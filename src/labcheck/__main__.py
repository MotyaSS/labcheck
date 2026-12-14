import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .adapter import LocalAdapter
from .app import build_app
from .declaration import DeclarationAnalyzer
from .intake import MemoryRepository, SubmissionService
from .sources import JSONLSource


def _demo(config: Path, submission_id: str) -> dict[str, object]:
    app = build_app(config, extensions=(DeclarationAnalyzer(),))
    summary = app.load()
    return {
        "import": asdict(summary),
        "reports": [
            app.analyze(submission_id, name).model_dump(mode="json")
            for name in app.analysis.analyzer_ids
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m labcheck")
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import", help="проверить файл со сдачами")
    importer.add_argument("path", type=Path)
    demo = commands.add_parser("demo", help="импортировать работы и показать отчёты по одной сдаче")
    demo.add_argument("submission_id")
    demo.add_argument("--config", type=Path, default=Path("config/demo.json"))
    args = parser.parse_args()
    try:
        if args.command == "import":
            adapter = LocalAdapter(SubmissionService(MemoryRepository()))
            result = asdict(adapter.import_source(JSONLSource(args.path)))
        else:
            result = _demo(args.config, args.submission_id)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
