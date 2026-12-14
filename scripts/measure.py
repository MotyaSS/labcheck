"""ЛР 1. Время сборки приложения, импорта и двух анализов каждой сдачи."""

import platform
from pathlib import Path
from statistics import median
from timeit import repeat

from labcheck.app import build_app

CONFIG = Path(__file__).resolve().parents[1] / "config/demo.json"


def run_once() -> tuple[int, int]:
    app = build_app(CONFIG)
    summary = app.load()
    if summary.errors or summary.duplicate:
        raise ValueError("Для замера нужен исходный набор сдач")
    count = 0
    for submission_id in summary.accepted:
        for analyzer in app.analysis.analyzer_ids:
            report = app.analyze(submission_id, analyzer)
            if any(f.kind == "processing_error" for f in report.findings):
                raise ValueError("Анализ завершился с ошибкой")
            count += 1
    return len(summary.accepted), count


def main() -> None:
    records, reports = run_once()
    print(
        platform.python_implementation(),
        platform.python_version(),
        platform.system(),
        platform.machine(),
    )
    print(f"Сдач {records}, отчётов {reports}")
    runs = 50
    times = [value * 1000 / runs for value in repeat(run_once, number=runs, repeat=7)]
    print("Среднее по каждой серии, мс", *(round(t, 3) for t in times))
    print("Медиана, мс", round(median(times), 3))


if __name__ == "__main__":
    main()
