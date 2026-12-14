from collections.abc import Mapping

from .domain import Submission
from .reports import AnalysisContext, AnalysisReport, Analyzer, Finding, make_report


def _validate_report(
    result: object, analyzer: Analyzer, submission: Submission, context: AnalysisContext
) -> AnalysisReport:
    report = AnalysisReport.model_validate(result)
    if (
        report.submission_id != submission.submission_id
        or report.submission_hash != submission.submission_hash
        or report.config_hash != context.config_hash
        or report.analyzer_id != analyzer.analyzer_id
        or report.analyzer_version != analyzer.analyzer_version
    ):
        raise ValueError("Отчёт не соответствует запросу")
    sizes = {"code": len(submission.code.splitlines()), "text": len(submission.text.splitlines())}
    for finding in report.findings:
        for hit in finding.evidence:
            if hit.submission_id != submission.submission_id:
                raise ValueError("Ссылка на другую сдачу")
            if not 1 <= hit.start_line <= hit.end_line <= sizes[hit.field]:
                raise ValueError("Неверный диапазон строк")
    return report


class AnalysisService:
    def __init__(self, analyzers: Mapping[str, Analyzer]) -> None:
        self._analyzers = dict(analyzers)

    @property
    def analyzer_ids(self) -> tuple[str, ...]:
        return tuple(self._analyzers)

    def analyze(
        self, analyzer_id: str, submission: Submission, context: AnalysisContext
    ) -> AnalysisReport:
        analyzer = self._analyzers[analyzer_id]
        if context.assignment.assignment_id != submission.assignment_id:
            raise ValueError("Контекст относится к другому заданию")
        try:
            result = analyzer.analyze(submission, context)
        except Exception:
            # Локализуем сбой расширения. Его сообщение может содержать исходный код.
            message = "Ошибка при выполнении анализатора."
        else:
            try:
                return _validate_report(result, analyzer, submission, context)
            except ValueError:
                message = "Анализатор вернул некорректный отчёт."
        failure = Finding(kind="processing_error", score=None, evidence=(), explanation=message)
        return make_report(analyzer, submission, context, failure, review_required=True)
