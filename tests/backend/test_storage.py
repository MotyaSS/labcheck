import asyncio
from dataclasses import replace

import pytest
from sqlalchemy.exc import IntegrityError

from labcheck.backend.access import Conflict, StartRequest
from labcheck.backend.jobs import QueueFull, Status
from labcheck.backend.worker import analyze

pytestmark = pytest.mark.asyncio


async def test_concurrent_insert(store, submission, student):
    assert await store.accept(submission, student) == "accepted"
    assert await store.accept(submission, student) == "duplicate"
    with pytest.raises(Conflict):
        await store.accept(replace(submission, text="changed"), student)
    request = StartRequest(idempotency_key="same", analyzer_id="length")
    barrier = asyncio.Barrier(8)

    async def create():
        await barrier.wait()
        return await store.create(submission.submission_id, student, request)

    results = await asyncio.wait_for(asyncio.gather(*(create() for _ in range(8))), 10)
    assert len({job.job_id for job, _ in results}) == 1
    assert sum(created for _, created in results) == 1
    first = results[0][0]
    again, created = await store.create(submission.submission_id, student, request, full=True)
    assert not created and first == again
    with pytest.raises(Conflict):
        await store.create(
            submission.submission_id, student, request.model_copy(update={"threshold": 0.8})
        )
    new = request.model_copy(update={"idempotency_key": "another"})
    with pytest.raises(QueueFull):
        await store.create(submission.submission_id, student, new, full=True)
    await store.save(first.transition(Status.FAILED, "interrupted"), None)
    job, created = await store.create(submission.submission_id, student, new)
    assert created and job.attempt_no == 2
    old, _ = await store.create(submission.submission_id, student, request)
    assert old.status == Status.FAILED and old.job_id == first.job_id


async def test_race_same_key_different_payload(store, submission, student):
    second = replace(submission, submission_id="version-two")
    for item in (submission, second):
        await store.accept(item, student)
    gate = asyncio.Barrier(2)

    async def enqueue(item):
        await gate.wait()
        return await store.create(
            item.submission_id, student, StartRequest(analyzer_id="template", idempotency_key="key")
        )

    results = await asyncio.gather(enqueue(submission), enqueue(second), return_exceptions=True)
    assert sum(isinstance(x, Conflict) for x in results) == 1
    assert sum(isinstance(x, tuple) and x[1] for x in results) == 1


async def test_transaction_rollback(store, submission, student):
    await store.accept(submission, student)

    async def start(key):
        job, _ = await store.create(
            submission.submission_id,
            student,
            StartRequest(analyzer_id="length", idempotency_key=key),
        )
        running = job.transition(Status.RUNNING)
        await store.save(running, None)
        return running

    first = await start("first")
    report = analyze(await store.load_work(first.job_id))
    await store.save(first.transition(Status.SUCCEEDED), report)
    second = await start("second")
    # Повтор идентификатора отчёта провоцирует реальный отказ уникального ограничения.
    with pytest.raises(IntegrityError):
        await store.save(second.transition(Status.SUCCEEDED), report)
    assert (await store.get_job(second.job_id, student)).status == Status.RUNNING
    assert await store.reports(submission.submission_id, student) == [report]
    with pytest.raises(ValueError):
        await store.save(second.transition(Status.SUCCEEDED), None)
    assert await store.recover() == []
    assert (await store.get_job(second.job_id, student)).error_code == "interrupted"
    assert (await store.get_job(first.job_id, student)).status == Status.SUCCEEDED
