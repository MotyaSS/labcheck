from dataclasses import replace

import pytest

from labcheck.app import ConfigurationError, build_app
from labcheck.declaration import DeclarationAnalyzer


def test_extension(data_dir):
    config = data_dir.parent / "config/defense.json"
    with pytest.raises(ConfigurationError, match="declaration"):
        build_app(config)
    app = build_app(config, extensions=(DeclarationAnalyzer(),))
    app.load()
    assert len(app.analysis.analyzer_ids) == 3
    assert "заполнена" in app.analyze("sub-003", "declaration").findings[0].explanation
    assert "не использовал" in app.analyze("sub-001", "declaration").findings[0].explanation


def test_incomplete_legacy_record(submission, context):
    # Обычный импорт отклоняет такое значение ещё до анализа.
    declaration = replace(submission.ai_declaration, used=True, tool="Assistant", purpose=" ")
    item = replace(submission, ai_declaration=declaration)
    result = DeclarationAnalyzer().analyze(item, context)
    assert result.review_required
    assert result.findings[0].score is None
