import json
from pathlib import Path
from typing import Any

import pytest

from labcheck.domain import Submission
from labcheck.schema import parse_submission

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture
def data_dir() -> Path:
    return DATA


@pytest.fixture
def raw() -> dict[str, Any]:
    with (DATA / "submissions.jsonl").open(encoding="utf-8") as stream:
        return dict(json.loads(next(stream)))


@pytest.fixture
def submission(raw: dict[str, Any]) -> Submission:
    return parse_submission(raw)
