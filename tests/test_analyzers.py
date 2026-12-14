from dataclasses import asdict, replace

import pytest

from labcheck.analyzers import LengthAnalyzer, TemplateAnalyzer
from labcheck.reports import AnalysisReport


@pytest.mark.parametrize("factory", [LengthAnalyzer, TemplateAnalyzer])
def test_analyzer_contract(factory, submission, context):
    before = asdict(submission)
    analyzer = factory()
    report = analyzer.analyze(submission, context)
    assert isinstance(report, AnalysisReport)
    assert report.submission_id == submission.submission_id
    assert report.submission_hash == submission.submission_hash
    assert report.analyzer_id == analyzer.analyzer_id
    assert report.analyzer_version == analyzer.analyzer_version
    assert report.config_hash == context.config_hash
    assert report.created_at.utcoffset() is not None
    assert not report.review_required
    again = analyzer.analyze(submission, context)
    assert report.report_id != again.report_id
    assert report.findings == again.findings
    assert asdict(submission) == before
    for finding in report.findings:
        assert finding.score is None
        for hit in finding.evidence:
            lines = getattr(submission, hit.field).splitlines()
            assert hit.submission_id == submission.submission_id
            assert 1 <= hit.start_line <= hit.end_line <= len(lines)


def test_length(submission, context):
    item = replace(submission, text="\n \nраз\n\t\nдва", code=" \r\npass\n")
    (finding,) = LengthAnalyzer().analyze(item, context).findings
    assert finding.kind == "rubric_feedback"
    assert finding.explanation == "Непустых строк в тексте — 2, в коде — 1."


def test_exact_original_lines(submission, context):
    template = context.assignment.allowed_template.rstrip("\n")
    item = replace(submission, code=f"\r\n {template}\n{template}\n\n{template} \n{template}")
    (finding,) = TemplateAnalyzer().analyze(item, context).findings
    assert finding.kind == "similarity"
    assert "разрешены" in finding.explanation
    assert [(e.start_line, e.end_line) for e in finding.evidence] == [(3, 3), (6, 6)]


def test_no_matches(submission, context):
    item = replace(submission, code="# from typing import Iterable")
    (finding,) = TemplateAnalyzer().analyze(item, context).findings
    assert finding.evidence == ()
