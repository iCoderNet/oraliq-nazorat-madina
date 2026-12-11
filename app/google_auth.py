"""Google OAuth 2.0: kafedra hisobi (bitta administrator) nomidan ishlash.

Kompaniya Google Workspace ishlatmagani uchun service account + domain-wide delegation
mumkin emas. Shuning uchun kafedraning bitta Google hisobi OAuth orqali ruxsat beradi,
voqealar shu hisobdagi "Topshiriqlar" taqvimida yaratiladi va xodimlar attendee
sifatida taklif qilinadi (ular voqeani o'z taqvimida ko'radi).
"""
from __future__ import annotations

from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

# Eng kam zarur huquqlar:
#  calendar.events - faqat voqealarni yaratish/o'zgartirish (taqvim sozlamalariga tegmaydi)
#  drive.file      - tizim o'zi yaratgan papkalar bilan ishlash va ularni ulashish
#  drive.readonly  - xodimlar shu papkalarga yuklagan fayllarni o'qish
SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/drive.readonly",
]


def load_credentials(token_file: str) -> Credentials:
    path = Path(token_file)
    if not path.exists():
        raise RuntimeError(f"{token_file} topilmadi. Avval `python scripts/google_auth.py` ni ishga tushiring.")
    creds = Credentials.from_authorized_user_file(str(path), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())  # muddati o'tgan token avtomatik yangilanadi
        path.write_text(creds.to_json())
    return creds
