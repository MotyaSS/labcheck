import json
import subprocess
import sys


def run_demo(tmp_path, *args):
    return subprocess.run(
        [sys.executable, "-m", "labcheck", *map(str, args)],
        cwd=tmp_path,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


def test_cli_import(data_dir, tmp_path):
    process = run_demo(tmp_path, "import", data_dir / "mixed.jsonl")
    assert process.returncode == 0, process.stderr
    result = json.loads(process.stdout)
    assert result["accepted"] == ["sub-001", "sub-002"]
    assert result["duplicate"] == ["sub-001"]
    assert [err["line_no"] for err in result["errors"]] == [2, 4, 5]


def test_demo_outside_repo(data_dir, tmp_path):
    config = data_dir.parent / "config/defense.json"
    process = run_demo(tmp_path, "demo", "sub-003", "--config", config)
    assert process.returncode == 0, process.stderr
    reports = json.loads(process.stdout)["reports"]
    assert [r["analyzer_id"] for r in reports] == ["length", "template", "declaration"]
    assert all(r["submission_id"] == "sub-003" for r in reports)


def test_invalid_config_exits_before_import(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps({"submissions": "missing", "assignments": "missing", "analyzers": ["unknown"]}),
        encoding="utf-8",
    )
    process = run_demo(tmp_path, "demo", "sub-001", "--config", bad)
    assert process.returncode == 2
    assert "Неизвестный анализатор" in process.stderr
    assert not process.stdout
