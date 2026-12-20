"""Ingest: turn a request into a ``calls`` row plus a queued pipeline task.

Idempotency rules:

* caller supplies ``external_id`` -> that key identifies the call; repeating the
  same payload returns the existing call (``replayed=True``), a different payload
  under the same key is a 409;
* no ``external_id`` -> the transcript content hash identifies the call, so an
  accidental double-submit still collapses into one call.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.analysis.types import Turn
from app.asr.base import compute_timings, parse_transcript_text
from app.config import settings
from app.models import Call
from app.schemas import CallCreate, TurnIn
from app.services.events import emit, publish

ALLOWED_AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".opus", ".webm", ".flac"}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


class IdempotencyConflict(RuntimeError):
    pass


class QueueUnavailable(RuntimeError):
    pass


def resolve_turns(payload: CallCreate) -> list[Turn]:
    if payload.turns:
        return compute_timings(payload.turns)
    pairs = parse_transcript_text(payload.transcript or "")
    return compute_timings([TurnIn(speaker=speaker, text=text) for speaker, text in pairs])


def content_hash(turns: list[Turn]) -> str:
    canonical = json.dumps(
        [[t.speaker, " ".join(t.text.split())] for t in turns],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _find_existing(session: Session, external_id: str | None, digest: str) -> Call | None:
    if external_id is not None:
        return session.scalar(select(Call).where(Call.external_id == external_id))
    return session.scalar(
        select(Call).where(Call.content_sha256 == digest).order_by(Call.created_at.asc()).limit(1)
    )


def _after_integrity_error(
    session: Session, external_id: str | None, digest: str
) -> tuple[Call, bool] | None:
    """A parallel request won the unique-key race: re-read and treat as replay."""
    existing = _find_existing(session, external_id, digest)
    if existing is not None and existing.content_sha256 == digest:
        return existing, True
    return None


def create_call_from_payload(session: Session, payload: CallCreate) -> tuple[Call, bool]:
    turns = resolve_turns(payload)
    digest = content_hash(turns)
    existing = _find_existing(session, payload.external_id, digest)
    if existing is not None:
        if existing.content_sha256 == digest:
            return existing, True
        raise IdempotencyConflict(
            f"external_id {payload.external_id!r} is already bound to different content"
        )

    call = Call(
        external_id=payload.external_id,
        content_sha256=digest,
        channel=payload.channel,
        source="provided",
        agent=payload.agent,
        customer=payload.customer,
        language=payload.language,
        status="queued",
        input_turns=[
            {"speaker": t.speaker, "text": t.text, "start_ms": t.start_ms, "end_ms": t.end_ms}
            for t in turns
        ],
        segments_count=len(turns),
        duration_ms=turns[-1].end_ms if turns else 0,
    )
    session.add(call)
    session.flush()
    event = emit(
        session,
        call,
        "call.queued",
        {"channel": payload.channel, "turns": len(turns), "source": "provided"},
    )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        replay = _after_integrity_error(session, payload.external_id, digest)
        if replay is not None:
            return replay
        raise IdempotencyConflict("external_id already used with different content") from None
    publish([event])
    return call, False


def create_call_from_audio(
    session: Session,
    *,
    filename: str,
    data: bytes,
    external_id: str | None = None,
    channel: str = "voice",
    agent: str | None = None,
    customer: str | None = None,
    language: str = "en",
) -> tuple[Call, bool]:
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_AUDIO_EXT:
        raise ValueError(f"unsupported audio extension {ext!r}")
    if not data:
        raise ValueError("audio file is empty")
    digest = hashlib.sha256(data).hexdigest()
    existing = _find_existing(session, external_id, digest)
    if existing is not None:
        if existing.content_sha256 == digest:
            return existing, True
        raise IdempotencyConflict(
            f"external_id {external_id!r} is already bound to different content"
        )

    call = Call(
        external_id=external_id,
        content_sha256=digest,
        channel=channel,
        source="audio",
        agent=agent,
        customer=customer,
        language=language,
        status="queued",
    )
    session.add(call)
    session.flush()

    rel = Path("audio") / f"{call.id}{ext}"
    path = Path(settings.data_dir) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    call.audio_path = str(path)

    event = emit(
        session,
        call,
        "call.queued",
        {
            "channel": channel,
            "turns": 0,
            "source": "audio",
            "bytes": len(data),
            "filename": Path(filename).name[:120],
        },
    )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        replay = _after_integrity_error(session, external_id, digest)
        if replay is not None:
            return replay
        raise IdempotencyConflict("external_id already used with different content") from None
    publish([event])
    return call, False


def enqueue_call(call_id: str) -> None:
    from app.services.pipeline import mark_failed
    from app.worker import process_call_task

    try:
        process_call_task.delay(call_id)
    except Exception as exc:  # broker down / connection refused
        mark_failed(call_id, RuntimeError(f"queue_unavailable: {exc}"))
        raise QueueUnavailable(str(exc)) from exc
