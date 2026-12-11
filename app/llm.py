"""OpenRouter orqali LLM chaqiruvlari (chat/completions, JSON sxema bilan tuzilgan chiqish).

Model `LLM_MODEL` orqali tanlanadi, shuning uchun Claude, GPT yoki ochiq modelni
kodni o'zgartirmasdan almashtirish mumkin. Vaqtinchalik xatolarda (429, 5xx,
tarmoq) eksponensial kutish bilan qayta uriniladi.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Protocol

import httpx

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class LLMClient(Protocol):
    async def json(self, system: str, user: str | list, schema: dict, name: str) -> dict: ...
    async def text(self, system: str, user: str | list, max_tokens: int = 4000) -> str: ...


class OpenRouterClient:
    def __init__(self, api_key: str, model: str, base_url: str = "https://openrouter.ai/api/v1",
                 timeout: float = 120.0, max_retries: int = 4):
        if not api_key:
            raise LLMError("OPENROUTER_API_KEY .env faylida ko'rsatilmagan")
        self.model = model
        self.max_retries = max_retries
        self._http = httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout,
            headers={
                "Authorization": f"Bearer {api_key}",
                "X-Title": "Oraliq-Nazorat agent",
            },
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def _post(self, payload: dict) -> dict:
        delay = 2.0
        for attempt in range(self.max_retries + 1):
            try:
                r = await self._http.post("/chat/completions", json=payload)
            except httpx.TransportError as exc:
                err: str = f"tarmoq xatosi: {exc}"
            else:
                if r.status_code == 200:
                    data = r.json()
                    if "error" in data:
                        err = str(data["error"])
                    else:
                        return data
                elif r.status_code in (408, 429) or r.status_code >= 500:
                    err = f"HTTP {r.status_code}: {r.text[:300]}"
                    retry_after = r.headers.get("retry-after")
                    if retry_after and retry_after.isdigit():
                        delay = max(delay, float(retry_after))
                else:
                    raise LLMError(f"HTTP {r.status_code}: {r.text[:500]}")
            if attempt == self.max_retries:
                raise LLMError(err)
            log.warning("LLM xatosi (%s), %.0fs dan keyin qayta urinish", err, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)
        raise LLMError("unreachable")

    @staticmethod
    def _content(data: dict) -> str:
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError) as exc:
            raise LLMError(f"Kutilmagan javob: {str(data)[:300]}") from exc

    async def json(self, system: str, user: str | list, schema: dict, name: str) -> dict:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}},
            "temperature": 0,
            "max_tokens": 4000,
        }
        data = await self._post(payload)
        return parse_json_loose(self._content(data))

    async def text(self, system: str, user: str | list, max_tokens: int = 4000) -> str:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.2,
            "max_tokens": max_tokens,
        }
        return self._content(await self._post(payload)).strip()


def parse_json_loose(text: str) -> dict:
    """Model sxemani qat'iy qo'llamasa ham JSON'ni ajratib oladi (```json bloklari va h.k.)."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    raise LLMError(f"LLM JSON qaytarmadi: {text[:300]}")
