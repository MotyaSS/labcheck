"""Каждый интеграционный тест получает собственную временную схему PostgreSQL."""

import os
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from labcheck.app import read_assignments
from labcheck.backend.access import Principal
from labcheck.backend.storage import Store


@pytest.fixture
def database_url():
    value = os.getenv("LABCHECK_TEST_URL")
    if not value:
        pytest.skip("Для интеграционного теста задайте LABCHECK_TEST_URL")
    url = make_url(value)
    assert url.drivername == "postgresql+psycopg" and url.database.endswith("_test")
    schema = "test_" + uuid4().hex
    target = url.update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(CreateSchema(schema))
    try:
        cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        cfg.attributes["database_url"] = target
        command.upgrade(cfg, "head")
        yield target
    finally:
        with engine.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        engine.dispose()


@pytest_asyncio.fixture
async def store(database_url, data_dir):
    engine = create_async_engine(database_url)
    try:
        yield Store(
            async_sessionmaker(engine, expire_on_commit=False),
            read_assignments(data_dir / "lab2/assignments.json"),
        )
    finally:
        await engine.dispose()


@pytest.fixture
def student():
    return Principal(role="student", subject="student-001")
