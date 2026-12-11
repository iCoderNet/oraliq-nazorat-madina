"""Calendar agenti: topshiriqni Google Calendar voqeasiga aylantiradi.

Idempotentlik: voqea ID'si topshiriq va xodimdan deterministik hosil qilinadi
(sha1 -> base32hex alifbosidagi hex). Xabar ikki marta qayta ishlansa ham Google
ikkinchi insert'ni 409 bilan rad etadi va biz shu voqeani yangilaymiz - takror voqea bo'lmaydi.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import random
from datetime import datetime, timedelta
from typing import Any, Callable

log = logging.getLogger(__name__)


def event_id_for(task_id: int, employee_key: str, salt: str = "oraliq") -> str:
    return "tn" + hashlib.sha1(f"{salt}:{task_id}:{employee_key}".encode()).hexdigest()


def build_event(task: dict, employee: dict, tz_name: str, drive_link: str | None, tg_link: str | None) -> dict:
    deadline = datetime.fromisoformat(task["deadline"])
    start = deadline - timedelta(minutes=30)  # muddatdan oldingi 30 daqiqalik "deadline" voqeasi
    desc = [
        f"Topshiriq #T-{task['id']}",
        "",
        task.get("description") or task["title"],
        "",
        f"Muddat: {deadline:%d.%m.%Y %H:%M}",
        f"Ustuvorlik: {task.get('priority', 'normal')}",
    ]
    if drive_link:
        desc.append(f"Hisobotni shu papkaga yuklang: {drive_link}")
    if tg_link:
        desc.append(f"Asl Telegram xabari: {tg_link}")
    desc.append("\nAvtomatik yaratildi (Oraliq-Nazorat agent). Qo'lda o'zgartirmang.")
    body: dict[str, Any] = {
        "summary": f"[T-{task['id']}] {task['title']}",
        "description": "\n".join(desc),
        "start": {"dateTime": start.isoformat(), "timeZone": tz_name},
        "end": {"dateTime": deadline.isoformat(), "timeZone": tz_name},
        "reminders": {"useDefault": False, "overrides": [
            {"method": "popup", "minutes": 24 * 60},
            {"method": "popup", "minutes": 60},
        ]},
        "extendedProperties": {"private": {"task_id": str(task["id"]), "employee": employee["key"]}},
    }
    if employee.get("google_email"):
        body["attendees"] = [{"email": employee["google_email"]}]
    return body


def with_retry(fn: Callable[[], Any], tries: int = 5) -> Any:
    """429 va 5xx xatolarda eksponensial kutish bilan qayta urinish."""
    from googleapiclient.errors import HttpError

    delay = 1.0
    for attempt in range(tries):
        try:
            return fn()
        except HttpError as exc:
            status = int(exc.resp.status)
            if status in (403, 429, 500, 502, 503, 504) and attempt < tries - 1 and (
                status != 403 or b"rateLimitExceeded" in (exc.content or b"") or b"userRateLimit" in (exc.content or b"")
            ):
                import time

                time.sleep(delay + random.random())
                delay *= 2
                continue
            raise


class CalendarService:
    def __init__(self, service, calendar_id: str, tz_name: str):
        self.svc = service  # googleapiclient discovery resource
        self.calendar_id = calendar_id
        self.tz_name = tz_name

    @classmethod
    def from_credentials(cls, creds, calendar_id: str, tz_name: str) -> "CalendarService":
        from googleapiclient.discovery import build

        return cls(build("calendar", "v3", credentials=creds, cache_discovery=False), calendar_id, tz_name)

    def _upsert_sync(self, event_id: str, body: dict) -> str:
        from googleapiclient.errors import HttpError

        events = self.svc.events()
        try:
            with_retry(lambda: events.insert(calendarId=self.calendar_id, body={**body, "id": event_id},
                                             sendUpdates="all").execute())
            log.info("Voqea yaratildi %s", event_id)
        except HttpError as exc:
            if int(exc.resp.status) != 409:
                raise
            # allaqachon bor (yoki o'chirilgan) - yangilaymiz va tiklaymiz
            with_retry(lambda: events.update(calendarId=self.calendar_id, eventId=event_id,
                                             body={**body, "status": "confirmed"}, sendUpdates="all").execute())
            log.info("Voqea yangilandi %s", event_id)
        return event_id

    async def upsert(self, task: dict, employee: dict, drive_link: str | None = None, tg_link: str | None = None) -> str:
        body = build_event(task, employee, self.tz_name, drive_link, tg_link)
        return await asyncio.to_thread(self._upsert_sync, event_id_for(task["id"], employee["key"]), body)

    async def cancel(self, event_id: str) -> None:
        from googleapiclient.errors import HttpError

        def _do():
            try:
                with_retry(lambda: self.svc.events().delete(calendarId=self.calendar_id, eventId=event_id,
                                                            sendUpdates="all").execute())
            except HttpError as exc:
                if int(exc.resp.status) not in (404, 410):
                    raise

        await asyncio.to_thread(_do)
