"""Порог и оценка на учебном корпусе."""

import argparse
import json
from pathlib import Path

from labcheck.similarity.evaluation import evaluate

BASE = Path(__file__).resolve().parents[1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=BASE / "results/lab2")
    args = parser.parse_args()
    print(json.dumps(evaluate(BASE / "data/lab2", args.out), indent=2))
