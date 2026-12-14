from .domain import Submission
from .reports import AnalysisContext, AnalysisReport, Evidence, Finding, make_report


def _count_lines(value: str) -> int:
    return sum(1 for line in value.splitlines() if line.strip())


class LengthAnalyzer:
    analyzer_id = "length"
    analyzer_version = "1.0"

    def analyze(self, submission: Submission, context: AnalysisContext) -> AnalysisReport:
        text = _count_lines(submission.text)
        code = _count_lines(submission.code)
        finding = Finding(
            kind="rubric_feedback",
            score=None,
            evidence=(),
            explanation=f"Непустых строк в тексте — {text}, в коде — {code}.",
        )
        return make_report(self, submission, context, finding)


class TemplateAnalyzer:
    analyzer_id = "template"
    analyzer_version = "1.0"

    def analyze(self, submission: Submission, context: AnalysisContext) -> AnalysisReport:
        template = context.assignment.allowed_template
        allowed = {line for line in template.splitlines() if line.strip()}
        matches = tuple(
            Evidence(submission_id=submission.submission_id, field="code", start_line=n, end_line=n)
            for n, line in enumerate(submission.code.splitlines(), start=1)
            if line in allowed
        )
        explanation = (
            f"Строк из шаблона — {len(matches)}. Эти совпадения разрешены условиями задания."
            if matches
            else "Точных совпадений с разрешённым шаблоном нет."
        )
        finding = Finding(kind="similarity", score=None, evidence=matches, explanation=explanation)
        return make_report(self, submission, context, finding)
