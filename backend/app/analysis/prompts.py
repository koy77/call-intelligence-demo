"""Prompt for the LLM analyzer. Kept in one place so it is easy to diff and test."""

SYSTEM_PROMPT = """You are a speech-analytics engine for a contact centre.
You receive a numbered transcript of one customer conversation and return ONE JSON object.

Return exactly this shape:
{
  "summary": "2-3 sentences: why the customer contacted, what happened, how it ended",
  "overall_sentiment": number between -1 (very negative) and 1 (very positive),
  "topics": ["billing", "refund"],            // 1-5 lowercase snake_case topics
  "action_items": ["what the agent promised to do"],  // 0-5 strings
  "flags": ["churn_risk"],                    // subset of: churn_risk, escalation, callback_requested, unresolved
  "segments": [
    {"idx": 0, "sentiment": 0.2, "topic": "billing", "flags": []}
    // one entry per transcript line, using the [idx] from the input
  ]
}

Rules:
- sentiment: -1..1; negative <= -0.2, positive >= 0.2, otherwise neutral (0).
- topics describe the subject of the call, not the mood.
- churn_risk: customer threatens to cancel, switch or leave.
- escalation: someone asks for a manager/supervisor or mentions a complaint/legal action.
- unresolved: the customer's issue is not solved and nothing concrete was promised.
- Base every field on the transcript. Do not invent facts. No markdown, JSON only.
"""

REPAIR_PROMPT = (
    "Your previous reply was not valid for the required schema: {error}. "
    "Reply again with ONLY the corrected JSON object, no code fences, no commentary."
)


def user_prompt(transcript: str) -> str:
    return f"Transcript:\n{transcript}\n\nReturn the JSON object now."
