from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.db import Database
from app.employees import Directory
from app.models import Employee

TZ = ZoneInfo("Asia/Tashkent")
# Payshanba, 2026-12-10 10:00
NOW = datetime(2026, 12, 10, 10, 0, tzinfo=TZ)
MANAGER = 111


@pytest.fixture
def db():
    d = Database(":memory:")
    for e in [
        Employee("aliyev_a", "Alisher Aliyev", ["Alisher", "Алишер"], "alisher_aliyev", google_email="alisher@example.com", groups=["dasturlash"]),
        Employee("karimova_d", "Dilnoza Karimova", ["Dilnoza", "Karimova"], "dilnoza_k", google_email="dilnoza@example.com", groups=["uslubiy"]),
        Employee("rahimov_b", "Bobur Rahimov", ["Bobur", "Rahimov"], "bobur_r", google_email="bobur@example.com", groups=["dasturlash"]),
        Employee("aliyev_s", "Sardor Aliyev", ["Sardor"], "sardor_a", google_email="sardor@example.com", groups=[]),
    ]:
        d.upsert_employee(e)
    return d


@pytest.fixture
def directory(db):
    return Directory(db, {"dasturlash": ["dasturlash bo'limi", "dasturchilar"]})


class FakeNotifier:
    def __init__(self):
        self.sent: list[tuple[int, str, object]] = []

    async def send(self, chat_id, text, buttons=None, reply_to=None):
        self.sent.append((chat_id, text, buttons))


class FakeCalendar:
    def __init__(self):
        self.events: dict[str, dict] = {}
        self.inserts = 0
        self.personal: set[int] = set()  # o'z hisobini ulagan xodimlar
        self.cancelled: list[tuple[str, str | None]] = []

    def account_for(self, employee):
        return f"emp:{employee['id']}" if employee.get("id") in self.personal else "admin"

    async def upsert(self, task, employee, drive_link=None, tg_link=None):
        from app.calendar_service import build_event, event_id_for

        eid = event_id_for(task["id"], employee["key"])
        if eid not in self.events:
            self.inserts += 1
        self.events[eid] = build_event(task, employee, "Asia/Tashkent", drive_link, tg_link)
        return eid

    async def cancel(self, event_id, account=None):
        self.cancelled.append((event_id, account))
        self.events.pop(event_id, None)


class FakeDrive:
    def __init__(self):
        self.folders: dict[str, list[dict]] = {}
        self.n = 0

    async def ensure_task_folder(self, emp_folder, name, email, task_id, title):
        emp_folder = emp_folder or f"emp-{name}"
        self.n += 1
        fid = f"task-{task_id}-{self.n}"
        self.folders[fid] = []
        return emp_folder, fid

    async def list_files(self, folder_id):
        return self.folders.get(folder_id, [])

    async def read_text(self, f):
        return f.get("_text", ""), None


class FakeLLM:
    """Oldindan berilgan javoblarni qaytaradi va chaqiruvlarni yozib boradi."""

    def __init__(self, json_reply=None, text_reply="Xulosa [F1]"):
        self.json_reply = json_reply or {}
        self.text_reply = text_reply
        self.calls: list[tuple] = []

    async def json(self, system, user, schema, name):
        self.calls.append(("json", user))
        return self.json_reply(user) if callable(self.json_reply) else self.json_reply

    async def text(self, system, user, max_tokens=4000):
        self.calls.append(("text", user))
        return self.text_reply
