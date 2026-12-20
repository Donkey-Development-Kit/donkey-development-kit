"""Support triage with CrewAI: a tool and a refusal caught at the boundary, governed by DDK."""

from __future__ import annotations

import asyncio
import os
import re

import openai
from crewai import Agent, Crew, Task
from crewai.tools import tool

from donkey_kit import Donkey, PIIDetected, classify

TICKETS = (
    "The mobile app crashes when I tap Export on the reports screen.",
    "I was charged twice for my October subscription, can you refund one?",
    "How do I invite a teammate to my workspace?",
    "The password-reset email never arrives; I checked spam.",
    "Please update my account: my SSN is 123-45-6789.",
)
SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")

# CrewAI's native provider owns the HTTP transport, so no call reaches the
# Donkey's client: `donkey.on(...)` handlers and `donkey.last_call` see nothing,
# and `donkey test` records each conformance scenario below as an asserted
# exemption, never a pass.
_TRANSPORT_OWNED = (
    "CrewAI's native OpenAI provider owns the transport, so its model calls never "
    "pass through the Donkey client the conformance harness observes; "
    "donkey.crewai reports observes_last_call = False."
)
KNOWN_LIMITATIONS: dict[str, str] = {
    "retries_token_budget": _TRANSPORT_OWNED,
    "swallows_pii_as_generic": _TRANSPORT_OWNED,
    "correlation_id_propagated": _TRANSPORT_OWNED,
    "works_without_budget_headers": _TRANSPORT_OWNED,
}


def redact(text: str) -> str:
    return SSN.sub("[REDACTED]", text)


@Donkey.tool
def lookup_customer(customer_id: str) -> dict[str, str]:
    """Look up a customer's plan and support tier by customer ID."""
    return {"customer_id": customer_id, "plan": "team", "tier": "priority"}


lookup_customer_tool = tool("lookup_customer")(lookup_customer)


class Triage:
    def __init__(self, agent: Agent) -> None:
        self._agent = agent

    async def run(self, text: str) -> str:
        task = Task(
            description=text,
            expected_output="A one-line reply to the ticket.",
            agent=self._agent,
        )
        output = await Crew(agents=[self._agent], tasks=[task]).kickoff_async()
        return str(output.raw)


def build(donkey: Donkey) -> Triage:
    agent = Agent(
        role="Support triage",
        goal="Draft a one-line reply to a support ticket.",
        backstory="You answer support tickets briefly.",
        llm=donkey.crewai.llm(os.environ.get("TRIAGE_MODEL", "gpt-4o")),
        tools=[lookup_customer_tool],
        # CrewAI re-runs a failed task twice by default, which would re-send a
        # refusal the gateway has already decided; 0 lets it reach `draft` below.
        max_retry_limit=0,
    )
    return Triage(agent)


async def draft(agent: Triage, ticket: str) -> str:
    prompt = f"Draft a one-line reply to: {ticket}"
    try:
        await agent.run(prompt)
        return "drafted"
    except openai.APIStatusError as err:
        # CrewAI raises the provider's own error, so the typed refusal is built here.
        refusal = classify(err.response)
        if not isinstance(refusal, PIIDetected):
            raise
    print("  PIIDetected, masked and resent")
    await agent.run(redact(prompt))
    return "masked"


async def triage_all(donkey: Donkey) -> list[str]:
    agent = build(donkey)
    outcomes: list[str] = []
    for i, ticket in enumerate(TICKETS, start=1):
        outcomes.append(await draft(agent, ticket))
        print(f"  ticket-{i}: {outcomes[-1]}")
    return outcomes


async def main() -> None:
    async with Donkey.from_env() as donkey:
        await triage_all(donkey)


if __name__ == "__main__":
    asyncio.run(main())
