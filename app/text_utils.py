"""Matnni normallashtirish: kirill -> lotin, kichik harf, apostroflar."""
from __future__ import annotations

import re

_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "'", "ы": "i", "ь": "", "э": "e", "ю": "yu",
    "я": "ya", "ў": "o'", "қ": "q", "ғ": "g'", "ҳ": "h",
}
_APOS = re.compile(r"[ʻʼ’‘`´]")


def to_latin(text: str) -> str:
    out = []
    for ch in text:
        low = ch.lower()
        if low in _CYR:
            rep = _CYR[low]
            out.append(rep.capitalize() if ch != low and rep else rep)
        else:
            out.append(ch)
    return "".join(out)


def normalize(text: str) -> str:
    text = _APOS.sub("'", to_latin(text)).lower()
    return re.sub(r"\s+", " ", text).strip()


_PHONE = re.compile(r"\+?\d[\d\s\-()]{7,}\d")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def redact_pii(text: str) -> str:
    """LLM'ga yuborishdan oldin telefon va e-pochtani yashirish."""
    return _PHONE.sub("[TELEFON]", _EMAIL.sub("[EMAIL]", text))


def split_message(text: str, limit: int = 4000) -> list[str]:
    """Telegram 4096 belgi cheklovi uchun xabarni paragraflar bo'yicha bo'lish."""
    if len(text) <= limit:
        return [text]
    parts, cur = [], ""
    for para in text.split("\n"):
        while len(para) > limit:
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(para[:limit])
            para = para[limit:]
        if len(cur) + len(para) + 1 > limit:
            parts.append(cur)
            cur = para
        else:
            cur = f"{cur}\n{para}" if cur else para
    if cur:
        parts.append(cur)
    return parts
