"""Прикладной слой. Чтение состояния идёт из БД даже для уже завершённых работ."""

import asyncio
from collections.abc import Awaitable, Callable
from functools import partial

from ..domain import Submission
from ..reports import AnalysisReport
from .access import Principal, StartRequest
from .jobs import AnalysisJob, Executor
from .storage import Store
from .worker import Work, run_process

type Adapter = Callable[[Work], Awaitable[AnalysisReport]]


class JobService:
    def __init__(
        self,
        store: Store,
        *,
        concurrency_limit: int = 3,
        queue_limit: int = 20,
        timeout: float = 15,
        adapter: Adapter = run_process,
    ) -> None:
        self.store = store
        self.adapter = adapter
        self.executor = Executor(
            store.save,
            concurrency_limit=concurrency_limit,
            queue_limit=queue_limit,
            timeout=timeout,
        )
        self._admission = asyncio.Lock()

    async def accept(self, item: Submission, actor: Principal) -> str:
        return await self.store.accept(item, actor)

    async def _perform(self, jid: str) -> AnalysisReport:
        return await self.adapter(await self.store.load_work(jid))

    def _dispatch(self, job: AnalysisJob) -> None:
        self.executor.submit(job, partial(self._perform, job.job_id))

    async def recover(self) -> None:
        # Вызывается до приёма HTTP-запросов. После изменения лимитов очередь может быть меньше.
        for job in await self.store.recover():
            if self.executor.full:
                await self.executor.join()
            self._dispatch(job)

    async def start(self, sid: str, actor: Principal, request: StartRequest) -> AnalysisJob:
        # Блокируем только приём, без удержания блокировки на время анализа.
        async with self._admission:
            job, created = await self.store.create(sid, actor, request, full=self.executor.full)
            if created:
                self._dispatch(job)
            return job

    async def status(self, jid: str, actor: Principal) -> AnalysisJob:
        return await self.store.get_job(jid, actor)

    async def cancel(self, jid: str, actor: Principal) -> AnalysisJob:
        async with self._admission:
            await self.status(jid, actor)
            await self.executor.cancel(jid)
            return await self.status(jid, actor)

    async def reports(self, sid: str, actor: Principal) -> list[AnalysisReport]:
        reports = await self.store.reports(sid, actor)
        if actor.role == "teacher":
            return reports
        # Ссылки на чужие работы доступны только преподавателю задания.
        visible = []
        for report in reports:
            if report.analyzer_id == "similarity":
                findings = tuple(
                    f.model_copy(
                        update={
                            "explanation": "Сходство с другой работой. Требуется проверка преподавателем."
                            if report.review_required
                            else "Анализ сходства выполнен."
                        }
                    )
                    for f in report.findings
                )
                report = report.model_copy(update={"findings": findings})
            visible.append(report)
        return visible

    async def close(self) -> None:
        async with self._admission:
            await self.executor.close()
