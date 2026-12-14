"""Последовательный эксперимент Backend на синтетических данных. Данные не участвуют в оценке."""

import argparse
import cProfile
import gc
import json
import platform
import random
import sys
import tracemalloc
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import pydantic

from labcheck.similarity.index import TokenIndex
from labcheck.similarity.loading import load_corpus
from labcheck.similarity.search import ComparisonService, FullScan

BASE = Path(__file__).resolve().parents[1]
SEED = 4217
SIZES = (100, 1000, 5000)
QUERIES = 32
K = 5
N_RUNS = 3
THRESHOLD = 0.30


def make_load(path: Path, size: int) -> list[str]:
    rng = random.Random(SEED)
    with (BASE / "data/submissions.jsonl").open(encoding="utf-8") as original:
        sample = json.loads(next(original))
    with path.open("w", encoding="utf-8") as output:
        for i in range(size):
            group = i // 5
            name = f"value_{group}"
            factor = rng.randrange(2, 30)
            cutoff = rng.randrange(10)
            code = (
                "from typing import Iterable\n\ndef solve(values: Iterable[int]) -> int:\n"
                f"    return sum({name} * {factor} for {name} in values if {name} >= {cutoff})\n"
            )
            item = dict(sample, submission_id=f"load-{i}", student_id=f"user-{i}", code=code)
            output.write(json.dumps(item, ensure_ascii=False) + "\n")
    return [f"load-{i}" for i in rng.sample(range(size), QUERIES)]


type Hits = dict[str, set[str]]


def run(method: type[FullScan], path: Path, ids: list[str]) -> tuple[dict[str, float], Hits, str]:
    start = perf_counter()
    source = method()
    load_corpus(source, path, BASE / "data/assignments.json")
    service = ComparisonService(source, THRESHOLD)
    loaded = perf_counter()
    results: Hits = {}
    comparisons = 0
    for sid in ids:
        result = service.search(sid, k=K)
        results[sid] = {r.right for r in result.matches}
        comparisons += result.comparisons
    end = perf_counter()
    return (
        dict(
            build_ms=(loaded - start) * 1000,
            search_ms=(end - loaded) * 1000,
            wall_ms=(end - start) * 1000,
            comparisons=comparisons,
        ),
        results,
        source.version,
    )


def measure(
    method: type[FullScan], path: Path, ids: list[str]
) -> tuple[dict[str, object], dict[str, float], Hits]:
    runs = []
    for _ in range(N_RUNS):
        gc.collect()
        times, hits, version = run(method, path, ids)
        # Отдельный проход для памяти, чтобы tracemalloc не влиял на замер времени.
        gc.collect()
        tracemalloc.start()
        try:
            _, other_hits, other_version = run(method, path, ids)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        if hits != other_hits or version != other_version:
            raise RuntimeError("Разные результаты повторных запусков")
        runs.append({**times, "peak_mib": peak / (1024**2)})
    medians = {key: median(row[key] for row in runs) for key in runs[0]}
    return {"runs": runs, "median": medians, "version": version}, medians, hits


def profile(path: Path, ids: list[str]) -> list[dict[str, str | float]]:
    profiler = cProfile.Profile()
    profiler.runcall(run, TokenIndex, path, ids)
    entries: list[dict[str, str | float]] = []
    for entry in profiler.getstats():
        code = entry.code
        if isinstance(code, str) or "labcheck/" not in code.co_filename.replace(chr(92), "/"):
            continue
        entries.append(
            dict(
                function=Path(code.co_filename).name + "." + code.co_name,
                calls=entry.callcount,
                self_ms=entry.inlinetime * 1000,
                cumulative_ms=entry.totaltime * 1000,
            )
        )
    return sorted(entries, key=lambda r: float(r["self_ms"]), reverse=True)[:8]


def benchmark(out: Path) -> None:
    rows = []
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "load.jsonl"
        for size in SIZES:
            ids = make_load(path, size)
            scan, a, reference = measure(FullScan, path, ids)
            index, b, found = measure(TokenIndex, path, ids)
            total = sum(len(reference[q]) for q in ids)
            kept = sum(len(found[q] & reference[q]) for q in ids)
            row = {
                "n": size,
                "scan": scan,
                "index": index,
                "found": kept,
                "total": total,
                "recall_at_k": kept / total,
                "speedup_search": a["search_ms"] / b["search_ms"],
                "speedup_wall": a["wall_ms"] / b["wall_ms"],
            }
            rows.append(row)
            print(size, a, b, kept, total, flush=True)
        slow = profile(path, ids)

    result = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "pydantic": pydantic.__version__,
        "seed": SEED,
        "repeats": N_RUNS,
        "queries": QUERIES,
        "k": K,
        "threshold": THRESHOLD,
        "sizes": rows,
        "profile_n": SIZES[-1],
        "profile_index": slow,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=BASE / "results/lab2/load.json")
    benchmark(parser.parse_args().out)
