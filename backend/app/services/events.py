"""Per-call event log helpers and Redis fan-out.

Events are rows in ``call_events`` written in the same transaction as the state
change they describe; ``publish`` ships them to Redis after commit. WebSocket
clients that were offline replay the rows from Postgres, so a lost publish is a
latency problem, never a data problem.
"""

from __future__ import annotations

import json

import redis
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Call, CallEvent, utcnow

ANALYTICS_CHANNEL = "analytics:events"


def call_channel(call_id: str) -> str:
    return f"call:{call_id}:events"


def event_dict(event: CallEvent) -> dict:
    return {
        "call_id": event.call_id,
        "seq": event.seq,
        "type": event.type,
        "payload": event.payload or {},
        "ts": (event.created_at or utcnow()).isoformat(),
    }


def emit(session: Session, call: Call, type_: str, payload: dict | None = None) -> CallEvent:
    call.next_seq = (call.next_seq or 0) + 1
    event = CallEvent(
        call_id=call.id,
        seq=call.next_seq,
        type=type_,
        payload=payload or {},
        created_at=utcnow(),
    )
    session.add(event)
    return event


def publish(events: list[CallEvent]) -> None:
    if not events:
        return
    client = redis.Redis.from_url(settings.redis_url)
    try:
        for event in events:
            body = json.dumps(event_dict(event))
            client.publish(call_channel(event.call_id), body)
            if event.type in ("call.completed", "call.failed"):
                client.publish(ANALYTICS_CHANNEL, body)
    finally:
        client.close()
