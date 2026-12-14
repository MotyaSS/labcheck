import json
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Never, Protocol

from .domain import SubmissionError


def _unique_keys(items: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in items:
        if key in result:
            raise ValueError("Повтор ключа в объекте")
        result[key] = value
    return result


def _reject_constant(token: str) -> Never:
    raise ValueError(f"{token} недопустим в JSON")


def decode_json(line: bytes | str) -> object:
    try:
        if isinstance(line, bytes):
            line = line.decode("utf-8")
        return json.loads(line, object_pairs_hook=_unique_keys, parse_constant=_reject_constant)
    except (ValueError, RecursionError) as exc:
        raise SubmissionError("invalid_json", "$", "Некорректный JSON или кодировка UTF-8") from exc


@dataclass(frozen=True, slots=True)
class SourceRecord:
    line_no: int
    raw: object = None
    error: SubmissionError | None = None


class Source(Protocol):
    def open(self) -> AbstractContextManager[Iterator[SourceRecord]]: ...


def _read_lines(lines: Iterator[bytes]) -> Iterator[SourceRecord]:
    for number, line in enumerate(lines, start=1):
        try:
            raw = decode_json(line)
        except SubmissionError as exc:
            yield SourceRecord(number, error=exc)
        else:
            yield SourceRecord(number, raw)


@dataclass(frozen=True, slots=True)
class JSONLSource:
    path: Path

    @contextmanager
    def open(self) -> Iterator[Iterator[SourceRecord]]:
        # Декодируем по одной строке, чтобы битый UTF-8 не мешал чтению остальных.
        with self.path.open("rb") as stream:
            yield _read_lines(stream)


class InMemorySource:
    def __init__(self, values: list[object]) -> None:
        self._values = deepcopy(values)

    @contextmanager
    def open(self) -> Iterator[Iterator[SourceRecord]]:
        yield (SourceRecord(n, deepcopy(item)) for n, item in enumerate(self._values, 1))
