from pathlib import Path

from ..app import read_assignments
from ..sources import JSONLSource
from .features import FeatureCache, submissions
from .search import FullScan


def load_corpus(
    target: FullScan, path: Path, assignments: Path, *, cache: FeatureCache | None = None
) -> None:
    tasks = read_assignments(assignments)
    extractor = cache if cache is not None else FeatureCache()
    for item in submissions(JSONLSource(path)):
        if item.assignment_id not in tasks:
            raise ValueError(f"Нет задания {item.assignment_id}")
        target.add(extractor.extract(item, tasks[item.assignment_id]))
