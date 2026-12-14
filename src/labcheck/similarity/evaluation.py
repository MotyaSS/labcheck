"""Оценка на размеченных парах. В поисковый индекс попадает только одна часть корпуса."""

import hashlib
import json
from functools import partial
from pathlib import Path
from statistics import median
from timeit import repeat
from typing import Literal

from pydantic import TypeAdapter

from ..app import read_assignments
from ..domain import stable_hash
from ..schema import StrictInput
from ..sources import JSONLSource
from .features import VERSION, FeatureCache, submissions
from .index import TokenIndex
from .search import ComparisonService, FullScan, PairReport

type Split = Literal["tune", "eval"]
type Observation = tuple[bool, float | None]
K = 5


class Origin(StrictInput):
    submission_id: str
    assignment_id: str
    family_id: str
    source: str
    variant: str
    parent_id: str | None
    split: Split


class Label(StrictInput):
    left: str
    right: str
    derivation_relation: bool
    template_only: bool
    split: Split


def read_labels[T: StrictInput](path: Path, model: type[T]) -> list[T]:
    adapter = TypeAdapter(model)
    with path.open(encoding="utf-8") as lines:
        return [adapter.validate_json(line) for line in lines]


def validate_split(origins: list[Origin], pairs: list[Label]) -> dict[str, Origin]:
    by_id = {o.submission_id: o for o in origins}
    if len(by_id) != len(origins):
        raise ValueError("Повтор ID в разметке")
    families: dict[str, Split] = {}
    for o in origins:
        if families.setdefault(o.family_id, o.split) != o.split:
            raise ValueError(f"Утечка семейства {o.family_id}")
        if o.parent_id and by_id[o.parent_id].family_id != o.family_id:
            raise ValueError("Производная отделена от оригинала")
    seen = set[tuple[str, ...]]()
    for pair in pairs:
        a, b = by_id[pair.left], by_id[pair.right]
        key = tuple(sorted((pair.left, pair.right)))
        if key in seen or pair.left == pair.right:
            raise ValueError("Повтор пары или сравнение с собой")
        seen.add(key)
        if not (a.split == b.split == pair.split and a.assignment_id == b.assignment_id):
            raise ValueError("Пара пересекает границу выборки или задания")
    return by_id


def metrics(values: list[Observation], threshold: float) -> dict[str, float | int]:
    tp = fp = tn = fn = unknown = 0
    for truth, score in values:
        if score is None:
            unknown += 1
        elif score >= threshold:
            if truth:
                tp += 1
            else:
                fp += 1
        elif truth:
            fn += 1
        else:
            tn += 1
    return dict(
        n=len(values),
        tp=tp,
        fp=fp,
        tn=tn,
        fn=fn,
        unknown=unknown,
        unknown_rate=unknown / max(1, len(values)),
        precision=tp / max(1, tp + fp),
        recall=tp / max(1, tp + fn),
        f1=2 * tp / max(1, 2 * tp + fp + fn),
    )


def tune(values: list[Observation]) -> float:
    def rank(t: float) -> tuple[float, float, float]:
        scores = metrics(values, t)
        return scores["f1"], scores["precision"], t

    return max((i / 20 for i in range(1, 21)), key=rank)


def build(base: Path, origins: dict[str, Origin], split: Split) -> tuple[FullScan, TokenIndex]:
    scan = FullScan()
    index = TokenIndex()
    cache = FeatureCache()
    tasks = read_assignments(base / "assignments.json")
    for item in submissions(JSONLSource(base / "submissions.jsonl")):
        origin = origins[item.submission_id]
        if origin.assignment_id != item.assignment_id:
            raise ValueError("Неверное задание в разметке")
        if origin.split == split:
            features = cache.extract(item, tasks[item.assignment_id])
            scan.add(features)
            index.add(features)
    if set(scan.items) != {s for s, o in origins.items() if o.split == split}:
        raise ValueError("Пропущена размеченная сдача")
    return scan, index


def top_k(service: ComparisonService, ids: list[str]) -> dict[str, set[str]]:
    return {sid: {row.right for row in service.search(sid, k=K).matches} for sid in ids}


def corpus_hash(base: Path) -> str:
    digest = {}
    for name in ("submissions.jsonl", "assignments.json", "origins.jsonl", "pairs.jsonl"):
        with (base / name).open("rb") as stream:
            digest[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return stable_hash(digest)


def evaluate(base: Path, out: Path) -> dict[str, object]:
    pairs = read_labels(base / "pairs.jsonl", Label)
    origins = validate_split(read_labels(base / "origins.jsonl", Origin), pairs)
    tuning, _ = build(base, origins, "tune")
    # Только оценки сходства нужны для выбора порога. Сигнал в этих отчётах не используется.
    reference = ComparisonService(tuning, 1)
    train = [
        (p.derivation_relation, reference.compare(p.left, p.right).score)
        for p in pairs
        if p.split == "tune"
    ]
    threshold = tune(train)
    scan, index = build(base, origins, "eval")
    full, fast = ComparisonService(scan, threshold), ComparisonService(index, threshold)
    truth: list[Observation] = []
    filtered: list[Observation] = []
    output_rows = []
    for p in pairs:
        if p.split != "eval":
            continue
        report: PairReport = full.compare(p.left, p.right)
        candidate = p.right in index.candidates(index.get(p.left))
        effective = report.score if candidate or report.score is None else 0.0
        truth.append((p.derivation_relation, report.score))
        filtered.append((p.derivation_relation, effective))
        output_rows.append(
            {
                **report.model_dump(mode="json"),
                "derivation_relation": p.derivation_relation,
                "template_only": p.template_only,
                "index_candidate": candidate,
                "index_review_required": candidate and report.review_required,
            }
        )
    ids = sorted(scan.items)
    baseline, actual = top_k(full, ids), top_k(fast, ids)
    found = sum(len(baseline[q] & actual[q]) for q in ids)
    total = sum(map(len, baseline.values()))
    times = {}
    series = {}
    for name, service in (("scan", full), ("index", fast)):
        runs = repeat(partial(top_k, service, ids), number=10, repeat=5)
        series[name] = [t * 1000 / 10 for t in runs]
        times[name] = median(series[name])
    result: dict[str, object] = {
        "analyzer_version": VERSION,
        "index_version": index.version,
        "corpus_hash": corpus_hash(base),
        "threshold": threshold,
        "tune": metrics(train, threshold),
        "scan": metrics(truth, threshold),
        "index": metrics(filtered, threshold),
        "queries": len(ids),
        "k": K,
        "found": found,
        "total": total,
        "recall_at_k": found / total,
        "comparisons": {
            name: sum(s.search(q, k=K).comparisons for q in ids)
            for name, s in (("scan", full), ("index", fast))
        },
        "query_batch_ms": times,
        "query_runs_ms": series,
        "speedup": times["scan"] / times["index"],
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "quality.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out / "pairs.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in output_rows), encoding="utf-8"
    )
    return result
