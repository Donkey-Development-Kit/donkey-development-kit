"""Support triage with the Anthropic SDK: a tool, a refusal handler and spans, governed by DDK."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any

from anthropic import APIStatusError, AsyncAnthropic
from anthropic.types import Message

from donkey_kit import Donkey, PIIDetected
from donkey_kit.core import RefusalContext
from donkey_kit.core.errors import classify
from donkey_kit.core.telemetry import current_correlation_id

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


# The Anthropic SDK takes a tool as a JSON schema, not a Python function, so the
# schema is written once here and bound to every call. Its description is the
# function's docstring, the same text DDK registered.
LOOKUP_CUSTOMER_TOOL: dict[str, Any] = {
    "name": "lookup_customer",
    "description": lookup_customer.__doc__,
    "input_schema": {
        "type": "object",
        "properties": {"customer_id": {"type": "string"}},
        "required": ["customer_id"],
    },
}


class Triage:
    def __init__(self, client: AsyncAnthropic, model: str) -> None:
        self._client = client
        self._model = model

    async def run(self, text: str) -> Message:
        """Send one ticket; run any tool the model asks for and send the result back."""
        logger.info("run: %s", current_correlation_id())
        messages: list[dict[str, Any]] = [{"role": "user", "content": text}]
        while True:
            try:
                reply = await self._client.messages.create(
                    model=self._model,
                    max_tokens=256,
                    tools=[LOOKUP_CUSTOMER_TOOL],
                    messages=messages,
                )
            except APIStatusError as exc:
                # The gateway's refusal rides on the SDK's error; classify() turns
                # it into the typed exception, so PIIDetected reaches the caller.
                raise classify(exc.response) from exc
            if reply.stop_reason != "tool_use":
                return reply
            messages.append({"role": "assistant", "content": reply.content})
            results = [
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(lookup_customer(**block.input)),
                }
                for block in reply.content
                if block.type == "tool_use"
            ]
            messages.append({"role": "user", "content": results})


def build(donkey: Donkey) -> Triage:
    model = os.environ.get("TRIAGE_MODEL", "claude-haiku-4-5-20251001")
    return Triage(donkey.anthropic.client(), model)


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
