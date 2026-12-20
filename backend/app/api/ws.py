"""WebSocket endpoints.

``/ws/calls/{id}``: on connect the client gets a snapshot of the call and every
event it has not seen yet (``after_seq``), then live events fanned out through
Redis pub/sub. Events are deduplicated by their per-call ``seq``, so a message
received both from the replay and from pub/sub is delivered once.

The Redis subscription is opened *before* the snapshot is read from Postgres:
an event committed in between is either in the replay, in the subscription, or
both — it can never fall into a gap.

``/ws/analytics``: KPI snapshot plus every ``call.completed`` / ``call.failed``
event for live dashboard updates.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, WebSocket
from redis.asyncio import Redis as AsyncRedis
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import settings
from app.db import SessionLocal
from app.models import Call, CallEvent
from app.schemas import CallDetail, CallSummary, EventOut, SegmentOut
from app.services.analytics import get_overview, get_timeseries
from app.services.events import ANALYTICS_CHANNEL, call_channel

router = APIRouter()

PING_INTERVAL_S = 15.0
Prepare = Callable[[], tuple[Callable[[], Awaitable[None]], int | None]]


class CallNotFound(LookupError):
    pass


def _event_dicts(events: list[CallEvent]) -> list[dict]:
    return [
        EventOut(
            call_id=e.call_id, seq=e.seq, type=e.type, payload=e.payload or {}, ts=e.created_at
        ).model_dump(mode="json")
        for e in events
    ]


async def _forward(ws: WebSocket, pubsub, last_seq: int | None) -> None:
    last_ping = time.monotonic()
    while True:
        message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.5)
        if message and message.get("type") == "message":
            data = json.loads(message["data"])
            seq = data.get("seq")
            if last_seq is not None and seq is not None and seq <= last_seq:
                continue
            await ws.send_json({"type": "event", "event": data})
            if last_seq is not None and seq is not None:
                last_seq = seq
            last_ping = time.monotonic()
        if time.monotonic() - last_ping >= PING_INTERVAL_S:
            await ws.send_json({"type": "ping", "ts": time.time()})
            last_ping = time.monotonic()


async def _wait_disconnect(ws: WebSocket) -> None:
    while True:
        message = await ws.receive()
        if message.get("type") == "websocket.disconnect":
            return


async def _bridge(ws: WebSocket, channel: str, prepare: Prepare) -> None:
    """Subscribe, let the handler build + send initial messages, then pump live events."""
    client = AsyncRedis.from_url(settings.redis_url, decode_responses=True)
    pubsub = client.pubsub()
    try:
        await pubsub.subscribe(channel)
        send_initial, last_seq = prepare()
        await send_initial()
        forward = asyncio.create_task(_forward(ws, pubsub, last_seq))
        watcher = asyncio.create_task(_wait_disconnect(ws))
        done, pending = await asyncio.wait({forward, watcher}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        for task in done:
            if not task.cancelled():
                with contextlib.suppress(Exception):
                    task.result()
    finally:
        with contextlib.suppress(Exception):
            await pubsub.aclose()
        with contextlib.suppress(Exception):
            await client.aclose()


@router.websocket("/ws/calls/{call_id}")
async def ws_call(ws: WebSocket, call_id: str, after_seq: int = 0):
    await ws.accept()
    after_seq = max(0, after_seq)

    def prepare() -> tuple[Callable[[], Awaitable[None]], int]:
        with SessionLocal() as session:
            call = session.scalar(
                select(Call).where(Call.id == call_id).options(selectinload(Call.segments))
            )
            if call is None:
                raise CallNotFound(call_id)
            last_seq = call.next_seq or 0
            effective_after = min(after_seq, last_seq)
            replay = session.scalars(
                select(CallEvent)
                .where(CallEvent.call_id == call_id, CallEvent.seq > effective_after)
                .order_by(CallEvent.seq)
            ).all()
            summary = CallSummary.model_validate(call).model_dump(mode="json")
            segments = [SegmentOut.model_validate(s).model_dump(mode="json") for s in call.segments]
            snapshot = {
                "type": "snapshot",
                "call": CallDetail(**summary, segments=segments).model_dump(mode="json"),
                "last_seq": last_seq,
            }
            pending = _event_dicts(replay)

        async def send_initial() -> None:
            await ws.send_json(snapshot)
            for event in pending:
                await ws.send_json({"type": "event", "event": event})

        return send_initial, max([effective_after, *(e["seq"] for e in pending)])

    try:
        await _bridge(ws, call_channel(call_id), prepare)
    except CallNotFound:
        await ws.send_json({"type": "error", "error": "call_not_found"})
        await ws.close(code=4404)


@router.websocket("/ws/analytics")
async def ws_analytics(ws: WebSocket):
    await ws.accept()

    def prepare() -> tuple[Callable[[], Awaitable[None]], None]:
        with SessionLocal() as session:
            snapshot = {
                "type": "snapshot",
                "overview": get_overview(session).model_dump(mode="json"),
                "timeseries": [p.model_dump(mode="json") for p in get_timeseries(session, 14)],
            }

        async def send_initial() -> None:
            await ws.send_json(snapshot)

        return send_initial, None

    await _bridge(ws, ANALYTICS_CHANNEL, prepare)
