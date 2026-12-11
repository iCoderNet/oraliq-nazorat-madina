"""Qaysi Google hisobidan foydalanishni hal qiladi.

* Calendar: xodim o'z hisobini ulagan bo'lsa - voqea uning o'z taqvimiga yoziladi.
  Ulamagan bo'lsa - mudir taqvimiga yoziladi va xodim attendee sifatida taklif qilinadi.
* Drive: mudir hisobida yuritiladi (ildiz papka avtomatik yaratiladi, xodim papkasi unga ulashiladi).
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from .calendar_service import CalendarService
from .drive_service import DriveService
from .oauth import OAuthManager, employee_subject

log = logging.getLogger(__name__)

ADMIN = "admin"


class GoogleHub:
    def __init__(self, oauth: OAuthManager | None, tz_name: str, manager_calendar_id: str = "primary",
                 drive_root_folder_id: str = "", token_file_loader: Callable[[], Any] | None = None):
        self.oauth = oauth
        self.tz_name = tz_name
        self.manager_calendar_id = manager_calendar_id
        self.drive_root = drive_root_folder_id
        self.token_file_loader = token_file_loader  # eski usul: scripts/google_auth.py bilan olingan token

    # ---------- hisob ma'lumotlari ----------
    def manager_creds(self):
        creds = self.oauth.credentials("manager") if self.oauth else None
        if creds is None and self.token_file_loader:
            try:
                creds = self.token_file_loader()
            except Exception:  # noqa: BLE001
                creds = None
        return creds

    def employee_creds(self, emp_id: int):
        return self.oauth.credentials(employee_subject(emp_id)) if self.oauth else None

    # ---------- Calendar ----------
    def account_for(self, employee: dict) -> str:
        if self.oauth and employee.get("id") and self.oauth.store.has(employee_subject(employee["id"])):
            return employee_subject(employee["id"])
        return ADMIN

    def _calendar(self, account: str) -> CalendarService | None:
        if account == ADMIN:
            creds = self.manager_creds()
            return CalendarService.from_credentials(creds, self.manager_calendar_id, self.tz_name) if creds else None
        creds = self.oauth.credentials(account)
        return CalendarService.from_credentials(creds, "primary", self.tz_name) if creds else None


class CalendarRouter:
    """Workflow uchun Calendar interfeysi: upsert / cancel / account_for."""

    def __init__(self, hub: GoogleHub):
        self.hub = hub

    def account_for(self, employee: dict) -> str:
        account = self.hub.account_for(employee)
        if account != ADMIN:
            return account
        return ADMIN if self.hub.manager_creds() else ""

    def __bool__(self) -> bool:
        return True

    async def upsert(self, task: dict, employee: dict, drive_link: str | None = None, tg_link: str | None = None) -> str | None:
        account = self.hub.account_for(employee)
        svc = self.hub._calendar(account)
        if svc is None and account != ADMIN:  # xodim tokeni bekor qilingan - mudir taqvimiga
            account = ADMIN
            svc = self.hub._calendar(account)
        if svc is None:
            log.warning("Calendar ulanmagan: T-%s uchun voqea yaratilmadi", task["id"])
            return None
        # O'z taqvimiga yozilganda attendee kerak emas (o'zini o'zi taklif qilmaydi)
        emp = employee if account == ADMIN else {**employee, "google_email": None}
        return await svc.upsert(task, emp, drive_link, tg_link)

    async def cancel(self, event_id: str, account: str | None = None) -> None:
        svc = self.hub._calendar(account or ADMIN)
        if svc:
            await svc.cancel(event_id)


class LazyDrive:
    """Mudir Google hisobini ulamaguncha False; ulangach DriveService'ga yo'naltiradi."""

    def __init__(self, hub: GoogleHub, kv_get: Callable[[str], str | None], kv_set: Callable[[str, str], None]):
        self.hub = hub
        self.kv_get = kv_get
        self.kv_set = kv_set
        self._svc: DriveService | None = None
        self._creds_token: str | None = None

    def _service(self) -> DriveService | None:
        creds = self.hub.manager_creds()
        if creds is None:
            return None
        if self._svc is None or self._creds_token != creds.token:
            root = self.hub.drive_root or self.kv_get("drive_root_folder_id") or ""
            self._svc = DriveService.from_credentials(creds, root)
            self._creds_token = creds.token
            if not root:
                root = self._svc.create_root("Kafedra hisobotlari")
                self.kv_set("drive_root_folder_id", root)
                self._svc.root = root
                log.info("Drive ildiz papkasi yaratildi: %s", root)
        return self._svc

    def __bool__(self) -> bool:
        return self.hub.manager_creds() is not None

    def __getattr__(self, name: str):
        svc = self._service()
        if svc is None:
            raise RuntimeError("Mudir Google hisobi ulanmagan (/connect)")
        return getattr(svc, name)
