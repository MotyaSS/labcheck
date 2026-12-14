"""По 20 запросов на одну и ту же фиксированную выборку. Без БД и HTTP."""

import argparse
import asyncio
import json
import platform
from collections.abc import Awaitable, Callable
from functools import partial
from pathlib import Path
from statistics import median
from time import perf_counter

from labcheck.app import read_assignments
from labcheck.backend.jobs import AnalysisJob, Executor, Status
from labcheck.backend.worker import Plan, Work, analyze, run_process
from labcheck.reports import AnalysisReport
from labcheck.similarity.features import submissions
from labcheck.sources import JSONLSource

ROOT = Path(__file__).resolve().parents[1]
type Adapter = Callable[[Work], Awaitable[AnalysisReport]]


def workload() -> list[Work]:
    base = ROOT / "data/lab2"
    task = read_assignments(base / "assignments.json")["even"]
    corpus = [
        s for s in submissions(JSONLSource(base / "submissions.jsonl")) if s.assignment_id == "even"
    ]
    batch = []
    for item in corpus[:20]:
        peers = tuple(p for p in corpus if p.student_id != item.student_id)
        plan = Plan(
            analyzer_id="similarity",
            assignment=task,
            references=tuple(p.submission_id for p in peers),
        )
        batch.append(Work(plan=plan, submission=item, peers=peers))
    return batch


async def threaded(work: Work) -> AnalysisReport:
    return await asyncio.to_thread(analyze, work)


async def delayed(work: Work) -> AnalysisReport:
    # Искусственная задержка только для замера модели I/O.
    await asyncio.sleep(0.03)
    return await threaded(work)


async def measure(batch: list[Work], limit: int, adapter: Adapter) -> dict[str, float]:
    completed = []

    async def save(job: AnalysisJob, report: AnalysisReport | None) -> None:
        if job.finished_at:
            completed.append(job.status)

    executor = Executor(save, concurrency_limit=limit, queue_limit=len(batch), timeout=15)
    start = perf_counter()
    for item in batch:
        job = AnalysisJob(
            submission_id=item.submission.submission_id,
            submission_hash=item.submission.submission_hash,
            analyzer_id=item.plan.analyzer_id,
            config_hash=item.plan.context.config_hash,
        )
        executor.submit(job, partial(adapter, item))
    await executor.close()
    duration = perf_counter() - start
    return {
        "wall_s": duration,
        "jobs_per_s": len(completed) / duration,
        "errors": len(batch) - completed.count(Status.SUCCEEDED),
    }


async def main(path: Path) -> None:
    batch = workload()
    modes: dict[str, Adapter] = {"process": run_process, "thread": threaded, "io_thread": delayed}
    rows = []
    for name, adapter in modes.items():
        for limit in (1, 3):
            runs = [await measure(batch, limit, adapter) for _ in range(3)]
            summary = {key: median(r[key] for r in runs) for key in runs[0]}
            print(name, limit, summary, flush=True)
            rows.append(dict(mode=name, limit=limit, median=summary, runs=runs))
    result = dict(
        python=platform.python_version(),
        platform=platform.platform(),
        jobs=len(batch),
        peers=len(batch[0].peers),
        results=rows,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "results/lab3/timing.json")
    asyncio.run(main(parser.parse_args().out))
