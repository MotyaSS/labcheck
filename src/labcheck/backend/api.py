"""HTTP-интерфейс с учебными Bearer-токенами из локальной конфигурации."""

import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from ..app import read_assignments
from ..reports import AnalysisReport
from ..schema import SubmissionInput
from .access import Conflict, NotFound, Principal, StartRequest
from .jobs import AnalysisJob, QueueFull
from .service import Adapter, JobService
from .storage import Store
from .worker import run_process


def create_app(
    database_url: str | URL,
    tokens: Mapping[str, Principal],
    *,
    assignments: Path = Path("data/lab2/assignments.json"),
    concurrency_limit: int = 3,
    queue_limit: int = 20,
    timeout: float = 15,
    adapter: Adapter = run_process,
) -> FastAPI:
    auth = dict(tokens)
    if not auth or any(len(key) < 16 or any(c.isspace() for c in key) for key in auth):
        raise ValueError("Нужны локальные непрозрачные токены от 16 символов")
    if make_url(database_url).drivername != "postgresql+psycopg":
        raise ValueError("Нужен URL postgresql+psycopg")
    tasks = read_assignments(assignments)
    engine = create_async_engine(database_url, hide_parameters=True)
    store = Store(async_sessionmaker(engine, expire_on_commit=False), tasks)
    service = JobService(
        store,
        concurrency_limit=concurrency_limit,
        queue_limit=queue_limit,
        timeout=timeout,
        adapter=adapter,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            await service.recover()
            yield
        finally:
            try:
                await service.close()
            finally:
                await engine.dispose()

    app = FastAPI(title="Labcheck", version="0.3.0", lifespan=lifespan)
    app.state.jobs = service

    async def principal(
        credentials: Annotated[
            HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
        ],
    ) -> Principal:
        actor = auth.get(credentials.credentials) if credentials else None
        if actor is None:
            raise HTTPException(
                401, "Требуется авторизация", headers={"WWW-Authenticate": "Bearer"}
            )
        return actor

    actor_dep = Depends(principal)

    @app.exception_handler(NotFound)
    async def missing(request: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse({"detail": "not_found"}, status_code=404)

    @app.exception_handler(Conflict)
    async def conflict(request: Request, exc: Conflict) -> JSONResponse:
        return JSONResponse({"detail": "conflict"}, status_code=409)

    @app.exception_handler(QueueFull)
    async def busy(request: Request, exc: QueueFull) -> JSONResponse:
        return JSONResponse({"detail": "queue_full"}, status_code=429)

    @app.post("/submissions")
    async def accept(body: SubmissionInput, actor: Principal = actor_dep) -> dict[str, str]:
        result = await service.accept(body.to_domain(), actor)
        return {"submission_id": body.submission_id, "status": result}

    @app.post("/submissions/{sid}/analysis", status_code=202)
    async def start(sid: str, body: StartRequest, actor: Principal = actor_dep) -> AnalysisJob:
        return await service.start(sid, actor, body)

    @app.get("/jobs/{jid}")
    async def status(jid: str, actor: Principal = actor_dep) -> AnalysisJob:
        return await service.status(jid, actor)

    @app.get("/submissions/{sid}/reports")
    async def reports(sid: str, actor: Principal = actor_dep) -> list[AnalysisReport]:
        return await service.reports(sid, actor)

    @app.post("/jobs/{jid}/cancel")
    async def cancel(jid: str, actor: Principal = actor_dep) -> AnalysisJob:
        return await service.cancel(jid, actor)

    return app


def from_env() -> FastAPI:
    try:
        tokens = TypeAdapter(dict[str, Principal]).validate_json(os.environ["LABCHECK_AUTH"])
    except (KeyError, ValidationError):
        raise ValueError("Проверьте LABCHECK_AUTH") from None
    return create_app(
        os.environ["LABCHECK_DATABASE_URL"],
        tokens,
        assignments=Path(os.getenv("LABCHECK_ASSIGNMENTS", "data/lab2/assignments.json")),
        concurrency_limit=int(os.getenv("LABCHECK_CONCURRENCY", "3")),
        queue_limit=int(os.getenv("LABCHECK_QUEUE", "20")),
        timeout=float(os.getenv("LABCHECK_TIMEOUT", "15")),
    )
