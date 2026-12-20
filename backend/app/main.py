"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import analytics, calls, health, ws
from app.config import settings


def create_app() -> FastAPI:
    app = FastAPI(
        title="CallIntel API",
        version="0.1.0",
        description="Conversation intelligence demo: ingest -> transcribe -> analyze -> live analytics.",
    )
    origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(calls.router)
    app.include_router(analytics.router)
    app.include_router(ws.router)
    return app


app = create_app()
