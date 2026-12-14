from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class SubmissionRow(Base):
    __tablename__ = "submissions"

    submission_id: Mapped[str] = mapped_column(primary_key=True)
    submission_hash: Mapped[str]
    student_id: Mapped[str] = mapped_column(index=True)
    assignment_id: Mapped[str] = mapped_column(index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)


class JobRow(Base):
    __tablename__ = "analysis_jobs"
    __table_args__ = (
        UniqueConstraint("owner", "idempotency_key", name="uq_job_request"),
        UniqueConstraint(
            "submission_id", "analyzer_id", "config_hash", "attempt_no", name="uq_job_attempt"
        ),
        CheckConstraint("attempt_no > 0", name="positive_attempt"),
        CheckConstraint(
            "status in ('queued','running','succeeded','failed','timed_out','cancelled')",
            name="job_status",
        ),
        CheckConstraint(
            "(status in ('queued','running')) = (finished_at IS NULL)", name="job_finished"
        ),
    )
    job_id: Mapped[str] = mapped_column(primary_key=True)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.submission_id"), index=True)
    submission_hash: Mapped[str]
    analyzer_id: Mapped[str]
    config_hash: Mapped[str]
    attempt_no: Mapped[int]
    execution_no: Mapped[int] = mapped_column(server_default="0")
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    owner: Mapped[str]
    idempotency_key: Mapped[str]
    plan: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None]


class ReportRow(Base):
    __tablename__ = "analysis_reports"
    job_id: Mapped[str] = mapped_column(ForeignKey("analysis_jobs.job_id"), primary_key=True)
    report_id: Mapped[str] = mapped_column(unique=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)


class AttemptRow(Base):
    __tablename__ = "analysis_attempts"
    job_id: Mapped[str] = mapped_column(ForeignKey("analysis_jobs.job_id"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str]
    error_code: Mapped[str | None]
    analyzer_version: Mapped[str]


class DecisionRow(Base):
    __tablename__ = "teacher_decisions"
    __table_args__ = (
        CheckConstraint(
            "outcome in ('no_issue','needs_clarification','policy_violation')",
            name="decision_outcome",
        ),
        CheckConstraint(
            "outcome != 'policy_violation' OR length(btrim(rationale)) > 0",
            name="required_rationale",
        ),
    )
    decision_id: Mapped[str] = mapped_column(primary_key=True)
    report_id: Mapped[str] = mapped_column(ForeignKey("analysis_reports.report_id"), index=True)
    teacher_id: Mapped[str]
    outcome: Mapped[str]
    rationale: Mapped[str]
    feedback: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
