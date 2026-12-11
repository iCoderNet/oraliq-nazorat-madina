"""Davriy ishlar: Drive tekshiruvi, muddat nazorati, haftalik hisobot."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from .workflow import Workflow

log = logging.getLogger(__name__)


async def _loop(name: str, seconds: int, fn):
    while True:
        try:
            await fn()
        except Exception:  # noqa: BLE001 - tashqi API ishlamasa ham sikl to'xtamasin
            log.exception("%s xatosi", name)
        await asyncio.sleep(seconds)


async def run_scheduler(wf: Workflow, drive_seconds: int, deadline_seconds: int, weekly_day: int, weekly_hour: int):
    last_weekly: list[str] = [""]

    async def weekly():
        now = datetime.now(wf.tz)
        key = now.strftime("%G-%V")
        if now.weekday() == weekly_day and now.hour >= weekly_hour and last_weekly[0] != key:
            done = wf.db.one("SELECT 1 FROM audit_log WHERE action='summary_saved' AND details LIKE ? AND at >= ?",
                             ('%"weekly"%', now.strftime("%Y-%m-%d")))
            if not done:
                await wf.weekly_report()
            last_weekly[0] = key

    await asyncio.gather(
        _loop("drive", drive_seconds, wf.poll_drive),
        _loop("deadline", deadline_seconds, wf.check_deadlines),
        _loop("weekly", 600, weekly),
    )
