"""Локальная точка входа для проверок до подключения HTTP."""

from dataclasses import dataclass, field

from .domain import SubmissionError
from .intake import Receipt, SubmissionService
from .schema import parse_submission
from .sources import Source


@dataclass
class ImportSummary:
    accepted: list[str] = field(default_factory=list)
    duplicate: list[str] = field(default_factory=list)
    errors: list[dict[str, str | int]] = field(default_factory=list)


@dataclass
class LocalAdapter:
    service: SubmissionService

    def submit(self, raw: object) -> Receipt:
        return self.service.accept(parse_submission(raw))

    def import_source(self, source: Source) -> ImportSummary:
        result = ImportSummary()
        with source.open() as records:
            for record in records:
                try:
                    if record.error is not None:
                        raise record.error
                    receipt = self.submit(record.raw)
                except SubmissionError as exc:
                    result.errors.append({"line_no": record.line_no, **exc.to_dict()})
                else:
                    group = result.accepted if receipt.status == "accepted" else result.duplicate
                    group.append(receipt.submission.submission_id)
        return result
