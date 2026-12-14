import json

import pytest

from labcheck.similarity.loading import load_corpus
from labcheck.similarity.search import ComparisonService, FullScan


@pytest.fixture
def service(data_dir):
    base = data_dir / "lab2"
    search = FullScan()
    load_corpus(search, base / "submissions.jsonl", base / "assignments.json")
    return ComparisonService(search, 0.5)


def test_self_versions_and_assignment(service):
    result = service.search("sub-001", assignment_id="assignment-01", k=80)
    assert result.comparisons == 10
    assert [r.right for r in result.matches[:2]] == ["sub-002", "sub-007"]
    assert result.matches[0].score == 1
    assert all(
        r.right not in {"sub-001", "sub-012"} and r.assignment_id == "assignment-01"
        for r in result.matches
    )
    assert all(r.score > 0 for r in result.matches)
    assert service.search("sub-001", k=1).matches == result.matches[:1]
    with pytest.raises(ValueError):
        service.search("sub-001", assignment_id="even")
    with pytest.raises(ValueError):
        service.search("sub-001", k=0)
    for sid in ("sub-001", "sub-012", "even-5a"):
        with pytest.raises(ValueError):
            service.compare("sub-001", sid)


def test_insufficient_or_invalid(service):
    empty = service.compare("empty-1", "empty-2")
    assert empty.score is None and not empty.review_required
    assert len(empty.allowed_template) == 4
    assert "Недостаточно" in empty.explanation
    assert service.search("sub-009").issue == "insufficient_data"
    assert service.search("sub-008").issue == "invalid_code"
    assert service.compare("sub-001", "sub-008").score is None


def test_all_pair_references(service, data_dir):
    base = data_dir / "lab2"
    code = {
        r["submission_id"]: r["code"].splitlines()
        for r in map(json.loads, (base / "submissions.jsonl").read_text().splitlines())
    }
    for row in map(json.loads, (base / "pairs.jsonl").read_text().splitlines()):
        pair = service.compare(row["left"], row["right"])
        if row["template_only"]:
            assert pair.allowed_template and not pair.evidence
            assert not pair.review_required
        if pair.score:
            assert {hit.submission_id for hit in pair.evidence} == {pair.left, pair.right}
        for e in pair.evidence + pair.allowed_template:
            assert 1 <= e.start_line <= e.end_line <= len(code[e.submission_id])


def test_assignment_change_is_visible(service, data_dir, tmp_path):
    base = data_dir / "lab2"
    tasks = json.loads((base / "assignments.json").read_text())
    tasks[-1]["allowed_template"] += "def solve(words: list[str]) -> int:\n"
    path = tmp_path / "changed.json"
    path.write_text(json.dumps(tasks))
    other = FullScan()
    load_corpus(other, base / "submissions.jsonl", path)
    after = ComparisonService(other, 0.5).compare("words-5a", "words-6a")
    before = service.compare("words-5a", "words-6a")
    assert before.score > after.score
    assert before.config_hash != after.config_hash
