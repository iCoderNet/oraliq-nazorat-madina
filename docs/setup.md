# O'rnatish va sozlash (≈20 daqiqa)

## 1. Telegram bot
1. @BotFather → `/newbot` → token oling.
2. `/setprivacy` → botni tanlang → **Disable** (guruhdagi barcha xabarlarni o'qishi uchun).
3. Botni kafedra guruhiga qo'shing.
4. Botga va guruhda `/myid` yozing: mudir ID'si va guruh ID'si (`-100...`) chiqadi.

## 2. OpenRouter
1. https://openrouter.ai/keys da kalit yarating, hisobni to'ldiring.
2. Model tanlang (https://openrouter.ai/models, "structured outputs" qo'llaydiganlari): masalan `anthropic/claude-sonnet-4.5`.

## 3. Google Cloud (bir marta, ~10 daqiqa)
Bu qism faqat bir marta qilinadi. Keyin mudir ham, xodimlar ham o'z Google hisobini **bot orqali** ulaydi:
botga `/connect` yozadi, tugmani bosadi, o'z hisobini tanlab ruxsat beradi. Hech kim kalit yoki fayl almashmaydi.

1. https://console.cloud.google.com → yangi loyiha (masalan, "Oraliq-Nazorat").
2. **APIs & Services → Library**: *Google Calendar API* va *Google Drive API* ni yoqing.
3. **Google Auth Platform → Branding / Audience** (eski nomi *OAuth consent screen*):
   * User type: **External**, ilova nomi va e-pochta.
   * **Audience → Test users**: mudir va har bir xodimning Gmail manzilini qo'shing (100 tagacha).
   * Muhim: ilova *Testing* holatida bo'lsa Google tokenlarni **7 kundan keyin** bekor qiladi va bot
     "qayta /connect qiling" deydi. Uzoq ishlatish uchun **Publish app** (In production) ni bosing: tekshiruvdan
     o'tmagan ilova uchun foydalanuvchi "Google hasn't verified this app → Advanced → Continue" ni bosadi, bu 100
     foydalanuvchigacha ishlaydi.
4. **Clients → Create client**:
   * Lokal sinov (bot noutbukda): turi **Desktop app**. Qaytish manzili `http://localhost:8080/oauth/callback`
     avtomatik ruxsat etiladi.
   * Server va domen bo'lsa: turi **Web application**, *Authorized redirect URIs* ga
     `https://bot.sizning-domen.uz/oauth/callback` ni qo'shing va `.env` dagi `OAUTH_REDIRECT_URL` ni shunga o'zgartiring.
5. JSON faylni yuklab oling va `secrets/client_secret.json` sifatida saqlang.

**Bot noutbukda ishlasa va xodim boshqa qurilmada ruxsat bersa:** Google ruxsatdan keyin brauzerni
`localhost` ga qaytaradi va sahifa ochilmaydi. Bu normal holat: xodim manzil satridagi to'liq manzilni nusxalab
botga yuboradi, bot uni o'zi qabul qiladi. Domen bilan serverda bu qadam kerak emas.

## 4. Loyiha
```bash
git clone <repo> && cd oraliq-nazorat-madina
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                       # va to'ldiring
cp config/employees.example.yaml config/employees.yaml   # xodimlarni yozing
python -m app.main
# Telegram'da: mudir botga /connect -> Google hisobini ulaydi (Drive papkasi avtomatik yaratiladi)
#              har bir xodim botga /start, keyin /connect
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
