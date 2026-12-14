from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from .domain import Assignment, Submission, stable_hash


class ReportPart(BaseModel):
    model_config = ConfigDict(
        strict=True, frozen=True, extra="forbid", revalidate_instances="always"
    )


class Evidence(ReportPart):
    submission_id: str
    field: Literal["text", "code"]
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)


class Finding(ReportPart):
    kind: Literal["similarity", "rubric_feedback", "processing_error"]
    score: float | None = Field(ge=0, le=1, allow_inf_nan=False)
    evidence: tuple[Evidence, ...]
    explanation: str = Field(pattern=r"\S")


class AnalysisReport(ReportPart):
    report_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1)
    submission_id: str
    submission_hash: str
    analyzer_id: str
    analyzer_version: str
    config_hash: str
    findings: tuple[Finding, ...] = Field(min_length=1)
    created_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    review_required: bool


@dataclass(frozen=True, slots=True)
class AnalysisContext:
    assignment: Assignment
    config_version: str = "1"

    @property
    def config_hash(self) -> str:
        return stable_hash(asdict(self))


class Analyzer(Protocol):
    @property
    def analyzer_id(self) -> str: ...

    @property
    def analyzer_version(self) -> str: ...

    def analyze(self, submission: Submission, context: AnalysisContext) -> AnalysisReport: ...


def make_report(
    analyzer: Analyzer,
    submission: Submission,
    context: AnalysisContext,
    *findings: Finding,
    review_required: bool = False,
) -> AnalysisReport:
    return AnalysisReport(
        submission_id=submission.submission_id,
        submission_hash=submission.submission_hash,
        analyzer_id=analyzer.analyzer_id,
        analyzer_version=analyzer.analyzer_version,
        config_hash=context.config_hash,
        findings=findings,
        review_required=review_required,
    )
