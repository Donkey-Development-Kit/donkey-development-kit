"""The support-triage agent, callable by other agents over A2A (BG §2.9)."""

from __future__ import annotations

from donkey_kit import A2AResult, A2ATask, Donkey

donkey = Donkey()

TICKETS = (
    "The mobile app crashes when I tap Export on the reports screen.",
    "I was charged twice for my October subscription, can you refund one?",
    "How do I invite a teammate to my workspace?",
    "The password-reset email never arrives; I checked spam.",
    "Please update my account: my SSN is 123-45-6789.",
)

# Keyword rules stand in for the model: the tutorial is about the call between
# agents, so the triage itself stays deterministic and offline.
RULES = (
    ("billing", "high", ("charged", "refund", "invoice")),
    ("bug", "high", ("crash", "error", "broken")),
    ("account", "normal", ("password", "invite", "account")),
)


def triage(ticket: str) -> tuple[str, str]:
    lowered = ticket.lower()
    for category, priority, words in RULES:
        if any(word in lowered for word in words):
            return category, priority
    return "other", "normal"


@donkey.agent(name="support-triage", skills=["triage", "draft-reply"])
async def handle(task: A2ATask) -> A2AResult:
    """Triages a support ticket and drafts a one-line reply."""
    category, priority = triage(task.input)
    return A2AResult(
        text=f"{category}/{priority}: thanks, an agent will reply shortly",
        data={"category": category, "priority": priority},
    )


if __name__ == "__main__":
    donkey.serve(handle)
