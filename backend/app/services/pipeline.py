"""The processing pipeline. Runs inside the Celery worker (or eagerly in tests).

Phases: (transcribe ->) analyze -> persist. Each phase is its own transaction
that updates ``calls`` and appends events to the call's gap-free log; after
commit the new events are published to Redis. Re-running a call is safe: the
previous segments and derived rows are replaced in the final transaction.
"""

from __future__ import annotations

import logging
import time
from collections import Counter

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.analysis.heuristic import HeuristicAnalyzer
from app.analysis.llm import LLMAnalyzer
from app.analysis.types import AnalysisFailed, Turn
from app.asr.transcribe import AsrUnavailable, transcribe_audio
from app.config import settings
from app.db import SessionLocal
from app.models import Call, CallEvent, CallTopic, Segment, utcnow
from app.services.events import emit, publish

logger = logging.getLogger(__name__)


class PipelineFailed(RuntimeError):
    pass


def get_analyzer():
    mode = (settings.analyzer or "auto").lower()
    llm_ready = bool(settings.llm_base_url and settings.llm_model)
    if mode == "heuristic" or (mode == "auto" and not llm_ready):
        return HeuristicAnalyzer()
    if mode in ("llm", "auto"):
        if not llm_ready:
            raise RuntimeError("ANALYZER=llm requires LLM_BASE_URL and LLM_MODEL")
        return LLMAnalyzer(
            base_url=settings.llm_base_url or "",
            model=settings.llm_model or "",
            api_key=settings.llm_api_key,
            timeout_s=settings.llm_timeout_s,
            max_chars=settings.max_transcript_chars,
        )
    raise RuntimeError(f"unknown ANALYZER mode: {settings.analyzer!r}")


def _turns_from_call(call: Call) -> list[Turn]:
    raw = call.input_turns or []
    return [
        Turn(
            speaker=t["speaker"],
            text=t["text"],
            start_ms=int(t.get("start_ms") or 0),
            end_ms=int(t.get("end_ms") or 0),
        )
        for t in raw
    ]


def _commit_and_publish(session: Session, events: list[CallEvent]) -> None:
    session.commit()
    publish(events)


def process_call(call_id: str) -> dict:
    started = time.monotonic()

    # ---- phase 1: claim ---------------------------------------------------
    with SessionLocal() as session:
        call = session.get(Call, call_id)
        if call is None:
            return {"call_id": call_id, "skipped": "not_found"}
        if call.status == "done":
            return {"call_id": call_id, "skipped": "already_done"}
        first_phase = "transcribing" if call.source == "audio" else "analyzing"
        call.status = first_phase
        call.error = None
        call.started_at = call.started_at or utcnow()
        event = emit(session, call, "call.started", {"phase": first_phase, "source": call.source})
        _commit_and_publish(session, [event])
        source, audio_path = call.source, call.audio_path
        turns = _turns_from_call(call)
        transcript_source = call.transcript_source
        context = {"agent": call.agent, "customer": call.customer, "channel": call.channel}

    # ---- phase 2: transcript ---------------------------------------------
    if source == "audio" and not turns:
        if not audio_path:
            raise PipelineFailed("audio_missing")
        try:
            turns = transcribe_audio(audio_path)
        except AsrUnavailable as exc:
            raise PipelineFailed(f"asr_unavailable: {exc}") from exc
        if not turns:
            raise PipelineFailed("asr_empty_transcript")
        transcript_source = "asr"
    else:
        transcript_source = transcript_source or "provided"

    if not turns:
        raise PipelineFailed("no_turns")
    duration_ms = max(t.end_ms for t in turns)
    with SessionLocal() as session:
        call = session.get(Call, call_id)
        if call is None:
            return {"call_id": call_id, "skipped": "deleted"}
        call.status = "analyzing"
        call.transcript_source = transcript_source
        call.input_turns = [
            {"speaker": t.speaker, "text": t.text, "start_ms": t.start_ms, "end_ms": t.end_ms}
            for t in turns
        ]
        call.segments_count = len(turns)
        call.duration_ms = duration_ms
        ready = emit(
            session,
            call,
            "transcript.ready",
            {"source": transcript_source, "segments": len(turns), "duration_ms": duration_ms},
        )
        _commit_and_publish(session, [ready])

    # ---- phase 3: analysis -------------------------------------------------
    analyzer = get_analyzer()
    fallback_reason: str | None = None
    try:
        outcome = analyzer.analyze(turns, context)
    except AnalysisFailed as exc:
        if analyzer.name == "heuristic":
            raise PipelineFailed(str(exc)) from exc
        logger.warning(
            "call %s: %s analyzer failed (%s), falling back", call_id, analyzer.name, exc
        )
        fallback_reason = str(exc)[:300]
        outcome = HeuristicAnalyzer().analyze(turns, context)

    if len(outcome.segments) != len(turns):
        raise PipelineFailed("analyzer_returned_wrong_segment_count")

    processing_ms = max(1, int((time.monotonic() - started) * 1000))

    # ---- phase 4: persist + publish ---------------------------------------
    with SessionLocal() as session:
        call = session.get(Call, call_id)
        if call is None:
            return {"call_id": call_id, "skipped": "deleted"}
        session.execute(delete(Segment).where(Segment.call_id == call_id))
        session.execute(delete(CallTopic).where(CallTopic.call_id == call_id))

        events: list[CallEvent] = []
        if fallback_reason:
            events.append(
                emit(
                    session,
                    call,
                    "analysis.fallback",
                    {"from": analyzer.name, "to": outcome.analyzer, "reason": fallback_reason},
                )
            )
        for turn, insight in zip(turns, outcome.segments, strict=True):
            session.add(
                Segment(
                    call_id=call_id,
                    idx=insight.idx,
                    speaker=turn.speaker,
                    start_ms=turn.start_ms,
                    end_ms=turn.end_ms,
                    text=turn.text,
                    sentiment=insight.sentiment,
                    sentiment_label=insight.label,
                    topic=insight.topic,
                    flags=insight.flags,
                )
            )
            events.append(
                emit(
                    session,
                    call,
                    "segment.analyzed",
                    {
                        "idx": insight.idx,
                        "speaker": turn.speaker,
                        "text": turn.text,
                        "start_ms": turn.start_ms,
                        "end_ms": turn.end_ms,
                        "sentiment": insight.sentiment,
                        "label": insight.label,
                        "topic": insight.topic,
                        "flags": insight.flags,
                    },
                )
            )

        mention_counts = Counter(s.topic for s in outcome.segments if s.topic != "general")
        for topic in outcome.topics:
            session.add(
                CallTopic(
                    call_id=call_id, topic=topic, mentions=max(1, mention_counts.get(topic, 0))
                )
            )

        call.summary = outcome.summary
        call.overall_sentiment = outcome.overall_sentiment
        call.talk_ratio_agent = outcome.talk_ratio_agent
        call.topics = outcome.topics
        call.action_items = outcome.action_items
        call.flags = outcome.flags
        call.analyzer = outcome.analyzer
        call.segments_count = len(turns)
        call.duration_ms = duration_ms
        call.processing_ms = processing_ms
        call.status = "done"
        call.error = None
        call.finished_at = utcnow()
        events.append(
            emit(
                session,
                call,
                "call.analyzed",
                {
                    "summary": outcome.summary,
                    "overall_sentiment": outcome.overall_sentiment,
                    "topics": outcome.topics,
                    "action_items": outcome.action_items,
                    "flags": outcome.flags,
                    "analyzer": outcome.analyzer,
                    "fallback_reason": fallback_reason,
                },
            )
        )
        events.append(
            emit(
                session,
                call,
                "call.completed",
                {
                    "overall_sentiment": outcome.overall_sentiment,
                    "topics": outcome.topics,
                    "processing_ms": processing_ms,
                    "segments": len(turns),
                },
            )
        )
        _commit_and_publish(session, events)

    return {
        "call_id": call_id,
        "status": "done",
        "segments": len(turns),
        "processing_ms": processing_ms,
        "analyzer": outcome.analyzer,
    }


def mark_failed(call_id: str, exc: BaseException) -> None:
    error = f"{type(exc).__name__}: {exc}"[:500]
    with SessionLocal() as session:
        call = session.get(Call, call_id)
        if call is None or call.status == "done":
            return
        call.status = "failed"
        call.error = error
        call.finished_at = utcnow()
        event = emit(session, call, "call.failed", {"error": error})
        session.commit()
        try:
            publish([event])
        except Exception:  # pragma: no cover - Redis down: the row is still durable
            logger.exception("call %s: failed to publish call.failed", call_id)
