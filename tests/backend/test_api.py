import asyncio
import secrets
from contextlib import asynccontextmanager

import httpx
import pytest

from labcheck.backend.access import Principal, StartRequest
from labcheck.backend.api import create_app
from labcheck.backend.jobs import Status
from labcheck.backend.reliability import RetryPolicy
from labcheck.backend.worker import analyze

pytestmark = pytest.mark.asyncio
START = "/submissions/sub-001/analysis"
REPORTS = "/submissions/sub-001/reports"


@pytest.fixture
def users(student):
    actors = {
        "student": student,
        "other": Principal(role="student", subject="student-002"),
        "teacher": Principal(role="teacher", subject="teacher-1", assignments=("assignment-01",)),
        "foreign": Principal(role="teacher", subject="teacher-2", assignments=("words",)),
    }
    return {key: (secrets.token_urlsafe(24), value) for key, value in actors.items()}


def headers(users, role):
    return {"Authorization": "Bearer " + users[role][0]}


@asynccontextmanager
async def web(database_url, users, **settings):
    app = create_app(database_url, dict(users.values()), **settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://local.test",
            headers=headers(users, "student"),
        ) as client:
            yield client, app.state.jobs.executor


def request(key="one", analyzer="length"):
    return {"idempotency_key": key, "analyzer_id": analyzer}


async def test_permissions_and_real_restart(database_url, users, raw):
    async with web(database_url, users) as (client, executor):
        assert (
            await client.get(REPORTS, headers={"Authorization": "Bearer unknown"})
        ).status_code == 401
        assert (
            await client.post("/submissions", json=raw, headers=headers(users, "other"))
        ).status_code == 404
        assert (await client.post("/submissions", json=raw)).json()["status"] == "accepted"
        assert (await client.post("/submissions", json=raw)).json()["status"] == "duplicate"
        assert (
            await client.post("/submissions", json={**raw, "text": "edited"})
        ).status_code == 409
        assert (
            await client.post("/submissions", json={**raw, "student_id": 42})
        ).status_code == 422
        start = await client.post(START, json=request())
        assert start.status_code == 202
        jid = start.json()["job_id"]
        url = "/jobs/" + jid
        await asyncio.wait_for(executor.join(), 10)
        state = (await client.get(url)).json()
        assert state["status"] == "succeeded"
        own = (await client.get(REPORTS)).json()
        assert len(own) == 1 and own[0]["submission_hash"] == state["submission_hash"]
        assert (await client.get(REPORTS, headers=headers(users, "teacher"))).json() == own
        for role in ("other", "foreign"):
            h = headers(users, role)
            missing = await client.get("/jobs/missing", headers=h)
            assert missing.status_code == 404
            for res in (
                await client.get(url, headers=h),
                await client.get(REPORTS, headers=h),
                await client.post(url + "/cancel", headers=h),
                await client.post(START, headers=h, json=request()),
            ):
                assert res.status_code == 404 and res.json() == missing.json()
    # Новые соединения, новый экземпляр приложения и пустая локальная очередь.
    async with web(database_url, users) as (client, executor):
        assert (await client.get(REPORTS)).json() == own
        assert (await client.get(url)).json() == state
        assert (await client.post(START, json=request())).json()["job_id"] == jid
        assert (await client.post(START, json=request(analyzer="template"))).status_code == 409


async def test_queue_and_cancel(database_url, users, raw):
    started, stopped = asyncio.Event(), asyncio.Event()
    calls = 0

    async def hold(work):
        nonlocal calls
        calls += 1
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    async with web(
        database_url, users, adapter=hold, concurrency_limit=1, queue_limit=1, timeout=3
    ) as (client, executor):
        await client.post("/submissions", json=raw)
        repeats = await asyncio.gather(*(client.post(START, json=request()) for _ in range(6)))
        assert all(r.status_code == 202 for r in repeats)
        assert len({r.json()["job_id"] for r in repeats}) == 1
        running = "/jobs/" + repeats[0].json()["job_id"]
        await asyncio.wait_for(started.wait(), 2)
        assert (await client.get(running)).json()["status"] == "running"
        second = await client.post(START, json=request("second"))
        pending = "/jobs/" + second.json()["job_id"]
        assert (await client.get(pending)).json()["status"] == "queued"
        assert (await client.post(START, json=request("third"))).status_code == 429
        assert (await client.post(START, json=request("second"))).status_code == 202
        assert (await client.post(pending + "/cancel")).json()["status"] == "cancelled"
        assert (await client.post(running + "/cancel")).json()["status"] == "cancelled"
        await executor.join()
        assert calls == 1 and stopped.is_set()
        assert (await client.get(REPORTS)).json() == []
        assert (await client.post("/submissions", json=raw)).json()["status"] == "duplicate"


async def test_retry_after_failure_and_timeout(database_url, users, raw):
    count = 0

    async def flaky(work):
        nonlocal count
        count += 1
        if count == 1:
            raise RuntimeError("sensitive exception")
        if count == 2:
            await asyncio.Event().wait()
        return analyze(work)

    async with web(database_url, users, adapter=flaky, timeout=0.25) as (client, executor):
        await client.post("/submissions", json=raw)
        ids = []
        for n, result in enumerate(("failed", "timed_out", "succeeded"), 1):
            response = await client.post(START, json=request(str(n)))
            ids.append(response.json()["job_id"])
            await asyncio.wait_for(executor.join(), 3)
            job = await client.get("/jobs/" + ids[-1])
            assert job.json()["attempt_no"] == n and job.json()["status"] == result
            assert "sensitive exception" not in job.text
            assert (await client.post(START, json=request(str(n)))).json()["job_id"] == ids[-1]
        assert len(set(ids)) == 3 and count == 3
        assert len((await client.get(REPORTS)).json()) == 1


async def test_startup_policy(database_url, store, student, submission, users):
    await store.accept(submission, student)
    running, _ = await store.create("sub-001", student, StartRequest(**request()))
    await store.save(running.transition(Status.RUNNING), None)
    waiting, _ = await store.create("sub-001", student, StartRequest(**request("two")))
    async with web(database_url, users, retry=RetryPolicy(max_attempts=1)) as (client, executor):
        await asyncio.wait_for(executor.join(), 10)
        old = (await client.get("/jobs/" + running.job_id)).json()
        assert old["status"] == "failed" and old["error_code"] == "interrupted"
        assert (await client.get("/jobs/" + waiting.job_id)).json()["status"] == "succeeded"
        assert len((await client.get(REPORTS)).json()) == 1


async def test_similarity_visibility(database_url, users, raw):
    peer = {**raw, "student_id": "student-002", "submission_id": "peer-private"}
    async with web(database_url, users) as (client, executor):
        await client.post("/submissions", json=raw)
        await client.post("/submissions", json=peer, headers=headers(users, "other"))
        res = await client.post(
            START, json=request(analyzer="similarity"), headers=headers(users, "teacher")
        )
        assert res.status_code == 202
        await asyncio.wait_for(executor.join(), 10)
        own = await client.get(REPORTS)
        teacher = await client.get(REPORTS, headers=headers(users, "teacher"))
        assert own.json()[0]["findings"][0]["score"] == 1.0
        assert "peer-private" not in own.text
        assert "peer-private" in teacher.text


async def test_liveness_without_database(database_url, users, tmp_path):
    target = database_url.update_query_dict({"host": str(tmp_path / "absent")})
    async with web(target, users) as (client, _):
        assert (await client.get("/health/live")).status_code == 200
        assert (await client.get("/health/ready")).status_code == 503
        assert (await client.get(REPORTS)).status_code == 503


async def test_retry_metrics_and_access(database_url, users, raw):
    from labcheck.backend.reliability import TemporaryFailure

    calls = 0

    async def adapter(work):
        nonlocal calls
        calls += 1
        if calls < 3:
            raise TemporaryFailure
        return analyze(work)

    async with web(database_url, users, adapter=adapter, retry=RetryPolicy(base_delay=0)) as (
        client,
        executor,
    ):
        assert (await client.get("/health/ready")).status_code == 200
        await client.post("/submissions", json=raw)
        job = (await client.post(START, json=request())).json()
        await asyncio.wait_for(executor.join(), 3)
        assert calls == 3
        assert (await client.get("/jobs/" + job["job_id"])).json()["execution_no"] == 3
        assert (await client.get("/diagnostics")).status_code == 404
        stats = (await client.get("/diagnostics", headers=headers(users, "teacher"))).json()
        assert stats["statuses"]["succeeded"] == 1 and stats["retries"] == 2
        assert stats["duration_ms"] > 0
        hidden = (await client.get("/diagnostics", headers=headers(users, "foreign"))).json()
        assert sum(hidden["statuses"].values()) == hidden["retries"] == 0


async def test_manual_review_history_and_privacy(database_url, users, raw):
    async with web(database_url, users) as (client, executor):
        assert (await client.post("/submissions", json=raw)).status_code == 200
        await client.post(START, json=request())
        await executor.join()
        original = (await client.get(REPORTS)).json()
        rid = original[0]["report_id"]
        path = f"/reports/{rid}/decisions"
        feedback = f"/reports/{rid}/feedback"
        teacher = headers(users, "teacher")
        assert (await client.get(path, headers=teacher)).json() == []
        assert (await client.get(feedback)).json() == []
        body = {
            "outcome": "policy_violation",
            "rationale": "private note",
            "feedback": "Откройте комментарий",
        }
        for role in ("other", "student", "foreign"):
            h = headers(users, role)
            assert (await client.post(path, headers=h, json=body)).status_code == 404
            assert (await client.get(path, headers=h)).status_code == 404
        for role in ("foreign", "other"):
            assert (await client.get(feedback, headers=headers(users, role))).status_code == 404
        for invalid in [
            {"outcome": "policy_violation"},
            {**body, "rationale": " \t "},
            {**body, "teacher_id": "spoof"},
            {**body, "outcome": "unknown"},
        ]:
            assert (await client.post(path, json=invalid, headers=teacher)).status_code == 422
        first = await client.post(path, json=body, headers=teacher)
        assert first.status_code == 201
        second = await client.post(
            path, json={"outcome": "no_issue", "feedback": "Уточнение принято"}, headers=teacher
        )
        assert second.status_code == 201
        assert first.json()["teacher_id"] == "teacher-1"
        assert first.json()["decision_id"] != second.json()["decision_id"]
        assert (await client.get(path, headers=teacher)).json() == [first.json(), second.json()]
        assert (await client.get(REPORTS)).json() == original
    async with web(database_url, users) as (client, _):
        student_view = await client.get(feedback)
        assert "private note" not in student_view.text
        assert [row["outcome"] for row in student_view.json()] == ["policy_violation", "no_issue"]
        assert set(student_view.json()[0]) == {"outcome", "feedback", "created_at"}
        assert student_view.json()[1]["feedback"] == "Уточнение принято"
        assert len((await client.get(path, headers=teacher)).json()) == 2
