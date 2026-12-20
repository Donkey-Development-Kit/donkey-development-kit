"""Support triage with Google ADK: a tool, a refusal handler and spans, governed by DDK."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.runners import InMemoryRunner
from google.genai import types

from donkey_kit import Donkey, PIIDetected, typed_refusals
from donkey_kit.core import RefusalContext
from donkey_kit.core.telemetry import current_correlation_id

logger = logging.getLogger("triage")

APP_NAME = "triage"
USER_ID = "support"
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


def raise_typed_refusal(
    callback_context: object,
    llm_request: object,
    error: Exception,
) -> None:
    """ADK's on_model_error_callback: re-raise a gateway refusal as its typed error."""
    typed = typed_refusals().resolve(error)
    if typed is not None:
        raise typed from error


class Triage:
    def __init__(self, runner: InMemoryRunner) -> None:
        self._runner = runner

    async def run(self, text: str) -> object:
        logger.info("run: %s", current_correlation_id())
        session = await self._runner.session_service.create_session(
            app_name=APP_NAME, user_id=USER_ID
        )
        message = types.Content(role="user", parts=[types.Part(text=text)])
        last_event = None
        async for event in self._runner.run_async(
            user_id=USER_ID, session_id=session.id, new_message=message
        ):
            last_event = event
        return last_event


def build(donkey: Donkey) -> Triage:
    agent = LlmAgent(
        name=APP_NAME,
        model=donkey.adk.model(os.environ.get("TRIAGE_MODEL", "gpt-4o")),
        instruction="Draft a one-line support reply. Look up the customer if an ID is given.",
        tools=[lookup_customer],
        on_model_error_callback=raise_typed_refusal,
    )
    return Triage(InMemoryRunner(agent=agent, app_name=APP_NAME))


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
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    logging.basicConfig(format="  %(message)s")
    logger.setLevel(logging.INFO)
    async with Donkey.from_env() as donkey:
        await triage_all(donkey)
        print("budget remaining:", donkey.budget.remaining, "tokens")


if __name__ == "__main__":
    asyncio.run(main())
