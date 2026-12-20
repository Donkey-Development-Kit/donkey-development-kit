"""Support triage with the OpenAI Agents SDK: a tool, a refusal handler and spans, under DDK."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any

from agents import Agent, RunConfig, RunContextWrapper, Runner, RunResult

from donkey_kit import Donkey, PIIDetected, typed_refusals
from donkey_kit.core import RefusalContext
from donkey_kit.core.telemetry import current_correlation_id
from donkey_kit.integrations.openai_agents import function_tool

logger = logging.getLogger("triage")

TICKETS = (
    "The mobile app crashes when I tap Export on the reports screen.",
    "I was charged twice for my October subscription, can you refund one?",
    "How do I invite a teammate to my workspace?",
    "The password-reset email never arrives; I checked spam.",
    "Please update my account: my SSN is 123-45-6789.",
)
SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


def redact(body: dict[str, Any]) -> dict[str, Any]:
    masked: dict[str, Any] = json.loads(SSN.sub("[REDACTED]", json.dumps(body)))
    return masked


@Donkey.tool
def lookup_customer(customer_id: str) -> dict[str, str]:
    """Look up a customer's plan and support tier by customer ID."""
    return {"customer_id": customer_id, "plan": "team", "tier": "priority"}


# Tracing off: the Agents SDK's default exporter posts to OpenAI, not the proxy.
_RUN_CONFIG = RunConfig(tracing_disabled=True)


def _instructions(_ctx: RunContextWrapper[Any], _agent: Agent[Any]) -> str:
    logger.info("run: %s", current_correlation_id())
    return "You draft one-line replies to customer support tickets."


class Triage:
    def __init__(self, agent: Agent[Any]) -> None:
        self._agent = agent

    async def run(self, text: str) -> RunResult:
        async with typed_refusals():
            return await Runner.run(self._agent, text, run_config=_RUN_CONFIG)


def build(donkey: Donkey) -> Triage:
    agent: Agent[Any] = Agent(
        name="triage",
        instructions=_instructions,
        model=donkey.openai_agents.model(os.environ.get("TRIAGE_MODEL", "gpt-4o")),
        tools=[function_tool(lookup_customer)],
    )
    return Triage(agent)


async def triage_all(donkey: Donkey) -> list[str]:
    masked: list[str] = []

    def mask_and_resend(ctx: RefusalContext) -> None:
        masked.append(current_correlation_id() or "")
        print(f"  {masked[-1]}: PIIDetected, masked and resent")
        ctx.resend(json=redact(ctx.body or {}))

    donkey.on(PIIDetected).call(mask_and_resend)
    agent = build(donkey)
    outcomes: list[str] = []
    for i, ticket in enumerate(TICKETS, start=1):
        run_id = f"ticket-{i}"
        async with donkey.run(id=run_id):
            try:
                await agent.run(f"Draft a one-line reply to: {ticket}")
                outcomes.append("masked" if run_id in masked else "drafted")
            except PIIDetected:
                outcomes.append("blocked")
        print(f"  {run_id}: {outcomes[-1]}")
    return outcomes


async def main() -> None:
    logging.basicConfig(format="  %(message)s")
    logger.setLevel(logging.INFO)
    async with Donkey.from_env() as donkey:
        await triage_all(donkey)
        print("budget remaining:", donkey.budget.remaining, "tokens")


if __name__ == "__main__":
    asyncio.run(main())
