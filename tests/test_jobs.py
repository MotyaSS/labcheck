import asyncio

import pytest

from labcheck.analyzers import LengthAnalyzer
from labcheck.backend.jobs import AnalysisJob, Executor, QueueFull, Status

pytestmark = pytest.mark.asyncio


@pytest.fixture
def report(submission, context):
    return LengthAnalyzer().analyze(submission, context)


@pytest.fixture
def job(report):
    return AnalysisJob(
        submission_id=report.submission_id,
        submission_hash=report.submission_hash,
        analyzer_id=report.analyzer_id,
        config_hash=report.config_hash,
    )


class Journal(dict):
    async def save(self, job, report):
        assert (report is not None) == (job.status == Status.SUCCEEDED)
        self[job.job_id] = job


async def test_twenty_jobs_limit_three(job, report):
    log = Journal()
    executor = Executor(log.save, concurrency_limit=3, queue_limit=17, timeout=5)
    ready = asyncio.Event()
    release = asyncio.Event()
    active = peak = 0

    async def controlled():
        nonlocal active, peak
        active += 1
        peak = max(active, peak)
        if active == 3:
            ready.set()
        try:
            await release.wait()
            return report
        finally:
            active -= 1

    for n in range(20):
        executor.submit(job.model_copy(update={"job_id": str(n)}), controlled)
    await asyncio.wait_for(ready.wait(), 2)
    assert active == 3
    with pytest.raises(QueueFull):
        executor.submit(job, controlled)
    release.set()
    await asyncio.wait_for(executor.close(), 2)
    assert len(log) == 20 and active == 0 and peak == 3
    assert all(
        j.status == Status.SUCCEEDED and j.created_at <= j.started_at <= j.finished_at
        for j in log.values()
    )
    with pytest.raises(QueueFull):
        executor.submit(job, controlled)


async def test_cancel_before_and_during(job, report):
    log = Journal()
    executor = Executor(log.save, concurrency_limit=1, queue_limit=1, timeout=5)
    started, stopped = asyncio.Event(), asyncio.Event()

    async def block():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    async def succeed():
        return report

    executor.submit(job, block)
    await asyncio.wait_for(started.wait(), 2)
    executor.submit(job.model_copy(update={"job_id": "waiting"}), block)
    await executor.cancel("waiting")
    assert log["waiting"].status == Status.CANCELLED and log["waiting"].started_at is None
    executor.submit(job.model_copy(update={"job_id": "next"}), succeed)
    await executor.cancel(job.job_id)
    await executor.close()
    assert stopped.is_set() and log[job.job_id].status == Status.CANCELLED
    assert log["next"].status == Status.SUCCEEDED


async def test_timeout_and_failure_isolation(job, report):
    log = Journal()
    executor = Executor(log.save, concurrency_limit=1, queue_limit=3, timeout=0.05)
    stopped = asyncio.Event()

    async def stall():
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    async def fail():
        raise RuntimeError("model error")

    async def invalid():
        return report.model_copy(update={"submission_id": "wrong"})

    async def succeed():
        return report

    for op in (stall, fail, invalid, succeed):
        executor.submit(job.model_copy(update={"job_id": op.__name__}), op)
    await asyncio.wait_for(executor.close(), 2)
    assert stopped.is_set()
    assert log["stall"].status == Status.TIMED_OUT
    assert log["fail"].error_code == log["invalid"].error_code == "analyzer_error"
    assert log["succeed"].status == Status.SUCCEEDED
    with pytest.raises(ValueError):
        log["succeed"].transition(Status.RUNNING)
