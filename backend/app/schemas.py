"""Pydantic contracts for the HTTP API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Speaker = Literal["agent", "customer", "unknown"]


class TurnIn(BaseModel):
    speaker: Speaker
    text: str = Field(min_length=1, max_length=6000)
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=0)


class CallCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_id: str | None = Field(default=None, min_length=1, max_length=128)
    channel: Literal["voice", "chat"] = "voice"
    agent: str | None = Field(default=None, max_length=128)
    customer: str | None = Field(default=None, max_length=128)
    language: str = Field(default="en", min_length=2, max_length=8)
    turns: list[TurnIn] | None = None
    transcript: str | None = Field(default=None, max_length=400_000)

    @model_validator(mode="after")
    def _one_source(self) -> CallCreate:
        if not self.turns and not (self.transcript and self.transcript.strip()):
            raise ValueError("provide either 'turns' or 'transcript'")
        if self.turns and self.transcript:
            raise ValueError("provide 'turns' or 'transcript', not both")
        if self.turns and len(self.turns) > 2000:
            raise ValueError("too many turns (max 2000)")
        return self


class CallSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    external_id: str | None
    channel: str
    agent: str | None
    customer: str | None
    language: str
    status: str
    error: str | None
    source: str
    transcript_source: str | None
    analyzer: str | None
    summary: str | None
    overall_sentiment: float | None
    talk_ratio_agent: float | None
    topics: list[str]
    action_items: list[str]
    flags: list[str]
    segments_count: int | None
    duration_ms: int | None
    processing_ms: int | None
    last_seq: int = 0
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class SegmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    idx: int
    speaker: str
    start_ms: int
    end_ms: int
    text: str
    sentiment: float | None
    sentiment_label: str | None
    topic: str | None
    flags: list[str]


class CallDetail(CallSummary):
    segments: list[SegmentOut] = []


class CallList(BaseModel):
    items: list[CallSummary]
    total: int
    limit: int
    offset: int


class EventOut(BaseModel):
    call_id: str | None = None
    seq: int
    type: str
    payload: dict = {}
    ts: datetime


class EventPage(BaseModel):
    call_id: str
    events: list[EventOut]
    next_seq: int


class IngestResponse(BaseModel):
    id: str
    status: str
    replayed: bool
    detail_url: str
    events_url: str


class TopicCount(BaseModel):
    topic: str
    calls: int
    mentions: int


class OverviewOut(BaseModel):
    calls_total: int
    calls_done: int
    calls_today: int
    avg_sentiment: float | None
    negative_share: float | None
    avg_processing_ms: float | None
    avg_talk_ratio: float | None
    by_status: dict[str, int]
    top_topics: list[TopicCount]


class TimeseriesPoint(BaseModel):
    date: str
    calls: int
    avg_sentiment: float | None
    negative_share: float | None


class TimeseriesOut(BaseModel):
    days: int
    points: list[TimeseriesPoint]
