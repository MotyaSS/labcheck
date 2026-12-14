"""Ограниченный исполнитель. Операции постановки выполняются в одном event loop."""

import asyncio
import logging
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated
from uuid import uuid4

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

from ..reports import AnalysisReport


class Status(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


UTCStamp = Annotated[AwareDatetime, AfterValidator(_utc)]


class AnalysisJob(BaseModel):
    model_config = ConfigDict(frozen=True)
    job_id: str = Field(default_factory=lambda: str(uuid4()))
    submission_id: str
    submission_hash: str
    analyzer_id: str
    config_hash: str
    status: Status = Status.QUEUED
    attempt_no: int = Field(default=1, ge=1)
    execution_no: int = Field(default=0, ge=0)
    created_at: UTCStamp = Field(default_factory=lambda: datetime.now(UTC))
    started_at: UTCStamp | None = None
    finished_at: UTCStamp | None = None
    error_code: str | None = None

    def transition(self, status: Status, error: str | None = None) -> "AnalysisJob":
        allowed = {
            Status.QUEUED: {Status.RUNNING, Status.CANCELLED, Status.FAILED},
            Status.RUNNING: {Status.SUCCEEDED, Status.FAILED, Status.TIMED_OUT, Status.CANCELLED},
        }
        if status not in allowed.get(self.status, set()):
            raise ValueError(f"{self.status} -> {status}")
        timestamp = "started_at" if status == Status.RUNNING else "finished_at"
        return self.model_copy(
            update={"status": status, "error_code": error, timestamp: datetime.now(UTC)}
        )


class QueueFull(Exception):
    pass


type Operation = Callable[[], Awaitable[AnalysisReport]]
type Save = Callable[[AnalysisJob, AnalysisReport | None], Awaitable[None]]


@dataclass
class _Ticket:
    job: AnalysisJob
    operation: Operation
    cancelled: bool = False
    child: asyncio.Future[AnalysisReport] | None = None
    runner: asyncio.Task[None] | None = None


class Executor:
    def __init__(
        self, save: Save, *, concurrency_limit: int, queue_limit: int, timeout: float
    ) -> None:
        if concurrency_limit < 1 or queue_limit < 0 or not 0 < timeout < float("inf"):
            raise ValueError("Некорректные лимиты исполнителя")
        self.save = save
        self.limit = concurrency_limit
        self.queue_limit = queue_limit
        self.timeout = timeout
        self._active: dict[str, _Ticket] = {}
        self._pending: OrderedDict[str, _Ticket] = OrderedDict()
        self._idle = asyncio.Event()
        self._idle.set()
        self._closed = False

    @property
    def full(self) -> bool:
        return self._closed or (
            len(self._active) >= self.limit and len(self._pending) >= self.queue_limit
        )

    def submit(self, job: AnalysisJob, operation: Operation) -> None:
        if job.status != Status.QUEUED or job.job_id in self._active or job.job_id in self._pending:
            raise ValueError("Задание уже поставлено")
        if self.full:
            raise QueueFull
        self._idle.clear()
        self._pending[job.job_id] = _Ticket(job, operation)
        self._dispatch()

    def _dispatch(self) -> None:
        while self._pending and len(self._active) < self.limit:
            key, ticket = self._pending.popitem(last=False)
            self._active[key] = ticket
            ticket.runner = asyncio.create_task(self._run(ticket), name=f"job-{key}")
        if not self._active and not self._pending:
            self._idle.set()

    async def cancel(self, job_id: str) -> None:
        waiting = self._pending.pop(job_id, None)
        if waiting is not None:
            await self.save(waiting.job.transition(Status.CANCELLED), None)
            return
        current = self._active.get(job_id)
        if current is not None:
            if not current.cancelled:
                current.cancelled = True
                if current.child is not None:
                    current.child.cancel()
            if current.runner is not None:
                await asyncio.shield(current.runner)

    async def _run(self, ticket: _Ticket) -> None:
        job = ticket.job
        try:
            if ticket.cancelled:
                await self.save(job.transition(Status.CANCELLED), None)
                return
            running = job.transition(Status.RUNNING)
            await self.save(running, None)
            job = running
            if ticket.cancelled:
                await self.save(job.transition(Status.CANCELLED), None)
                return
            report = None
            try:
                async with asyncio.timeout(self.timeout):
                    ticket.child = asyncio.ensure_future(ticket.operation())
                    result = await ticket.child
                    if (
                        result.submission_id != job.submission_id
                        or result.submission_hash != job.submission_hash
                        or result.config_hash != job.config_hash
                        or result.analyzer_id != job.analyzer_id
                        or any(f.kind == "processing_error" for f in result.findings)
                    ):
                        raise ValueError("Недействительный отчёт")
                    report = result
            except TimeoutError:
                final = job.transition(Status.TIMED_OUT, "timeout")
            except asyncio.CancelledError:
                # Отмену дочернего анализа сохраняем. Отмена самого runner уходит вызывающему.
                owner = asyncio.current_task()
                if owner is not None and owner.cancelling():
                    raise
                final = job.transition(Status.CANCELLED)
            except Exception as exc:
                from .reliability import transient

                final = job.transition(
                    Status.FAILED, "retries_exhausted" if transient(exc) else "analyzer_error"
                )
            else:
                if ticket.cancelled:
                    final = job.transition(Status.CANCELLED)
                    report = None
                else:
                    final = job.transition(Status.SUCCEEDED)
            await self.save(final, report)
        except Exception:
            # При сбое записи результата прежняя транзакция уже откачена.
            try:
                await self.save(job.transition(Status.FAILED, "storage_error"), None)
            except Exception:
                logging.getLogger(__name__).error("Не удалось сохранить статус %s", job.job_id)
        finally:
            del self._active[job.job_id]
            self._dispatch()

    async def join(self) -> None:
        await self._idle.wait()

    async def close(self) -> None:
        self._closed = True
        await self.join()
