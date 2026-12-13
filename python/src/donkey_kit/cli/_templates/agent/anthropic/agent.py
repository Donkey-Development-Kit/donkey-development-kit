"""A governed Anthropic SDK agent: one tool, one model call.

Every model call goes through ``donkey.anthropic``, so the gateway's policies
reach this agent and a refusal comes back as a typed error, not a generic one.

* ``build(donkey)`` returns the agent. ``donkey test --agent agent:build`` and
  the tests in ``test_agent.py`` drive it.
* ``handle`` is the A2A entry point. ``donkey dev agent:handle`` serves it.
* ``lookup_order`` is the one tool. ``donkey scan`` finds it and the agent
  without importing this file.
"""

from __future__ import annotations

import logging
import os

from anthropic import APIStatusError, AsyncAnthropic
from anthropic.types import Message

from donkey_kit import Donkey
from donkey_kit.a2a import A2ATask
from donkey_kit.core.errors import classify
from donkey_kit.core.telemetry import current_correlation_id

logger = logging.getLogger("agent")


@Donkey.tool(server="starter-mcp")
def lookup_order(order_id: str) -> dict[str, str]:
    """Look up an order by its ID. A stand-in: replace it with your own tool."""
    return {"order_id": order_id, "status": "shipped"}


class StarterAgent:
    """What the conformance harness drives: an awaitable ``run(text)``."""

    def __init__(self, client: AsyncAnthropic, model: str) -> None:
        self._client = client
        self._model = model

    async def run(self, text: str) -> Message:
        # The run's correlation id reaches this line without being passed in;
        # logging it ties your logs to the gateway's and the spans'.
        logger.info("answering", extra={"correlation_id": current_correlation_id()})
        order = lookup_order("A-1001")
        try:
            return await self._client.messages.create(
                model=self._model,
                max_tokens=256,
                system=f"You answer questions about an order, briefly. Order data: {order}",
                messages=[{"role": "user", "content": text}],
            )
        except APIStatusError as exc:
            # The gateway's refusal rides on the SDK's error; classify() types it,
            # so the caller sees PIIDetected or BudgetExceeded, not APIStatusError.
            raise classify(exc.response) from exc


def build(donkey: Donkey) -> StarterAgent:
    """Take the governed ``AsyncAnthropic`` from ``donkey`` and return the agent."""
    return StarterAgent(
        donkey.anthropic.client(), os.environ.get("AGENT_MODEL", "claude-haiku-4-5-20251001")
    )


def _reply(message: Message) -> str:
    """The reply's text blocks, joined. Other block types are skipped."""
    return " ".join(block.text for block in message.content if block.type == "text")


@Donkey.agent(name="starter-agent", skills=["answer"])
async def handle(task: A2ATask) -> str:
    """Answer a question about an order."""
    with Donkey.from_env() as donkey:
        message = await build(donkey).run(task.input)
    return _reply(message)
