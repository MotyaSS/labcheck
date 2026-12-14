"""Политика повторов и журнал с фиксированным набором полей."""

import asyncio
import json
import logging
import math
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from ..analyzers import LengthAnalyzer, TemplateAnalyzer
from ..declaration import DeclarationAnalyzer
from ..similarity.analyzer import SimilarityAnalyzer
from .jobs import AnalysisJob

LOG = logging.getLogger("uvicorn.error.labcheck")


class TemporaryFailure(Exception):
    """Адаптер явно разрешил повтор вызова."""


class PermanentFailure(Exception):
    """Повтор с тем же входом не исправит ошибку."""


def transient(exc: Exception) -> bool:
    if isinstance(exc, PermanentFailure):
        return False
    if isinstance(exc, DBAPIError):
        code = getattr(exc.orig, "sqlstate", None)
        if code:
            return bool(
                code.startswith("08") or code in {"40001", "40P01", "57P01", "57P03", "53300"}
            )
        return exc.connection_invalidated or isinstance(exc, OperationalError)
    return isinstance(exc, (TemporaryFailure, ConnectionError, PoolTimeout))


def version(name: str) -> str:
    return {
        p.analyzer_id: p.analyzer_version
        for p in (LengthAnalyzer, TemplateAnalyzer, DeclarationAnalyzer, SimilarityAnalyzer)
    }.get(name, "unknown")


def event(
    job: AnalysisJob, n: int, status: str, duration_ms: float, error_code: str | None = None
) -> None:
    LOG.info(
        json.dumps(
            {
                "correlation_id": job.job_id,
                "job_id": job.job_id,
                "attempt_no": n,
                "request_no": job.attempt_no,
                "status": status,
                "duration_ms": round(duration_ms, 3),
                "error_code": error_code,
                "analyzer_version": version(job.analyzer_id),
            },
            separators=(",", ":"),
        )
    )


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay: float = 0.1
    max_delay: float = 2.0
    jitter: float = 0.25
    random_value: Callable[[], float] = random.random
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep

    def __post_init__(self) -> None:
        if not 1 <= self.max_attempts <= 30:
            raise ValueError("max_attempts от 1 до 30")
        if (
            not 0 <= self.jitter <= 1
            or not 0 <= self.base_delay <= self.max_delay
            or not math.isfinite(self.max_delay)
        ):
            raise ValueError("Неверные параметры backoff")

    def delay(self, attempt: int) -> float:
        factor = 1 + self.jitter * (2 * self.random_value() - 1)
        return min(self.max_delay, self.base_delay * math.ldexp(1.0, attempt - 1) * factor)

    async def run[T](
        self,
        operation: Callable[[], Awaitable[T]],
        *,
        first: int = 1,
        retrying: Callable[[int], Awaitable[None]] | None = None,
    ) -> T:
        attempt = first
        while True:
            try:
                return await operation()
            except Exception as exc:
                if not transient(exc) or attempt >= self.max_attempts:
                    raise
            await self.sleep(self.delay(attempt))
            if retrying is not None:
                await retrying(attempt)
            attempt += 1
