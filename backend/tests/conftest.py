from __future__ import annotations

import os
import tempfile

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://callintel:callintel@127.0.0.1:15432/callintel"
)
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:16379/0")
os.environ.setdefault("ANALYZER", "heuristic")
os.environ.setdefault("ASR_BACKEND", "none")
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="callintel-test-data-"))


def _test_database_url(url: str) -> str:
    """Point the test-suite at ``<db>_test`` so truncating never touches demo data."""
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(url)
    name = parts.path.lstrip("/") or "callintel"
    if name.endswith("_test"):
        return url
    test_name = f"{name}_test"
    admin = urlunsplit(parts._replace(path="/postgres")).replace(
        "postgresql+psycopg://", "postgresql://"
    )
    try:
        import psycopg

        with psycopg.connect(admin, autocommit=True, connect_timeout=3) as conn:
            exists = conn.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (test_name,)
            ).fetchone()
            if not exists:
                conn.execute(f'CREATE DATABASE "{test_name}"')
    except Exception as exc:  # pragma: no cover - depends on server permissions
        print(f"warning: could not prepare {test_name} ({exc}); using configured database")
        return url
    return urlunsplit(parts._replace(path=f"/{test_name}"))


os.environ["DATABASE_URL"] = _test_database_url(os.environ["DATABASE_URL"])

import pytest
import redis as redis_lib
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import settings
from app.db import engine
from app.main import app
from app.models import Base
from app.worker import celery_app


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.create_all(engine)
    yield


@pytest.fixture(autouse=True)
def _clean(_schema):
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE calls, segments, call_events, call_topics RESTART IDENTITY CASCADE"
            )
        )
    client = redis_lib.Redis.from_url(settings.redis_url)
    client.flushdb()
    client.close()
    yield


@pytest.fixture
def client():
    celery_app.conf.task_always_eager = True
    celery_app.conf.task_eager_propagates = False
    with TestClient(app) as test_client:
        yield test_client
    celery_app.conf.task_always_eager = False


def db_scalar(sql: str) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text(sql)).scalar() or 0)
