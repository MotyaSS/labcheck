import asyncio
from dataclasses import replace

import pytest

from labcheck.backend.worker import Plan, Work, analyze, run_process


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["length", "template", "declaration", "similarity"])
async def test_real_worker(submission, context, name):
    peer = replace(submission, submission_id="other", student_id="other")
    peers = (peer,) if name == "similarity" else ()
    plan = Plan(
        analyzer_id=name,
        assignment=context.assignment,
        references=tuple(p.submission_id for p in peers),
    )
    work = Work(plan=plan, submission=submission, peers=peers)
    result = await asyncio.wait_for(run_process(work), 10)
    assert result.findings == analyze(work).findings
    assert result.config_hash == plan.context.config_hash
    if name == "similarity":
        assert result.review_required and result.findings[0].score == 1.0


@pytest.mark.asyncio
async def test_cancel_reaps_process(submission, context, monkeypatch):
    spawned = asyncio.Event()
    real_spawn = asyncio.create_subprocess_exec
    children = []

    async def capture(*args, **kwargs):
        proc = await real_spawn(*args, **kwargs)
        children.append(proc)
        spawned.set()
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", capture)
    work = Work(
        plan=Plan(analyzer_id="length", assignment=context.assignment), submission=submission
    )
    task = asyncio.create_task(run_process(work))
    await asyncio.wait_for(spawned.wait(), 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert children[0].returncode is not None
