"""Дополнительный анализатор для демонстрации расширяемости."""

from .domain import Submission
from .reports import AnalysisContext, AnalysisReport, Finding, make_report


class DeclarationAnalyzer:
    analyzer_id = "declaration"
    analyzer_version = "1.0"

    def analyze(self, submission: Submission, context: AnalysisContext) -> AnalysisReport:
        declaration = submission.ai_declaration
        missing = declaration.used and not all(
            (value or "").strip() for value in (declaration.tool, declaration.purpose)
        )
        if not declaration.used:
            explanation = "Студент указал, что не использовал ИИ."
        elif missing:
            explanation = "Нужно уточнить инструмент ИИ и цель использования."
        else:
            explanation = "Декларация заполнена. Указаны инструмент ИИ и цель использования."
        finding = Finding(kind="rubric_feedback", score=None, evidence=(), explanation=explanation)
        return make_report(self, submission, context, finding, review_required=missing)
