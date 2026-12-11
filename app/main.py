"""Ishga tushirish: python -m app.main"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .bot import TelegramNotifier, build_router, create_bot
from .config import load_settings
from .db import Database
from .employees import Directory
from .extractor import LLMExtractor
from .google_hub import CalendarRouter, GoogleHub, LazyDrive
from .llm import OpenRouterClient
from .oauth import OAuthManager, TokenStore, load_or_create_key
from .oauth_server import build_app, start_server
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

    # ---- Google: bot orqali OAuth (/connect) ----
    key = load_or_create_key(s.token_encryption_key)
    store = TokenStore(db, key)
    oauth = OAuthManager(store, s.google_client_secret_file, s.oauth_redirect_url,
                         hashlib.sha256(b"state:" + key).digest())
    if not oauth.configured:
        log.warning("%s topilmadi: /connect ishlamaydi, Calendar/Drive o'chirilgan", s.google_client_secret_file)

    def token_file_loader():
        from .google_auth import load_credentials

        return load_credentials(s.google_token_file) if Path(s.google_token_file).exists() else None

    hub = GoogleHub(oauth, s.timezone, s.google_calendar_id, s.drive_root_folder_id, token_file_loader)

    bot, dp = create_bot(s.telegram_bot_token)
    notifier = TelegramNotifier(bot)
    wf = Workflow(db=db, directory=directory,
                  extractor=LLMExtractor(llm, s.tz, s.default_deadline_time, s.llm_redact_pii),
                  notifier=notifier, calendar=CalendarRouter(hub), drive=LazyDrive(hub, store.kv_get, store.kv_set),
                  summarizer=Summarizer(llm), manager_ids=s.manager_ids, tz=s.tz, auto_confirm=s.auto_confirm)
    dp.include_router(build_router(wf, s.allowed_chat_ids, oauth))

    async def on_connected(res, *_):
        text = await wf.on_google_connected(res.subject, res.telegram_id, res.email)
        await notifier.send(res.telegram_id, text)

    runner = await start_server(build_app(oauth, on_connected), s.oauth_listen_host, s.oauth_listen_port)

    log.info("Bot ishga tushdi. Model: %s", s.llm_model)
    sched = asyncio.create_task(run_scheduler(wf, s.drive_poll_seconds, s.deadline_check_seconds,
                                              s.weekly_report_day, s.weekly_report_hour))
    try:
        await dp.start_polling(bot, allowed_updates=["message", "edited_message", "callback_query"])
    finally:
        sched.cancel()
        await runner.cleanup()
        await llm.close()


if __name__ == "__main__":
    asyncio.run(main())
