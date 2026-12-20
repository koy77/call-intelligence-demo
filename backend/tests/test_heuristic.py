from __future__ import annotations

from app.analysis.heuristic import (
    HeuristicAnalyzer,
    extract_action_items,
    label_for,
    score_text,
    segment_topic,
    talk_ratio,
    top_topics,
)
from app.analysis.types import Turn


def test_score_text_detects_positive_and_negative():
    assert score_text("Thank you, that was really helpful and great.") >= 0.2
    assert score_text("This is terrible, the app is broken and wrong.") <= -0.2
    assert score_text("The weather is cloudy today.") == 0.0


def test_score_text_handles_negation():
    assert score_text("I am not happy with this service.") <= -0.2
    assert score_text("This never works.") <= -0.2


def test_label_boundaries():
    assert label_for(0.2) == "positive"
    assert label_for(0.19) == "neutral"
    assert label_for(-0.19) == "neutral"
    assert label_for(-0.2) == "negative"


def test_segment_topic_uses_word_stems_not_substrings():
    assert segment_topic("I was charged twice for the invoice") == "billing"
    # "coffee" must not count as the billing keyword "fee"
    assert segment_topic("I spilled coffee on my desk") == "general"


def test_top_topics_orders_by_hits_and_falls_back_to_general():
    text = "I need a refund. The refund is late and the delivery never arrived."
    # delivery: late + delivery + arrive = 3 hits; refund: 2 hits
    assert top_topics([text]) == ["delivery", "refund"]
    assert top_topics(["hello there"]) == ["general"]


def test_talk_ratio_counts_agent_characters_only():
    turns = [
        Turn("agent", "x" * 30),
        Turn("customer", "y" * 70),
    ]
    assert talk_ratio(turns) == 0.3
    assert talk_ratio([Turn("unknown", "abc")]) == 0.0


def test_extract_action_items_from_agent_sentences():
    turns = [
        Turn("customer", "I will cancel if nobody helps."),
        Turn(
            "agent",
            "Let me check your account. I will send you a corrected invoice today. We will follow up tomorrow.",
        ),
    ]
    items = extract_action_items(turns)
    assert items == [
        "Let me check your account.",
        "I will send you a corrected invoice today.",
        "We will follow up tomorrow.",
    ]


def test_analyzer_flags_churn_escalation_and_callback():
    turns = [
        Turn("agent", "How can I help?"),
        Turn("customer", "This is terrible. I want to speak to your manager and I will cancel."),
        Turn("customer", "Please call me back when it is done."),
    ]
    outcome = HeuristicAnalyzer().analyze(turns, {"customer": "Andriy", "channel": "voice"})
    assert len(outcome.segments) == 3
    assert "escalation" in outcome.flags
    assert "churn_risk" in outcome.flags
    assert "callback_requested" in outcome.flags
    assert outcome.analyzer == "heuristic"
    assert "Andriy" in outcome.summary
    assert -1.0 <= outcome.overall_sentiment <= 1.0


def test_analyzer_is_deterministic():
    turns = [
        Turn("agent", "I will check that for you."),
        Turn("customer", "Thank you, great service."),
    ]
    context = {"customer": "Iryna", "channel": "chat"}
    first = HeuristicAnalyzer().analyze(turns, context)
    second = HeuristicAnalyzer().analyze(turns, context)
    assert first == second


def test_analyzer_marks_unresolved_negative_call():
    turns = [
        Turn("agent", "There is nothing I can do."),
        Turn("customer", "This is unacceptable and I am very disappointed."),
    ]
    outcome = HeuristicAnalyzer().analyze(turns, {})
    assert outcome.overall_sentiment <= -0.2
    assert "unresolved" in outcome.flags
    assert outcome.action_items == []
