# Oraliq-Nazorat: Telegram – Google Calendar – Drive agent tizimi

Kompyuter injiniringi kafedrasi uchun oraliq nazorat loyihasi. Tizim kafedra mudirining Telegram guruhidagi
xabarlaridan topshiriq, ijrochi va muddatni ajratadi, ularni xodimlarning Google Calendar'iga qo'shadi,
Google Drive'dagi hisobotlarni yig'adi va mudirga manbaga tayangan umumlashtirilgan xulosa yuboradi.

```
Mudir xabari → LLM tahlil → ✅ tasdiq → Calendar voqeasi + Drive papka → xodim hisobot yuklaydi
            → matn ajratiladi → LLM xulosa [F1] → mudirga Telegram → 👍 qabul / 🔁 qayta ishlash
```

## Imkoniyatlar
- O'zbek (lotin/kirill), rus va aralash tildagi xabarlarni tushunadi; "ertaga", "juma 15:00 gacha", "hafta oxirigacha",
  "15-dekabrgacha" kabi muddatlarni Asia/Tashkent vaqtiga aylantiradi.
- Bitta xabarda bir nechta topshiriq, bitta topshiriq bir nechta xodim yoki bo'limga.
- Noaniq ijrochi/muddatda aniqlashtirish so'raydi; taqvimga qo'shishdan oldin mudir tasdig'i.
- Idempotent: takroriy xabar yoki qayta ishga tushirish takroriy voqea yaratmaydi; tahrir voqeani yangilaydi.
- Drive: har bir xodim va topshiriq uchun alohida papka; DOCX, PDF, XLSX, Google Docs/Sheets, rasm.
- Kech yuklangan va begona shaxs yuklagan fayllarni belgilaydi; muddat o'tsa eslatma va ogohlantirish.
- Xulosadagi har bir da'vo manba faylga havola qiladi; uydirma havolalar olib tashlanadi.
- Google'ga ulanish bot ichida: mudir va xodimlar `/connect` bilan o'z hisobini ulaydi, topshiriq xodimning
  o'z taqvimiga tushadi; tokenlar shifrlangan holda saqlanadi.
- LLM OpenRouter orqali - model `.env` da almashtiriladi.

## Tez boshlash
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env && cp config/employees.example.yaml config/employees.yaml
pytest -q                               # 62 ta test
python eval/run_eval.py --mode rule     # ajratish sifati (API kalitsiz)
python -m app.main                      # botni ishga tushirish (.env to'ldirilgach)
```
To'liq sozlash: [docs/setup.md](docs/setup.md).

## Hujjatlar
| Fayl | Mazmuni |
|------|---------|
| [docs/architecture.md](docs/architecture.md) | Arxitektura sxemasi, komponentlar, ma'lumotlar modeli, oqim misoli |
| [docs/technical.md](docs/technical.md) | Texnik hujjat: 1–8-bosqich savollariga javoblar |
| [docs/setup.md](docs/setup.md) | Telegram, OpenRouter, Google Cloud sozlash va ishga tushirish |
| [docs/user_guide.md](docs/user_guide.md) | Mudir va xodimlar uchun qo'llanma |
| [docs/test_results.md](docs/test_results.md) | Test va baholash natijalari |
| [docs/demo.md](docs/demo.md) | 10–15 daqiqalik namoyish ssenariysi |

## Tuzilma
```
app/
  bot.py               Telegram agenti (aiogram 3)
  extractor.py         Xabar tahlilchisi (LLM + qoidaviy bazaviy usul)
  llm.py               OpenRouter mijozi
  dates.py             Nisbiy sanalarni aniqlash
  employees.py         Xodimlar katalogi va ism moslashtirish
  calendar_service.py  Google Calendar agenti
  drive_service.py     Google Drive kuzatuvchisi
  extract_text.py      Fayllardan matn ajratish
  summarizer.py        Hisobot generatori
  workflow.py          Orkestrator (to'liq sikl)
  scheduler.py         Davriy ishlar
  oauth.py             Google OAuth (/connect), shifrlangan tokenlar
  oauth_server.py      OAuth qaytish manzili (aiohttp)
  google_hub.py        Qaysi Google hisobidan foydalanishni tanlash
  db.py, models.py     SQLite va holatlar
eval/                  40 xabarlik test to'plami va baholash skripti
tests/                 pytest testlari
scripts/               (ixtiyoriy) eski usul: tokenni fayl orqali olish
```

## Xavfsizlik
Barcha kalitlar faqat `.env` va `secrets/` da (ikkalasi `.gitignore` da). Repoga hech qachon token qo'ymang.
