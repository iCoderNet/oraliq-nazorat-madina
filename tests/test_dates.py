from datetime import datetime

import pytest

from app.dates import parse_deadline, parse_iso
from tests.conftest import NOW, TZ


@pytest.mark.parametrize("text,expected", [
    ("ertaga", "2026-12-11 18:00"),
    ("Ertaga soat 10:00 gacha", "2026-12-11 10:00"),
    ("индинга", "2026-12-12 18:00"),
    ("bugun soat 17:30", "2026-12-10 17:30"),
    ("juma kuni soat 15:00 gacha", "2026-12-11 15:00"),
    ("hafta oxirigacha", "2026-12-11 18:00"),
    ("15-dekabrgacha", "2026-12-15 18:00"),
    ("5-yanvargacha", "2027-01-05 18:00"),
    ("20.12 gacha", "2026-12-20 18:00"),
    ("3 kun ichida", "2026-12-13 18:00"),
    ("dushanbagacha", "2026-12-14 18:00"),
    ("oy oxirigacha", "2026-12-31 18:00"),
    ("до пятницы", "2026-12-11 18:00"),
    ("завтра в 9:00", "2026-12-11 09:00"),
    ("keyingi hafta", "2026-12-18 18:00"),
])
def test_parse_deadline(text, expected):
    got = parse_deadline(text, NOW)
    assert got is not None, text
    assert got.strftime("%Y-%m-%d %H:%M") == expected
    assert got.tzinfo is not None


def test_no_deadline():
    assert parse_deadline("Hammaga rahmat", NOW) is None


def test_parse_iso_adds_tz():
    dt = parse_iso("2026-12-11T15:00", TZ)
    assert dt == datetime(2026, 12, 11, 15, 0, tzinfo=TZ)
    assert parse_iso("2026-12-11", TZ).hour == 18
    assert parse_iso("noto'g'ri", TZ) is None
    assert parse_iso(None, TZ) is None
