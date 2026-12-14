"""Демонстрация на локальной PostgreSQL. Отдельная учебная БД, один процесс API."""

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

from labcheck.backend.access import Principal
from labcheck.backend.api import create_app
from labcheck.backend.worker import Work, run_process
from labcheck.reports import AnalysisReport

ROOT = Path(__file__).resolve().parents[1]


async def controlled(work: Work) -> AnalysisReport:
    # Только в этой демонстрации держим один анализ до явной отмены.
    if work.plan.analyzer_id == "declaration":
        await asyncio.Event().wait()
    return await run_process(work)


def serve(fd: int) -> None:
    token = os.environ["LABCHECK_DEMO_KEY"]
    actor = Principal(role="student", subject="student-001")
    app = create_app(
        os.environ["LABCHECK_DATABASE_URL"],
        {token: actor},
        adapter=controlled,
        assignments=ROOT / "data/lab2/assignments.json",
    )
    with socket.socket(fileno=fd) as sock:
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        asyncio.run(server.serve(sockets=[sock]))


@contextmanager
def local_server() -> Iterator[httpx.Client]:
    key = secrets.token_urlsafe(32)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        fd = sock.fileno()
        child = subprocess.Popen(
            [sys.executable, __file__, "--serve", str(fd)],
            pass_fds=(fd,),
            env={**os.environ, "LABCHECK_DEMO_KEY": key},
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}",
                trust_env=False,
                headers={"Authorization": "Bearer " + key},
                timeout=5,
            ) as client:
                deadline = time.monotonic() + 12
                while time.monotonic() < deadline and child.poll() is None:
                    try:
                        client.get("/openapi.json").raise_for_status()
                    except httpx.ConnectError:
                        time.sleep(0.05)
                    else:
                        break
                else:
                    raise RuntimeError("API не запустился")
                print("Запущен Uvicorn, PID", child.pid, flush=True)
                yield client
        finally:
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def wait_for(client: httpx.Client, job_id: str, target: str) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        state = client.get(f"/jobs/{job_id}").raise_for_status().json()["status"]
        if state == target:
            return
        if state not in ("queued", "running"):
            raise RuntimeError(f"Получен неожиданный статус {state}")
        time.sleep(0.025)
    raise TimeoutError(target)


def demo() -> None:
    if "LABCHECK_DATABASE_URL" not in os.environ:
        raise SystemExit("Задайте LABCHECK_DATABASE_URL и выполните миграции")
    sid = f"demo-{uuid4().hex}"
    with (ROOT / "data/submissions.jsonl").open(encoding="utf-8") as source:
        row = json.loads(next(source))
    row["submission_id"] = sid
    path = f"/submissions/{sid}"
    with local_server() as client:
        client.post("/submissions", json=row).raise_for_status()
        print("Принята сдача", sid)
        first = {"analyzer_id": "declaration", "idempotency_key": sid + "-a"}
        jid = client.post(path + "/analysis", json=first).raise_for_status().json()["job_id"]
        wait_for(client, jid, "running")
        cancelled = client.post(f"/jobs/{jid}/cancel").raise_for_status().json()
        if cancelled["status"] != "cancelled":
            raise RuntimeError("Ошибка отмены")
        print("Отмена", jid, "running → cancelled")
        second = {"analyzer_id": "length", "idempotency_key": sid + "-b"}
        done = client.post(path + "/analysis", json=second).raise_for_status().json()["job_id"]
        wait_for(client, done, "succeeded")
        original = client.get(path + "/reports").raise_for_status().json()
        print("Отчёт до остановки", original[0]["report_id"])
    with local_server() as client:
        saved = client.get(path + "/reports").raise_for_status().json()
        if saved != original or len(saved) != 1:
            raise RuntimeError("Сохранённые данные изменились")
        replay = client.post(path + "/analysis", json=second).raise_for_status().json()
        if replay["job_id"] != done or replay["status"] != "succeeded":
            raise RuntimeError("Потерян ключ идемпотентности")
        wait_for(client, jid, "cancelled")
        print("После перезапуска", saved[0]["report_id"])
        print("Содержимое совпало. Повторный запрос вернул то же задание.")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--serve":
        serve(int(sys.argv[2]))
    else:
        demo()
