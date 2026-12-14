"""Сервис сравнения. Способ получения кандидатов задаёт вызывающая сторона."""

import hashlib
from collections.abc import Iterable
from typing import Protocol

from pydantic import Field

from ..reports import Evidence, ReportPart
from .features import VERSION, Features, jaccard


class Candidates(Protocol):
    @property
    def version(self) -> str: ...

    def get(self, submission_id: str) -> Features: ...

    def candidates(self, query: Features) -> Iterable[str]: ...


class FullScan:
    @property
    def version(self) -> str:
        return f"scan-1/{self._digest.hexdigest()}"

    def __init__(self) -> None:
        self._digest = hashlib.sha256()
        self.items: dict[str, Features] = {}
        self._assignments: dict[str, set[str]] = {}
        self._config: dict[str, str] = {}

    def add(self, item: Features) -> None:
        existing = self.items.get(item.submission_id)
        if existing is not None and existing.submission_hash != item.submission_hash:
            raise ValueError(f"Конфликт ID {item.submission_id}")
        if self._config.setdefault(item.assignment_id, item.config_hash) != item.config_hash:
            raise ValueError("Шаблон изменился, пересоберите признаки задания")
        if existing is not None:
            return
        self._digest.update((item.submission_hash + item.config_hash).encode("ascii"))
        self.items[item.submission_id] = item
        self._assignments.setdefault(item.assignment_id, set()).add(item.submission_id)

    def get(self, submission_id: str) -> Features:
        if submission_id not in self.items:
            raise ValueError(f"Неизвестная сдача {submission_id}")
        return self.items[submission_id]

    def candidates(self, query: Features) -> Iterable[str]:
        return self._assignments[query.assignment_id]


class PairReport(ReportPart):
    left: str
    right: str
    assignment_id: str
    analyzer_version: str = VERSION
    config_hash: str
    score: float | None = Field(ge=0, le=1)
    threshold: float
    review_required: bool
    evidence: tuple[Evidence, ...]
    allowed_template: tuple[Evidence, ...]
    explanation: str


class SearchResult(ReportPart):
    submission_id: str
    assignment_id: str
    index_version: str
    comparisons: int
    matches: tuple[PairReport, ...]
    issue: str | None


def _evidence(row: Features, start: int, end: int) -> Evidence:
    return Evidence(submission_id=row.submission_id, field="code", start_line=start, end_line=end)


def eligible(a: Features, b: Features) -> bool:
    return (
        a.submission_id != b.submission_id
        and a.assignment_id == b.assignment_id
        and a.student_id != b.student_id
    )


class ComparisonService:
    def __init__(self, source: Candidates, threshold: float) -> None:
        if not 0 < threshold <= 1:
            raise ValueError("Порог должен быть больше 0 и не больше 1")
        self.source = source
        self.threshold = threshold

    def compare(self, left: str, right: str) -> PairReport:
        a, b = self.source.get(left), self.source.get(right)
        if not eligible(a, b):
            raise ValueError("Нужны работы разных студентов по одному заданию")
        return self._report(a, b, jaccard(a, b))

    def _report(self, a: Features, b: Features, score: float | None) -> PairReport:
        evidence: tuple[Evidence, ...] = ()
        common = a.grams.keys() & b.grams.keys()
        if common:
            gram = min(common)
            evidence = tuple(_evidence(row, *row.grams[gram]) for row in (a, b))
        allowed = tuple(_evidence(row, n, n) for row in (a, b) for n in row.template_lines)
        if a.error or b.error:
            reason = "Ошибка синтаксиса, код не удалось разобрать."
        elif score is None:
            reason = "Недостаточно данных для сравнения."
        else:
            reason = f"Общих токеновых троек — {len(common)}."
        if allowed:
            reason += " Разрешённые строки шаблона исключены."
        if score is not None and score >= self.threshold:
            reason += " Требуется ручной разбор."
        return PairReport(
            left=a.submission_id,
            right=b.submission_id,
            assignment_id=a.assignment_id,
            config_hash=a.config_hash,
            score=score,
            threshold=self.threshold,
            review_required=score is not None and score >= self.threshold,
            evidence=evidence,
            allowed_template=allowed,
            explanation=reason,
        )

    def search(
        self, submission_id: str, *, k: int = 5, assignment_id: str | None = None
    ) -> SearchResult:
        if k < 1:
            raise ValueError("k должно быть положительным")
        query = self.source.get(submission_id)
        if assignment_id is not None and assignment_id != query.assignment_id:
            raise ValueError("Сдача относится к другому заданию")
        issue = query.error or (None if query.grams else "insufficient_data")
        ranking: list[tuple[float, str]] = []
        comparisons = 0
        if not issue:
            for sid in self.source.candidates(query):
                other = self.source.get(sid)
                if not eligible(query, other):
                    continue
                comparisons += 1
                score = jaccard(query, other)
                if score is not None and score > 0:
                    ranking.append((-score, sid))
        ranking.sort()
        return SearchResult(
            submission_id=submission_id,
            assignment_id=query.assignment_id,
            index_version=self.source.version,
            comparisons=comparisons,
            issue=issue,
            matches=tuple(
                self._report(query, self.source.get(sid), -neg) for neg, sid in ranking[:k]
            ),
        )
