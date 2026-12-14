import pytest
from pydantic import ValidationError

from labcheck.analysis import AnalysisService
from labcheck.analyzers import LengthAnalyzer, TemplateAnalyzer
from labcheck.reports import Evidence, Finding, make_report


class Broken:
    analyzer_id = "broken"
    analyzer_version = "1"

    def analyze(self, submission, context):
        raise RuntimeError("private detail")


def test_failure_does_not_break_next_analysis(submission, context):
    service = AnalysisService({"broken": Broken(), "length": LengthAnalyzer()})
    result = service.analyze("broken", submission, context)
    assert result.review_required
    assert result.findings[0].kind == "processing_error"
    assert "private detail" not in result.model_dump_json()
    assert not service.analyze("length", submission, context).review_required


@pytest.mark.parametrize(
    "start,end,owner", [(1, 200, "sub-001"), (3, 2, "sub-001"), (1, 1, "other")]
)
def test_untrusted_line_numbers(start, end, owner, submission, context):
    class BadReference(TemplateAnalyzer):
        def analyze(self, submission, context):
            hit = Evidence(submission_id=owner, field="code", start_line=start, end_line=end)
            finding = Finding(kind="similarity", score=None, evidence=(hit,), explanation="test")
            return make_report(self, submission, context, finding)

    result = AnalysisService({"template": BadReference()}).analyze("template", submission, context)
    assert result.review_required
    assert result.findings[0].kind == "processing_error"
    assert not result.findings[0].evidence


@pytest.mark.parametrize(
    "field", ["submission_id", "submission_hash", "analyzer_id", "analyzer_version", "config_hash"]
)
def test_bad_provenance(field, submission, context):
    class WrongReport(LengthAnalyzer):
        def analyze(self, submission, context):
            report = super().analyze(submission, context)
            return report.model_copy(update={field: "wrong"})

    report = AnalysisService({"length": WrongReport()}).analyze("length", submission, context)
    assert report.findings[0].kind == "processing_error"


@pytest.mark.parametrize("score", [-0.1, 1.01, float("nan"), True])
def test_bad_score(score):
    with pytest.raises(ValidationError):
        Finding(kind="similarity", score=score, evidence=(), explanation="test")
