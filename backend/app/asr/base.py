"""Transcript / turn normalisation shared by ingest and ASR."""

from __future__ import annotations

import re

from app.analysis.types import Turn
from app.schemas import TurnIn

TRANSCRIPT_LINE_RE = re.compile(r"^\s*(agent|customer|a|c|speaker|caller)\s*:\s*(.+?)\s*$", re.I)
SPEAKER_MAP = {
    "agent": "agent",
    "a": "agent",
    "customer": "customer",
    "c": "customer",
    "speaker": "unknown",
    "caller": "unknown",
}


def parse_transcript_text(text: str) -> list[tuple[str, str]]:
    """Parse ``Agent: ...`` / ``Customer: ...`` lines into (speaker, text) pairs."""
    turns: list[tuple[str, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        match = TRANSCRIPT_LINE_RE.match(line)
        if match:
            turns.append((SPEAKER_MAP[match.group(1).lower()], match.group(2).strip()))
        elif turns:
            speaker, previous = turns[-1]
            turns[-1] = (speaker, f"{previous} {line}".strip())
        else:
            turns.append(("unknown", line))
    if not turns:
        raise ValueError("transcript is empty")
    return turns


def compute_timings(turns: list[TurnIn]) -> list[Turn]:
    """Fill missing start/end offsets with a deterministic reading-speed estimate."""
    out: list[Turn] = []
    cursor = 0
    for item in turns:
        start = item.start_ms if item.start_ms is not None else cursor
        if item.end_ms is not None:
            end = item.end_ms
        else:
            end = start + max(800, 350 * max(1, len(item.text.split())))
        if end < start:
            end = start + 800
        out.append(Turn(speaker=item.speaker, text=item.text, start_ms=start, end_ms=end))
        cursor = end + 250
    return out
