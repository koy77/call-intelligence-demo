#!/usr/bin/env python3
"""Generate the deterministic sample conversations committed under data/sample_calls/."""

from __future__ import annotations

import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sample_calls"

AGENTS = ["Olena K.", "Dmytro S.", "Marta H.", "Ihor V."]
CUSTOMERS = [
    "Andriy M.",
    "Iryna P.",
    "Serhiy B.",
    "Natalia V.",
    "Oksana T.",
    "Petro L.",
    "Yuliya R.",
    "Mykola D.",
]

TEMPLATES: dict[str, list[tuple[str, str]]] = {
    "billing": [
        ("agent", "Thank you for calling NovaPay support, my name is {agent}. How can I help you today?"),
        ("customer", "Hello. I was charged twice for my November invoice and I am really frustrated about it."),
        ("agent", "I am sorry about that. Let me check your account and the last two payments right now."),
        ("customer", "I want a refund for the duplicate charge today. Otherwise I will cancel my subscription."),
        ("agent", "I will send you a corrected invoice today and I will escalate the refund to our billing team."),
        ("customer", "Okay, thank you. Please call me back when the refund is done."),
    ],
    "technical": [
        ("agent", "Good morning, support team, {agent} speaking. What can I help you with?"),
        ("customer", "Hi, the mobile app crashes every time I try to log in with my new password."),
        ("agent", "Let me check the latest error reports for your account. Is the app updated to the latest version?"),
        ("customer", "Yes, I installed the update this morning but the login is still broken."),
        ("agent", "I will send you a reset link and a short setup guide right now. Could you try signing in again?"),
        ("customer", "It works now, thank you so much. Great support, I really appreciate it."),
    ],
    "delivery": [
        ("agent", "Hello, this is {agent} from the delivery desk. How can I help?"),
        ("customer", "My package is two weeks late and the tracking page has not changed since Monday."),
        ("agent", "I am sorry for the delay. Let me check the courier tracking and the local shipment status."),
        ("customer", "The delivery was promised last week. I am disappointed, this is the second delay."),
        ("agent", "I will arrange a replacement shipment today and I will follow up with the courier for you."),
        ("customer", "Alright, thank you. Please call me back when the package is shipped."),
    ],
    "cancellation": [
        ("agent", "Hi, thank you for calling. You mentioned you want to close your account?"),
        ("customer", "Yes. The last delivery arrived damaged and the support was useless. I want to cancel."),
        ("agent", "I understand how frustrating that is. Let me check the shipment and see what compensation we can offer."),
        ("customer", "I am disappointed and I want to cancel. I will switch to a competitor unless this is fixed today."),
        ("agent", "I will arrange a free replacement delivery today and I will escalate the complaint to my manager for a discount."),
        ("customer", "Fine, but please call me back when the replacement is shipped."),
    ],
    "pricing": [
        ("agent", "Thanks for contacting sales, this is {agent}. Are you looking at a plan for your team?"),
        ("customer", "Hi. I need the price for the team plan and whether there is a discount for annual billing."),
        ("agent", "The team plan is on our pricing page. Let me prepare a quote with the annual discount for you."),
        ("customer", "Thanks, that would help. The monthly plan looked quite expensive for a small team."),
        ("agent", "I will send the quote by email today and I will include a comparison of the tiers for you."),
        ("customer", "Great, thank you. I will review the quote with my partner."),
    ],
    "onboarding": [
        ("agent", "Welcome to the onboarding session. Today I will help you set up your workspace."),
        ("customer", "Thank you. I managed to install the desktop app and configure my profile, but I cannot activate the team plan."),
        ("agent", "Let me look at your workspace settings. I will send you an activation link for the team plan."),
        ("customer", "Great, the activation link works. Everything is set up and the dashboard looks good."),
        ("agent", "Perfect. I will follow up by email with a getting started tutorial and a checklist for your team."),
        ("customer", "Sounds good, thank you for the help."),
    ],
    "refund": [
        ("agent", "Hello, this is {agent}. I understand you are calling about a refund?"),
        ("customer", "Yes, I returned the order last week but the payment has not been refunded yet."),
        ("agent", "Let me check the return details and the payment status in our billing system."),
        ("customer", "Thank you. I am a bit annoyed because nobody informed me about the delay."),
        ("agent", "I will confirm the refund with the payment team today and I will send you a receipt by email."),
        ("customer", "Perfect, thank you for resolving this so quickly."),
    ],
    "complaint": [
        ("agent", "Hello, this is {agent}. How can I help?"),
        ("customer", "The last three invoices were wrong and nobody answered my emails. This is unacceptable."),
        ("agent", "I am very sorry about this experience. Let me review the invoices and the email history right now."),
        ("customer", "I want to speak to your supervisor if this is not fixed today. I am really angry."),
        ("agent", "I will escalate this to my manager immediately and I will send the corrected invoices within the hour."),
        ("customer", "Okay. I will wait for your manager to call me back today."),
    ],
}


def make_turn_list(key: str, index: int, agent: str, customer: str, rng: random.Random) -> list[dict]:
    turns = []
    for speaker, text in TEMPLATES[key]:
        turns.append({"speaker": speaker, "text": text.format(agent=agent, customer=customer)})
    if key in ("billing", "technical", "delivery", "onboarding"):
        extra = {
            "billing": ("agent", "Just to confirm the reference number for your case is {ref}."),
            "technical": ("agent", "The support ticket number for this issue is {ref}."),
            "delivery": ("agent", "Your new tracking number starts with {ref}."),
            "onboarding": ("agent", "Your onboarding checklist number is {ref}."),
        }[key]
        turns.insert(-1, {"speaker": extra[0], "text": extra[1].format(ref=f"REF-{index:04d}-{rng.randint(100, 999)}")})
    return turns


def main() -> None:
    rng = random.Random(20261219)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("sample-*.json"):
        old.unlink()
    keys = list(TEMPLATES)
    total = 24
    for index in range(total):
        key = keys[index % len(keys)]
        agent = AGENTS[index % len(AGENTS)]
        customer = CUSTOMERS[(index * 3) % len(CUSTOMERS)]
        channel = "chat" if index % 6 == 5 else "voice"
        payload = {
            "external_id": f"sample-{index + 1:03d}",
            "channel": channel,
            "agent": agent,
            "customer": customer,
            "language": "en",
            "turns": make_turn_list(key, index + 1, agent, customer, rng),
        }
        path = OUT / f"sample-{index + 1:03d}-{key}.json"
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {total} samples to {OUT}")


if __name__ == "__main__":
    main()
