"""Nisbiy va turli formatdagi muddatlarni aniq sana-vaqtga aylantirish (Asia/Tashkent).

LLM `deadline_iso` qaytaradi, lekin uni tekshirish va LLM'siz ishlash uchun
qoidaviy parser ham bor. Vaqt mintaqasi faqat shu yerda va config.tz da hisobga olinadi.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .text_utils import normalize

MONTHS = {
    "yanvar": 1, "fevral": 2, "mart": 3, "aprel": 4, "may": 5, "iyun": 6,
    "iyul": 7, "avgust": 8, "sentabr": 9, "sentyabr": 9, "oktabr": 10, "oktyabr": 10,
    "noyabr": 11, "dekabr": 12,
    # ruscha (lotinlashtirilgan) o'zaklar
    "yanvarya": 1, "fevralya": 2, "marta": 3, "aprelya": 4, "maya": 5, "iyunya": 6,
    "iyulya": 7, "avgusta": 8, "sentyabrya": 9, "oktyabrya": 10, "noyabrya": 11, "dekabrya": 12,
}
WEEKDAYS = {
    "dushanba": 0, "seshanba": 1, "chorshanba": 2, "payshanba": 3, "juma": 4, "shanba": 5, "yakshanba": 6,
    "ponedelnik": 0, "vtornik": 1, "sred": 2, "chetverg": 3, "pyatnits": 4, "subbot": 5, "voskresen": 6,
}

_TIME = re.compile(r"(\d{1,2}):(\d{2})|soat\s*(\d{1,2})\.(\d{2})")
_TIME_HOUR = re.compile(r"soat\s+(\d{1,2})(?!\s*[:.]\d)")
_DAY_MONTH = re.compile(r"(\d{1,2})\s*-?\s*([a-z']+)")
_NUMERIC = re.compile(r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\b")
_IN_DAYS = re.compile(r"(\d+|bir|ikki|uch|to'rt|besh)\s+(kun|hafta)\s+(ichida|ichi|dan keyin|keyin)")
_NUMS = {"bir": 1, "ikki": 2, "uch": 3, "to'rt": 4, "besh": 5}


def _next_weekday(today: date, wd: int, *, allow_today: bool = True) -> date:
    delta = (wd - today.weekday()) % 7
    if delta == 0 and not allow_today:
        delta = 7
    return today + timedelta(days=delta)


def parse_deadline(text: str, now: datetime, default_time: time = time(18, 0)) -> datetime | None:
    """Matndagi muddatni topadi. Topilmasa None.

    Qo'llab-quvvatlanadi: bugun, ertaga, indinga, juma kuni, hafta oxirigacha,
    oy oxirigacha, 5-dekabrgacha, 05.12, 3 kun ichida, soat 15:00, ruscha zavtra/do pyatnitsy.
    """
    tz = now.tzinfo or ZoneInfo("Asia/Tashkent")
    s = normalize(text)
    today = now.date()
    d: date | None = None

    if re.search(r"\bindin|\bposlezavtra", s):
        d = today + timedelta(days=2)
    elif re.search(r"\bertaga|\bzavtra", s):
        d = today + timedelta(days=1)
    elif re.search(r"\bbugun|\bsegodnya|\bkun oxiri", s):
        d = today
    elif re.search(r"hafta oxiri|kontsa nedeli|konets nedeli", s):
        d = _next_weekday(today, 4)  # ish haftasi oxiri - juma
    elif re.search(r"keyingi hafta|kelasi hafta|sleduyushch\w* nedel", s):
        d = _next_weekday(today, 0, allow_today=False)
        if d - today < timedelta(days=1):
            d += timedelta(days=7)
        d = d + timedelta(days=4)  # keyingi haftaning jumasi
    elif re.search(r"oy oxiri|kontsa mesyatsa", s):
        nxt = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
        d = nxt - timedelta(days=1)

    if d is None:
        m = _IN_DAYS.search(s)
        if m:
            n = int(m.group(1)) if m.group(1).isdigit() else _NUMS[m.group(1)]
            d = today + timedelta(days=n * (7 if m.group(2) == "hafta" else 1))

    if d is None:
        for m in _DAY_MONTH.finditer(s):
            word = m.group(2)
            month = next((v for k, v in MONTHS.items() if word.startswith(k)), None)
            if month:
                day = int(m.group(1))
                year = today.year
                try:
                    d = date(year, month, day)
                except ValueError:
                    continue
                if d < today - timedelta(days=1):
                    d = date(year + 1, month, day)
                break

    if d is None:
        m = _NUMERIC.search(s)
        if m:
            day, month = int(m.group(1)), int(m.group(2))
            year = int(m.group(3)) if m.group(3) else today.year
            if year < 100:
                year += 2000
            try:
                d = date(year, month, day)
                if not m.group(3) and d < today - timedelta(days=1):
                    d = date(year + 1, month, day)
            except ValueError:
                d = None

    if d is None:
        for word, wd in WEEKDAYS.items():
            if re.search(rf"\b{word}", s):
                d = _next_weekday(today, wd)
                break

    t: time | None = None
    m = _TIME.search(s)
    if m:
        hh, mm = (int(m.group(1)), int(m.group(2))) if m.group(1) else (int(m.group(3)), int(m.group(4)))
        if 0 <= hh < 24 and 0 <= mm < 60:
            t = time(hh, mm)
    if t is None:
        m2 = _TIME_HOUR.search(s)
        if m2 and 0 <= int(m2.group(1)) < 24:
            t = time(int(m2.group(1)), 0)

    if d is None and t is None:
        return None
    if d is None:  # faqat soat aytilgan -> bugun (o'tib ketgan bo'lsa ertaga)
        d = today if datetime.combine(today, t, tz) > now else today + timedelta(days=1)
    return datetime.combine(d, t or default_time, tz)


def parse_iso(value: str | None, tz: ZoneInfo, default_time: time = time(18, 0)) -> datetime | None:
    """LLM qaytargan ISO qatorni tekshiradi va vaqt mintaqasini qo'yadi."""
    if not value:
        return None
    try:
        if len(value) == 10:
            return datetime.combine(date.fromisoformat(value), default_time, tz)
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt.replace(tzinfo=tz) if dt.tzinfo is None else dt.astimezone(tz)


UZ_WEEKDAYS = ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"]


def human(dt: datetime) -> str:
    return f"{dt:%d.%m.%Y %H:%M} ({UZ_WEEKDAYS[dt.weekday()]})"
