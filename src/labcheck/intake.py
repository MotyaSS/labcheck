from dataclasses import dataclass
from typing import Literal, Protocol

from .domain import Submission, SubmissionError


class Repository(Protocol):
    def get(self, submission_id: str) -> Submission | None: ...

    def add(self, submission: Submission) -> None: ...


class MemoryRepository:
    def __init__(self) -> None:
        self._items: dict[str, Submission] = {}

    def get(self, submission_id: str) -> Submission | None:
        return self._items.get(submission_id)

    def add(self, submission: Submission) -> None:
        if submission.submission_id in self._items:
            raise ValueError("Запись уже существует")
        self._items[submission.submission_id] = submission

    def __len__(self) -> int:
        return len(self._items)


@dataclass(frozen=True, slots=True)
class Receipt:
    status: Literal["accepted", "duplicate"]
    submission: Submission


class SubmissionService:
    def __init__(self, repository: Repository) -> None:
        self._repository = repository

    def accept(self, submission: Submission) -> Receipt:
        original = self._repository.get(submission.submission_id)
        if original is None:
            self._repository.add(submission)
            return Receipt("accepted", submission)
        if original.submission_hash == submission.submission_hash:
            return Receipt("duplicate", original)
        raise SubmissionError("conflict", "submission_id", "С этим ID уже принята другая работа")
