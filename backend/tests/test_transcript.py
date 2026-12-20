from __future__ import annotations

import pytest

from app.asr.base import compute_timings, parse_transcript_text
from app.schemas import TurnIn


def test_parse_transcript_text_maps_speakers_and_merges_continuation():
    text = """
    Agent: Hello, how can I help?
    Customer: I have a problem with my invoice.
    It was charged twice.
    A: Let me check.
    """
    turns = parse_transcript_text(text)
    assert turns == [
        ("agent", "Hello, how can I help?"),
        ("customer", "I have a problem with my invoice. It was charged twice."),
        ("agent", "Let me check."),
    ]


def test_parse_transcript_text_without_prefix_becomes_unknown_speaker():
    assert parse_transcript_text("just a block of text") == [("unknown", "just a block of text")]


def test_parse_transcript_text_rejects_empty_input():
    with pytest.raises(ValueError):
        parse_transcript_text("   \n  \n")


def test_compute_timings_fills_gaps_deterministically():
    turns = [
        TurnIn(speaker="agent", text="Hello there"),
        TurnIn(speaker="customer", text="Hi, I need help with my invoice today please"),
        TurnIn(speaker="agent", text="Sure", start_ms=5000, end_ms=6000),
    ]
    timed = compute_timings(turns)
    assert timed[0].start_ms == 0
    assert timed[0].end_ms == 800
    assert timed[1].start_ms == 800 + 250
    assert timed[1].end_ms > timed[1].start_ms
    assert (timed[2].start_ms, timed[2].end_ms) == (5000, 6000)
    assert timed == compute_timings(turns)
