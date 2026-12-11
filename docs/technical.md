# Texnik hujjat

Bu hujjat topshiriqdagi bosqich savollariga loyiha qanday javob berishini qisqacha tushuntiradi.
Arxitektura sxemasi va ma'lumotlar modeli: [architecture.md](architecture.md).

## 1. Maqsad va talablar

**Muammo.** Hozir mudir topshiriqni guruhga yozadi, xodimlar uni xabarlar orasida yo'qotadi, muddat hech qayerda
qayd etilmaydi, hisobotlar turli kanallarda (Telegram, e-pochta, qog'oz) keladi va mudir ularni qo'lda yig'adi.

**Foydalanuvchilar.**
* *Mudir (menejer)*: guruhga oddiy tilda yozadi, tasdiqlash tugmasini bosadi, xulosa oladi, qabul qiladi yoki qaytaradi.
* *Xodim*: taqvimda voqea va botdan shaxsiy xabar oladi, hisobotni Drive papkasiga yuklaydi.
* *Administrator*: `.env` va `config/employees.yaml` ni sozlaydi, jurnalni kuzatadi.

**Topshiriq maydonlari.** Majburiy: nomi, ijrochi(lar), muddat. Ixtiyoriy: tavsif (bo'lmasa nom), ustuvorlik
(standart `normal`). Tizim qo'shadi: ID, holat, manba xabar, taqvim voqeasi, Drive papkasi.

**Hayot sikli** (`app/models.py`):
`new → pending_confirmation → scheduled → report_uploaded → completed`, qo'shimcha `needs_clarification`
(ijrochi/muddat noaniq), `overdue` (muddat o'tdi, hisobot yo'q), `rework` (mudir qaytardi), `cancelled`.
Ruxsat etilmagan o'tishlar rad etiladi va jurnalga yoziladi.

**Chegaralar (tizim nima qilmaydi).** Hisobot sifatini baholamaydi (faqat umumlashtiradi), topshiriqni
o'zi tayinlamaydi, shaxsiy chatlarni o'qimaydi, Google Workspace domen boshqaruvini qilmaydi, ovozli xabarlarni tanimaydi.

**Funksional talablar va qabul mezonlari.**

| # | Talab | Qanday tekshiriladi |
|---|-------|---------------------|
| F1 | Faqat menejer xabarlari tahlil qilinadi | `test_non_manager_ignored` |
| F2 | Topshiriq/ijrochi/muddat ajratiladi | `eval/run_eval.py`, F1 ≥ 0.85 (LLM) |
| F3 | Noaniq bo'lsa aniqlashtirish so'raladi | `test_missing_deadline_asks_clarification`, `test_ambiguous_assignee` |
| F4 | Tasdiqdan keyin har ijrochiga taqvim voqeasi | `test_full_cycle`, `test_group_assignment_creates_event_per_employee` |
| F5 | Takroriy xabar takroriy voqea yaratmaydi | `test_idempotent_message`, `test_calendar_upsert_is_idempotent` |
| F6 | Tahrir muddatni yangilaydi | `test_edit_updates_deadline` |
| F7 | Drive fayli topshiriqqa bog'lanadi, kech yuklash belgilanadi | `test_overdue_and_late_report` |
| F8 | Xulosa faqat mavjud manbalarga havola qiladi | `test_full_cycle` ([F9] olib tashlanadi) |
| F9 | Muddat o'tsa xodim va menejer ogohlantiriladi | `test_overdue_and_late_report` |

**Nofunksional talablar.** Xabardan tasdiqlash kartochkasigacha ≤ 10 s (LLM javobi 2–6 s); tasdiqdan taqvimgacha ≤ 5 s;
Drive fayli 60 s ichida aniqlanadi. 1 kafedra, 50 tagacha xodim, 5 tagacha guruh. Qayta ishga tushishda ma'lumot yo'qolmaydi.

**Til.** Xabarlar o'zbek lotin/kirill, rus yoki aralash. LLM ko'p tilli; ism moslashtirishdan oldin matn kirilldan lotinga
o'giriladi (`text_utils.normalize`), o'zbekcha qo'shimchalar (`-ga`, `-ning`) va murojaatlar (`aka`, `opa`) olib tashlanadi.

**Bir nechta ijrochi / topshiriq.** Bitta xabarda bir nechta topshiriq bo'lsa, har biri alohida `seq` bilan
saqlanadi. Bitta topshiriq bir nechta xodimga yoki bo'limga berilsa, har bir xodimga alohida voqea va papka yaratiladi;
xulosa hamma topshirganda yoki muddat o'tganda tuziladi.

**Muvaffaqiyat ko'rsatkichlari.** Ajratish F1 (test to'plamida), tasdiqlashsiz tuzatilgan topshiriqlar ulushi,
o'z vaqtida yuborilgan eslatmalar ulushi, o'z vaqtida topshirilgan hisobotlar ulushi.

## 3. Telegram va xabar tahlili

* **Bot API** tanlandi (MTProto/Telethon emas): rasmiy, foydalanuvchi akkaunti va telefon raqami kerak emas,
  akkaunt bloklanishi xavfi yo'q. Cheklov: bot faqat o'zi qo'shilgandan keyingi xabarlarni ko'radi.
* **Privacy mode** yoqilgan bo'lsa bot faqat buyruqlar va o'ziga javoblarni ko'radi. @BotFather → `/setprivacy` → Disable
  qilinadi yoki bot guruh admini qilinadi.
* **Long polling** (webhook emas): ommaviy domen va SSL kerak emas.
* **Menejerni aniqlash:** `from_user.id` `.env` dagi `MANAGER_TELEGRAM_IDS` bilan solishtiriladi. Ism/username
  emas, o'zgarmas raqamli ID ishlatiladi, shuning uchun soxta akkaunt menejer nomidan topshiriq bera olmaydi.
* **Tahrirlangan xabar** qayta tahlil qilinadi va mavjud topshiriq/voqea yangilanadi; topshiriq emas bo'lib qolsa
  bekor qilinadi. **Reply** bo'lsa asl xabar matni kontekst sifatida LLM'ga beriladi. Fayl biriktirilsa uning izohi (caption)
  tahlil qilinadi. O'chirilgan xabarlarni Bot API bildirmaydi, shuning uchun bekor qilish `/cancel T-5` yoki tugma bilan.
* **Topshiriqmi?** Avval arzon filtr (`quick_reject`: salom, rahmat, ok), keyin LLM `is_task` qaytaradi.
* **Usul tanlovi** (`eval/run_eval.py` bilan o'lchanadi):

| Usul | Aniqlik | Narx | Tezlik |
|------|---------|------|--------|
| Qoida + regex (`RuleExtractor`) | Xabar F1 0.91, topshiriq F1 0.70 (40 xabar) | 0 | < 1 ms |
| Klassik NER | O'zbek tili uchun tayyor model yo'q, belgilangan korpus kerak | o'qitish | tez |
| LLM + JSON sxema (`LLMExtractor`) | `--mode llm` bilan o'lchanadi | ~$0.002/xabar | 2–6 s |

* **Prompt va sxema:** `app/extractor.py` dagi `SYSTEM_PROMPT` va `EXTRACTION_SCHEMA` (`strict: true`,
  `additionalProperties: false`).
* **Sanalar:** LLM'ga hozirgi sana, hafta kuni va mintaqa beriladi; u `deadline_iso` qaytaradi. Agar LLM sana bermasa,
  `dates.parse_deadline` qoidaviy parseri `deadline_text` dan tiklaydi. Mintaqa (`Asia/Tashkent`) `config.tz` da
  yagona joyda belgilangan. Soat aytilmasa 18:00 qo'yiladi.
* **Ijrochini moslashtirish:** `@username` → aniq; bo'lim nomi → bo'limning hamma xodimi; ism/taxallus → aniq moslik;
  aks holda tokenlar bo'yicha. Ikki xodim mos kelsa (masalan, "Aliyev") tizim taxmin qilmaydi va so'raydi.
* **Muddat yoki ijrochi yo'q bo'lsa:** topshiriq `needs_clarification` holatida saqlanadi, bot nima yetishmayotganini
  yozadi. Mudir xabarni tahrirlasa avtomatik davom etadi.
* **Xatoni tuzatish:** har bir topshiriq taqvimga qo'shilishidan oldin kartochka + ✅/❌ tugmalari (sozlamada `AUTO_CONFIRM=1`
  bilan o'chiriladi). Keyin ham xabarni tahrirlash yoki `/cancel` mumkin.
* **Sifat:** `eval/dataset.jsonl` - 40 ta sun'iy xabar (o'zbek lotin/kirill, rus, aralash, prompt injection),
  xabar va topshiriq darajasida precision/recall.

## 4. Google Calendar

* **Ulanish bot orqali (OAuth 2.0, `/connect`).** Har bir foydalanuvchi o'z Google hisobini o'zi ulaydi:
  bot imzolangan `state` va PKCE bilan Google ruxsat havolasini yuboradi, Google kodni `/oauth/callback` ga qaytaradi
  (yoki foydalanuvchi manzilni botga nusxalaydi), token **Fernet bilan shifrlanib** bazaga yoziladi va muddati o'tganda
  avtomatik yangilanadi. Workspace va domain-wide delegation kerak emas. Ulangan hisobning e-pochtasi Google'dan olinadi,
  shuning uchun moslik jadvalidagi `google_email` ham avtomatik to'ldiriladi.
* **Scope'lar (eng kam huquq):** xodim - faqat `calendar.events` (+ e-pochtasini bilish uchun `openid email`);
  mudir - `calendar.events`, `drive.file`, `drive.readonly`. Taqvim sozlamalari, kontaktlar yoki pochtaga huquq yo'q:
  token o'g'irlansa ham zarar cheklangan.
* **Voqea qayerga yoziladi:** xodim o'z hisobini ulagan bo'lsa - to'g'ridan-to'g'ri uning **shaxsiy taqvimiga**.
  Ulamagan bo'lsa - mudir taqvimiga yoziladi va xodim **attendee** sifatida taklif qilinadi (taklifni qabul qilishi kerak).
  Xodim keyinroq ulansa, ochiq topshiriqlari mudir taqvimidan uning taqvimiga avtomatik ko'chiriladi.
  Qaysi hisobda turgani `task_assignees.calendar_account` da saqlanadi.
* **Muddat ko'rinishi:** muddatdan 30 daqiqa oldin boshlanib, muddatda tugaydigan voqea; eslatmalar 1 kun va 1 soat oldin.
* **Tavsif:** topshiriq ID, matn, muddat, ustuvorlik, Drive papkasi havolasi, asl Telegram xabari havolasi.
* **Yangilash/bekor qilish:** `task_assignees.calendar_event_id` bog'lanishni saqlaydi; tahrirda `events.update`,
  bekor qilishda `events.delete` (`sendUpdates=all`).
* **Idempotentlik:** voqea ID deterministik (`sha1(task_id, xodim)`). Ikkinchi `insert` 409 qaytaradi va `update` ga o'tiladi.
* **Kvota va xatolar:** 429/5xx/rateLimitExceeded uchun eksponensial kutish (`with_retry`), muddati o'tgan token
  `refresh_token` bilan avtomatik yangilanadi.
* **Xabardor qilish:** xodim Google taklifi + botdan shaxsiy xabar oladi; mudir "✅ Taqvimga qo'shildi" javobini oladi.

## 5. Google Drive

* **Tuzilma:** `Hisobotlar/<Xodim>/T-<id> <nom>`. Papkalarni tizim tasdiqlash paytida yaratadi.
* **Faylni topshiriqqa bog'lash:** papka joylashuvi bo'yicha (fayl nomi qoidasiga bog'liq emas). Xodim faylni
  noto'g'ri joyga yuklasa, u ko'rilmaydi; bot xabaridagi havola to'g'ri papkani ochadi.
* **Yangi fayllarni aniqlash:** ochiq topshiriqlar papkalarini 60 s da so'rash. `changes.watch` tezroq, lekin
  ommaviy webhook kerak; Apps Script trigger esa alohida joylashtirish talab qiladi.
* **Fayl turlari:** Google Docs/Sheets/Slides (eksport), DOCX (python-docx), PDF (pypdf), XLSX (openpyxl), TXT/CSV,
  rasm va skanlar (LLM vision orqali matn). 25 MB dan katta fayl o'qilmaydi, bo'sh fayl haqida ogohlantiriladi.
* **Bir nechta fayl/versiya:** har bir faylning eng oxirgi versiyasi (`modifiedTime`) olinadi, papkadagi barcha fayllar
  birgalikda yakuniy hisobot hisoblanadi.
* **Holat:** fayl kelganda `report_uploaded`; `modifiedTime > deadline` bo'lsa "kech" deb belgilanadi.
* **Hisobot yo'q, muddat o'tgan:** holat `overdue`, xodimga eslatma, mudirga ogohlantirish. 24 soat oldin ham eslatma.
* **Huquqlar:** har bir xodim papkasi faqat shu xodimga `writer` sifatida ulashiladi, shuning uchun xodimlar bir-birinikini ko'rmaydi.
* **Yuklovchini tekshirish:** fayl egasi yoki `lastModifyingUser` e-pochtasi xodim e-pochtasi bilan solishtiriladi; mos
  kelmasa mudirga ogohlantirish va xulosada belgi.

## 6. Umumlashtirish va xabar

* **Qachon:** barcha ijrochilar topshirganda avtomatik; mudir `/report T-5` bilan istalgan payt; haftalik jadval juma 17:00.
* **Shablon:** qisqa xulosa → xodimlar bo'yicha → muammolar → keyingi qadamlar → manbalar ro'yxati → topshirmaganlar.
* **Uzun hujjatlar:** 24 000 belgidan uzun matn bo'laklarga bo'linadi, har biri alohida qisqartiriladi (map), so'ng birlashtiriladi (reduce).
* **Gallyutsinatsiyaga qarshi:** prompt faqat manbadan foydalanishni talab qiladi, har bir fakt `[F1]` havolasiga ega;
  `check_citations` mavjud bo'lmagan manbaga havola qilgan qatorlarni olib tashlaydi va buni ko'rsatadi.
* **Kanal:** Telegram shaxsiy xabari (mudir har doim o'qiydi, tugmalar bilan javob berish mumkin), xulosa bazada arxivlanadi.
* **Uzunlik:** 4096 belgi chegarasi uchun `split_message` xabarni paragraflar bo'yicha bo'ladi.
* **Javob:** 👍 Qabul qilindi → `completed`; 🔁 Qayta ishlash → `rework`, xodimga xabar, yangi versiya kutiladi.
* **Arxiv:** `summaries` jadvali, `/search so'z` buyrug'i bilan qidiriladi.

## 7. Xavfsizlik va chidamlilik

* **Kalitlar** faqat `.env` va `secrets/` da; ikkalasi `.gitignore` da. Repoda faqat `.env.example`.
  Foydalanuvchilarning Google tokenlari bazada shifrlangan (`TOKEN_ENCRYPTION_KEY` yoki `secrets/token_key`).
  OAuth `state` HMAC bilan imzolangan, 15 daqiqa amal qiladi va bir marta ishlatiladi (CSRF va qayta ishlatishdan himoya).
  Foydalanuvchi `/disconnect` bilan yoki myaccount.google.com/permissions orqali ruxsatni istalgan payt qaytarib oladi.
* **Tashqi LLM xavfi:** ichki yozishmalar OpenRouter va model provayderiga o'tadi. Choralar: telefon va e-pochta yashiriladi
  (`LLM_REDACT_PII=1`), salomlashish kabi xabarlar LLM'ga umuman yuborilmaydi, OpenRouter'da ma'lumotni saqlamaydigan
  provayderlarni tanlash mumkin. `LLM_MODEL` va `OPENROUTER_BASE_URL` orqali mahalliy model (masalan, Ollama'ning
  OpenAI-mos API'si) ga o'tish kodni o'zgartirmasdan mumkin.
* **Rozilik va qonun:** xodimlarga ularning xabarlari va taqvimi qayta ishlanishi haqida yozma xabar beriladi
  ("Shaxsga doir ma'lumotlar to'g'risida"gi Qonun). Ma'lumotlar kafedra serverida saqlanadi, faqat kerakli maydonlar yig'iladi.
* **Soxta topshiriq va prompt injection:** faqat menejer ID'si; xabar `<message>` tegi ichida ma'lumot sifatida
  beriladi; LLM faqat JSON qaytaradi, harakat qilish huquqi yo'q; ijrochilar faqat katalogdagi xodimlardan tanlanadi;
  taqvimga qo'shishdan oldin inson tasdig'i.
* **Inson tasdig'i talab qilinadi:** topshiriqni taqvimga qo'shish (standart), bekor qilish, natijani qabul qilish/qaytarish.
  Avtomatik: eslatmalar, Drive tekshiruvi, xulosa tuzish.
* **API ishlamasa:** qayta urinish (eksponensial), rejalashtiruvchi keyingi siklda davom etadi, Google ulanmasa
  bot Calendar/Drive'siz ishlashda davom etadi va jurnalga yozadi.
* **Jurnal:** `data/app.log` (aylanma fayl) + `audit_log` jadvali (kim, nima, qaysi topshiriq). LLM'ning xom javobi `messages.llm_raw` da.
* **Monitoring:** jurnaldagi ERROR soni, `needs_clarification` ulushi, `overdue` soni, LLM javob vaqti.

## 8. Testlash va joylashtirish

* **Unit testlar:** sanalar, ism moslashtirish, ajratgich, holat o'tishlari, matn ajratish, havolalar tekshiruvi.
* **To'liq sikl testlari:** `tests/test_workflow.py` - Telegram, Google va LLM soxta (fake) klasslar bilan almashtirilgan.
* **Chekka holatlar:** o'tib ketgan sana, noma'lum va bir xil ismli xodim, bo'sh fayl, kech yuklangan fayl, begona yuklovchi,
  takroriy xabar, tahrir, aralash til, prompt injection (dataset #38).
* **Joylashtirish:** Docker (`docker compose up -d`, `restart: unless-stopped`) yoki istalgan VPS.
* **Yangi kafedraga ulash (~20 daq):** BotFather token → Google Cloud'da OAuth client → `.env` → `employees.yaml` →
  `docker compose up -d` → mudir va xodimlar botga `/connect`.
* **Xarajat (taxminan, oyiga):** VPS $5. LLM: oyiga ~300 xabar va ~60 hisobot (10 xodim) ≈ $1–3;
  100 xodim ≈ $10–25. Google API va Telegram bepul.

## Cheklovlar va keyingi versiya

* O'chirilgan xabarlar avtomatik bekor qilinmaydi (Bot API bildirmaydi).
* Google ilovasi tekshiruvdan o'tmagan: *Testing* holatida tokenlar 7 kunda eskiradi, *Production* da "unverified app" ogohlantirishi chiqadi.
* Drive polling 60 s kechikish beradi; katta hajmda `changes.watch` ga o'tish kerak.
* Ovozli xabarlarni matnga o'girish (Whisper) qo'shish.
* Web-panel (topshiriqlar jadvali, statistika).
