"""Shared value objects for transcription and analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class Turn:
    speaker: str
    text: str
    start_ms: int = 0
    end_ms: int = 0


@dataclass
class SegmentInsight:
    idx: int
    sentiment: float
    label: str
    topic: str
    flags: list[str] = field(default_factory=list)


@dataclass
class AnalysisOutcome:
    summary: str
    overall_sentiment: float
    talk_ratio_agent: float
    topics: list[str]
    action_items: list[str]
    flags: list[str]
    segments: list[SegmentInsight]
    analyzer: str


class AnalysisFailed(RuntimeError):
    """Raised when an analyzer cannot produce a valid result."""


class Analyzer(Protocol):
    name: str

    def analyze(self, turns: list[Turn], context: dict) -> AnalysisOutcome: ...
