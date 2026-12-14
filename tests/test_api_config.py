import json
import secrets

import pytest

from labcheck.backend.api import from_env


def test_settings(monkeypatch):
    monkeypatch.setenv("LABCHECK_DATABASE_URL", "postgresql+psycopg:///labcheck")
    key = secrets.token_urlsafe(24)
    monkeypatch.setenv(
        "LABCHECK_AUTH", json.dumps({key: {"role": "student", "subject": "student-001"}})
    )
    doc = from_env().openapi()
    assert {"/health/live", "/health/ready", "/diagnostics", "/submissions", "/jobs/{jid}"} <= doc[
        "paths"
    ].keys()
    assert key not in json.dumps(doc)
    monkeypatch.setenv("LABCHECK_AUTH", json.dumps({key: {"role": "admin", "subject": "demo"}}))
    with pytest.raises(ValueError) as error:
        from_env()
    assert key not in str(error.value)
