"""Drive kuzatuvchisi agenti.

Papkalar tuzilmasi: <Hisobotlar ildizi>/<Xodim F.I.Sh>/T-<id> <nom>
* Papkalarni tizim topshiriq tasdiqlanganda yaratadi.
* Har bir xodim papkasi faqat o'sha xodimga (writer) ulashiladi - xodimlar bir-birining
  hisobotini ko'rmaydi; menejer ildiz papka egasi sifatida hammasini ko'radi.
* Yangi fayllar davriy tekshiruv (polling) bilan aniqlanadi: ochiq topshiriqlar
  papkalari ro'yxati so'raladi. Bu changes.watch'dan sodda va ommaviy HTTPS manzil talab qilmaydi.
"""
from __future__ import annotations

import asyncio
import io
import logging

from .calendar_service import with_retry
from .extract_text import GOOGLE_EXPORT, IMAGE_TYPES, MAX_BYTES, csv_to_text, text_from_bytes

log = logging.getLogger(__name__)
FOLDER = "application/vnd.google-apps.folder"
FILE_FIELDS = "id,name,mimeType,modifiedTime,createdTime,size,webViewLink,owners(emailAddress),lastModifyingUser(emailAddress,displayName)"


def folder_link(folder_id: str) -> str:
    return f"https://drive.google.com/drive/folders/{folder_id}"


class DriveService:
    def __init__(self, service, root_folder_id: str):
        self.svc = service
        self.root = root_folder_id

    @classmethod
    def from_credentials(cls, creds, root_folder_id: str) -> "DriveService":
        from googleapiclient.discovery import build

        return cls(build("drive", "v3", credentials=creds, cache_discovery=False), root_folder_id)

    # ---------- papkalar ----------
    def create_root(self, name: str) -> str:
        meta = {"name": name, "mimeType": FOLDER}
        return with_retry(lambda: self.svc.files().create(body=meta, fields="id").execute())["id"]

    def _find_or_create_folder(self, name: str, parent: str) -> str:
        safe = name.replace("'", "\\'")
        q = f"name = '{safe}' and '{parent}' in parents and mimeType = '{FOLDER}' and trashed = false"
        found = with_retry(lambda: self.svc.files().list(q=q, fields="files(id)", pageSize=1).execute())["files"]
        if found:
            return found[0]["id"]
        meta = {"name": name, "mimeType": FOLDER, "parents": [parent]}
        return with_retry(lambda: self.svc.files().create(body=meta, fields="id").execute())["id"]

    def _share(self, folder_id: str, email: str) -> None:
        body = {"type": "user", "role": "writer", "emailAddress": email}
        with_retry(lambda: self.svc.permissions().create(fileId=folder_id, body=body, sendNotificationEmail=False).execute())

    async def ensure_task_folder(self, employee_folder_id: str | None, employee_name: str, employee_email: str | None,
                                 task_id: int, title: str) -> tuple[str, str]:
        """(xodim_papkasi, topshiriq_papkasi) qaytaradi."""
        def _do():
            emp_folder = employee_folder_id
            if not emp_folder:
                emp_folder = self._find_or_create_folder(employee_name, self.root)
                if employee_email:
                    self._share(emp_folder, employee_email)
            task_folder = self._find_or_create_folder(f"T-{task_id} {title[:60]}", emp_folder)
            return emp_folder, task_folder

        return await asyncio.to_thread(_do)

    # ---------- fayllar ----------
    async def list_files(self, folder_id: str) -> list[dict]:
        q = f"'{folder_id}' in parents and trashed = false and mimeType != '{FOLDER}'"
        res = await asyncio.to_thread(lambda: with_retry(
            lambda: self.svc.files().list(q=q, fields=f"files({FILE_FIELDS})", orderBy="modifiedTime", pageSize=100).execute()))
        return res.get("files", [])

    async def read_text(self, f: dict) -> tuple[str, bytes | None]:
        """(matn, rasm_baytlari) qaytaradi. Rasm bo'lsa matnni LLM (vision) ajratadi."""
        from googleapiclient.http import MediaIoBaseDownload

        mime = f.get("mimeType", "")

        def _download(request) -> bytes:
            buf = io.BytesIO()
            dl = MediaIoBaseDownload(buf, request)
            done = False
            while not done:
                _, done = dl.next_chunk()
                if buf.tell() > MAX_BYTES:
                    raise ValueError("fayl juda katta")
            return buf.getvalue()

        def _do():
            if mime in GOOGLE_EXPORT:
                exp = GOOGLE_EXPORT[mime]
                data = _download(self.svc.files().export_media(fileId=f["id"], mimeType=exp))
                return (csv_to_text(data) if exp == "text/csv" else data.decode("utf-8", "replace")), None
            if int(f.get("size") or 0) > MAX_BYTES:
                return f"[Fayl juda katta: {int(f['size']) // 1024 // 1024} MB, o'qilmadi]", None
            data = _download(self.svc.files().get_media(fileId=f["id"]))
            if mime in IMAGE_TYPES:
                return "", data
            return text_from_bytes(data, mime, f.get("name", "")), None

        return await asyncio.to_thread(_do)


def uploaded_by_employee(f: dict, email: str | None) -> tuple[bool, str | None]:
    """Fayl haqiqatan ham tegishli xodim tomonidan yuklanganmi (egasi yoki oxirgi tahrirlovchi)."""
    owners = [o.get("emailAddress", "").lower() for o in f.get("owners", [])]
    last = (f.get("lastModifyingUser") or {}).get("emailAddress", "").lower() or None
    if not email:
        return False, last or (owners[0] if owners else None)
    email = email.lower()
    return email in owners or email == last, last or (owners[0] if owners else None)
