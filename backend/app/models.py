"""SQLAlchemy models.

Two ideas carry most of the weight:

* ``Call.next_seq`` + ``UNIQUE(call_id, seq)`` give every call a gap-free event log.
  State changes and their events are written in one transaction, so a client that
  reconnects with ``after_seq`` can always rebuild the exact state.
* ``segments.tsv`` is a stored ``tsvector`` with a GIN index, which is all the
  transcript search needs from Postgres.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    external_id: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    content_sha256: Mapped[str] = mapped_column(String(64), index=True)
    channel: Mapped[str] = mapped_column(String(16), default="voice")
    source: Mapped[str] = mapped_column(String(16), default="provided")  # provided | audio
    audio_path: Mapped[str | None] = mapped_column(String(512))

    agent: Mapped[str | None] = mapped_column(String(128))
    customer: Mapped[str | None] = mapped_column(String(128))
    language: Mapped[str] = mapped_column(String(8), default="en")

    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    error: Mapped[str | None] = mapped_column(Text)
    transcript_source: Mapped[str | None] = mapped_column(String(16))
    analyzer: Mapped[str | None] = mapped_column(String(24))

    summary: Mapped[str | None] = mapped_column(Text)
    overall_sentiment: Mapped[float | None] = mapped_column(Float)
    talk_ratio_agent: Mapped[float | None] = mapped_column(Float)
    topics: Mapped[list[str]] = mapped_column(JSONB, default=list)
    action_items: Mapped[list[str]] = mapped_column(JSONB, default=list)
    flags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    input_turns: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)

    segments_count: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    processing_ms: Mapped[int | None] = mapped_column(Integer)
    next_seq: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    segments: Mapped[list[Segment]] = relationship(
        back_populates="call", order_by="Segment.idx", cascade="all, delete-orphan"
    )
    events: Mapped[list[CallEvent]] = relationship(
        back_populates="call", order_by="CallEvent.seq", cascade="all, delete-orphan"
    )
    topic_rows: Mapped[list[CallTopic]] = relationship(
        back_populates="call", cascade="all, delete-orphan"
    )

    @property
    def last_seq(self) -> int:
        return self.next_seq or 0


class Segment(Base):
    __tablename__ = "segments"
    __table_args__ = (
        UniqueConstraint("call_id", "idx", name="uq_segments_call_idx"),
        Index("ix_segments_tsv", "tsv", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(16))
    start_ms: Mapped[int] = mapped_column(Integer, default=0)
    end_ms: Mapped[int] = mapped_column(Integer, default=0)
    text: Mapped[str] = mapped_column(Text)
    sentiment: Mapped[float | None] = mapped_column(Float)
    sentiment_label: Mapped[str | None] = mapped_column(String(16))
    topic: Mapped[str | None] = mapped_column(String(48))
    flags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', text)", persisted=True)
    )

    call: Mapped[Call] = relationship(back_populates="segments")


class CallTopic(Base):
    __tablename__ = "call_topics"

    call_id: Mapped[str] = mapped_column(
        ForeignKey("calls.id", ondelete="CASCADE"), primary_key=True
    )
    topic: Mapped[str] = mapped_column(String(48), primary_key=True)
    mentions: Mapped[int] = mapped_column(Integer, default=1)

    call: Mapped[Call] = relationship(back_populates="topic_rows")


class CallEvent(Base):
    __tablename__ = "call_events"
    __table_args__ = (UniqueConstraint("call_id", "seq", name="uq_call_events_seq"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    call_id: Mapped[str] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(48))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    call: Mapped[Call] = relationship(back_populates="events")
