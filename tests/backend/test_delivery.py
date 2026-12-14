import asyncio
import logging
from dataclasses import replace

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from labcheck.backend.access import Conflict, StartRequest
from labcheck.backend.jobs import Status
from labcheck.backend.reliability import PermanentFailure, RetryPolicy, TemporaryFailure
from labcheck.backend.service import JobService
from labcheck.backend.tables import AttemptRow, JobRow
from labcheck.backend.worker import analyze

pytestmark = pytest.mark.asyncio


async def make_job(store, student, submission):
    await store.accept(submission, student)
    job, _ = await store.create(
        submission.submission_id,
        student,
        StartRequest(analyzer_id="length", idempotency_key="demo"),
    )
    running = job.transition(Status.RUNNING)
    await store.save(running, None)
    report = analyze(await store.load_work(job.job_id))
    return running, report


async def history(store):
    async with store.sessions() as s:
        rows = await s.scalars(select(AttemptRow.status).order_by(AttemptRow.number))
        return list(rows)


@pytest.mark.parametrize("saved", [False, True])
async def test_crash_replay_and_original(store, student, submission, saved):
    running, report = await make_job(store, student, submission)
    if saved:
        await store.save(running.transition(Status.SUCCEEDED), report)
    count = 0

    async def adapter(work):
        nonlocal count
        count += 1
        return analyze(work)

    service = JobService(store, adapter=adapter)
    await service.recover()
    await service.close()
    assert count == int(not saved)
    assert await history(store) == (["succeeded"] if saved else ["interrupted", "succeeded"])
    jobs = await store.recover(max_attempts=3)
    assert not jobs
    job = await store.get_job(running.job_id, student)
    assert job.status == Status.SUCCEEDED
    (original,) = await store.reports(submission.submission_id, student)
    if saved:
        assert original == report
    await asyncio.gather(store.save(job, original), store.save(job, original))
    with pytest.raises(Conflict):
        await store.save(job, original.model_copy(update={"report_id": "replacement"}))
    assert await store.reports(submission.submission_id, student) == [original]
    async with store.sessions() as s:
        row = await s.get_one(JobRow, job.job_id)
        assert row.acknowledged_at is not None


@pytest.mark.parametrize("error,expected", [(TemporaryFailure, 3), (PermanentFailure, 1)])
async def test_failure_budget_and_no_secrets(store, student, submission, error, expected, caplog):
    calls = 0
    secret = "sensitive-value-only-for-test"
    item = replace(submission, code="print('hidden code marker')")

    async def broken(work):
        nonlocal calls
        calls += 1
        raise error(secret)

    service = JobService(store, adapter=broken, retry=RetryPolicy(base_delay=0))
    with caplog.at_level(logging.INFO, logger="uvicorn.error.labcheck"):
        await service.accept(item, student)
        job = await service.start(
            item.submission_id,
            student,
            StartRequest(analyzer_id="template", idempotency_key=secret),
        )
        await service.close()
    final = await service.status(job.job_id, student)
    assert final.status == Status.FAILED
    assert final.error_code == ("retries_exhausted" if expected == 3 else "analyzer_error")
    assert calls == expected and len(await history(store)) == expected
    assert not await service.reports(item.submission_id, student)
    assert secret not in caplog.text and "hidden code marker" not in caplog.text
    assert job.job_id in caplog.text


async def test_lost_commit_response(store, student, submission, monkeypatch):
    save = store.save
    replies = 0

    async def uncertain(job, report):
        nonlocal replies
        number = await save(job, report)
        if report is not None:
            replies += 1
            if replies == 1:
                raise ConnectionError
        return number

    monkeypatch.setattr(store, "save", uncertain)

    async def adapter(work):
        return analyze(work)

    service = JobService(store, adapter=adapter, retry=RetryPolicy(base_delay=0))
    await service.accept(submission, student)
    job = await service.start(
        submission.submission_id,
        student,
        StartRequest(analyzer_id="length", idempotency_key="lost"),
    )
    await service.close()
    assert replies == 2
    assert (await service.status(job.job_id, student)).status == Status.SUCCEEDED
    assert len(await service.reports(submission.submission_id, student)) == 1
    assert await history(store) == ["succeeded"]


async def test_deferred_commit_failure(store, student, submission):
    # Ограничение проверяется PostgreSQL именно при COMMIT, после успешного INSERT.
    running, report = await make_job(store, student, submission)
    async with store.sessions.begin() as s:
        await s.execute(text("CREATE TABLE expected_reports (id varchar PRIMARY KEY)"))
        await s.execute(
            text(
                "ALTER TABLE analysis_reports ADD CONSTRAINT force_failure "
                "FOREIGN KEY(report_id) REFERENCES expected_reports(id) DEFERRABLE INITIALLY DEFERRED"
            )
        )
    with pytest.raises(DBAPIError) as err:
        await store.save(running.transition(Status.SUCCEEDED), report)
    assert err.value.orig.sqlstate == "23503"
    assert (await store.get_job(running.job_id, student)).status == Status.RUNNING
    assert await history(store) == ["running"]
    assert not await store.reports(submission.submission_id, student)
