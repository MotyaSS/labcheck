import json

import pytest

from labcheck.adapter import LocalAdapter
from labcheck.intake import MemoryRepository, SubmissionService
from labcheck.sources import InMemorySource, JSONLSource


@pytest.fixture(params=["file", "memory"])
def source(request, data_dir):
    path = data_dir / "submissions.jsonl"
    if request.param == "file":
        return JSONLSource(path)
    values = [json.loads(row) for row in path.read_text(encoding="utf-8").splitlines()]
    result = InMemorySource(values)
    values.clear()
    return result


def test_source_contract(source, raw):
    with source.open() as records:
        first = next(records)
        assert first.raw == raw
        assert first.error is None
        assert first.line_no == 1
        first.raw["ai_declaration"]["used"] = True
        assert [row.line_no for row in records] == list(range(2, 13))
    with source.open() as reopened:
        assert next(reopened).raw == raw


def test_swap_source_without_changing_service(source):
    adapter = LocalAdapter(SubmissionService(MemoryRepository()))
    expected = [f"sub-{n:03}" for n in range(1, 13)]
    result = adapter.import_source(source)
    assert result.accepted == expected
    assert not result.errors
    assert adapter.import_source(source).duplicate == expected
