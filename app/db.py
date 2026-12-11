"""SQLite ma'lumotlar bazasi: agentlar o'rtasidagi umumiy holat va idempotentlik kaliti.

Barcha agentlar bir-biri bilan shu baza orqali bog'lanadi. Tizim qayta ishga
tushganda holat yo'qolmaydi: qayta ishlangan xabarlar, taqvim voqealari va
ko'rilgan Drive fayllari shu yerda saqlanadi.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .models import Employee, TaskStatus, can_transition

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY,
    key TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '[]',
    groups TEXT NOT NULL DEFAULT '[]',
    telegram_username TEXT,
    telegram_id INTEGER,
    google_email TEXT,
    drive_folder_id TEXT,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    sender_id INTEGER,
    text TEXT NOT NULL,
    edit_date INTEGER NOT NULL DEFAULT 0,
    received_at TEXT NOT NULL,
    is_task INTEGER,
    llm_raw TEXT,
    UNIQUE(chat_id, message_id, edit_date)
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    seq INTEGER NOT NULL DEFAULT 0,          -- bitta xabardagi nechanchi topshiriq
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'normal',
    deadline TEXT,
    deadline_text TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    overdue_notified INTEGER NOT NULL DEFAULT 0,
    UNIQUE(chat_id, message_id, seq)
);

CREATE TABLE IF NOT EXISTS task_assignees (
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    calendar_event_id TEXT,
    calendar_account TEXT,                  -- 'admin' yoki 'emp:<id>' (voqea qaysi hisob taqvimida)
    drive_folder_id TEXT,
    submitted INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(task_id, employee_id)
);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY,
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    drive_file_id TEXT NOT NULL,
    name TEXT NOT NULL,
    mime_type TEXT,
    modified_time TEXT NOT NULL,
    uploaded_by TEXT,
    owner_verified INTEGER NOT NULL DEFAULT 0,
    is_late INTEGER NOT NULL DEFAULT 0,
    text TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(drive_file_id, modified_time)
);

CREATE TABLE IF NOT EXISTS summaries (
    id INTEGER PRIMARY KEY,
    task_id INTEGER REFERENCES tasks(id),
    kind TEXT NOT NULL,                       -- task | weekly
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    manager_decision TEXT                      -- accepted | rework
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    task_id INTEGER,
    details TEXT
);
"""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Database:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(task_assignees)")}
        if "calendar_account" not in cols:
            self.conn.execute("ALTER TABLE task_assignees ADD COLUMN calendar_account TEXT")
            self.conn.commit()

    # ---------- umumiy ----------
    def q(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, tuple(params)).fetchall()

    def one(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, tuple(params)).fetchone()

    def ex(self, sql: str, params: Iterable[Any] = ()) -> int:
        cur = self.conn.execute(sql, tuple(params))
        self.conn.commit()
        return cur.lastrowid

    def log(self, actor: str, action: str, task_id: int | None = None, **details: Any) -> None:
        self.ex(
            "INSERT INTO audit_log(at, actor, action, task_id, details) VALUES (?,?,?,?,?)",
            (_now(), actor, action, task_id, json.dumps(details, ensure_ascii=False, default=str)),
        )

    # ---------- xodimlar ----------
    def upsert_employee(self, e: Employee) -> int:
        self.ex(
            """INSERT INTO employees(key, full_name, aliases, groups, telegram_username, google_email)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(key) DO UPDATE SET full_name=excluded.full_name, aliases=excluded.aliases,
                 groups=excluded.groups, telegram_username=excluded.telegram_username,
                 google_email=excluded.google_email""",
            (e.key, e.full_name, json.dumps(e.aliases, ensure_ascii=False), json.dumps(e.groups),
             (e.telegram_username or "").lstrip("@").lower() or None, e.google_email),
        )
        return self.one("SELECT id FROM employees WHERE key=?", (e.key,))["id"]

    def employees(self) -> list[Employee]:
        return [self._emp(r) for r in self.q("SELECT * FROM employees WHERE active=1")]

    def employee(self, emp_id: int) -> Employee | None:
        r = self.one("SELECT * FROM employees WHERE id=?", (emp_id,))
        return self._emp(r) if r else None

    def employee_by_telegram(self, tg_id: int | None, username: str | None) -> Employee | None:
        r = None
        if tg_id:
            r = self.one("SELECT * FROM employees WHERE telegram_id=?", (tg_id,))
        if not r and username:
            r = self.one("SELECT * FROM employees WHERE telegram_username=?", (username.lstrip("@").lower(),))
        return self._emp(r) if r else None

    def set_google_email(self, emp_id: int, email: str) -> None:
        self.ex("UPDATE employees SET google_email=? WHERE id=?", (email.lower(), emp_id))

    def link_telegram(self, emp_id: int, tg_id: int) -> None:
        self.ex("UPDATE employees SET telegram_id=? WHERE id=?", (tg_id, emp_id))

    def set_employee_folder(self, emp_id: int, folder_id: str) -> None:
        self.ex("UPDATE employees SET drive_folder_id=? WHERE id=?", (folder_id, emp_id))

    def employee_folder(self, emp_id: int) -> str | None:
        r = self.one("SELECT drive_folder_id FROM employees WHERE id=?", (emp_id,))
        return r["drive_folder_id"] if r else None

    @staticmethod
    def _emp(r: sqlite3.Row) -> Employee:
        return Employee(
            id=r["id"], key=r["key"], full_name=r["full_name"], aliases=json.loads(r["aliases"]),
            groups=json.loads(r["groups"]), telegram_username=r["telegram_username"],
            telegram_id=r["telegram_id"], google_email=r["google_email"],
        )

    # ---------- xabarlar (idempotentlik) ----------
    def save_message(self, chat_id: int, message_id: int, sender_id: int | None, text: str, edit_date: int = 0) -> bool:
        """Xabarni saqlaydi. Avval qayta ishlangan bo'lsa False qaytaradi."""
        try:
            self.ex(
                "INSERT INTO messages(chat_id, message_id, sender_id, text, edit_date, received_at) VALUES (?,?,?,?,?,?)",
                (chat_id, message_id, sender_id, text, edit_date, _now()),
            )
            return True
        except sqlite3.IntegrityError:
            return False

    def mark_message(self, chat_id: int, message_id: int, edit_date: int, is_task: bool, raw: str) -> None:
        self.ex("UPDATE messages SET is_task=?, llm_raw=? WHERE chat_id=? AND message_id=? AND edit_date=?",
                (int(is_task), raw, chat_id, message_id, edit_date))

    # ---------- topshiriqlar ----------
    def create_task(self, chat_id: int, message_id: int, seq: int, title: str, description: str,
                    priority: str, deadline: datetime | None, deadline_text: str | None,
                    status: TaskStatus, employee_ids: list[int]) -> int:
        existing = self.one("SELECT id FROM tasks WHERE chat_id=? AND message_id=? AND seq=?", (chat_id, message_id, seq))
        if existing:
            return existing["id"]
        now = _now()
        tid = self.ex(
            """INSERT INTO tasks(chat_id, message_id, seq, title, description, priority, deadline, deadline_text,
                                 status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (chat_id, message_id, seq, title, description, priority,
             deadline.isoformat() if deadline else None, deadline_text, status.value, now, now),
        )
        for eid in employee_ids:
            self.ex("INSERT OR IGNORE INTO task_assignees(task_id, employee_id) VALUES (?,?)", (tid, eid))
        self.log("parser", "task_created", tid, status=status.value, assignees=employee_ids)
        return tid

    def task(self, task_id: int) -> sqlite3.Row | None:
        return self.one("SELECT * FROM tasks WHERE id=?", (task_id,))

    def tasks_for_message(self, chat_id: int, message_id: int) -> list[sqlite3.Row]:
        return self.q("SELECT * FROM tasks WHERE chat_id=? AND message_id=? ORDER BY seq", (chat_id, message_id))

    def tasks_by_status(self, *statuses: TaskStatus) -> list[sqlite3.Row]:
        marks = ",".join("?" * len(statuses))
        return self.q(f"SELECT * FROM tasks WHERE status IN ({marks}) ORDER BY deadline", [s.value for s in statuses])

    def set_status(self, task_id: int, new: TaskStatus, actor: str = "system", force: bool = False) -> bool:
        row = self.task(task_id)
        if not row:
            return False
        old = TaskStatus(row["status"])
        if old == new:
            return True
        if not force and not can_transition(old, new):
            self.log(actor, "invalid_transition", task_id, old=old.value, new=new.value)
            return False
        self.ex("UPDATE tasks SET status=?, updated_at=? WHERE id=?", (new.value, _now(), task_id))
        self.log(actor, "status", task_id, old=old.value, new=new.value)
        return True

    def update_task(self, task_id: int, **fields: Any) -> None:
        if "deadline" in fields and isinstance(fields["deadline"], datetime):
            fields["deadline"] = fields["deadline"].isoformat()
        cols = ", ".join(f"{k}=?" for k in fields)
        self.ex(f"UPDATE tasks SET {cols}, updated_at=? WHERE id=?", [*fields.values(), _now(), task_id])
        self.log("system", "task_updated", task_id, **fields)

    def assignees(self, task_id: int) -> list[sqlite3.Row]:
        return self.q(
            """SELECT ta.*, e.full_name, e.google_email, e.telegram_id, e.telegram_username, e.key
               FROM task_assignees ta JOIN employees e ON e.id = ta.employee_id WHERE ta.task_id=?""",
            (task_id,),
        )

    def set_assignee_field(self, task_id: int, employee_id: int, **fields: Any) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        self.ex(f"UPDATE task_assignees SET {cols} WHERE task_id=? AND employee_id=?", [*fields.values(), task_id, employee_id])

    def assignment_by_folder(self, folder_id: str) -> sqlite3.Row | None:
        return self.one("SELECT * FROM task_assignees WHERE drive_folder_id=?", (folder_id,))

    # ---------- hisobotlar ----------
    def add_report(self, task_id: int, employee_id: int, file_id: str, name: str, mime: str | None,
                   modified_time: str, uploaded_by: str | None, owner_verified: bool, is_late: bool,
                   text: str | None) -> int | None:
        try:
            rid = self.ex(
                """INSERT INTO reports(task_id, employee_id, drive_file_id, name, mime_type, modified_time,
                     uploaded_by, owner_verified, is_late, text, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (task_id, employee_id, file_id, name, mime, modified_time, uploaded_by,
                 int(owner_verified), int(is_late), text, _now()),
            )
        except sqlite3.IntegrityError:
            return None  # bu fayl versiyasi allaqachon ko'rilgan
        self.set_assignee_field(task_id, employee_id, submitted=1)
        self.log("drive", "report_added", task_id, file=name, late=is_late, verified=owner_verified)
        return rid

    def final_reports(self, task_id: int) -> list[sqlite3.Row]:
        """Har bir xodim uchun har bir fayl nomining eng oxirgi versiyasi yakuniy hisoblanadi."""
        return self.q(
            """SELECT r.*, e.full_name FROM reports r JOIN employees e ON e.id = r.employee_id
               WHERE r.task_id=? AND r.id IN (
                   SELECT id FROM reports r2 WHERE r2.task_id=r.task_id AND r2.drive_file_id=r.drive_file_id
                   ORDER BY modified_time DESC LIMIT 1)
               ORDER BY e.full_name, r.name""",
            (task_id,),
        )

    def all_submitted(self, task_id: int) -> bool:
        r = self.one("SELECT COUNT(*) AS n, SUM(submitted) AS s FROM task_assignees WHERE task_id=?", (task_id,))
        return bool(r["n"]) and r["n"] == (r["s"] or 0)

    def save_summary(self, task_id: int | None, kind: str, text: str) -> int:
        sid = self.ex("INSERT INTO summaries(task_id, kind, text, created_at) VALUES (?,?,?,?)", (task_id, kind, text, _now()))
        self.log("reporter", "summary_saved", task_id, kind=kind, summary_id=sid)
        return sid

    def search_summaries(self, query: str, limit: int = 5) -> list[sqlite3.Row]:
        return self.q("SELECT * FROM summaries WHERE text LIKE ? ORDER BY created_at DESC LIMIT ?", (f"%{query}%", limit))
