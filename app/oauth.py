"""Google hisobini bot orqali ulash (OAuth 2.0, /connect).

Oqim:
1. Foydalanuvchi botga /connect yozadi.
2. Bot unga Google ruxsat sahifasi havolasini yuboradi (state + PKCE bilan).
3. Foydalanuvchi o'z Google hisobini tanlab ruxsat beradi.
4. Google brauzerni OAUTH_REDIRECT_URL ga qaytaradi:
   * server ommaviy manzilda bo'lsa - ichki veb-server (`oauth_server.py`) kodni avtomatik oladi;
   * localhost bo'lsa va foydalanuvchi boshqa kompyuterda bo'lsa - sahifa ochilmaydi, lekin manzil
     satrida kod bor: foydalanuvchi o'sha manzilni nusxalab botga yuboradi.
5. Token shifrlangan holda bazaga yoziladi va muddati o'tganda avtomatik yangilanadi.

Kimga qanday ruxsat so'raladi (eng kam huquq):
* Mudir: taqvim voqealari + Drive (papka yaratish va xodimlar yuklagan fayllarni o'qish).
* Xodim: faqat taqvim voqealari - topshiriq uning o'z taqvimiga yoziladi.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .db import Database

log = logging.getLogger(__name__)

# Google ba'zan scope tartibini o'zgartirib qaytaradi - oauthlib buni xato deb hisoblamasin
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

IDENTITY = ["openid", "https://www.googleapis.com/auth/userinfo.email"]
CALENDAR = ["https://www.googleapis.com/auth/calendar.events"]
DRIVE = ["https://www.googleapis.com/auth/drive.file", "https://www.googleapis.com/auth/drive.readonly"]

MANAGER_SCOPES = IDENTITY + CALENDAR + DRIVE
EMPLOYEE_SCOPES = IDENTITY + CALENDAR

STATE_TTL = 15 * 60

TOKENS_SQL = """
CREATE TABLE IF NOT EXISTS oauth_tokens (
    subject TEXT PRIMARY KEY,          -- 'manager' yoki 'emp:<id>'
    email TEXT,
    scopes TEXT NOT NULL,
    token_enc BLOB NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS oauth_pending (
    state TEXT PRIMARY KEY,
    subject TEXT NOT NULL,
    telegram_id INTEGER NOT NULL,
    code_verifier TEXT,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def load_or_create_key(value: str | None, path: str = "secrets/token_key") -> bytes:
    """Tokenlarni shifrlash kaliti: .env dan yoki birinchi ishga tushishda yaratilib secrets/ ga yoziladi."""
    from cryptography.fernet import Fernet

    if value:
        return value.encode()
    p = Path(path)
    if p.exists():
        return p.read_bytes().strip()
    p.parent.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    p.write_bytes(key)
    os.chmod(p, 0o600)
    log.warning("Token shifrlash kaliti yaratildi: %s (uni yo'qotmang)", path)
    return key


class TokenStore:
    """OAuth tokenlarini Fernet (AES-128 + HMAC) bilan shifrlab SQLite'da saqlaydi."""

    def __init__(self, db: Database, key: bytes):
        from cryptography.fernet import Fernet

        self.db = db
        self.f = Fernet(key)
        db.conn.executescript(TOKENS_SQL)

    def save(self, subject: str, email: str | None, scopes: list[str], token_json: str) -> None:
        self.db.ex(
            """INSERT INTO oauth_tokens(subject, email, scopes, token_enc, updated_at) VALUES (?,?,?,?,?)
               ON CONFLICT(subject) DO UPDATE SET email=excluded.email, scopes=excluded.scopes,
                 token_enc=excluded.token_enc, updated_at=excluded.updated_at""",
            (subject, email, " ".join(scopes), self.f.encrypt(token_json.encode()), int(time.time())),
        )

    def load(self, subject: str) -> tuple[dict, str | None] | None:
        r = self.db.one("SELECT * FROM oauth_tokens WHERE subject=?", (subject,))
        if not r:
            return None
        return json.loads(self.f.decrypt(r["token_enc"]).decode()), r["email"]

    def has(self, subject: str) -> bool:
        return self.db.one("SELECT 1 FROM oauth_tokens WHERE subject=?", (subject,)) is not None

    def delete(self, subject: str) -> None:
        self.db.ex("DELETE FROM oauth_tokens WHERE subject=?", (subject,))

    def kv_get(self, key: str) -> str | None:
        r = self.db.one("SELECT value FROM kv WHERE key=?", (key,))
        return r["value"] if r else None

    def kv_set(self, key: str, value: str) -> None:
        self.db.ex("INSERT INTO kv(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def employee_subject(emp_id: int) -> str:
    return f"emp:{emp_id}"


def sign_state(secret: bytes, subject: str) -> str:
    """Taxmin qilib bo'lmaydigan, imzolangan state (CSRF himoyasi)."""
    nonce = secrets.token_urlsafe(12)
    payload = f"{subject}|{nonce}|{int(time.time())}"
    mac = hmac.new(secret, payload.encode(), hashlib.sha256).digest()[:12]
    return base64.urlsafe_b64encode(payload.encode() + b"." + mac).decode().rstrip("=")


def verify_state(secret: bytes, state: str, ttl: int = STATE_TTL) -> str | None:
    try:
        raw = base64.urlsafe_b64decode(state + "=" * (-len(state) % 4))
        payload, mac = raw.rsplit(b".", 1)
    except Exception:  # noqa: BLE001
        return None
    good = hmac.new(secret, payload, hashlib.sha256).digest()[:12]
    if not hmac.compare_digest(good, mac):
        return None
    subject, _, ts = payload.decode().split("|")
    if time.time() - int(ts) > ttl:
        return None
    return subject


def parse_redirect(text: str) -> tuple[str, str] | None:
    """Foydalanuvchi yuborgan manzildan (code, state) ni ajratadi."""
    text = text.strip()
    if "code=" not in text or "state=" not in text:
        return None
    q = parse_qs(urlparse(text if "://" in text else "http://x/?" + text.split("?", 1)[-1]).query)
    if "code" in q and "state" in q:
        return q["code"][0], q["state"][0]
    return None


@dataclass
class ConnectResult:
    subject: str
    telegram_id: int
    email: str | None


class OAuthManager:
    def __init__(self, store: TokenStore, client_secret_file: str, redirect_uri: str, state_secret: bytes):
        self.store = store
        self.client_secret_file = client_secret_file
        self.redirect_uri = redirect_uri
        self.secret = state_secret

    @property
    def configured(self) -> bool:
        return Path(self.client_secret_file).exists()

    def _flow(self, scopes: list[str], code_verifier: str | None = None):
        from google_auth_oauthlib.flow import Flow

        return Flow.from_client_secrets_file(self.client_secret_file, scopes=scopes, redirect_uri=self.redirect_uri,
                                             code_verifier=code_verifier, autogenerate_code_verifier=code_verifier is None)

    @staticmethod
    def scopes_for(subject: str) -> list[str]:
        return MANAGER_SCOPES if subject == "manager" else EMPLOYEE_SCOPES

    def start(self, subject: str, telegram_id: int, login_hint: str | None = None) -> str:
        """Google ruxsat sahifasi havolasini qaytaradi."""
        state = sign_state(self.secret, subject)
        flow = self._flow(self.scopes_for(subject))
        kwargs = {"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true", "state": state}
        if login_hint:
            kwargs["login_hint"] = login_hint
        url, _ = flow.authorization_url(**kwargs)
        self.store.db.ex("DELETE FROM oauth_pending WHERE created_at < ?", (int(time.time()) - STATE_TTL,))
        self.store.db.ex("INSERT INTO oauth_pending(state, subject, telegram_id, code_verifier, created_at) VALUES (?,?,?,?,?)",
                         (state, subject, telegram_id, flow.code_verifier, int(time.time())))
        return url

    def finish(self, code: str, state: str) -> ConnectResult:
        """Google qaytargan kodni tokenga almashtiradi va saqlaydi. Xato bo'lsa ValueError."""
        subject = verify_state(self.secret, state)
        row = self.store.db.one("SELECT * FROM oauth_pending WHERE state=?", (state,))
        if not subject or not row or row["subject"] != subject:
            raise ValueError("Havola eskirgan yoki noto'g'ri. /connect ni qaytadan yuboring.")
        self.store.db.ex("DELETE FROM oauth_pending WHERE state=?", (state,))  # bir martalik
        scopes = self.scopes_for(subject)
        flow = self._flow(scopes, row["code_verifier"])
        flow.fetch_token(code=code)
        creds = flow.credentials
        if not creds.refresh_token:
            raise ValueError("Google refresh token bermadi. myaccount.google.com/permissions da ilovani o'chirib, qayta ulang.")
        granted = set(creds.granted_scopes or scopes)
        missing = [s for s in scopes if s not in granted and s != "openid"]
        if missing:
            raise ValueError("Barcha ruxsatlar berilmadi (belgilarni qo'ying): " + ", ".join(m.rsplit("/", 1)[-1] for m in missing))
        email = self._email(creds)
        self.store.save(subject, email, scopes, creds.to_json())
        log.info("Google hisobi ulandi: %s -> %s", subject, email)
        return ConnectResult(subject, row["telegram_id"], email)

    @staticmethod
    def _email(creds) -> str | None:
        from googleapiclient.discovery import build

        try:
            return build("oauth2", "v2", credentials=creds, cache_discovery=False).userinfo().get().execute().get("email")
        except Exception:  # noqa: BLE001
            log.exception("E-pochtani olib bo'lmadi")
            return None

    def credentials(self, subject: str):
        """Saqlangan tokendan Credentials; muddati o'tgan bo'lsa yangilab, qayta saqlaydi."""
        from google.auth.exceptions import RefreshError
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        loaded = self.store.load(subject)
        if not loaded:
            return None
        info, email = loaded
        creds = Credentials.from_authorized_user_info(info)
        if not creds.valid and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError:
                log.warning("%s tokeni bekor qilingan yoki eskirgan - qayta /connect kerak", subject)
                self.store.delete(subject)
                return None
            self.store.save(subject, email, info.get("scopes") or self.scopes_for(subject), creds.to_json())
        return creds
