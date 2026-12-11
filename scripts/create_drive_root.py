"""Drive'da "Hisobotlar" ildiz papkasini yaratadi va ID'sini chiqaradi (.env DRIVE_ROOT_FOLDER_ID uchun)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dotenv import load_dotenv
from googleapiclient.discovery import build

from app.google_auth import load_credentials

load_dotenv()
creds = load_credentials(os.getenv("GOOGLE_TOKEN_FILE", "secrets/token.json"))
svc = build("drive", "v3", credentials=creds, cache_discovery=False)
f = svc.files().create(body={"name": "Kafedra hisobotlari", "mimeType": "application/vnd.google-apps.folder"}, fields="id").execute()
print("DRIVE_ROOT_FOLDER_ID=" + f["id"])
