"""LLM analyzer: OpenAI-compatible chat completions with a strict JSON contract.

The model is asked for one JSON object; anything that does not validate against
the pydantic contract gets exactly one repair attempt and then fails, so the
pipeline can fall back to the deterministic analyzer and record why.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.analysis.heuristic import HeuristicAnalyzer, label_for
from app.analysis.prompts import REPAIR_PROMPT, SYSTEM_PROMPT, user_prompt
from app.analysis.types import AnalysisFailed, AnalysisOutcome, SegmentInsight, Turn

_SLUG_RE = re.compile(r"[^a-z0-9_]+")
FLAG_WHITELIST = frozenset({"churn_risk", "escalation", "callback_requested", "unresolved"})


class _LLMSegment(BaseModel):
    idx: int = Field(ge=0)
    sentiment: float = Field(ge=-1, le=1)
    topic: str = "general"
    flags: list[str] = Field(default_factory=list)


class _LLMPayload(BaseModel):
    summary: str = Field(min_length=10, max_length=3000)
    overall_sentiment: float = Field(ge=-1, le=1)
    topics: list[str] = Field(default_factory=list)
    action_items: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    segments: list[_LLMSegment] = Field(default_factory=list)


def _extract_json(text: str) -> Any:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start >= 0 and end > start:
        return json.loads(cleaned[start : end + 1])
    raise ValueError("no JSON object found in model output")


def _clean_slug(value: Any, fallback: str = "") -> str:
    slug = _SLUG_RE.sub("_", str(value or "").strip().lower()).strip("_")[:32]
    return slug or fallback


def _clean_flags(values: Any) -> list[str]:
    out: list[str] = []
    for value in values or []:
        flag = _clean_slug(value)
        if flag in FLAG_WHITELIST and flag not in out:
            out.append(flag)
    return out


class LLMAnalyzer:
    name = "llm"

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_s: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        max_chars: int = 24000,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout_s = timeout_s
        self._transport = transport
        self.max_chars = max_chars
        self._heuristic = HeuristicAnalyzer()

    # -- transport ---------------------------------------------------------

    def _chat(self, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            with httpx.Client(timeout=self.timeout_s, transport=self._transport) as client:
                response = client.post(
                    f"{self.base_url}/chat/completions", json=payload, headers=headers
                )
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPError as exc:
            raise AnalysisFailed(f"llm_unreachable: {exc}") from exc
        except ValueError as exc:
            raise AnalysisFailed(f"llm_bad_response: {exc}") from exc
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AnalysisFailed("llm_bad_response: missing choices[0].message.content") from exc
        if not isinstance(content, str) or not content.strip():
            raise AnalysisFailed("llm_empty_output")
        return content

    # -- analysis ----------------------------------------------------------

    def _parse(self, content: str) -> _LLMPayload:
        return _LLMPayload.model_validate(_extract_json(content))

    def analyze(self, turns: list[Turn], context: dict) -> AnalysisOutcome:
        if not turns:
            raise AnalysisFailed("no_turns")
        transcript = "\n".join(f"[{i}] {t.speaker}: {t.text}" for i, t in enumerate(turns))
        if len(transcript) > self.max_chars:
            transcript = transcript[: self.max_chars] + "\n[transcript truncated]"
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt(transcript)},
        ]
        content = self._chat(messages)
        try:
            payload = self._parse(content)
        except (ValueError, ValidationError) as first_error:
            messages += [
                {"role": "assistant", "content": content[:4000]},
                {"role": "user", "content": REPAIR_PROMPT.format(error=str(first_error)[:500])},
            ]
            content = self._chat(messages)
            try:
                payload = self._parse(content)
            except (ValueError, ValidationError) as second_error:
                raise AnalysisFailed(f"llm_invalid_output: {second_error}") from second_error
        return self._to_outcome(payload, turns, context)

    def _to_outcome(
        self, payload: _LLMPayload, turns: list[Turn], context: dict
    ) -> AnalysisOutcome:
        base = self._heuristic.analyze(turns, context)

        by_idx: dict[int, _LLMSegment] = {}
        for seg in payload.segments:
            if 0 <= seg.idx < len(turns) and seg.idx not in by_idx:
                by_idx[seg.idx] = seg

        segments: list[SegmentInsight] = []
        for idx in range(len(turns)):
            seg = by_idx.get(idx)
            if seg is None:
                segments.append(base.segments[idx])
                continue
            score = round(max(-1.0, min(1.0, seg.sentiment)), 3)
            segments.append(
                SegmentInsight(
                    idx=idx,
                    sentiment=score,
                    label=label_for(score),
                    topic=_clean_slug(seg.topic, "general"),
                    flags=_clean_flags(seg.flags),
                )
            )

        topics: list[str] = []
        for topic in payload.topics:
            cleaned = _clean_slug(topic)
            if cleaned and cleaned not in topics:
                topics.append(cleaned)
        topics = topics[:5] or base.topics

        action_items: list[str] = []
        for item in payload.action_items:
            text = " ".join(str(item).split())[:300]
            if text and text not in action_items:
                action_items.append(text)
        action_items = action_items[:5]

        flags: list[str] = []
        for flag in [*base.flags, *_clean_flags(payload.flags)]:
            if flag not in flags:
                flags.append(flag)

        return AnalysisOutcome(
            summary=" ".join(str(payload.summary).split())[:2000],
            overall_sentiment=round(max(-1.0, min(1.0, payload.overall_sentiment)), 3),
            talk_ratio_agent=base.talk_ratio_agent,
            topics=topics,
            action_items=action_items,
            flags=flags,
            segments=segments,
            analyzer=self.name,
        )
