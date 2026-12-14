"""Одна операция репозитория — одна AsyncSession и одна короткая транзакция."""

import json
from collections.abc import Mapping
from dataclasses import asdict

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..domain import Assignment, Submission
from ..reports import AnalysisReport
from ..schema import parse_submission
from .access import Conflict, NotFound, Principal, StartRequest
from .jobs import AnalysisJob, QueueFull, Status
from .tables import JobRow, ReportRow, SubmissionRow
from .worker import Plan, Work


def _job(row: JobRow) -> AnalysisJob:
    return AnalysisJob.model_validate(row, from_attributes=True)


def _require(row: SubmissionRow | None, actor: Principal) -> SubmissionRow:
    if row is None:
        raise NotFound
    actor.check(row.student_id, row.assignment_id)
    return row


class Store:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], assignments: Mapping[str, Assignment]
    ) -> None:
        self.sessions = sessions
        self.assignments = assignments

    async def accept(self, item: Submission, actor: Principal) -> str:
        if actor.role != "student" or item.assignment_id not in self.assignments:
            raise NotFound
        actor.check(item.student_id, item.assignment_id)
        async with self.sessions.begin() as s:
            stmt = (
                insert(SubmissionRow)
                .values(
                    submission_id=item.submission_id,
                    submission_hash=item.submission_hash,
                    assignment_id=item.assignment_id,
                    student_id=item.student_id,
                    payload=asdict(item),
                )
                .on_conflict_do_nothing()
                .returning(SubmissionRow.submission_id)
            )
            if await s.scalar(stmt) is not None:
                return "accepted"
            existing = _require(await s.get(SubmissionRow, item.submission_id), actor)
            if existing.submission_hash != item.submission_hash:
                raise Conflict
            return "duplicate"

    async def create(
        self, sid: str, actor: Principal, request: StartRequest, *, full: bool = False
    ) -> tuple[AnalysisJob, bool]:
        async with self.sessions.begin() as s:
            # Строка сдачи сериализует выдачу attempt_no для одной неизменяемой версии.
            item = _require(await s.get(SubmissionRow, sid, with_for_update=True), actor)
            if item.assignment_id not in self.assignments:
                raise NotFound
            query = select(JobRow).where(
                JobRow.owner == actor.scope, JobRow.idempotency_key == request.idempotency_key
            )
            existing = await s.scalar(query)
            references: tuple[str, ...] = ()
            if existing is not None:
                references = Plan.model_validate(existing.plan).references
            elif request.analyzer_id == "similarity":
                ids = await s.scalars(
                    select(SubmissionRow.submission_id)
                    .where(
                        SubmissionRow.assignment_id == item.assignment_id,
                        SubmissionRow.student_id != item.student_id,
                    )
                    .order_by(SubmissionRow.submission_id)
                )
                references = tuple(ids)
            plan = Plan(
                assignment=self.assignments[item.assignment_id],
                analyzer_id=request.analyzer_id,
                references=references,
                k=request.k,
                threshold=request.threshold,
            )
            digest = plan.context.config_hash

            def replay(prior: JobRow) -> tuple[AnalysisJob, bool]:
                if (prior.submission_hash, prior.analyzer_id, prior.config_hash) != (
                    item.submission_hash,
                    request.analyzer_id,
                    digest,
                ):
                    raise Conflict
                return _job(prior), False

            if existing is not None:
                return replay(existing)
            if full:
                raise QueueFull
            latest = await s.scalar(
                select(func.max(JobRow.attempt_no)).where(
                    JobRow.submission_id == sid,
                    JobRow.analyzer_id == plan.analyzer_id,
                    JobRow.config_hash == digest,
                )
            )
            job = AnalysisJob(
                submission_id=sid,
                submission_hash=item.submission_hash,
                analyzer_id=plan.analyzer_id,
                config_hash=digest,
                attempt_no=(latest or 0) + 1,
            )
            stmt = (
                insert(JobRow)
                .values(
                    **job.model_dump(),
                    owner=actor.scope,
                    idempotency_key=request.idempotency_key,
                    plan=plan.model_dump(mode="json"),
                )
                .on_conflict_do_nothing(constraint="uq_job_request")
                .returning(JobRow.job_id)
            )
            if await s.scalar(stmt) is not None:
                return job, True
            # Другой запрос мог зафиксировать тот же ключ с другой сдачей.
            return replay((await s.scalars(query)).one())

    async def get_job(self, jid: str, actor: Principal) -> AnalysisJob:
        async with self.sessions() as s:
            row = await s.get(JobRow, jid)
            if row is None:
                raise NotFound
            _require(await s.get(SubmissionRow, row.submission_id), actor)
            return _job(row)

    async def load_work(self, jid: str) -> Work:
        async with self.sessions() as s:
            row = await s.get_one(JobRow, jid)
            plan = Plan.model_validate(row.plan)
            item = await s.get_one(SubmissionRow, row.submission_id)
            peers = await s.scalars(
                select(SubmissionRow.payload)
                .where(SubmissionRow.submission_id.in_(plan.references))
                .order_by(SubmissionRow.submission_id)
            )
            return Work(
                plan=plan,
                submission=parse_submission(item.payload),
                peers=tuple(map(parse_submission, peers)),
            )

    async def save(self, job: AnalysisJob, report: AnalysisReport | None) -> None:
        if (job.status == Status.SUCCEEDED) != (report is not None):
            raise ValueError("Для succeeded нужен один отчёт")
        async with self.sessions.begin() as s:
            row = await s.get_one(JobRow, job.job_id, with_for_update=True)
            original = _job(row)
            original.transition(job.status)
            if report is not None:
                if (
                    report.submission_id,
                    report.submission_hash,
                    report.analyzer_id,
                    report.config_hash,
                ) != (
                    original.submission_id,
                    original.submission_hash,
                    original.analyzer_id,
                    original.config_hash,
                ):
                    raise ValueError("Отчёт не соответствует заданию")
                s.add(
                    ReportRow(
                        job_id=job.job_id,
                        report_id=report.report_id,
                        payload=report.model_dump(mode="json"),
                    )
                )
            row.status = job.status.value
            row.started_at = job.started_at
            row.finished_at = job.finished_at
            row.error_code = job.error_code

    async def reports(self, sid: str, actor: Principal) -> list[AnalysisReport]:
        async with self.sessions() as s:
            _require(await s.get(SubmissionRow, sid), actor)
            payloads = await s.scalars(
                select(ReportRow.payload)
                .join(JobRow)
                .where(JobRow.submission_id == sid)
                .order_by(JobRow.finished_at, JobRow.job_id)
            )
            return [AnalysisReport.model_validate_json(json.dumps(p)) for p in payloads]

    async def recover(self) -> list[AnalysisJob]:
        async with self.sessions.begin() as s:
            await s.execute(
                update(JobRow)
                .where(JobRow.status == Status.RUNNING.value)
                .values(
                    status=Status.FAILED.value, error_code="interrupted", finished_at=func.now()
                )
            )
            waiting = await s.scalars(
                select(JobRow)
                .where(JobRow.status == Status.QUEUED.value)
                .order_by(JobRow.created_at, JobRow.job_id)
            )
            return [_job(row) for row in waiting]
