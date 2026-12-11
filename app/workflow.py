"""Orkestrator: agentlarni (tahlilchi, Calendar, Drive, hisobotchi, xabarchi) bitta siklga bog'laydi.

Telegram'dan mustaqil - shuning uchun testlarda soxta (mock) xizmatlar bilan to'liq sinab ko'riladi.
"""
from __future__ import annotations

import html
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

from .dates import human
from .db import Database
from .drive_service import folder_link, uploaded_by_employee
from .employees import Directory
from .models import OPEN_STATUSES, ExtractionResult, TaskStatus
from .summarizer import Source, Summarizer, weekly_digest

log = logging.getLogger(__name__)


class Notifier(Protocol):
    async def send(self, chat_id: int, text: str, buttons: list[list[tuple[str, str]]] | None = None,
                   reply_to: int | None = None) -> None: ...


@dataclass
class Reply:
    text: str
    buttons: list[list[tuple[str, str]]] | None = None


@dataclass
class Workflow:
    db: Database
    directory: Directory
    extractor: Any
    notifier: Notifier
    calendar: Any | None
    drive: Any | None
    summarizer: Summarizer | None
    manager_ids: set[int]
    tz: Any
    auto_confirm: bool = False
    _now: Any = field(default=None)

    def now(self) -> datetime:
        return self._now() if self._now else datetime.now(self.tz)

    @staticmethod
    def tg_link(chat_id: int, message_id: int) -> str | None:
        s = str(chat_id)
        return f"https://t.me/c/{s[4:]}/{message_id}" if s.startswith("-100") else None

    # =============== 1-2. Xabarni o'qish va tahlil ===============
    async def handle_message(self, chat_id: int, message_id: int, sender_id: int, text: str,
                             edit_date: int = 0, reply_to_text: str | None = None) -> list[Reply]:
        if sender_id not in self.manager_ids:
            return []  # faqat menejer xabarlari tahlil qilinadi (soxta topshiriqdan himoya)
        if not self.db.save_message(chat_id, message_id, sender_id, text, edit_date):
            log.info("Xabar %s/%s allaqachon qayta ishlangan", chat_id, message_id)
            return []
        result, raw = await self.extractor.extract(text, self.now(), reply_to_text)
        self.db.mark_message(chat_id, message_id, edit_date, result.is_task, raw)

        existing = self.db.tasks_for_message(chat_id, message_id)
        if edit_date and existing:
            return await self._apply_edit(existing, result)
        if not result.is_task:
            return []
        return [await self._register(chat_id, message_id, seq, t) for seq, t in enumerate(result.tasks)]

    async def _register(self, chat_id: int, message_id: int, seq: int, t) -> Reply:
        res = self.directory.resolve(t.assignees)
        problems = []
        if not t.assignees:
            problems.append("ijrochi ko'rsatilmagan")
        if res.unknown:
            problems.append("noma'lum xodim: " + ", ".join(res.unknown))
        for name, cands in res.ambiguous.items():
            problems.append(f"«{name}» bir nechta xodimga mos: " + ", ".join(c.full_name for c in cands))
        if t.deadline is None:
            problems.append("muddat ko'rsatilmagan")
        elif t.deadline < self.now():
            problems.append(f"muddat o'tib ketgan sana ({human(t.deadline)})")

        status = TaskStatus.NEEDS_CLARIFICATION if problems else (
            TaskStatus.NEW if self.auto_confirm else TaskStatus.PENDING_CONFIRMATION)
        tid = self.db.create_task(chat_id, message_id, seq, t.title, t.description, t.priority,
                                  t.deadline, t.deadline_text, status, [e.id for e in res.employees])
        card = self._card(tid)
        if problems:
            return Reply(
                f"❓ Topshiriqni aniqlashtirish kerak:\n{card}\n\n• " + "\n• ".join(problems) +
                "\n\nXabarni tahrirlang (edit) yoki to'liq ma'lumot bilan qayta yozing.",
                [[("❌ Bekor qilish", f"cancel:{tid}")]],
            )
        if self.auto_confirm:
            return Reply(await self.confirm(tid, actor="auto"))
        return Reply(f"📝 Yangi topshiriq aniqlandi:\n{card}\n\nTaqvimga qo'shaymi?",
                     [[("✅ Tasdiqlash", f"confirm:{tid}"), ("❌ Bekor", f"cancel:{tid}")]])

    def _card(self, tid: int) -> str:
        t = self.db.task(tid)
        names = ", ".join(a["full_name"] for a in self.db.assignees(tid)) or "—"
        dl = human(datetime.fromisoformat(t["deadline"])) if t["deadline"] else "—"
        return (f"<b>T-{tid}: {html.escape(t['title'])}</b>\n👤 {html.escape(names)}\n⏰ {dl}"
                f"\n⚡ {t['priority']}")

    async def _apply_edit(self, existing, result: ExtractionResult) -> list[Reply]:
        """Menejer xabarni tahrirlasa: muddat/nom yangilanadi, taqvim voqeasi ham yangilanadi."""
        replies = []
        if not result.is_task:
            for row in existing:
                replies.append(Reply(await self.cancel(row["id"], actor="edit")))
            return replies
        for row, t in zip(existing, result.tasks):
            res = self.directory.resolve(t.assignees)
            self.db.update_task(row["id"], title=t.title, description=t.description, priority=t.priority,
                                deadline=t.deadline, deadline_text=t.deadline_text)
            for e in res.employees:
                self.db.ex("INSERT OR IGNORE INTO task_assignees(task_id, employee_id) VALUES (?,?)", (row["id"], e.id))
            status = TaskStatus(row["status"])
            ready = res.ok and t.deadline is not None
            if status == TaskStatus.NEEDS_CLARIFICATION and ready:
                if self.auto_confirm:
                    replies.append(Reply(await self.confirm(row["id"], actor="edit")))
                else:
                    self.db.set_status(row["id"], TaskStatus.PENDING_CONFIRMATION, "edit")
                    replies.append(Reply(f"📝 Aniqlashtirildi:\n{self._card(row['id'])}\n\nTaqvimga qo'shaymi?",
                                         [[("✅ Tasdiqlash", f"confirm:{row['id']}"), ("❌ Bekor", f"cancel:{row['id']}")]]))
            elif status in OPEN_STATUSES:
                await self._sync_calendar(row["id"])
                replies.append(Reply(f"✏️ Topshiriq yangilandi:\n{self._card(row['id'])}"))
        return replies

    # =============== 3. Taqvimga qo'shish ===============
    async def confirm(self, task_id: int, actor: str = "manager") -> str:
        t = self.db.task(task_id)
        if not t or TaskStatus(t["status"]) not in (TaskStatus.PENDING_CONFIRMATION, TaskStatus.NEW):
            return "Bu topshiriq allaqachon qayta ishlangan."
        await self._sync_calendar(task_id)
        self.db.set_status(task_id, TaskStatus.SCHEDULED, actor)
        for a in self.db.assignees(task_id):
            if a["telegram_id"]:
                link = folder_link(a["drive_folder_id"]) if a["drive_folder_id"] else None
                msg = (f"📌 Sizga yangi topshiriq:\n{self._card(task_id)}\n\n{html.escape(t['description'])}"
                       + (f"\n\n📁 Hisobotni shu papkaga yuklang: {link}" if link else ""))
                await self.notifier.send(a["telegram_id"], msg)
        return f"✅ Taqvimga qo'shildi:\n{self._card(task_id)}"

    async def _sync_calendar(self, task_id: int) -> None:
        t = dict(self.db.task(task_id))
        for a in self.db.assignees(task_id):
            folder = a["drive_folder_id"]
            if self.drive and not folder:
                emp_folder = self.db.employee_folder(a["employee_id"])
                emp_folder, folder = await self.drive.ensure_task_folder(
                    emp_folder, a["full_name"], a["google_email"], task_id, t["title"])
                self.db.set_employee_folder(a["employee_id"], emp_folder)
                self.db.set_assignee_field(task_id, a["employee_id"], drive_folder_id=folder)
            if self.calendar and t["deadline"]:
                emp = {"id": a["employee_id"], "key": a["key"], "google_email": a["google_email"]}
                account = self.calendar.account_for(emp)
                if a["calendar_event_id"] and a["calendar_account"] and a["calendar_account"] != account:
                    # xodim keyinroq o'z hisobini uladi - eski voqeani mudir taqvimidan ko'chiramiz
                    await self.calendar.cancel(a["calendar_event_id"], a["calendar_account"])
                eid = await self.calendar.upsert(
                    t, emp, folder_link(folder) if folder else None, self.tg_link(t["chat_id"], t["message_id"]))
                if eid:
                    self.db.set_assignee_field(task_id, a["employee_id"], calendar_event_id=eid, calendar_account=account)
        self.db.log("calendar", "synced", task_id)

    async def cancel(self, task_id: int, actor: str = "manager") -> str:
        t = self.db.task(task_id)
        if not t:
            return "Topshiriq topilmadi."
        if not self.db.set_status(task_id, TaskStatus.CANCELLED, actor):
            return f"T-{task_id} ni bekor qilib bo'lmaydi (holati: {t['status']})."
        for a in self.db.assignees(task_id):
            if self.calendar and a["calendar_event_id"]:
                await self.calendar.cancel(a["calendar_event_id"], a["calendar_account"])
            if a["telegram_id"] and t["status"] in {s.value for s in OPEN_STATUSES}:
                await self.notifier.send(a["telegram_id"], f"🚫 T-{task_id} «{html.escape(t['title'])}» bekor qilindi.")
        return f"🚫 T-{task_id} bekor qilindi."

    # =============== Google hisobini ulash ===============
    async def on_google_connected(self, subject: str, telegram_id: int, email: str | None) -> str:
        if subject == "manager":
            self.db.log("oauth", "manager_connected", email=email)
            return (f"✅ Google hisobingiz ulandi: {html.escape(email or '')}\n"
                    "Drive'da «Kafedra hisobotlari» papkasi avtomatik yaratiladi, topshiriqlar taqvimingizga yoziladi.")
        emp_id = int(subject.split(":")[1])
        emp = self.db.employee(emp_id)
        note = ""
        if email and emp and (emp.google_email or "").lower() != email.lower():
            if emp.google_email:
                note = f"\n(Ro'yxatdagi e-pochta {html.escape(emp.google_email)} edi, {html.escape(email)} ga yangilandi.)"
                await self._to_managers(f"ℹ️ {html.escape(emp.full_name)} Google hisobini uladi: {html.escape(email)} "
                                        f"(avval {html.escape(emp.google_email)})")
            self.db.set_google_email(emp_id, email)
        self.db.log("oauth", "employee_connected", employee=emp_id, email=email)
        moved = 0
        for t in self.db.q("""SELECT t.id FROM tasks t JOIN task_assignees a ON a.task_id=t.id
                              WHERE a.employee_id=? AND t.status IN (?,?,?,?)""",
                           (emp_id, *(s.value for s in OPEN_STATUSES))):
            await self._sync_calendar(t["id"])
            moved += 1
        extra = f"\nOchiq {moved} ta topshiriq taqvimingizga qo'shildi." if moved else ""
        return (f"✅ Google hisobingiz ulandi: {html.escape(email or '')}\n"
                f"Endi topshiriqlar to'g'ridan-to'g'ri sizning Google Calendar'ingizga yoziladi.{extra}{note}")

    # =============== 4-5. Drive hisobotlarini yig'ish ===============
    async def poll_drive(self) -> int:
        if not self.drive:
            return 0
        new_count = 0
        open_tasks = self.db.tasks_by_status(*OPEN_STATUSES, TaskStatus.REPORT_UPLOADED)
        for t in open_tasks:
            for a in self.db.assignees(t["id"]):
                if not a["drive_folder_id"]:
                    continue
                for f in await self.drive.list_files(a["drive_folder_id"]):
                    if self.db.one("SELECT 1 FROM reports WHERE drive_file_id=? AND modified_time=?",
                                   (f["id"], f["modifiedTime"])):
                        continue
                    new_count += await self._ingest(dict(t), a, f)
        return new_count

    async def _ingest(self, t: dict, a, f: dict) -> int:
        try:
            text, image = await self.drive.read_text(f)
            if image is not None and self.summarizer:
                text = await self.summarizer.transcribe_image(image, f.get("mimeType", "image/png"))
        except Exception as exc:  # noqa: BLE001 - bitta buzuq fayl butun siklni to'xtatmasin
            log.exception("Faylni o'qib bo'lmadi %s", f.get("name"))
            text = f"[Matn ajratilmadi: {exc}]"
        verified, uploader = uploaded_by_employee(f, a["google_email"])
        modified = datetime.fromisoformat(f["modifiedTime"].replace("Z", "+00:00")).astimezone(self.tz)
        late = bool(t["deadline"]) and modified > datetime.fromisoformat(t["deadline"])
        rid = self.db.add_report(t["id"], a["employee_id"], f["id"], f["name"], f.get("mimeType"),
                                 f["modifiedTime"], uploader, verified, late, text)
        if rid is None:
            return 0
        self.db.set_status(t["id"], TaskStatus.REPORT_UPLOADED, "drive")
        note = f"📥 T-{t['id']}: {html.escape(a['full_name'])} hisobot yukladi — {html.escape(f['name'])}"
        if late:
            note += " (⏰ muddatdan keyin)"
        if not verified:
            note += f"\n⚠️ Faylni {html.escape(uploader or 'nomaʼlum')} yuklagan, xodim emas"
        if not (text or "").strip():
            note += "\n⚠️ Fayl bo'sh yoki matni o'qilmadi"
        await self._to_managers(note)
        if self.db.all_submitted(t["id"]):
            await self.summarize(t["id"])
        return 1

    # =============== 5-6. Umumlashtirish va menejerga yuborish ===============
    async def summarize(self, task_id: int) -> str:
        t = dict(self.db.task(task_id))
        reports = self.db.final_reports(task_id)
        sources = [Source(f"F{i}", r["full_name"], r["name"], r["text"] or "", bool(r["is_late"]), bool(r["owner_verified"]))
                   for i, r in enumerate(reports, 1)]
        missing = [a["full_name"] for a in self.db.assignees(task_id) if not a["submitted"]]
        if not sources:
            text = f"📋 T-{task_id}: hali hisobot yuklanmagan. Kutilmoqda: {', '.join(missing)}"
        elif self.summarizer:
            text = await self.summarizer.summarize_task(t, sources, missing)
        else:
            text = f"📋 T-{task_id}: {len(sources)} ta hisobot yuklandi (LLM sozlanmagan)."
        self.db.save_summary(task_id, "task", text)
        await self._to_managers(text, [[("👍 Qabul qilindi", f"accept:{task_id}"), ("🔁 Qayta ishlash", f"rework:{task_id}")]])
        return text

    async def decide(self, task_id: int, accepted: bool) -> str:
        new = TaskStatus.COMPLETED if accepted else TaskStatus.REWORK
        if not self.db.set_status(task_id, new, "manager"):
            return "Holatni o'zgartirib bo'lmadi."
        self.db.ex("UPDATE summaries SET manager_decision=? WHERE id=(SELECT MAX(id) FROM summaries WHERE task_id=?)",
                   ("accepted" if accepted else "rework", task_id))
        t = self.db.task(task_id)
        for a in self.db.assignees(task_id):
            if not accepted:
                self.db.set_assignee_field(task_id, a["employee_id"], submitted=0)
            if a["telegram_id"]:
                msg = (f"✅ T-{task_id} «{html.escape(t['title'])}» qabul qilindi. Rahmat!" if accepted else
                       f"🔁 T-{task_id} «{html.escape(t['title'])}» qayta ishlash uchun qaytarildi. Yangi versiyani o'sha papkaga yuklang.")
                await self.notifier.send(a["telegram_id"], msg)
        return "✅ Yakunlandi." if accepted else "🔁 Qayta ishlashga qaytarildi."

    # =============== Muddat nazorati ===============
    async def check_deadlines(self) -> int:
        now = self.now()
        n = 0
        for t in self.db.tasks_by_status(TaskStatus.SCHEDULED, TaskStatus.IN_PROGRESS, TaskStatus.REWORK):
            if not t["deadline"]:
                continue
            dl = datetime.fromisoformat(t["deadline"])
            pending = [a for a in self.db.assignees(t["id"]) if not a["submitted"]]
            if dl < now:
                self.db.set_status(t["id"], TaskStatus.OVERDUE, "scheduler")
                for a in pending:
                    if a["telegram_id"]:
                        await self.notifier.send(a["telegram_id"], f"⏰ T-{t['id']} «{html.escape(t['title'])}» muddati o'tdi. Iltimos, hisobotni tezroq yuklang.")
                names = ", ".join(a["full_name"] for a in pending) or "—"
                await self._to_managers(f"⚠️ T-{t['id']} «{html.escape(t['title'])}» muddati o'tdi. Hisobot yo'q: {html.escape(names)}")
                n += 1
            elif dl - now < timedelta(hours=24) and not t["overdue_notified"]:
                self.db.update_task(t["id"], overdue_notified=1)  # 24 soat oldin bir marta eslatma
                for a in pending:
                    if a["telegram_id"]:
                        await self.notifier.send(a["telegram_id"], f"🔔 Eslatma: T-{t['id']} «{html.escape(t['title'])}» muddati {human(dl)}.")
        return n

    async def weekly_report(self) -> str:
        since = (self.now() - timedelta(days=7)).isoformat()
        rows = [dict(r) for r in self.db.q("SELECT * FROM tasks WHERE updated_at >= ? OR status='overdue'", (since,))]
        text = weekly_digest(rows, self.now())
        self.db.save_summary(None, "weekly", text)
        await self._to_managers(text)
        return text

    async def _to_managers(self, text: str, buttons=None) -> None:
        for mid in self.manager_ids:
            await self.notifier.send(mid, text, buttons)
