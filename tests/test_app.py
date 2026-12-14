import json

import pytest

from labcheck.analyzers import LengthAnalyzer
from labcheck.app import ConfigurationError, build_app
from labcheck.sources import InMemorySource


@pytest.fixture
def config(data_dir):
    return data_dir.parent / "config/demo.json"


def test_whole_dataset(config):
    app = build_app(config)
    result = app.load()
    assert len(result.accepted) == 12
    assert not result.errors
    assert app.analysis.analyzer_ids == ("length", "template")
    for sid in result.accepted:
        for analyzer in app.analysis.analyzer_ids:
            report = app.analyze(sid, analyzer)
            assert report.submission_id == sid
            assert not report.review_required


def test_isolated_apps_and_memory_override(config, raw):
    app = build_app(config, source=InMemorySource([raw]))
    assert app.load().accepted == ["sub-001"]
    other = build_app(config)
    assert other.repository.get("sub-001") is None
    with pytest.raises(ValueError, match="Сдача не найдена"):
        other.analyze("sub-001", "template")


@pytest.mark.parametrize(
    "changes",
    [
        {"analyzers": []},
        {"analyzers": ["unknown"]},
        {"analyzers": ["template", "template"]},
        {"assignments": "missing"},
        {"submissions": "missing"},
        {"unexpected": True},
    ],
)
def test_bad_configuration_rejected_before_import(tmp_path, data_dir, changes):
    config = tmp_path / "settings.json"
    values = {
        "assignments": str(data_dir / "assignments.json"),
        "submissions": str(data_dir / "submissions.jsonl"),
        "analyzers": ["length"],
    }
    config.write_text(json.dumps({**values, **changes}), encoding="utf-8")
    with pytest.raises(ConfigurationError):
        build_app(config)


def test_plugin_collision(config):
    with pytest.raises(ConfigurationError, match="length"):
        build_app(config, extensions=(LengthAnalyzer(),))


@pytest.mark.parametrize("kind", ["duplicate", "invalid", "empty", "wrong_type"])
def test_bad_assignment_file(tmp_path, config, data_dir, kind):
    item = json.loads((data_dir / "assignments.json").read_text(encoding="utf-8"))[0]
    content = {
        "duplicate": json.dumps([item, item]),
        "empty": "[]",
        "invalid": "{",
        "wrong_type": json.dumps([{**item, "requirements": True}]),
    }
    (tmp_path / "items.json").write_text(content[kind], encoding="utf-8")
    values = json.loads(config.read_text(encoding="utf-8"))
    values.update(assignments="items.json", submissions=str(data_dir / "submissions.jsonl"))
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps(values), encoding="utf-8")
    with pytest.raises(ConfigurationError):
        build_app(cfg)
