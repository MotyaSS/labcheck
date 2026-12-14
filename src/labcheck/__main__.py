import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .adapter import LocalAdapter
from .intake import MemoryRepository, SubmissionService
from .sources import JSONLSource


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m labcheck")
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import", help="проверить файл со сдачами")
    importer.add_argument("path", type=Path)
    args = parser.parse_args()
    adapter = LocalAdapter(SubmissionService(MemoryRepository()))
    try:
        summary = adapter.import_source(JSONLSource(args.path))
    except OSError as exc:
        parser.error(str(exc))
    print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
