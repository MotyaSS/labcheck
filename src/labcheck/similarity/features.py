import ast
import io
import tokenize
from collections.abc import Iterator, Mapping
from dataclasses import asdict, dataclass
from types import MappingProxyType

from ..domain import Assignment, Submission, SubmissionError, stable_hash
from ..schema import parse_submission
from ..sources import Source

VERSION = "token-jaccard-1"
type Gram = tuple[str, str, str]
type Span = tuple[int, int]

_IGNORE = frozenset(
    {
        tokenize.ENCODING,
        tokenize.ENDMARKER,
        tokenize.COMMENT,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.NEWLINE,
        tokenize.NL,
    }
)


def submissions(source: Source) -> Iterator[Submission]:
    """Для эксперимента пропуск повреждённой строки менял бы фиксированную выборку."""
    with source.open() as records:
        for record in records:
            try:
                if record.error is not None:
                    raise record.error
                yield parse_submission(record.raw)
            except SubmissionError as exc:
                raise ValueError(f"Строка {record.line_no}, {exc.field}, {exc.code}") from exc


@dataclass(frozen=True, slots=True)
class Features:
    submission_id: str
    student_id: str
    assignment_id: str
    submission_hash: str
    config_hash: str
    grams: Mapping[Gram, Span]
    template_lines: tuple[int, ...]
    error: str | None


def _trigrams(code: str, excluded: set[int]) -> dict[Gram, Span]:
    # Проверяем синтаксис до токенизации. Например, tokenize пропускает пропущенное двоеточие.
    ast.parse(code)
    tokens = [
        t
        for t in tokenize.generate_tokens(io.StringIO(code).readline)
        if t.type not in _IGNORE and t.start[0] not in excluded
    ]
    grams: dict[Gram, Span] = {}
    for i in range(len(tokens) - 2):
        a, b, c = tokens[i : i + 3]
        grams.setdefault((a.string, b.string, c.string), (a.start[0], c.end[0]))
    return grams


def feature_config(assignment: Assignment) -> str:
    return stable_hash({"version": VERSION, "assignment": asdict(assignment)})


class FeatureCache:
    def __init__(self) -> None:
        self._values: dict[tuple[str, str], Features] = {}

    def extract(self, item: Submission, assignment: Assignment) -> Features:
        if item.assignment_id != assignment.assignment_id:
            raise ValueError("Шаблон относится к другому заданию")
        cfg = feature_config(assignment)
        digest = item.submission_hash
        key = digest, cfg
        if key in self._values:
            return self._values[key]
        allowed = {line for line in assignment.allowed_template.splitlines() if line.strip()}
        code = item.code.replace("\r\n", "\n").replace("\r", "\n")
        lines = tuple(n for n, line in enumerate(code.split("\n"), 1) if line in allowed)
        error = None
        try:
            grams = _trigrams(code, set(lines))
        except (SyntaxError, tokenize.TokenError, ValueError, RecursionError):
            grams = {}
            error = "invalid_code"
        result = Features(
            item.submission_id,
            item.student_id,
            item.assignment_id,
            digest,
            cfg,
            MappingProxyType(grams),
            lines,
            error,
        )
        self._values[key] = result
        return result


def jaccard(a: Features, b: Features) -> float | None:
    if a.config_hash != b.config_hash:
        raise ValueError("Несовместимые признаки")
    if a.error or b.error:
        return None
    common = len(a.grams.keys() & b.grams.keys())
    size = len(a.grams) + len(b.grams) - common
    return common / size if size else None
