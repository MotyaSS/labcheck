from dataclasses import replace

import pytest

from labcheck.similarity.features import FeatureCache
from labcheck.similarity.index import TokenIndex
from labcheck.similarity.loading import load_corpus
from labcheck.similarity.search import ComparisonService, FullScan


def test_incremental_update_invalidates_cache(context, submission):
    cache = FeatureCache()
    index = TokenIndex()
    query = cache.extract(submission, context.assignment)
    index.add(query)
    service = ComparisonService(index, 0.5)
    before = service.search(query.submission_id)
    assert not before.matches
    assert index.candidates(query) is index.candidates(query)
    index.add(query)
    assert index.version == before.index_version
    copy = replace(submission, submission_id="new", student_id="other")
    index.add(cache.extract(copy, context.assignment))
    after = service.search(query.submission_id)
    assert after.index_version != before.index_version
    assert after.matches[0].right == "new" and after.matches[0].score == 1.0
    with pytest.raises(ValueError, match="Конфликт"):
        index.add(cache.extract(replace(copy, code="pass"), context.assignment))
    changed = replace(context.assignment, allowed_template="")
    with pytest.raises(ValueError, match="Шаблон"):
        index.add(cache.extract(copy, changed))
    assert service.search(query.submission_id) == after


def test_same_scoring_and_order(data_dir):
    base = data_dir / "lab2"
    scan = FullScan()
    index = TokenIndex()
    for target in (scan, index):
        load_corpus(target, base / "submissions.jsonl", base / "assignments.json")
    full = ComparisonService(scan, 0.5)
    fast = ComparisonService(index, 0.5)
    for sid in scan.items:
        reference = full.search(sid, k=100)
        obtained = fast.search(sid, k=100)
        assert obtained.comparisons <= reference.comparisons
        ids = {r.right for r in obtained.matches}
        assert obtained.matches == tuple(r for r in reference.matches if r.right in ids)
    assert fast.search("sub-001", k=1).matches[0].right == "sub-002"


def test_template_version(data_dir, tmp_path):
    base = data_dir / "lab2"
    shared = FeatureCache()
    default = TokenIndex()
    load_corpus(default, base / "submissions.jsonl", base / "assignments.json", cache=shared)
    changed = TokenIndex()
    new = tmp_path / "new.json"
    old = (base / "assignments.json").read_text()
    new.write_text(old.replace("from collections import Counter", ""))
    load_corpus(changed, base / "submissions.jsonl", new, cache=shared)
    assert default.version != changed.version
    assert changed.get("words-5a") is not default.get("words-5a")
    assert changed.get("even-5a") is default.get("even-5a")


def test_lab1_contract(context, submission):
    from labcheck.analysis import AnalysisService
    from labcheck.similarity.analyzer import SimilarityAnalyzer

    cache = FeatureCache()
    index = TokenIndex()
    index.add(cache.extract(submission, context.assignment))
    plugin = SimilarityAnalyzer(ComparisonService(index, 0.5))
    service = AnalysisService({plugin.analyzer_id: plugin})
    stale = plugin.context(context.assignment)
    other = replace(submission, submission_id="other", student_id="someone")
    index.add(cache.extract(other, context.assignment))
    current = plugin.context(context.assignment)
    assert stale.config_hash != current.config_hash
    assert service.analyze("similarity", submission, stale).findings[0].kind == "processing_error"
    result = service.analyze("similarity", submission, current)
    assert result.findings[0].kind == "similarity" and result.findings[0].score == 1.0
    assert result.review_required
    assert "other" in result.findings[0].explanation
