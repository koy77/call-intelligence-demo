BILLING_TURNS = [
    {
        "speaker": "agent",
        "text": "Thank you for calling NovaPay support, my name is Olena. How can I help you today?",
    },
    {
        "speaker": "customer",
        "text": "Hello. I was charged twice for my November invoice and I am really frustrated about it.",
    },
    {
        "speaker": "agent",
        "text": "I am sorry about that. Let me check your account and the last two payments right now.",
    },
    {
        "speaker": "customer",
        "text": "I want a refund for the duplicate charge today. Otherwise I will cancel my subscription.",
    },
    {
        "speaker": "agent",
        "text": "I will send you a corrected invoice today and I will escalate the refund to our billing team.",
    },
    {
        "speaker": "customer",
        "text": "Okay, thank you. Please call me back when the refund is done.",
    },
]

BILLING_TRANSCRIPT = "\n".join(f"{t['speaker'].title()}: {t['text']}" for t in BILLING_TURNS)
