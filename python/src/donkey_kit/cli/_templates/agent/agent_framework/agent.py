"""A governed Microsoft Agent Framework agent: one tool, one model call.

Every model call goes through ``donkey.agent_framework``, so the gateway's
policies reach this agent and a refusal comes back as a typed error, not the
framework's generic ``ChatClientException``.

* ``build(donkey)`` returns the agent. ``donkey test --agent agent:build`` and
  the tests in ``test_agent.py`` drive it.
* ``handle`` is the A2A entry point. ``donkey dev agent:handle`` serves it.
* ``lookup_order`` is the one tool. ``donkey scan`` finds it and the agent
  without importing this file.
"""

from __future__ import annotations

import logging
import os

from agent_framework import Agent

from donkey_kit import Donkey
from donkey_kit.a2a import A2ATask
from donkey_kit.core.telemetry import current_correlation_id

logger = logging.getLogger("agent")


@Donkey.tool(server="starter-mcp")
def lookup_order(order_id: str) -> dict[str, str]:
    """Look up an order by its ID. A stand-in: replace it with your own tool."""
    return {"order_id": order_id, "status": "shipped"}


class StarterAgent:
    """What the conformance harness drives: an awaitable ``run(text)``."""

    def __init__(self, agent: Agent) -> None:
        self._agent = agent

    async def run(self, text: str) -> str:
        # The run's correlation id reaches this code without being passed in;
        # logging it ties your logs to the gateway's and the spans'.
        logger.info("answering", extra={"correlation_id": current_correlation_id()})
        response = await self._agent.run(text)
        return str(response.text)


def build(donkey: Donkey) -> StarterAgent:
    """Hand the governed chat client to an ``Agent`` and return it.
    ``policy_middleware()`` ends the run on a proxy refusal with the typed error
    (PIIDetected, BudgetExceeded, ...)."""
    order = lookup_order("A-1001")
    agent = Agent(
        client=donkey.agent_framework.chat_client(os.environ.get("AGENT_MODEL", "gpt-4o")),
        name="starter",
        instructions=f"You answer questions about an order, briefly. Order data: {order}",
        middleware=[donkey.agent_framework.policy_middleware()],
    )
    return StarterAgent(agent)


@Donkey.agent(name="starter-agent", skills=["answer"])
async def handle(task: A2ATask) -> str:
    """Answer a question about an order."""
    with Donkey.from_env() as donkey:
        return await build(donkey).run(task.input)
