from app.calendar_service import event_id_for
from app.drive_service import uploaded_by_employee
from app.extract_text import text_from_bytes
from app.llm import parse_json_loose
from app.models import TaskStatus, can_transition
from app.summarizer import check_citations, chunk
from app.text_utils import normalize, redact_pii, split_message


def test_event_id_valid_base32hex():
    eid = event_id_for(5, "aliyev_a")
    assert eid == event_id_for(5, "aliyev_a")
    assert eid != event_id_for(5, "rahimov_b")
    assert 5 <= len(eid) <= 1024 and set(eid) <= set("0123456789abcdefghijklmnopqrstuv")


def test_transitions():
    assert can_transition(TaskStatus.SCHEDULED, TaskStatus.REPORT_UPLOADED)
    assert not can_transition(TaskStatus.COMPLETED, TaskStatus.SCHEDULED)


def test_normalize_cyrillic():
    assert normalize("Ўқув режа") == "o'quv reja"


def test_redact():
    assert redact_pii("tel +998 90 123-45-67, a@b.uz") == "tel [TELEFON], [EMAIL]"


def test_split_message():
    parts = split_message("a" * 9000, 4000)
    assert [len(p) for p in parts] == [4000, 4000, 1000]


def test_chunk_and_citations():
    assert len(chunk("x" * 50_000, 24_000)) == 3
    text, bad = check_citations("ok [F1]\nyolg'on [F7]", {"F1"})
    assert text == "ok [F1]" and bad == ["F7"]


def test_parse_json_loose():
    assert parse_json_loose('```json\n{"a": 1}\n```') == {"a": 1}


def test_uploader_check():
    f = {"owners": [{"emailAddress": "A@x.uz"}]}
    assert uploaded_by_employee(f, "a@x.uz")[0]
    assert not uploaded_by_employee(f, "b@x.uz")[0]


def test_text_extract_docx_and_empty():
    import io

    import docx

    d = docx.Document()
    d.add_paragraph("Salom hisobot")
    buf = io.BytesIO()
    d.save(buf)
    assert "Salom hisobot" in text_from_bytes(buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert text_from_bytes(b"", "application/pdf") == ""
