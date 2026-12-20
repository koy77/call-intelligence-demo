"""Celery entrypoint: ``celery -A app.worker worker``.

``task_acks_late`` + an idempotent ``process_call`` give at-least-once delivery
without duplicated output: a task redelivered after a worker crash simply
re-runs and overwrites the call's derived rows in one transaction.
"""

from __future__ import annotations

from celery import Celery
from redis.exceptions import RedisError
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.services.pipeline import mark_failed, process_call

celery_app = Celery("callintel", broker=settings.redis_url)
celery_app.conf.update(
    task_default_queue="calls",
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_track_started=True,
    task_time_limit=120,
    task_soft_time_limit=100,
    broker_connection_retry_on_startup=True,
    task_publish_retry=False,
    timezone="UTC",
    enable_utc=True,
)


@celery_app.task(bind=True, name="callintel.process_call", max_retries=3, default_retry_delay=2)
def process_call_task(self, call_id: str) -> dict:
    try:
        return process_call(call_id)
    except (OperationalError, RedisError) as exc:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=2 ** (self.request.retries + 1)) from exc
        mark_failed(call_id, exc)
        return {"call_id": call_id, "failed": f"{type(exc).__name__}: {exc}"[:300]}
    except Exception as exc:
        # A permanent failure (bad payload, missing ASR, analyzer crash) is a
        # terminal state for this delivery: record it and move on.
        mark_failed(call_id, exc)
        return {"call_id": call_id, "failed": f"{type(exc).__name__}: {exc}"[:300]}
