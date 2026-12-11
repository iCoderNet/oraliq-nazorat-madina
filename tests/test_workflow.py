"""To'liq sikl: xabar -> tasdiqlash -> taqvim -> Drive hisobot -> umumlashtirish -> menejer qarori."""
from datetime import timedelta

import pytest

from app.extractor import LLMExtractor
from app.models import TaskStatus
from app.summarizer import Summarizer
from app.workflow import Workflow
from tests.conftest import MANAGER, NOW, TZ, FakeCalendar, FakeDrive, FakeLLM, FakeNotifier

CHAT = -1001234567890


def task_json(assignees, iso="2026-12-11T15:00", title="O'quv reja"):
    return {"is_task": True, "reason": "", "tasks": [{
        "title": title, "description": title + " tayyorlash", "assignees": assignees,
        "deadline_text": "juma 15:00", "deadline_iso": iso, "priority": "normal", "confidence": 0.9}]}


@pytest.fixture
def make_wf(db, directory):
    def _make(json_reply, auto=False, clock=None):
        llm = FakeLLM(json_reply, text_reply="<b>Qisqa xulosa</b>\nReja tayyor [F1]\nUydirma [F9]")
        wf = Workflow(db=db, directory=directory, extractor=LLMExtractor(llm, TZ), notifier=FakeNotifier(),
                      calendar=FakeCalendar(), drive=FakeDrive(), summarizer=Summarizer(llm),
                      manager_ids={MANAGER}, tz=TZ, auto_confirm=auto, _now=clock or (lambda: NOW))
        db.link_telegram(db.employee_by_telegram(None, "dilnoza_k").id, 222)
        return wf
    return _make


async def test_non_manager_ignored(make_wf):
    wf = make_wf(task_json(["@dilnoza_k"]))
    assert await wf.handle_message(CHAT, 1, 999, "@dilnoza_k ertaga rejani yuboring") == []
    assert wf.db.q("SELECT * FROM tasks") == []


async def test_full_cycle(make_wf):
    wf = make_wf(task_json(["@dilnoza_k"]))
    replies = await wf.handle_message(CHAT, 10, MANAGER, "@dilnoza_k juma 15:00 gacha o'quv rejani tayyorlang")
    assert len(replies) == 1 and replies[0].buttons[0][0][1].startswith("confirm:")
    tid = int(replies[0].buttons[0][0][1].split(":")[1])
    assert wf.db.task(tid)["status"] == TaskStatus.PENDING_CONFIRMATION

    msg = await wf.confirm(tid)
    assert "Taqvimga qo'shildi" in msg
    assert wf.db.task(tid)["status"] == TaskStatus.SCHEDULED
    assert wf.calendar.inserts == 1
    ev = next(iter(wf.calendar.events.values()))
    assert ev["end"]["dateTime"].startswith("2026-12-11T15:00")
    assert ev["attendees"] == [{"email": "dilnoza@example.com"}]
    assert "drive.google.com" in ev["description"]
    assert any(cid == 222 for cid, _, _ in wf.notifier.sent)  # xodim xabardor qilindi

    folder = wf.db.assignees(tid)[0]["drive_folder_id"]
    wf.drive.folders[folder].append({"id": "f1", "name": "hisobot.docx", "mimeType": "x", "modifiedTime": "2026-12-11T05:00:00Z",
                                     "owners": [{"emailAddress": "dilnoza@example.com"}], "_text": "Reja tayyorlandi, 12 bet."})
    assert await wf.poll_drive() == 1
    assert await wf.poll_drive() == 0  # takroriy fayl qayta ishlanmaydi
    assert wf.db.task(tid)["status"] == TaskStatus.REPORT_UPLOADED

    summary = wf.db.one("SELECT text FROM summaries WHERE task_id=?", (tid,))["text"]
    assert "[F1]" in summary and "[F9]" not in summary  # uydirma manba olib tashlandi
    assert "olib tashlandi" in summary

    assert "Yakunlandi" in await wf.decide(tid, accepted=True)
    assert wf.db.task(tid)["status"] == TaskStatus.COMPLETED


async def test_idempotent_message(make_wf):
    wf = make_wf(task_json(["@dilnoza_k"]), auto=True)
    await wf.handle_message(CHAT, 11, MANAGER, "@dilnoza_k juma 15:00 gacha reja")
    assert await wf.handle_message(CHAT, 11, MANAGER, "@dilnoza_k juma 15:00 gacha reja") == []
    assert len(wf.db.q("SELECT * FROM tasks")) == 1
    assert wf.calendar.inserts == 1


async def test_calendar_upsert_is_idempotent(make_wf):
    wf = make_wf(task_json(["@dilnoza_k"]), auto=True)
    await wf.handle_message(CHAT, 12, MANAGER, "@dilnoza_k juma 15:00 gacha reja")
    tid = wf.db.q("SELECT id FROM tasks")[0]["id"]
    await wf._sync_calendar(tid)
    await wf._sync_calendar(tid)
    assert wf.calendar.inserts == 1 and len(wf.calendar.events) == 1


async def test_edit_updates_deadline(make_wf):
    replies = {"r": task_json(["@dilnoza_k"])}
    wf = make_wf(lambda user: replies["r"], auto=True)
    await wf.handle_message(CHAT, 13, MANAGER, "@dilnoza_k juma 15:00 gacha reja")
    replies["r"] = task_json(["@dilnoza_k"], iso="2026-12-14T12:00")
    out = await wf.handle_message(CHAT, 13, MANAGER, "@dilnoza_k dushanba 12:00 gacha reja", edit_date=5)
    assert "yangilandi" in out[0].text
    ev = next(iter(wf.calendar.events.values()))
    assert ev["end"]["dateTime"].startswith("2026-12-14T12:00")
    assert wf.calendar.inserts == 1


async def test_missing_deadline_asks_clarification(make_wf):
    wf = make_wf(task_json(["@dilnoza_k"], iso=None) | {})
    wf.extractor.llm.json_reply["tasks"][0]["deadline_text"] = None
    out = await wf.handle_message(CHAT, 14, MANAGER, "@dilnoza_k rejani tayyorlang")
    assert "aniqlashtirish" in out[0].text and "muddat" in out[0].text
    assert wf.calendar.inserts == 0


async def test_ambiguous_assignee(make_wf):
    wf = make_wf(task_json(["Aliyev"]))
    out = await wf.handle_message(CHAT, 15, MANAGER, "Aliyev ertaga hisobot bersin")
    assert "bir nechta xodimga mos" in out[0].text


async def test_past_deadline_flagged(make_wf):
    wf = make_wf(task_json(["@dilnoza_k"], iso="2026-12-01T10:00"))
    out = await wf.handle_message(CHAT, 16, MANAGER, "@dilnoza_k 1-dekabrgacha")
    assert "o'tib ketgan" in out[0].text


async def test_group_assignment_creates_event_per_employee(make_wf):
    wf = make_wf(task_json(["dasturlash bo'limi"]), auto=True)
    await wf.handle_message(CHAT, 17, MANAGER, "Dasturlash bo'limi juma 15:00 gacha")
    assert wf.calendar.inserts == 2


async def test_cancel_removes_events(make_wf):
    wf = make_wf(task_json(["@dilnoza_k"]), auto=True)
    await wf.handle_message(CHAT, 18, MANAGER, "@dilnoza_k juma 15:00 gacha reja")
    tid = wf.db.q("SELECT id FROM tasks")[0]["id"]
    await wf.cancel(tid)
    assert wf.calendar.events == {}
    assert wf.db.task(tid)["status"] == TaskStatus.CANCELLED


async def test_overdue_and_late_report(make_wf):
    clock = {"now": NOW}
    wf = make_wf(task_json(["@dilnoza_k"]), auto=True, clock=lambda: clock["now"])
    await wf.handle_message(CHAT, 19, MANAGER, "@dilnoza_k juma 15:00 gacha reja")
    tid = wf.db.q("SELECT id FROM tasks")[0]["id"]
    clock["now"] = NOW + timedelta(days=2)
    assert await wf.check_deadlines() == 1
    assert wf.db.task(tid)["status"] == TaskStatus.OVERDUE
    assert any("muddati o'tdi" in t for c, t, _ in wf.notifier.sent if c == MANAGER)

    folder = wf.db.assignees(tid)[0]["drive_folder_id"]
    wf.drive.folders[folder].append({"id": "f2", "name": "kech.pdf", "mimeType": "application/pdf",
                                     "modifiedTime": "2026-12-12T06:00:00Z",
                                     "lastModifyingUser": {"emailAddress": "begona@example.com"}, "_text": "Hisobot"})
    await wf.poll_drive()
    r = wf.db.one("SELECT * FROM reports WHERE drive_file_id='f2'")
    assert r["is_late"] == 1 and r["owner_verified"] == 0
