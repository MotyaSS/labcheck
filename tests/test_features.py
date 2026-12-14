from dataclasses import replace

import pytest

from labcheck.similarity.features import FeatureCache, jaccard, submissions
from labcheck.sources import InMemorySource, JSONLSource


def test_stream_and_invalid_record(raw):
    stream = submissions(InMemorySource([raw, {}]))
    assert next(stream).submission_id == raw["submission_id"]
    with pytest.raises(ValueError, match="Строка 2"):
        next(stream)


def test_examples(data_dir, context):
    cache = FeatureCache()
    samples = [
        cache.extract(row, context.assignment)
        for row in submissions(JSONLSource(data_dir / "submissions.jsonl"))
    ]
    first = samples[0]
    assert first.template_lines == (1,)
    assert jaccard(first, samples[1]) == jaccard(first, samples[6]) == 1
    assert 0 < jaccard(first, samples[2]) < 1
    assert jaccard(first, samples[3]) < 1
    assert samples[7].error == "invalid_code"
    assert jaccard(first, samples[7]) is None
    assert not samples[8].grams and not samples[8].error
    assert jaccard(samples[8], samples[8]) is None
    assert jaccard(first, samples[8]) == 0


def test_cache_key_and_line_numbers(context, submission):
    cache = FeatureCache()
    row = replace(submission, code="# note\r\n\nx = 3\nx = 3\n")
    first = cache.extract(row, context.assignment)
    assert ("x", "=", "3") in first.grams
    assert first.grams["x", "=", "3"] == (3, 3)
    assert first is cache.extract(row, context.assignment)
    changed = cache.extract(replace(row, code="x = 4"), context.assignment)
    assert first.submission_hash != changed.submission_hash
    other = cache.extract(row, replace(context.assignment, allowed_template="x = 3"))
    assert not other.grams and other.template_lines == (3, 4)
    assert first.config_hash != other.config_hash
    with pytest.raises(ValueError, match="Несовместимые"):
        jaccard(first, other)


def test_exact_triples_and_set_score(submission, context):
    cache = FeatureCache()

    def features(code):
        return cache.extract(replace(submission, code=code), context.assignment)

    a = features("x = 1 + 2 # comment")
    b = features("x=1 + 3")
    assert set(a.grams) == {("x", "=", "1"), ("=", "1", "+"), ("1", "+", "2")}
    assert jaccard(a, b) == jaccard(b, a) == 2 / 4
    assert not features("").grams
    assert features("x = (").error == "invalid_code"
