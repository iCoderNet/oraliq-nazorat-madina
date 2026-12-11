"""Ishga tushirish: python -m app.main"""
from __future__ import annotations

import asyncio
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .bot import TelegramNotifier, build_router, create_bot
from .config import load_settings
from .db import Database
from .employees import Directory
from .extractor import LLMExtractor
from .llm import OpenRouterClient
from .scheduler import run_scheduler
from .summarizer import Summarizer
from .workflow import Workflow


def setup_logging(level: str) -> None:
    Path("data").mkdir(exist_ok=True)
    fmt = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    logging.basicConfig(level=level, format=fmt, handlers=[
        logging.StreamHandler(),
        RotatingFileHandler("data/app.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8"),
    ])
    logging.getLogger("httpx").setLevel(logging.WARNING)


async def main() -> None:
    s = load_settings()
    setup_logging(s.log_level)
    log = logging.getLogger("main")
    if not s.telegram_bot_token or not s.manager_ids:
        raise SystemExit("TELEGRAM_BOT_TOKEN va MANAGER_TELEGRAM_IDS .env da bo'lishi shart")

    db = Database(s.database_path)
    directory = Directory.from_yaml(db, s.employees_file)
    llm = OpenRouterClient(s.openrouter_api_key, s.llm_model, s.openrouter_base_url)

    calendar = drive = None
    try:
        from .calendar_service import CalendarService
        from .drive_service import DriveService
        from .google_auth import load_credentials

        creds = load_credentials(s.google_token_file)
        calendar = CalendarService.from_credentials(creds, s.google_calendar_id, s.timezone)
        if s.drive_root_folder_id:
            drive = DriveService.from_credentials(creds, s.drive_root_folder_id)
    except Exception as exc:  # noqa: BLE001
        log.warning("Google xizmatlari ulanmadi (%s). Bot Calendar/Drive'siz ishlaydi.", exc)

    bot, dp = create_bot(s.telegram_bot_token)
    wf = Workflow(db=db, directory=directory,
                  extractor=LLMExtractor(llm, s.tz, s.default_deadline_time, s.llm_redact_pii),
                  notifier=TelegramNotifier(bot), calendar=calendar, drive=drive, summarizer=Summarizer(llm),
                  manager_ids=s.manager_ids, tz=s.tz, auto_confirm=s.auto_confirm)
    dp.include_router(build_router(wf, s.allowed_chat_ids))

    log.info("Bot ishga tushdi. Model: %s", s.llm_model)
    sched = asyncio.create_task(run_scheduler(wf, s.drive_poll_seconds, s.deadline_check_seconds,
                                              s.weekly_report_day, s.weekly_report_hour))
    try:
        await dp.start_polling(bot, allowed_updates=["message", "edited_message", "callback_query"])
    finally:
        sched.cancel()
        await llm.close()


if __name__ == "__main__":
    asyncio.run(main())
