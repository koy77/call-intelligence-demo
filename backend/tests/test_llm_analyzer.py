from __future__ import annotations

import json

import httpx
import pytest

from app.analysis.heuristic import HeuristicAnalyzer
from app.analysis.llm import LLMAnalyzer
from app.analysis.types import AnalysisFailed, Turn
from tests.samples import BILLING_TURNS

TURNS = [Turn(speaker=t["speaker"], text=t["text"]) for t in BILLING_TURNS]
CONTEXT = {"customer": "Andriy", "channel": "voice"}

VALID_PAYLOAD = {
    "summary": "Customer was double charged on the November invoice and asked for a refund. The agent promised a corrected invoice and escalated the refund.",
    "overall_sentiment": -0.25,
    "topics": ["Billing Issue", "refund"],
    "action_items": ["Send a corrected invoice today", "Escalate the refund to the billing team"],
    "flags": ["churn_risk", "not_a_real_flag"],
    "segments": [
        {"idx": 0, "sentiment": 0.4, "topic": "onboarding", "flags": []},
        {"idx": 1, "sentiment": -0.7, "topic": "billing", "flags": ["churn_risk"]},
        {"idx": 2, "sentiment": 0.1, "topic": "billing", "flags": []},
        {"idx": 3, "sentiment": -0.5, "topic": "refund", "flags": ["churn_risk"]},
        {"idx": 4, "sentiment": 0.3, "topic": "refund", "flags": []},
        {"idx": 5, "sentiment": 0.2, "topic": "refund", "flags": ["callback_requested"]},
    ],
}


def _mock_transport(replies: list[str | tuple[int, str]]) -> tuple[httpx.MockTransport, list[dict]]:
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(
            {
                "headers": dict(request.headers),
                "body": json.loads(request.content),
                "url": str(request.url),
            }
        )
        reply = replies.pop(0)
        if isinstance(reply, tuple):
            return httpx.Response(reply[0], json={"error": {"message": reply[1]}})
        return httpx.Response(200, json={"choices": [{"message": {"content": reply}}]})

    return httpx.MockTransport(handler), calls


def _analyzer(transport: httpx.MockTransport, api_key: str | None = "secret") -> LLMAnalyzer:
    return LLMAnalyzer(
        base_url="http://llm.test/v1",
        model="test-model",
        api_key=api_key,
        timeout_s=5,
        transport=transport,
    )


def test_llm_analyzer_parses_and_cleans_output():
    transport, calls = _mock_transport([json.dumps(VALID_PAYLOAD)])
    outcome = _analyzer(transport).analyze(TURNS, CONTEXT)

    assert outcome.analyzer == "llm"
    assert outcome.topics == ["billing_issue", "refund"]
    assert outcome.flags == ["churn_risk", "escalation", "callback_requested"]
    assert outcome.segments[1].label == "negative"
    assert outcome.segments[1].sentiment == -0.7
    assert outcome.talk_ratio_agent == HeuristicAnalyzer().analyze(TURNS, CONTEXT).talk_ratio_agent
    assert len(calls) == 1
    assert calls[0]["url"] == "http://llm.test/v1/chat/completions"
    assert calls[0]["headers"]["authorization"] == "Bearer secret"
    assert calls[0]["body"]["response_format"] == {"type": "json_object"}
    assert calls[0]["body"]["model"] == "test-model"


def test_llm_analyzer_fills_missing_segments_from_heuristic():
    payload = dict(VALID_PAYLOAD)
    payload["segments"] = VALID_PAYLOAD["segments"][:2]
    transport, _ = _mock_transport([json.dumps(payload)])
    outcome = _analyzer(transport).analyze(TURNS, CONTEXT)
    base = HeuristicAnalyzer().analyze(TURNS, CONTEXT)
    assert len(outcome.segments) == len(TURNS)
    assert outcome.segments[5].sentiment == base.segments[5].sentiment


def test_llm_analyzer_accepts_fenced_json():
    fenced = "```json\n" + json.dumps(VALID_PAYLOAD) + "\n```"
    transport, _ = _mock_transport([fenced])
    outcome = _analyzer(transport).analyze(TURNS, CONTEXT)
    assert outcome.summary.startswith("Customer was double charged")


def test_llm_analyzer_repairs_invalid_json_once():
    transport, calls = _mock_transport(["this is not json", json.dumps(VALID_PAYLOAD)])
    outcome = _analyzer(transport).analyze(TURNS, CONTEXT)
    assert outcome.analyzer == "llm"
    assert len(calls) == 2
    repair_messages = calls[1]["body"]["messages"]
    assert "not valid for the required schema" in repair_messages[-1]["content"]
    assert repair_messages[-2]["role"] == "assistant"


def test_llm_analyzer_fails_after_two_invalid_replies():
    transport, calls = _mock_transport(
        [json.dumps({"summary": "too short"}), json.dumps({"summary": "still broken"})]
    )
    with pytest.raises(AnalysisFailed, match="llm_invalid_output"):
        _analyzer(transport).analyze(TURNS, CONTEXT)
    assert len(calls) == 2


def test_llm_analyzer_reports_http_errors():
    transport, _ = _mock_transport([(500, "boom")])
    with pytest.raises(AnalysisFailed, match="llm_unreachable"):
        _analyzer(transport).analyze(TURNS, CONTEXT)


def test_llm_analyzer_omits_auth_header_without_key():
    transport, calls = _mock_transport([json.dumps(VALID_PAYLOAD)])
    _analyzer(transport, api_key=None).analyze(TURNS, CONTEXT)
    assert "authorization" not in calls[0]["headers"]


def test_llm_analyzer_rejects_empty_transcript():
    transport, calls = _mock_transport([])
    with pytest.raises(AnalysisFailed, match="no_turns"):
        _analyzer(transport).analyze([], CONTEXT)
    assert calls == []
