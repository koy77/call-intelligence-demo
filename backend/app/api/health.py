"""Liveness and dependency-aware readiness."""

from __future__ import annotations

import redis
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import settings
from app.db import SessionLocal

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz():
    return {"status": "ok"}


@router.get("/readyz")
def readyz():
    checks = {"db": False, "redis": False}
    try:
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
            checks["db"] = True
    except Exception:
        pass
    try:
        client = redis.Redis.from_url(settings.redis_url)
        client.ping()
        client.close()
        checks["redis"] = True
    except Exception:
        pass
    ok = all(checks.values())
    return JSONResponse(
        status_code=200 if ok else 503,
        content={"status": "ok" if ok else "degraded", "checks": checks},
    )
