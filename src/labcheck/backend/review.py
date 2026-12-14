"""История решений преподавателя, отдельно от результатов машинного анализа."""

from datetime import UTC, datetime
from typing import Literal, Self
from uuid import uuid4

from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..schema import StrictInput
from .access import NotFound, Principal
from .jobs import UTCStamp
from .tables import DecisionRow, JobRow, ReportRow, SubmissionRow

type Outcome = Literal["no_issue", "needs_clarification", "policy_violation"]


class DecisionInput(StrictInput):
    outcome: Outcome
    rationale: str = Field(default="", max_length=4000)
    feedback: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def reason_required(self) -> Self:
        if self.outcome == "policy_violation" and not self.rationale.strip():
            raise ValueError("Укажите обоснование решения")
        return self


class TeacherDecision(DecisionInput):
    decision_id: str = Field(default_factory=lambda: str(uuid4()))
    report_id: str
    teacher_id: str
    created_at: UTCStamp = Field(default_factory=lambda: datetime.now(UTC))


class Feedback(StrictInput):
    outcome: Outcome
    feedback: str
    created_at: UTCStamp


async def _check(s: AsyncSession, rid: str, actor: Principal) -> None:
    submission = await s.scalar(
        select(SubmissionRow).join(JobRow).join(ReportRow).where(ReportRow.report_id == rid)
    )
    if submission is None:
        raise NotFound
    actor.check(submission.student_id, submission.assignment_id)


class ReviewService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions

    async def decide(self, rid: str, data: DecisionInput, actor: Principal) -> TeacherDecision:
        if actor.role != "teacher":
            raise NotFound
        async with self.sessions.begin() as s:
            await _check(s, rid, actor)
            decision = TeacherDecision(**data.model_dump(), report_id=rid, teacher_id=actor.subject)
            s.add(DecisionRow(**decision.model_dump()))
            return decision

    async def history(self, rid: str, actor: Principal) -> list[TeacherDecision]:
        if actor.role != "teacher":
            raise NotFound
        async with self.sessions() as s:
            await _check(s, rid, actor)
            rows = await s.scalars(
                select(DecisionRow)
                .where(DecisionRow.report_id == rid)
                .order_by(DecisionRow.created_at, DecisionRow.decision_id)
            )
            return [TeacherDecision.model_validate(r, from_attributes=True) for r in rows]

    async def feedback(self, rid: str, actor: Principal) -> list[Feedback]:
        async with self.sessions() as s:
            await _check(s, rid, actor)
            # В выборку студента не входят закрытое обоснование и ID преподавателя.
            rows = await s.execute(
                select(DecisionRow.outcome, DecisionRow.feedback, DecisionRow.created_at)
                .where(DecisionRow.report_id == rid)
                .order_by(DecisionRow.created_at, DecisionRow.decision_id)
            )
            return [Feedback.model_validate(r, from_attributes=True) for r in rows]
