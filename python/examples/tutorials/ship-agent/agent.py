"""Support triage: the agent you already have, marked so `donkey scan` can find it.

Nothing here is specific to shipping. `@Donkey.agent` and `@Donkey.tool` only record a
name, skills and a docstring, and change nothing about how the functions run.
"""

from __future__ import annotations

import os

from donkey_kit import Donkey


@Donkey.tool(server="support-tools")
def lookup_customer(customer_id: str) -> dict[str, str]:
    """Look up a customer's plan and support tier by customer ID."""
    return {"customer_id": customer_id, "plan": "team", "tier": "priority"}


@Donkey.agent(name="support-triage", skills=["triage"])
async def triage(donkey: Donkey, ticket: str) -> str:
    """Triage a support ticket and draft a one-line reply for a human to send."""
    customer = lookup_customer("C-1001")
    reply = await donkey.openai().chat.completions.create(
        model=os.environ.get("TRIAGE_MODEL", "gpt-4o"),
        messages=[
            {"role": "system", "content": f"You triage support tickets. Customer: {customer}."},
            {"role": "user", "content": f"Draft a one-line reply to: {ticket}"},
        ],
    )
    return reply.choices[0].message.content or ""
