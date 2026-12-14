import json
import subprocess
import sys
from statistics import median

import pytest

from labcheck.similarity.evaluation import corpus_hash


def test_measurement_archive(data_dir):
    base = data_dir.parent / "results/lab2"
    quality = json.loads((base / "quality.json").read_text(encoding="utf-8"))
    assert quality["corpus_hash"] == corpus_hash(data_dir / "lab2")
    load = json.loads((base / "load.json").read_text(encoding="utf-8"))
    assert load["threshold"] == quality["threshold"]
    assert [row["n"] for row in load["sizes"]] == [100, 1000, 5000]
    for row in load["sizes"]:
        assert row["scan"]["median"]["comparisons"] == load["queries"] * (row["n"] - 1)
        assert row["found"] / row["total"] == pytest.approx(row["recall_at_k"])
        for method in ["scan", "index"]:
            runs = row[method]["runs"]
            assert len(runs) == load["repeats"] >= 3
            for key, score in row[method]["median"].items():
                assert score == median(t[key] for t in runs)
            assert all(t["peak_mib"] > 0 for t in runs)
            assert all(t["wall_ms"] == pytest.approx(t["search_ms"] + t["build_ms"]) for t in runs)


def test_cli_template_change(data_dir, tmp_path):
    base = data_dir / "lab2"

    def run(config):
        command = [
            sys.executable,
            "-m",
            "labcheck.similarity",
            "words-5a",
            "--with",
            "words-6a",
            "--input",
            str(base / "submissions.jsonl"),
            "--assignments",
            str(config),
            "--threshold",
            "0.3",
        ]
        return json.loads(subprocess.check_output(command, cwd=tmp_path))

    before = run(base / "assignments.json")
    after = run(data_dir.parent / "config/expanded-template.json")
    assert before["config_hash"] != after["config_hash"]
    assert before["score"] == pytest.approx(2 / 3)
    assert after["score"] == pytest.approx(3 / 11)
    assert before["review_required"] and not after["review_required"]
