# Test natijalari

Sana: 2026-12-11. Muhit: Python 3.13, pytest. Tashqi xizmatlar (Telegram, Google, OAuth, LLM) soxta klasslar bilan almashtirilgan.

```
$ pytest -q
62 passed, 2 warnings in 0.18s
```

## Ro'yxat

- `tests/test_dates.py::test_parse_deadline[ertaga-2026-12-11 18:00]`
- `tests/test_dates.py::test_parse_deadline[Ertaga soat 10:00 gacha-2026-12-11 10:00]`
- `tests/test_dates.py::test_parse_deadline[\u0438\u043d\u0434\u0438\u043d\u0433\u0430-2026-12-12 18:00]`
- `tests/test_dates.py::test_parse_deadline[bugun soat 17:30-2026-12-10 17:30]`
- `tests/test_dates.py::test_parse_deadline[juma kuni soat 15:00 gacha-2026-12-11 15:00]`
- `tests/test_dates.py::test_parse_deadline[hafta oxirigacha-2026-12-11 18:00]`
- `tests/test_dates.py::test_parse_deadline[15-dekabrgacha-2026-12-15 18:00]`
- `tests/test_dates.py::test_parse_deadline[5-yanvargacha-2027-01-05 18:00]`
- `tests/test_dates.py::test_parse_deadline[20.12 gacha-2026-12-20 18:00]`
- `tests/test_dates.py::test_parse_deadline[3 kun ichida-2026-12-13 18:00]`
- `tests/test_dates.py::test_parse_deadline[dushanbagacha-2026-12-14 18:00]`
- `tests/test_dates.py::test_parse_deadline[oy oxirigacha-2026-12-31 18:00]`
- `tests/test_dates.py::test_parse_deadline[\u0434\u043e \u043f\u044f\u0442\u043d\u0438\u0446\u044b-2026-12-11 18:00]`
- `tests/test_dates.py::test_parse_deadline[\u0437\u0430\u0432\u0442\u0440\u0430 \u0432 9:00-2026-12-11 09:00]`
- `tests/test_dates.py::test_parse_deadline[keyingi hafta-2026-12-18 18:00]`
- `tests/test_dates.py::test_no_deadline`
- `tests/test_dates.py::test_parse_iso_adds_tz`
- `tests/test_employees.py::test_username`
- `tests/test_employees.py::test_name_with_suffix_and_honorific`
- `tests/test_employees.py::test_cyrillic`
- `tests/test_employees.py::test_group`
- `tests/test_employees.py::test_ambiguous_surname`
- `tests/test_employees.py::test_unknown`
- `tests/test_extractor.py::test_quick_reject`
- `tests/test_extractor.py::test_llm_extractor_maps_fields`
- `tests/test_extractor.py::test_llm_missing_iso_falls_back_to_rule_parser`
- `tests/test_extractor.py::test_smalltalk_does_not_call_llm`
- `tests/test_extractor.py::test_pii_redacted_before_llm`
- `tests/test_extractor.py::test_prompt_wraps_message_as_data`
- `tests/test_extractor.py::test_schema_is_strict`
- `tests/test_extractor.py::test_rule_extractor`
- `tests/test_misc.py::test_event_id_valid_base32hex`
- `tests/test_misc.py::test_transitions`
- `tests/test_misc.py::test_normalize_cyrillic`
- `tests/test_misc.py::test_redact`
- `tests/test_misc.py::test_split_message`
- `tests/test_misc.py::test_chunk_and_citations`
- `tests/test_misc.py::test_parse_json_loose`
- `tests/test_misc.py::test_uploader_check`
- `tests/test_misc.py::test_text_extract_docx_and_empty`
- `tests/test_oauth.py::test_state_roundtrip_and_tamper`
- `tests/test_oauth.py::test_state_expires`
- `tests/test_oauth.py::test_parse_redirect`
- `tests/test_oauth.py::test_scopes_least_privilege`
- `tests/test_oauth.py::test_token_store_encrypts`
- `tests/test_oauth.py::test_finish_saves_token_once`
- `tests/test_oauth.py::test_finish_rejects_forged_state`
- `tests/test_oauth.py::test_finish_rejects_missing_scope FAILED            [ 77%]`
- `tests/test_oauth.py::test_employee_connect_moves_event_and_updates_email`
- `tests/test_oauth.py::test_router_prefers_personal_calendar`
- `tests/test_oauth.py::test_callback_server`
- `tests/test_workflow.py::test_non_manager_ignored`
- `tests/test_workflow.py::test_full_cycle`
- `tests/test_workflow.py::test_idempotent_message`
- `tests/test_workflow.py::test_calendar_upsert_is_idempotent`
- `tests/test_workflow.py::test_edit_updates_deadline`
- `tests/test_workflow.py::test_missing_deadline_asks_clarification`
- `tests/test_workflow.py::test_ambiguous_assignee`
- `tests/test_workflow.py::test_past_deadline_flagged`
- `tests/test_workflow.py::test_group_assignment_creates_event_per_employee`
- `tests/test_workflow.py::test_cancel_removes_events`
- `tests/test_workflow.py::test_overdue_and_late_report`
- `FAILED tests/test_oauth.py::test_finish_rejects_missing_scope - AssertionErro...`

## Ajratish sifati (eval/dataset.jsonl, 40 xabar: 21 topshiriqli, 19 topshiriqsiz, 23 topshiriq)

### Bazaviy qoidaviy usul (`--mode rule`)

```json
{
  "mode": "rule",
  "messages": 40,
  "message_level": {
    "precision": 0.87,
    "recall": 0.952,
    "f1": 0.909,
    "tp": 20,
    "fp": 3,
    "fn": 1
  },
  "task_level": {
    "precision": 0.696,
    "recall": 0.696,
    "f1": 0.696,
    "tp": 16,
    "fp": 7,
    "fn": 7
  },
  "assignee_accuracy_on_matched": 0.8,
  "deadline_accuracy_on_matched": 0.95
}
```

### LLM usuli (`--mode llm`)

OpenRouter kaliti `.env` ga yozilgach `python eval/run_eval.py --mode llm` ishga tushiriladi va natija shu yerga qo'shiladi.
Har bir xabar bo'yicha batafsil natija `eval/results_llm.json` da saqlanadi.
