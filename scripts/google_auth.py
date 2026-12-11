"""Bir martalik: kafedra Google hisobi bilan OAuth ruxsatini olib, token faylini yaratadi.

    python scripts/google_auth.py
Brauzer ochiladi -> hisobni tanlang -> ruxsat bering. secrets/token.json yaratiladi.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
from google_auth_oauthlib.flow import InstalledAppFlow

from app.google_auth import SCOPES

load_dotenv()
secret = os.getenv("GOOGLE_CLIENT_SECRET_FILE", "secrets/client_secret.json")
token = Path(os.getenv("GOOGLE_TOKEN_FILE", "secrets/token.json"))
flow = InstalledAppFlow.from_client_secrets_file(secret, SCOPES)
creds = flow.run_local_server(port=0)
token.parent.mkdir(parents=True, exist_ok=True)
token.write_text(creds.to_json())
print(f"Tayyor: {token}")
