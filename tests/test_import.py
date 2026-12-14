import pytest

from labcheck.adapter import LocalAdapter
from labcheck.domain import SubmissionError
from labcheck.intake import MemoryRepository, SubmissionService
from labcheck.sources import JSONLSource, decode_json


@pytest.fixture
def adapter():
    return LocalAdapter(SubmissionService(MemoryRepository()))


def test_partial_import(data_dir, adapter, raw):
    result = adapter.import_source(JSONLSource(data_dir / "mixed.jsonl"))
    assert result.accepted == ["sub-001", "sub-002"]
    assert result.duplicate == ["sub-001"]
    assert [(e["line_no"], e["code"], e["field"]) for e in result.errors] == [
        (2, "invalid_json", "$"),
        (4, "conflict", "submission_id"),
        (5, "schema_error", "student_id"),
    ]
    assert all(e["message"] for e in result.errors)
    assert adapter.submit(raw).status == "duplicate"


@pytest.mark.parametrize("line", [b"", b"\xff", b"{", b'{"a":1,"a":2}', b"NaN", b"Infinity"])
def test_invalid_json(line):
    with pytest.raises(SubmissionError) as err:
        decode_json(line)
    assert err.value.code == "invalid_json"


def test_invalid_utf8_then_new_record(tmp_path, data_dir, adapter):
    path = tmp_path / "input.jsonl"
    path.write_bytes(b"\xff\n\nnull\n" + (data_dir / "submissions.jsonl").read_bytes())
    summary = adapter.import_source(JSONLSource(path))
    assert len(summary.accepted) == 12
    assert [e["code"] for e in summary.errors] == ["invalid_json", "invalid_json", "schema_error"]


def test_open_error(tmp_path, adapter):
    with pytest.raises(FileNotFoundError):
        adapter.import_source(JSONLSource(tmp_path / "missing"))
