"""Два жёстких останова собственных процессов API. Только в одноразовой схеме *_test."""

import argparse
import asyncio
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import httpx
import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from labcheck.backend.api import from_env
from labcheck.backend.jobs import AnalysisJob
from labcheck.reports import AnalysisReport

ROOT = Path(__file__).resolve().parents[1]


def serve(fd: int, point: str) -> None:
    app = from_env()
    # Эти точки отказа существуют только внутри дочернего процесса демонстрации.
    store = app.state.jobs.store
    save = store.save

    async def before(job: AnalysisJob, report: AnalysisReport | None) -> int:
        if report is not None:
            # Родитель уже получил ответ 202.
            if sys.stdin.buffer.read(1) != b"1":
                raise RuntimeError("Нет подтверждения родителя")
            os._exit(81)
        return int(await save(job, report))

    async def after(jid: str) -> None:
        os._exit(82)

    if point == "before":
        store.save = before
    elif point == "after":
        store.acknowledge = after
    with socket.socket(fileno=fd) as sock:
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="info"))
        asyncio.run(server.serve(sockets=[sock]))


@contextmanager
def database() -> Iterator[str]:
    url = make_url(os.environ["LABCHECK_TEST_URL"])
    if not (url.database or "").endswith("_test"):
        raise ValueError("Используйте выделенную базу с суффиксом _test")
    schema = "demo_" + uuid4().hex
    target = url.update_query_dict({"options": "-csearch_path=" + schema})
    engine = create_engine(url, hide_parameters=True)
    with engine.begin() as s:
        s.execute(CreateSchema(schema))
    try:
        config = Config(str(ROOT / "alembic.ini"))
        config.attributes["database_url"] = target
        command.upgrade(config, "head")
        yield target.render_as_string(hide_password=False)
    finally:
        with engine.begin() as s:
            s.execute(DropSchema(schema, cascade=True))
        engine.dispose()


@contextmanager
def server(
    env: dict[str, str], point: str
) -> Iterator[tuple[httpx.Client, subprocess.Popen[bytes]]]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        fd = sock.fileno()
        child = subprocess.Popen(
            [sys.executable, __file__, "--fd", str(fd), "--point", point],
            pass_fds=(fd,),
            stdin=subprocess.PIPE,
            env=env,
            cwd=ROOT,
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=5, trust_env=False
            ) as client:
                if point != "after":
                    deadline = time.monotonic() + 15
                    while child.poll() is None and time.monotonic() < deadline:
                        try:
                            if client.get("/health/ready").is_success:
                                break
                        except httpx.ConnectError:
                            pass
                        time.sleep(0.05)
                    else:
                        raise RuntimeError("Не удалось запустить API")
                yield client, child
        finally:
            if child.stdin:
                child.stdin.close()
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def demo(url: str) -> dict[str, object]:
    a, b = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    auth = {
        a: {"role": "student", "subject": "student-003"},
        b: {"role": "teacher", "subject": "reviewer", "assignments": ["assignment-01"]},
    }
    env = {
        **os.environ,
        "LABCHECK_AUTH": json.dumps(auth),
        "LABCHECK_DATABASE_URL": url,
        "LABCHECK_MAX_ATTEMPTS": "3",
        "LABCHECK_ASSIGNMENTS": str(ROOT / "data/lab2/assignments.json"),
    }
    student = {"Authorization": "Bearer " + a}
    teacher = {"Authorization": "Bearer " + b}
    with (ROOT / "data/submissions.jsonl").open(encoding="utf-8") as f:
        item = next(row for row in map(json.loads, f) if row["submission_id"] == "sub-003")
    path = "/submissions/sub-003"
    request = {"analyzer_id": "declaration", "idempotency_key": "declaration-demo"}
    with server(env, "before") as (client, child):
        client.post("/submissions", headers=student, json=item).raise_for_status()
        job = (
            client.post(path + "/analysis", headers=student, json=request).raise_for_status().json()
        )
        if child.stdin:
            child.stdin.write(b"1")
            child.stdin.flush()
        if child.wait(timeout=20) != 81:
            raise RuntimeError("Первая точка отказа не достигнута")
    print("1. Процесс остановлен после вычисления, до записи.", flush=True)
    with server(env, "after") as (_, child):
        if child.wait(timeout=20) != 82:
            raise RuntimeError("Вторая точка отказа не достигнута")
    print("2. Повторный запуск остановлен сразу после COMMIT.", flush=True)
    with server(env, "normal") as (client, _):
        replay = (
            client.post(path + "/analysis", headers=student, json=request).raise_for_status().json()
        )
        if (
            replay["job_id"] != job["job_id"]
            or replay["status"] != "succeeded"
            or replay["execution_no"] != 2
        ):
            raise RuntimeError("Повторная доставка создала лишнее задание")
        (report,) = client.get(path + "/reports", headers=teacher).raise_for_status().json()
        rid = report["report_id"]
        print("3. Один сохранённый отчёт.", report["findings"][0]["explanation"])
        endpoint = f"/reports/{rid}/decisions"
        if client.get(endpoint, headers=teacher).raise_for_status().json():
            raise RuntimeError("Решение появилось без преподавателя")
        for outcome, note in (
            ("needs_clarification", "Уточните способ проверки ответа."),
            ("no_issue", "Пояснение принято."),
        ):
            body = {
                "outcome": outcome,
                "rationale": "Закрытая заметка преподавателя",
                "feedback": note,
            }
            client.post(endpoint, headers=teacher, json=body).raise_for_status()
        decisions = client.get(endpoint, headers=teacher).raise_for_status().json()
        (own,) = client.get(path + "/reports", headers=student).raise_for_status().json()
        feedback = client.get(f"/reports/{rid}/feedback", headers=student).raise_for_status().json()
        if (
            len(decisions) != 2
            or own["report_id"] != rid
            or [x["outcome"] for x in feedback] != ["needs_clarification", "no_issue"]
            or any({"rationale", "teacher_id"} & x.keys() for x in feedback)
        ):
            raise RuntimeError("Нарушена история или доступ к решению")
        print("4. Студент видит два комментария. Последний —", feedback[-1]["feedback"])
        summary = client.get("/diagnostics", headers=teacher).raise_for_status().json()
    engine = create_engine(url)
    with engine.connect() as conn:
        attempts = list(
            conn.execute(text("SELECT status FROM analysis_attempts ORDER BY number")).scalars()
        )
        ack = conn.scalar(
            text("SELECT count(*) FROM analysis_jobs WHERE acknowledged_at IS NOT NULL")
        )
    engine.dispose()
    if attempts != ["interrupted", "succeeded"] or ack != 1:
        raise RuntimeError("Не удалось подтвердить восстановление")
    return {
        "stops": ["before_save", "after_commit"],
        "attempts": attempts,
        "reports": 1,
        "acknowledged": ack,
        "decisions": len(decisions),
        "feedback": feedback[-1]["feedback"],
        "summary": summary,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fd", type=int)
    parser.add_argument("--point", choices=("before", "after", "normal"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.fd is not None:
        serve(args.fd, args.point)
    else:
        with database() as target:
            result = demo(target)
        data = json.dumps(result, indent=2, ensure_ascii=False)
        print(data)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(data + "\n", encoding="utf-8")
