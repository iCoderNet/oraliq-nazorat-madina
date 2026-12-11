# Arxitektura

## Umumiy sxema

```mermaid
flowchart LR
    M[Kafedra mudiri] -- xabar --> TG[(Telegram guruhi)]
    TG -- long polling --> A1[1. Telegram agenti<br/>app/bot.py]
    A1 --> A2[2. Xabar tahlilchisi<br/>app/extractor.py]
    A2 -- JSON sxema --> LLM[[OpenRouter LLM]]
    A2 --> DIR[Xodimlar katalogi<br/>app/employees.py]
    A1 -- tasdiqlash tugmasi --> M
    A1 --> ORC{{Orkestrator<br/>app/workflow.py}}
    ORC --> A3[3. Calendar agenti<br/>app/calendar_service.py]
    A3 --> GC[(Google Calendar)]
    ORC --> A4[4. Drive kuzatuvchisi<br/>app/drive_service.py]
    A4 <--> GD[(Google Drive<br/>Hisobotlar/Xodim/T-id)]
    X[Xodim] -- hisobot yuklaydi --> GD
    GC -- taklif + eslatma --> X
    ORC --> A5[5. Hisobot generatori<br/>app/summarizer.py]
    A5 -- map-reduce --> LLM
    ORC --> A6[6. Xabar yuboruvchi<br/>TelegramNotifier]
    A6 -- xulosa + tugmalar --> M
    A6 -- eslatmalar --> X
    SCH[Rejalashtiruvchi<br/>app/scheduler.py] --> ORC
    U[Mudir / xodim] -- /connect --> OA[OAuth<br/>app/oauth.py]
    OA -- shifrlangan token --> DB
    OA <--> G[(Google OAuth)]
    A3 -. token .-> OA
    A4 -. token .-> OA
    ORC <--> DB[(SQLite<br/>app/db.py)]
```

## Komponentlar (har biri bir jumlada)

| # | Komponent | Vazifasi |
|---|-----------|----------|
| 1 | Telegram agenti (`bot.py`) | Guruh xabarlarini, tahrirlarni va tugma bosishlarni qabul qiladi, javoblarni yuboradi. |
| 2 | Xabar tahlilchisi (`extractor.py`) | Xabar topshiriqmi yoki yo'qligini aniqlaydi va topshiriq, ijrochi, muddatni JSON ko'rinishida ajratadi. |
| 3 | Calendar agenti (`calendar_service.py`) | Har bir ijrochi uchun idempotent voqea yaratadi, yangilaydi yoki o'chiradi. |
| 4 | Drive kuzatuvchisi (`drive_service.py`) | Topshiriq papkalarini yaratadi, yangi fayllarni topadi va matnini ajratadi. |
| 5 | Hisobot generatori (`summarizer.py`) | Hisobotlarni manbaga havolalar bilan umumlashtiradi va uydirma havolalarni olib tashlaydi. |
| 6 | Xabar yuboruvchi (`TelegramNotifier`) | Menejer va xodimlarga xabar, eslatma va ogohlantirish yuboradi (4096 belgi chegarasi bilan). |
| – | Orkestrator (`workflow.py`) | Yuqoridagilarni bitta hayot sikliga bog'laydi; Telegram'dan mustaqil, shuning uchun to'liq testlanadi. |
| – | OAuth (`oauth.py`, `oauth_server.py`, `google_hub.py`) | Har bir foydalanuvchi o'z Google hisobini bot orqali ulaydi; voqea xodimning o'z taqvimiga yoki mudir taqvimiga yo'naltiriladi. |
| – | Rejalashtiruvchi (`scheduler.py`) | Drive tekshiruvi, muddat nazorati va haftalik hisobotni davriy ishga tushiradi. |

## Nega bitta ilova + agent modullari?

Har bir "agent" alohida modul va aniq interfeysga ega (`Notifier`, `CalendarService`, `DriveService`, `LLMClient`),
lekin bitta jarayonda ishlaydi va umumiy SQLite bazasi orqali holat almashadi.

* **Afzalligi:** oddiy joylashtirish (bitta Docker konteyner), tranzaksiyalar oson, testlarda har bir agentni soxta
  versiya bilan almashtirish mumkin, oyiga xarajat minimal.
* **Kamchiligi:** gorizontal kengaytirish cheklangan. 100+ xodim yoki bir nechta kafedra uchun agentlarni navbat
  (Redis/RabbitMQ) orqali alohida jarayonlarga ajratish oson, chunki interfeyslar allaqachon ajratilgan.
* n8n / LangGraph / CrewAI ishlatilmadi: oqim deterministik (LLM faqat ikki joyda kerak), orkestrator kod sifatida
  testlanadi va qo'shimcha infratuzilma talab qilmaydi.

## Ma'lumotlar modeli

```mermaid
erDiagram
    EMPLOYEES ||--o{ TASK_ASSIGNEES : bajaradi
    TASKS ||--o{ TASK_ASSIGNEES : "beriladi"
    MESSAGES ||--o{ TASKS : "manba (chat_id, message_id)"
    TASKS ||--o{ REPORTS : ""
    EMPLOYEES ||--o{ REPORTS : yuklaydi
    TASKS ||--o{ SUMMARIES : ""
    TASKS ||--o{ AUDIT_LOG : ""

    EMPLOYEES { int id PK; text key UK; text full_name; json aliases; json groups; text telegram_username; int telegram_id; text google_email; text drive_folder_id }
    MESSAGES { int id PK; int chat_id; int message_id; int edit_date; text text; bool is_task; json llm_raw }
    TASKS { int id PK; int chat_id; int message_id; int seq; text title; text description; text priority; datetime deadline; text status }
    OAUTH_TOKENS { text subject PK; text email; blob token_enc; text scopes }
    EMPLOYEES ||--o| OAUTH_TOKENS : ulaydi
    TASK_ASSIGNEES { int task_id PK; int employee_id PK; text calendar_event_id; text calendar_account; text drive_folder_id; bool submitted }
    REPORTS { int id PK; int task_id; int employee_id; text drive_file_id; text modified_time; bool owner_verified; bool is_late; text text }
    SUMMARIES { int id PK; int task_id; text kind; text text; text manager_decision }
    AUDIT_LOG { int id PK; datetime at; text actor; text action; json details }
```

**Moslik jadvali** (`employees`): bitta qator = bitta xodim; unda Telegram username/ID, Google e-pochta va
Drive papkasi birga saqlanadi. `telegram_id` xodim botga `/start` yozganda username orqali avtomatik bog'lanadi.

**Idempotentlik kalitlari:** `messages(chat_id, message_id, edit_date)`, `tasks(chat_id, message_id, seq)`,
taqvim voqeasi ID = `sha1(task_id, xodim)`, `reports(drive_file_id, modified_time)`.

## Hodisa yoki polling?

| Komponent | Usul | Sabab |
|-----------|------|-------|
| Telegram | Long polling | Ommaviy HTTPS manzil va sertifikat kerak emas; kechikish < 1 s. |
| Drive | Polling (60 s) | `changes.watch` ommaviy webhook va kanalni har 7 kunda yangilashni talab qiladi; 60 s kechikish hisobot uchun yetarli. |
| Muddat nazorati | Polling (5 daq) | Vaqtga bog'liq hodisa, tashqi trigger yo'q. |
| Haftalik hisobot | Jadval (juma 17:00) | |

## Ishdan chiqishga chidamlilik

* Barcha holat SQLite'da (WAL rejimi). Qayta ishga tushganda qayta ishlangan xabarlar va ko'rilgan fayllar takrorlanmaydi.
* Telegram long polling'da xabarlar serverda 24 soatgacha saqlanadi, bot qaytganda olinadi.
* LLM va Google chaqiruvlari 429/5xx da eksponensial kutish bilan qayta uriniladi.
* Rejalashtiruvchi har bir siklda xatoni jurnalga yozadi va keyingi siklda davom etadi.

## Bitta misol: boshidan oxirigacha

1. Mudir guruhga yozadi: *"@dilnoza_k juma 15:00 gacha o'quv rejani tayyorlang"*.
2. Bot xabarni oladi, yuboruvchi `MANAGER_TELEGRAM_IDS` da ekanini tekshiradi, `messages` ga yozadi.
3. Tahlilchi LLM'dan JSON oladi: `assignees=["@dilnoza_k"], deadline_iso="2026-12-11T15:00"`.
4. Katalog `@dilnoza_k` ni Dilnoza Karimovaga bog'laydi. `tasks` da T-7 `pending_confirmation` holatida yaratiladi.
5. Bot guruhga kartochka va **✅ Tasdiqlash** tugmasini yuboradi. Mudir bosadi.
6. Drive'da `Hisobotlar/Dilnoza Karimova/T-7 O'quv reja` papkasi yaratiladi (faqat Dilnozaga ulashilgan).
7. Dilnoza avval `/connect` qilgani uchun 14:30–15:00 voqea to'g'ridan-to'g'ri uning taqvimiga yoziladi (ulamagan
   bo'lsa mudir taqvimiga, Dilnoza taklif qilinadi), eslatmalar 1 kun va 1 soat oldin. Holat `scheduled`.
8. Dilnoza botdan shaxsiy xabar oladi: topshiriq + papka havolasi.
9. Dilnoza `reja.docx` ni papkaga yuklaydi. 60 s ichida Drive kuzatuvchisi uni topadi, yuklovchi e-pochtasini
   tekshiradi, matnni ajratadi, `reports` ga yozadi. Holat `report_uploaded`, mudirga "hisobot yuklandi" xabari.
10. Barcha ijrochilar topshirgani uchun hisobot generatori LLM bilan [F1] havolali xulosa tuzadi.
11. Mudir xulosani va **👍 Qabul qilindi / 🔁 Qayta ishlash** tugmalarini oladi. Qabul qilsa holat `completed`.
