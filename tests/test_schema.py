import json
from copy import deepcopy
from dataclasses import FrozenInstanceError, asdict

import pytest

from labcheck.domain import AIDeclaration, SubmissionError
from labcheck.schema import SubmissionInput, parse_submission


def test_mapping_preserves_source(raw):
    raw.update(text="\n Решение.  \n", code="\r\npass\r\n", submitted_at="2026-01-01T10:00:00Z")
    original = deepcopy(raw)
    dto = SubmissionInput.model_validate(raw)
    item = dto.to_domain()
    assert asdict(item) == raw == original
    assert isinstance(item.ai_declaration, AIDeclaration)
    assert item.submission_hash == parse_submission(dict(reversed(raw.items()))).submission_hash
    raw["ai_declaration"]["used"] = True
    assert not item.ai_declaration.used
    with pytest.raises(FrozenInstanceError):
        item.ai_declaration.tool = "another"


def test_course_examples(data_dir):
    lines = (data_dir / "invalid_submissions.jsonl").read_text(encoding="utf-8").splitlines()
    fields = [
        "schema_version",
        "schema_version",
        "code",
        "submitted_at",
        "student_id",
        "unknown",
        "text/code",
        "ai_declaration",
    ]
    for i, (line, field) in enumerate(zip(lines, fields, strict=True)):
        raw = json.loads(line)
        before = deepcopy(raw)
        with pytest.raises(SubmissionError) as err:
            parse_submission(raw)
        assert err.value.field == field
        assert err.value.code == ("unsupported_version" if i == 1 else "schema_error")
        assert err.value.message
        assert before == raw


@pytest.mark.parametrize(
    "key, value",
    [
        ("submitted_at", "nonsense"),
        ("submitted_at", "2026-02-30T00:00:00Z"),
        ("student_id", 9),
        ("assignment_id", ""),
        ("submission_id", "  "),
        ("template_id", " "),
        ("text", None),
        ("ai_declaration", []),
    ],
)
def test_bad_value(raw, key, value):
    with pytest.raises(SubmissionError) as err:
        parse_submission({**raw, key: value})
    assert err.value.field == key


@pytest.mark.parametrize(
    "change",
    [
        {"used": 1},
        {"verified_by_student": "yes"},
        {"unknown": True},
        {"used": True, "tool": "  ", "purpose": "тест"},
        {"used": True, "tool": "ИИ", "purpose": "  "},
    ],
)
def test_strict_declaration(raw, change):
    raw["ai_declaration"].update(change)
    with pytest.raises(SubmissionError, match="."):
        parse_submission(raw)


def test_missing_field(raw):
    del raw["student_id"]
    with pytest.raises(SubmissionError) as err:
        parse_submission(raw)
    assert err.value.field == "student_id"


@pytest.mark.parametrize("timestamp", ["2026-09-01T10:01:00+03:60", "2026-09-01X10:01:00Z"])
def test_malformed_offset_or_separator(raw, timestamp):
    with pytest.raises(SubmissionError) as err:
        parse_submission(dict(raw, submitted_at=timestamp))
    assert err.value.field == "submitted_at"


def test_invalid_unicode_does_not_reach_hash(raw):
    with pytest.raises(SubmissionError) as err:
        parse_submission(dict(raw, code=chr(0xD800)))
    assert err.value.field == "code"
