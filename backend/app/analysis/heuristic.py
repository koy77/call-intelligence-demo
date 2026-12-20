"""Deterministic, offline analyzer.

It exists for two reasons: the demo and the test-suite must run without an LLM
key, and the LLM path needs a sane fallback when a provider times out or returns
invalid JSON. The rules are deliberately small and predictable — lexicon
sentiment, keyword topics, sentence-level action items — not an attempt to
imitate a model.
"""

from __future__ import annotations

import re

from app.analysis.types import AnalysisOutcome, SegmentInsight, Turn

WORD_RE = re.compile(r"[a-z']+")
SENTENCE_RE = re.compile(r"[^.!?]+[.!?]?")

POSITIVE = frozenset(
    [
        "thanks",
        "thank",
        "great",
        "good",
        "happy",
        "appreciate",
        "perfect",
        "resolved",
        "helpful",
        "excellent",
        "love",
        "glad",
        "fixed",
        "satisfied",
        "wonderful",
        "nice",
        "works",
        "awesome",
    ]
)
NEGATIVE = frozenset(
    [
        "angry",
        "frustrated",
        "frustrating",
        "terrible",
        "awful",
        "bad",
        "worst",
        "hate",
        "broken",
        "unacceptable",
        "ridiculous",
        "disappointed",
        "problem",
        "error",
        "failed",
        "never",
        "impossible",
        "useless",
        "wrong",
        "missing",
        "damaged",
        "stuck",
        "upset",
        "annoyed",
        "unhappy",
    ]
)
NEGATORS = frozenset(
    [
        "not",
        "no",
        "never",
        "cannot",
        "without",
        "don't",
        "didn't",
        "isn't",
        "wasn't",
        "won't",
        "can't",
    ]
)

TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "billing": ("invoice", "charge", "overcharge", "bill", "payment", "receipt", "fee"),
    "refund": ("refund", "money back", "reimburse", "chargeback"),
    "technical": (
        "error",
        "bug",
        "crash",
        "broken",
        "not working",
        "doesn't work",
        "login",
        "password",
        "glitch",
        "outage",
    ),
    "delivery": (
        "delivery",
        "shipping",
        "package",
        "tracking",
        "courier",
        "late",
        "arrive",
        "shipment",
    ),
    "cancellation": (
        "cancel",
        "close my account",
        "unsubscribe",
        "switch to",
        "competitor",
        "terminate",
    ),
    "pricing": ("price", "expensive", "plan", "discount", "quote", "tier", "subscription"),
    "onboarding": (
        "setup",
        "onboarding",
        "install",
        "configure",
        "tutorial",
        "getting started",
        "activate",
        "registration",
    ),
}

CHURN_TERMS = (
    "cancel",
    "close my account",
    "unsubscribe",
    "switch to",
    "competitor",
    "terminate",
    "end the contract",
)
ESCALATION_TERMS = (
    "manager",
    "supervisor",
    "escalate",
    "complaint",
    "legal",
    "lawyer",
    "ombudsman",
)
CALLBACK_TERMS = ("call me back", "callback", "call back")

ACTION_PATTERNS = (
    "i will ",
    "i'll ",
    "we will ",
    "we'll ",
    "will send",
    "will follow",
    "will escalate",
    "will check",
    "will arrange",
    "will credit",
    "will refund",
    "will resend",
    "will call",
    "will update",
    "follow up",
    "let me check",
    "let me look",
    "going to",
)


def score_text(text: str) -> float:
    """Lexicon polarity in [-1, 1]; a negator within three words flips a hit."""
    words = WORD_RE.findall(text.lower())
    pos = neg = 0
    for i, word in enumerate(words):
        if word not in POSITIVE and word not in NEGATIVE:
            continue
        window = words[max(0, i - 3) : i]
        flipped = any(w in NEGATORS for w in window)
        if (word in POSITIVE) != flipped:
            pos += 1
        else:
            neg += 1
    if pos == 0 and neg == 0:
        return 0.0
    return round(max(-1.0, min(1.0, (pos - neg) / 2.0)), 3)


def label_for(score: float) -> str:
    if score >= 0.2:
        return "positive"
    if score <= -0.2:
        return "negative"
    return "neutral"


EXACT_TERMS = frozenset({"late"})


def _term_pattern(term: str) -> re.Pattern[str]:
    # Stem-style match on word starts: "charge" matches charge/charged/charges,
    # "bill" matches bill/billing/billed, but "fee" never matches "coffee".
    # A few terms ("late") must match exactly so "latest" does not count.
    if term in EXACT_TERMS:
        return re.compile(rf"(?<![a-z]){re.escape(term)}(?![a-z])")
    return re.compile(rf"(?<![a-z]){re.escape(term)}[a-z]*(?![a-z])")


_TERM_CACHE: dict[str, re.Pattern[str]] = {}


def _count_term(text_low: str, term: str) -> int:
    pattern = _TERM_CACHE.get(term)
    if pattern is None:
        pattern = _TERM_CACHE[term] = _term_pattern(term)
    return len(pattern.findall(text_low))


def _contains_any(text: str, terms: tuple[str, ...]) -> bool:
    low = text.lower()
    return any(_count_term(low, term) for term in terms)


def topic_hits(text: str) -> dict[str, float]:
    low = text.lower()
    hits: dict[str, float] = {}
    for topic, keywords in TOPIC_KEYWORDS.items():
        count = sum(_count_term(low, kw) for kw in keywords)
        if count:
            hits[topic] = float(count)
    return hits


def top_topics(texts: list[str], limit: int = 3) -> list[str]:
    totals: dict[str, float] = {}
    for text in texts:
        for topic, count in topic_hits(text).items():
            totals[topic] = totals.get(topic, 0.0) + count
    if not totals:
        return ["general"]
    ranked = sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))
    return [topic for topic, _ in ranked[:limit]]


def segment_topic(text: str) -> str:
    hits = topic_hits(text)
    if not hits:
        return "general"
    return sorted(hits.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def talk_ratio(turns: list[Turn]) -> float:
    agent_chars = sum(len(t.text) for t in turns if t.speaker == "agent")
    total = sum(len(t.text) for t in turns if t.speaker in ("agent", "customer"))
    return round(agent_chars / total, 3) if total else 0.0


def extract_action_items(turns: list[Turn], limit: int = 5) -> list[str]:
    items: list[str] = []
    for turn in turns:
        if turn.speaker != "agent":
            continue
        for sentence in SENTENCE_RE.findall(turn.text):
            candidate = " ".join(sentence.split())
            if not candidate:
                continue
            low = candidate.lower()
            if any(pattern in low for pattern in ACTION_PATTERNS) and candidate not in items:
                items.append(candidate[:300])
    return items[:limit]


def _segment_flags(speaker: str, text: str, score: float) -> list[str]:
    flags: list[str] = []
    is_customer = speaker == "customer"
    if is_customer and score <= 0 and _contains_any(text, CHURN_TERMS):
        flags.append("churn_risk")
    if _contains_any(text, ESCALATION_TERMS):
        flags.append("escalation")
    if is_customer and _contains_any(text, CALLBACK_TERMS):
        flags.append("callback_requested")
    return flags


class HeuristicAnalyzer:
    name = "heuristic"

    def analyze(self, turns: list[Turn], context: dict) -> AnalysisOutcome:
        segments: list[SegmentInsight] = []
        for idx, turn in enumerate(turns):
            score = score_text(turn.text)
            segments.append(
                SegmentInsight(
                    idx=idx,
                    sentiment=score,
                    label=label_for(score),
                    topic=segment_topic(turn.text),
                    flags=_segment_flags(turn.speaker, turn.text, score),
                )
            )

        customer_scores = [
            s.sentiment for s, t in zip(segments, turns, strict=True) if t.speaker == "customer"
        ]
        pool = customer_scores or [s.sentiment for s in segments]
        overall = round(sum(pool) / len(pool), 3) if pool else 0.0
        overall_label = label_for(overall)

        topics = top_topics([t.text for t in turns])
        action_items = extract_action_items(turns)
        ratio = talk_ratio(turns)

        flags: list[str] = []
        for seg in segments:
            for flag in seg.flags:
                if flag not in flags:
                    flags.append(flag)
        if overall <= -0.2 and not action_items and "unresolved" not in flags:
            flags.append("unresolved")

        channel = context.get("channel") or "voice"
        who = context.get("customer") or "The customer"
        verb = "called" if channel == "voice" else "contacted support via chat"
        summary = (
            f"{who} {verb} about {', '.join(topics[:3])}. "
            f"Tone: {overall_label} ({overall:+.2f}). "
            f"{len(turns)} turns, agent talk {ratio:.0%}. "
            + (
                f"Next step: {action_items[0]}"
                if action_items
                else "No explicit follow-up captured."
            )
        )

        return AnalysisOutcome(
            summary=summary,
            overall_sentiment=overall,
            talk_ratio_agent=ratio,
            topics=topics,
            action_items=action_items,
            flags=flags,
            segments=segments,
            analyzer=self.name,
        )
