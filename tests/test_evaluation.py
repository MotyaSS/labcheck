import json

import pytest

from labcheck.similarity.evaluation import (
    Origin,
    evaluate,
    metrics,
    read_labels,
    tune,
    validate_split,
)


def test_observations_and_threshold():
    data = [(True, 0.3), (True, None), (False, 0.1), (False, 0.35), (True, 0.25)]
    m = metrics(data, 0.3)
    assert (m["tp"], m["fp"], m["tn"], m["fn"]) == (1, 1, 1, 1)
    assert m["unknown_rate"] == 0.2
    assert m["f1"] == m["precision"] == m["recall"] == 0.5
    assert tune(data) == 0.25
    assert metrics([(False, None)], 0.3)["f1"] == 0


def test_reject_leak(data_dir):
    records = read_labels(data_dir / "lab2/origins.jsonl", Origin)
    records[1] = records[1].model_copy(update={"split": "eval"})
    with pytest.raises(ValueError, match="Утечка"):
        validate_split(records, [])


def test_same_results_except_timings(tmp_path, data_dir):
    result = evaluate(data_dir / "lab2", tmp_path)
    rows = [
        json.loads(line)
        for line in (tmp_path / "pairs.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(rows) == 49
    assert result["tune"]["n"] == 64
    for method, key in [("scan", "review_required"), ("index", "index_review_required")]:
        expected = metrics(
            [
                (p["derivation_relation"], None if p["score"] is None else float(p[key]))
                for p in rows
            ],
            1,
        )
        assert expected == result[method]
    assert 0 < result["recall_at_k"] <= 1
    assert result["comparisons"]["index"] < result["comparisons"]["scan"]
    assert result["threshold"] == 0.3
