"""Адаптер синхронных проверок. Обмен с дочерним процессом только через JSON."""

import asyncio
import os
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict

from ..analysis import AnalysisService
from ..analyzers import LengthAnalyzer, TemplateAnalyzer
from ..declaration import DeclarationAnalyzer
from ..domain import Assignment, Submission, stable_hash
from ..reports import AnalysisContext, AnalysisReport, Analyzer, make_report
from ..similarity.analyzer import SimilarityAnalyzer
from ..similarity.features import FeatureCache
from ..similarity.search import ComparisonService, FullScan

type AnalyzerName = Literal["length", "template", "declaration", "similarity"]


class Plan(BaseModel):
    model_config = ConfigDict(frozen=True)
    analyzer_id: AnalyzerName
    assignment: Assignment
    # ID неизменяемых версий фиксируются при постановке. Поздние сдачи не участвуют.
    references: tuple[str, ...] = ()
    threshold: float = 0.30
    k: int = 5

    @property
    def context(self) -> AnalysisContext:
        return AnalysisContext(
            self.assignment, config_version=stable_hash(self.model_dump(mode="json"))
        )


class Work(BaseModel):
    model_config = ConfigDict(frozen=True)
    plan: Plan
    submission: Submission
    peers: tuple[Submission, ...] = ()


def analyze(work: Work) -> AnalysisReport:
    plan = work.plan
    item = work.submission
    context = plan.context
    if item.assignment_id != plan.assignment.assignment_id:
        raise ValueError("Неверное задание")
    if plan.analyzer_id == "similarity":
        if tuple(peer.submission_id for peer in work.peers) != plan.references:
            raise ValueError("Неверная выборка")
        source = FullScan()
        cache = FeatureCache()
        for row in (item, *work.peers):
            source.add(cache.extract(row, plan.assignment))
        plugin = SimilarityAnalyzer(ComparisonService(source, plan.threshold), plan.k)
        result = plugin.analyze(item, plugin.context(plan.assignment))
        # В контексте job учтены зафиксированные ID и параметры планировщика.
        return make_report(
            plugin, item, context, *result.findings, review_required=result.review_required
        )
    plugins: tuple[Analyzer, ...] = (LengthAnalyzer(), TemplateAnalyzer(), DeclarationAnalyzer())
    registry = {plugin.analyzer_id: plugin for plugin in plugins}
    return AnalysisService(registry).analyze(plan.analyzer_id, item, context)


async def run_process(work: Work) -> AnalysisReport:
    payload = await asyncio.to_thread(work.model_dump_json)
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "labcheck.backend.worker",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env={k: v for k, v in os.environ.items() if not k.startswith(("LABCHECK_", "PG"))},
    )
    try:
        output, _ = await child.communicate(payload.encode("utf-8"))
    finally:
        if child.returncode is None:
            try:
                child.kill()
            except ProcessLookupError:
                pass
            await child.wait()
    if child.returncode:
        raise RuntimeError("Анализатор завершился с ошибкой")
    return AnalysisReport.model_validate_json(output)


if __name__ == "__main__":
    task = Work.model_validate_json(sys.stdin.buffer.read())
    sys.stdout.buffer.write(analyze(task).model_dump_json().encode("utf-8"))
