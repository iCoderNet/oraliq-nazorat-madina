import json
import time

import pytest
from cryptography.fernet import Fernet

from app.google_hub import ADMIN, CalendarRouter, GoogleHub
from app.oauth import (EMPLOYEE_SCOPES, MANAGER_SCOPES, OAuthManager, TokenStore, parse_redirect, sign_state,
                       verify_state)
from app.models import TaskStatus
from tests.test_workflow import CHAT, MANAGER, make_wf, task_json  # noqa: F401

SECRET = b"s" * 32


def test_state_roundtrip_and_tamper():
    st = sign_state(SECRET, "emp:3")
    assert verify_state(SECRET, st) == "emp:3"
    assert verify_state(b"x" * 32, st) is None
    assert verify_state(SECRET, st[:-2] + "AA") is None
    assert verify_state(SECRET, "garbage") is None


def test_state_expires(monkeypatch):
    st = sign_state(SECRET, "manager")
    monkeypatch.setattr(time, "time", lambda: 10**10)
    assert verify_state(SECRET, st) is None


def test_parse_redirect():
    url = "http://localhost:8080/oauth/callback?state=abc&code=4/0Ab-xyz&scope=email"
    assert parse_redirect(url) == ("4/0Ab-xyz", "abc")
    assert parse_redirect("salom") is None


def test_scopes_least_privilege():
    assert not any("drive" in s for s in EMPLOYEE_SCOPES)
    assert any("calendar.events" in s for s in EMPLOYEE_SCOPES)
    assert not any(s.endswith("/calendar") for s in MANAGER_SCOPES)  # to'liq taqvim boshqaruvi so'ralmaydi


def test_token_store_encrypts(db):
    store = TokenStore(db, Fernet.generate_key())
    store.save("emp:1", "a@x.uz", EMPLOYEE_SCOPES, json.dumps({"refresh_token": "SECRET-RT"}))
    raw = db.one("SELECT token_enc FROM oauth_tokens")["token_enc"]
    assert b"SECRET-RT" not in raw
    info, email = store.load("emp:1")
    assert info["refresh_token"] == "SECRET-RT" and email == "a@x.uz"
    store.delete("emp:1")
    assert store.load("emp:1") is None


class FakeCreds:
    refresh_token = "rt"
    granted_scopes = MANAGER_SCOPES

    def to_json(self):
        return json.dumps({"refresh_token": "rt", "token": "at"})


class FakeFlow:
    code_verifier = "verifier-123"
    fetched = []

    def authorization_url(self, **kw):
        return "https://accounts.google.com/o/oauth2/auth?state=" + kw["state"], kw["state"]

    def fetch_token(self, code):
        FakeFlow.fetched.append(code)
        self.credentials = FakeCreds()


@pytest.fixture
def oauth(db, monkeypatch, tmp_path):
    secret = tmp_path / "client_secret.json"
    secret.write_text("{}")
    m = OAuthManager(TokenStore(db, Fernet.generate_key()), str(secret), "http://localhost:8080/oauth/callback", SECRET)
    monkeypatch.setattr(m, "_flow", lambda scopes, code_verifier=None: FakeFlow())
    monkeypatch.setattr(OAuthManager, "_email", staticmethod(lambda creds: "dilnoza.new@gmail.com"))
    return m


def test_finish_saves_token_once(oauth):
    url = oauth.start("emp:2", 222)
    state = url.split("state=")[1]
    res = oauth.finish("CODE1", state)
    assert res.subject == "emp:2" and res.telegram_id == 222 and res.email == "dilnoza.new@gmail.com"
    assert oauth.store.has("emp:2")
    with pytest.raises(ValueError):  # state bir martalik
        oauth.finish("CODE1", state)


def test_finish_rejects_forged_state(oauth):
    with pytest.raises(ValueError):
        oauth.finish("CODE", sign_state(b"other" * 8, "manager"))


def test_finish_rejects_missing_scope(oauth, monkeypatch):
    monkeypatch.setattr(FakeCreds, "granted_scopes", ["openid"])
    state = oauth.start("emp:2", 222).split("state=")[1]
    with pytest.raises(ValueError, match="ruxsatlar"):
        oauth.finish("C", state)


async def test_employee_connect_moves_event_and_updates_email(make_wf):
    wf = make_wf(task_json(["@dilnoza_k"]), auto=True)
    await wf.handle_message(CHAT, 50, MANAGER, "@dilnoza_k juma 15:00 gacha reja")
    tid = wf.db.q("SELECT id FROM tasks")[0]["id"]
    a = wf.db.assignees(tid)[0]
    assert a["calendar_account"] == "admin"

    emp_id = a["employee_id"]
    wf.calendar.personal.add(emp_id)
    text = await wf.on_google_connected(f"emp:{emp_id}", 222, "dilnoza.new@gmail.com")
    assert "ulandi" in text and "1 ta topshiriq" in text
    a = wf.db.assignees(tid)[0]
    assert a["calendar_account"] == f"emp:{emp_id}"
    assert wf.calendar.cancelled == [(a["calendar_event_id"], "admin")]  # eski taklif olib tashlandi
    assert wf.db.employee(emp_id).google_email == "dilnoza.new@gmail.com"
    assert any("Google hisobini uladi" in t for c, t, _ in wf.notifier.sent if c == MANAGER)
    assert wf.db.task(tid)["status"] == TaskStatus.SCHEDULED


class StubCal:
    def __init__(self, name):
        self.name = name
        self.calls = []

    async def upsert(self, task, employee, drive_link=None, tg_link=None):
        self.calls.append(employee)
        return f"{self.name}-ev"


async def test_router_prefers_personal_calendar(db, monkeypatch):
    store = TokenStore(db, Fernet.generate_key())
    store.save("emp:1", "a@x.uz", EMPLOYEE_SCOPES, "{}")
    oauth = OAuthManager(store, "missing.json", "http://localhost", SECRET)
    hub = GoogleHub(oauth, "Asia/Tashkent")
    cals = {"emp:1": StubCal("personal"), ADMIN: StubCal("admin")}
    monkeypatch.setattr(hub, "_calendar", lambda account: cals.get(account))
    monkeypatch.setattr(hub, "manager_creds", lambda: object())
    router = CalendarRouter(hub)
    task = {"id": 1}

    assert await router.upsert(task, {"id": 1, "key": "a", "google_email": "a@x.uz"}) == "personal-ev"
    assert cals["emp:1"].calls[0]["google_email"] is None  # o'z taqvimida o'zini taklif qilmaydi
    assert await router.upsert(task, {"id": 2, "key": "b", "google_email": "b@x.uz"}) == "admin-ev"
    assert cals[ADMIN].calls[0]["google_email"] == "b@x.uz"  # mudir taqvimi + xodim taklif qilinadi
    assert router.account_for({"id": 1}) == "emp:1" and router.account_for({"id": 2}) == ADMIN


async def test_callback_server(oauth):
    from aiohttp.test_utils import TestClient, TestServer

    from app.oauth_server import build_app

    done = []

    async def on_done(res, *_):
        done.append(res)

    state = oauth.start("manager", 111).split("state=")[1]
    client = TestClient(TestServer(build_app(oauth, on_done)))
    await client.start_server()
    try:
        r = await client.get("/oauth/callback", params={"code": "C", "state": state})
        assert r.status == 200 and "ulandi" in await r.text()
        assert done[0].subject == "manager"
        r = await client.get("/oauth/callback", params={"code": "C", "state": state})
        assert r.status == 400  # takroriy foydalanish rad etiladi
        r = await client.get("/oauth/callback", params={"error": "access_denied"})
        assert "berilmadi" in await r.text()
    finally:
        await client.close()
