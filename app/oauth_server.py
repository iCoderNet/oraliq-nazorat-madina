"""Google OAuth qaytish manzilini qabul qiluvchi kichik veb-server (aiohttp)."""
from __future__ import annotations

import html
import logging
from typing import Awaitable, Callable

from aiohttp import web

from .oauth import ConnectResult, OAuthManager

log = logging.getLogger(__name__)

PAGE = """<!doctype html><html lang="uz"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Oraliq-Nazorat</title><body style="font-family:system-ui;max-width:480px;margin:15vh auto;text-align:center">
<h2>{title}</h2><p>{body}</p></body></html>"""


def build_app(oauth: OAuthManager, on_done: Callable[[ConnectResult | None, int | None, str | None], Awaitable[None]],
              path: str = "/oauth/callback") -> web.Application:
    async def callback(request: web.Request) -> web.Response:
        q = request.query
        if "error" in q:
            return web.Response(text=PAGE.format(title="Ruxsat berilmadi", body=html.escape(q["error"])), content_type="text/html")
        try:
            res = oauth.finish(q.get("code", ""), q.get("state", ""))
        except Exception as exc:  # noqa: BLE001
            log.warning("OAuth xatosi: %s", exc)
            return web.Response(status=400, text=PAGE.format(title="Xatolik", body=html.escape(str(exc))), content_type="text/html")
        await on_done(res, None, None)
        return web.Response(text=PAGE.format(
            title="✅ Google hisobi ulandi",
            body=f"{html.escape(res.email or '')}<br>Telegram'ga qaytishingiz mumkin."), content_type="text/html")

    app = web.Application()
    app.router.add_get(path, callback)
    app.router.add_get("/health", lambda _: web.Response(text="ok"))
    return app


async def start_server(app: web.Application, host: str, port: int) -> web.AppRunner:
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    log.info("OAuth serveri %s:%s da tinglayapti", host, port)
    return runner
