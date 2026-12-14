"""Сборка приложения. Каждому экземпляру принадлежит своё хранилище."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import Field, TypeAdapter, ValidationError

from .adapter import ImportSummary, LocalAdapter
from .analysis import AnalysisService
from .analyzers import LengthAnalyzer, TemplateAnalyzer
from .domain import Assignment, SubmissionError
from .intake import MemoryRepository, Repository, SubmissionService
from .reports import AnalysisContext, AnalysisReport, Analyzer
from .schema import NonBlank, StrictInput
from .sources import JSONLSource, Source, decode_json


class ConfigurationError(ValueError):
    pass


class Settings(StrictInput):
    submissions: NonBlank
    assignments: NonBlank
    analyzers: list[NonBlank] = Field(min_length=1)


class AssignmentInput(StrictInput):
    assignment_id: NonBlank
    allowed_template: str
    requirements: list[NonBlank]


@dataclass(frozen=True)
class Application:
    source: Source
    adapter: LocalAdapter
    repository: Repository
    analysis: AnalysisService
    assignments: Mapping[str, Assignment]

    def load(self) -> ImportSummary:
        return self.adapter.import_source(self.source)

    def analyze(self, submission_id: str, analyzer_id: str) -> AnalysisReport:
        submission = self.repository.get(submission_id)
        if submission is None:
            raise ValueError(f"Сдача не найдена: {submission_id}")
        assignment = self.assignments.get(submission.assignment_id)
        if assignment is None:
            raise ValueError(f"Нет описания задания: {submission.assignment_id}")
        return self.analysis.analyze(analyzer_id, submission, AnalysisContext(assignment))


def _read_assignments(path: Path) -> dict[str, Assignment]:
    entries = TypeAdapter(list[AssignmentInput]).validate_python(decode_json(path.read_bytes()))
    if not entries:
        raise ConfigurationError("Пустой список заданий")
    assignments = {}
    for entry in entries:
        key = entry.assignment_id
        if key in assignments:
            raise ConfigurationError(f"Повтор задания: {key}")
        assignments[key] = Assignment(key, entry.allowed_template, tuple(entry.requirements))
    return assignments


def _registry(names: list[str], extensions: Sequence[Analyzer]) -> dict[str, Analyzer]:
    available: dict[str, Analyzer] = {}
    plugins: tuple[Analyzer, ...] = (LengthAnalyzer(), TemplateAnalyzer(), *extensions)
    for plugin in plugins:
        key = plugin.analyzer_id
        if not key.strip() or not plugin.analyzer_version.strip() or key in available:
            raise ConfigurationError(f"Проверьте ID и версию анализатора: {key}")
        available[key] = plugin
    if len(set(names)) != len(names):
        raise ConfigurationError("Повтор анализатора в конфигурации")
    for name in names:
        if name not in available:
            raise ConfigurationError(f"Неизвестный анализатор: {name}")
    return {name: available[name] for name in names}


def build_app(
    config: Path, *, extensions: Sequence[Analyzer] = (), source: Source | None = None
) -> Application:
    try:
        settings = Settings.model_validate(decode_json(config.read_bytes()))
        analyzers = _registry(settings.analyzers, extensions)
        assignments = _read_assignments(config.parent / settings.assignments)
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        field = ".".join(map(str, error["loc"]))
        raise ConfigurationError(f"Ошибка настройки {field}: {error['msg']}") from exc
    except (OSError, SubmissionError) as exc:
        raise ConfigurationError(str(exc)) from exc

    if source is None:
        path = config.parent / settings.submissions
        if not path.is_file():
            raise ConfigurationError(f"Нет файла со сдачами: {path}")
        source = JSONLSource(path)

    repo = MemoryRepository()
    adapter = LocalAdapter(SubmissionService(repo))
    return Application(source, adapter, repo, AnalysisService(analyzers), assignments)
