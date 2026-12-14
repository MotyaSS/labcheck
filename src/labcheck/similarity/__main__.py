import argparse
from pathlib import Path

from ..domain import SubmissionError
from .index import TokenIndex
from .loading import load_corpus
from .search import ComparisonService, FullScan


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Сравнить сдачу с другой работой или вывести top-k"
    )
    parser.add_argument("query")
    parser.add_argument("--with", dest="other")
    parser.add_argument("--assignment")
    parser.add_argument(
        "--method", choices=("scan", "index"), default="scan", help="отбор кандидатов для top-k"
    )
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--threshold", type=float, required=True)
    parser.add_argument("--input", type=Path, default=Path("data/lab2/submissions.jsonl"))
    parser.add_argument("--assignments", type=Path, default=Path("data/lab2/assignments.json"))
    args = parser.parse_args()
    try:
        index = TokenIndex() if args.method == "index" else FullScan()
        load_corpus(index, args.input, args.assignments)
        service = ComparisonService(index, args.threshold)
        if args.other:
            if args.assignment and index.get(args.query).assignment_id != args.assignment:
                raise ValueError("Сдача относится к другому заданию")
            print(service.compare(args.query, args.other).model_dump_json(indent=2))
        else:
            print(
                service.search(args.query, k=args.k, assignment_id=args.assignment).model_dump_json(
                    indent=2
                )
            )
    except (OSError, ValueError, SubmissionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
