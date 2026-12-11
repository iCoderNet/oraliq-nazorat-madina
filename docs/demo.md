# Namoyish ssenariysi (10–15 daqiqa)

**Tayyorgarlik:** test Telegram guruhi (mudir + 2 xodim + bot), kafedra Gmail, "Topshiriqlar" taqvimi,
`config/employees.yaml` da 3 xodim, ikkita namunaviy hisobot (DOCX va PDF).

| Vaqt | Qadam | Nima ko'rsatiladi |
|------|-------|-------------------|
| 0–2 | Muammo va arxitektura | `docs/architecture.md` sxemasi |
| 2–3 | Mudir va bitta xodim botga `/connect` | Google ruxsat sahifasi, "✅ ulandi" xabari |
| 3–4 | Mudir guruhga: *"@dilnoza_k juma 15:00 gacha o'quv rejani tayyorlang. Bobur hafta oxirigacha lab jadvalini yuborsin"* | Bot 2 ta kartochka yuboradi |
| 4–5 | ✅ Tasdiqlash | Ulangan xodimning o'z taqvimida voqea, ikkinchisiga taklif, xodimlarga shaxsiy xabar + Drive papka havolasi |
| 5–6 | Mudir xabarni tahrirlaydi (juma → dushanba) | Taqvim voqeasi yangilanadi, takror yo'q |
| 6–7 | *"Aliyev ertaga hisobot bersin"* (ikki Aliyev) | Bot aniqlashtirish so'raydi |
| 7–9 | Dilnoza papkaga `reja.docx` yuklaydi | 1 daqiqa ichida mudirga "hisobot yuklandi" |
| 9–11 | Bobur PDF yuklaydi | Mudirga [F1], [F2] havolali xulosa + 👍/🔁 |
| 11–12 | 👍 Qabul qilindi | Holat `completed`, xodimlarga xabar |
| 12–14 | Testlar va baholash | `pytest -q`, `python eval/run_eval.py --mode llm` natijasi |
| 14–15 | Cheklovlar va keyingi qadamlar | `docs/technical.md` oxiri |
