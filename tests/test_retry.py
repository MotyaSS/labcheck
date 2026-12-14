import asyncio
import json
import logging

import pytest

from labcheck.backend.jobs import AnalysisJob
from labcheck.backend.reliability import PermanentFailure, RetryPolicy, TemporaryFailure, event


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind", [PermanentFailure, ValueError, SyntaxError, asyncio.CancelledError]
)
async def test_no_retry(kind):
    calls = 0

    async def broken():
        nonlocal calls
        calls += 1
        raise kind

    with pytest.raises(kind):
        await RetryPolicy(base_delay=0).run(broken)
    assert calls == 1


@pytest.mark.asyncio
async def test_delay_and_limit():
    delays = []
    calls = 0

    async def clock(delay):
        delays.append(delay)

    async def broken():
        nonlocal calls
        calls += 1
        raise TemporaryFailure

    policy = RetryPolicy(
        max_attempts=4,
        base_delay=1,
        max_delay=3,
        jitter=0.2,
        random_value=lambda: 0.75,
        sleep=clock,
    )
    with pytest.raises(TemporaryFailure):
        await policy.run(broken)
    assert delays == pytest.approx([1.1, 2.2, 3])
    assert calls == 4


def test_log_allowlist(caplog):
    job = AnalysisJob(
        submission_id="private-token",
        submission_hash="source text",
        analyzer_id="similarity",
        config_hash="private-setting",
    )
    with caplog.at_level(logging.INFO, logger="uvicorn.error.labcheck"):
        event(job, 2, "retry", 10.01, "temporary")
    data = json.loads(caplog.records[-1].message)
    assert data["job_id"] == data["correlation_id"] == job.job_id
    assert data["attempt_no"] == 2 and data["duration_ms"] == 10.01
    assert "private" not in caplog.text and "source text" not in caplog.text
    assert data["analyzer_version"] != "unknown"
