"""Адаптер контракта ЛР 1. Полные ссылки на обе стороны доступны в PairReport."""

from dataclasses import dataclass

from ..domain import Assignment, Submission, stable_hash
from ..reports import AnalysisContext, AnalysisReport, Finding, make_report
from .features import VERSION, feature_config
from .search import ComparisonService


@dataclass(frozen=True)
class SimilarityAnalyzer:
    service: ComparisonService
    k: int = 5
    analyzer_id = "similarity"
    analyzer_version = VERSION

    def context(self, assignment: Assignment) -> AnalysisContext:
        version = stable_hash(
            {
                "version": VERSION,
                "index": self.service.source.version,
                "k": self.k,
                "threshold": self.service.threshold,
            }
        )
        return AnalysisContext(assignment, config_version=version)

    def analyze(self, submission: Submission, context: AnalysisContext) -> AnalysisReport:
        query = self.service.source.get(submission.submission_id)
        if (
            submission.submission_hash != query.submission_hash
            or context != self.context(context.assignment)
            or query.config_hash != feature_config(context.assignment)
        ):
            raise ValueError("Устаревший запрос")
        result = self.service.search(
            query.submission_id, k=self.k, assignment_id=context.assignment.assignment_id
        )
        findings = [
            Finding(
                kind="similarity",
                score=pair.score,
                evidence=tuple(hit for hit in pair.evidence if hit.submission_id == pair.left),
                explanation=f"Пара с {pair.right}. {pair.explanation}",
            )
            for pair in result.matches
        ]
        if not findings:
            if result.issue == "invalid_code":
                reason = "Не удалось разобрать код."
            elif result.issue:
                reason = "Недостаточно данных."
            else:
                reason = "Среди просмотренных кандидатов общих троек нет."
            findings.append(Finding(kind="similarity", score=None, evidence=(), explanation=reason))
        return make_report(
            self,
            submission,
            context,
            *findings,
            review_required=any(p.review_required for p in result.matches),
        )
