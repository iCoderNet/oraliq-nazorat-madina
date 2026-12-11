"""Sozlamalar faqat muhit o'zgaruvchilaridan (.env) o'qiladi. Kalitlar kodga yozilmaydi."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import time
from zoneinfo import ZoneInfo

from dotenv import load_dotenv


def _ints(value: str | None) -> set[int]:
    return {int(v) for v in (value or "").replace(" ", "").split(",") if v}


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str = ""
    manager_ids: set[int] = field(default_factory=set)
    allowed_chat_ids: set[int] = field(default_factory=set)
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "anthropic/claude-sonnet-4.5"
    llm_redact_pii: bool = True
    google_client_secret_file: str = "secrets/client_secret.json"
    google_token_file: str = "secrets/token.json"
    google_calendar_id: str = "primary"
    oauth_redirect_url: str = "http://localhost:8080/oauth/callback"
    oauth_listen_host: str = "0.0.0.0"
    oauth_listen_port: int = 8080
    token_encryption_key: str = ""
    drive_root_folder_id: str = ""
    timezone: str = "Asia/Tashkent"
    database_path: str = "data/app.db"
    employees_file: str = "config/employees.yaml"
    default_deadline_time: time = time(18, 0)
    auto_confirm: bool = False
    drive_poll_seconds: int = 60
    deadline_check_seconds: int = 300
    weekly_report_day: int = 4
    weekly_report_hour: int = 17
    log_level: str = "INFO"

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


def load_settings() -> Settings:
    load_dotenv()
    e = os.getenv
    hh, mm = (e("DEFAULT_DEADLINE_TIME") or "18:00").split(":")
    return Settings(
        telegram_bot_token=e("TELEGRAM_BOT_TOKEN", ""),
        manager_ids=_ints(e("MANAGER_TELEGRAM_IDS")),
        allowed_chat_ids=_ints(e("ALLOWED_CHAT_IDS")),
        openrouter_api_key=e("OPENROUTER_API_KEY", ""),
        openrouter_base_url=e("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
        llm_model=e("LLM_MODEL", "anthropic/claude-sonnet-4.5"),
        llm_redact_pii=e("LLM_REDACT_PII", "1") == "1",
        google_client_secret_file=e("GOOGLE_CLIENT_SECRET_FILE", "secrets/client_secret.json"),
        google_token_file=e("GOOGLE_TOKEN_FILE", "secrets/token.json"),
        google_calendar_id=e("GOOGLE_CALENDAR_ID", "primary"),
        oauth_redirect_url=e("OAUTH_REDIRECT_URL", "http://localhost:8080/oauth/callback"),
        oauth_listen_host=e("OAUTH_LISTEN_HOST", "0.0.0.0"),
        oauth_listen_port=int(e("OAUTH_LISTEN_PORT", "8080")),
        token_encryption_key=e("TOKEN_ENCRYPTION_KEY", ""),
        drive_root_folder_id=e("DRIVE_ROOT_FOLDER_ID", ""),
        timezone=e("TIMEZONE", "Asia/Tashkent"),
        database_path=e("DATABASE_PATH", "data/app.db"),
        employees_file=e("EMPLOYEES_FILE", "config/employees.yaml"),
        default_deadline_time=time(int(hh), int(mm)),
        auto_confirm=e("AUTO_CONFIRM", "0") == "1",
        drive_poll_seconds=int(e("DRIVE_POLL_SECONDS", "60")),
        deadline_check_seconds=int(e("DEADLINE_CHECK_SECONDS", "300")),
        weekly_report_day=int(e("WEEKLY_REPORT_DAY", "4")),
        weekly_report_hour=int(e("WEEKLY_REPORT_HOUR", "17")),
        log_level=e("LOG_LEVEL", "INFO"),
    )
