# O'rnatish va sozlash (≈20 daqiqa)

## 1. Telegram bot
1. @BotFather → `/newbot` → token oling.
2. `/setprivacy` → botni tanlang → **Disable** (guruhdagi barcha xabarlarni o'qishi uchun).
3. Botni kafedra guruhiga qo'shing.
4. Botga va guruhda `/myid` yozing: mudir ID'si va guruh ID'si (`-100...`) chiqadi.

## 2. OpenRouter
1. https://openrouter.ai/keys da kalit yarating, hisobni to'ldiring.
2. Model tanlang (https://openrouter.ai/models, "structured outputs" qo'llaydiganlari): masalan `anthropic/claude-sonnet-4.5`.

## 3. Google Cloud
1. https://console.cloud.google.com → yangi loyiha.
2. **APIs & Services → Library**: *Google Calendar API* va *Google Drive API* ni yoqing.
3. **OAuth consent screen**: External, test foydalanuvchisi sifatida kafedra Gmail'ini qo'shing.
4. **Credentials → Create credentials → OAuth client ID → Desktop app** → JSON'ni `secrets/client_secret.json` ga saqlang.
5. Google Calendar'da "Topshiriqlar" nomli yangi taqvim yarating, **Settings → Integrate calendar → Calendar ID** ni oling.

## 4. Loyiha
```bash
git clone <repo> && cd oraliq-nazorat-madina
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                       # va to'ldiring
cp config/employees.example.yaml config/employees.yaml   # xodimlarni yozing
python scripts/google_auth.py              # brauzerda kafedra hisobiga ruxsat bering
python scripts/create_drive_root.py        # chiqqan ID'ni .env DRIVE_ROOT_FOLDER_ID ga yozing
python -m app.main
```

## 5. Docker bilan (server uchun)
```bash
docker compose up -d --build
docker compose logs -f
```
`secrets/`, `data/`, `config/employees.yaml` va `.env` konteynerga tashqaridan ulanadi.

## 6. Testlar
```bash
pip install -r requirements-dev.txt
pytest -q
python eval/run_eval.py --mode rule
python eval/run_eval.py --mode llm      # OPENROUTER_API_KEY kerak
```
