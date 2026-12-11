"""Hisobot fayllaridan matn ajratish: DOCX, PDF, XLSX, TXT/CSV. Google Docs/Sheets Drive eksporti orqali."""
from __future__ import annotations

import csv
import io
import logging

log = logging.getLogger(__name__)

MAX_BYTES = 25 * 1024 * 1024  # juda katta fayllar o'qilmaydi

GOOGLE_EXPORT = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.spreadsheet": "text/csv",
    "application/vnd.google-apps.presentation": "text/plain",
}
IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}


def text_from_bytes(data: bytes, mime: str, name: str = "") -> str:
    name = name.lower()
    if not data:
        return ""
    if mime == "application/pdf" or name.endswith(".pdf"):
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages).strip()
    if "wordprocessingml" in mime or name.endswith(".docx"):
        import docx

        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n".join(parts).strip()
    if "spreadsheetml" in mime or name.endswith(".xlsx"):
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        out = []
        for ws in wb.worksheets:
            out.append(f"# {ws.title}")
            for row in ws.iter_rows(values_only=True):
                if any(v is not None for v in row):
                    out.append(" | ".join("" if v is None else str(v) for v in row))
        return "\n".join(out).strip()
    if mime.startswith("text/") or name.endswith((".txt", ".md", ".csv")):
        return data.decode("utf-8", errors="replace").strip()
    return ""


def csv_to_text(data: bytes) -> str:
    rows = csv.reader(io.StringIO(data.decode("utf-8", errors="replace")))
    return "\n".join(" | ".join(r) for r in rows)
