"""A governed OpenAI Agents SDK agent: one tool, one model call.

Every model call goes through ``donkey.openai_agents``, so the gateway's
policies reach this agent and a refusal comes back as a typed error, not a
generic one.

* ``build(donkey)`` returns the agent. ``donkey test --agent agent:build`` and
  the tests in ``test_agent.py`` drive it.
* ``handle`` is the A2A entry point. ``donkey dev agent:handle`` serves it.
* ``lookup_order`` is the one tool. ``donkey scan`` finds it and the agent
  without importing this file.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from agents import Agent, RunConfig, RunContextWrapper, Runner, RunResult

from donkey_kit import Donkey, typed_refusals
from donkey_kit.a2a import A2ATask
from donkey_kit.core.telemetry import current_correlation_id

logger = logging.getLogger("agent")

# The SDK's own tracing exporter posts to OpenAI, not to your gateway.
_RUN_CONFIG = RunConfig(tracing_disabled=True)


@Donkey.tool(server="starter-mcp")
def lookup_order(order_id: str) -> dict[str, str]:
    """Look up an order by its ID. A stand-in: replace it with your own tool."""
    return {"order_id": order_id, "status": "shipped"}


class StarterAgent:
    """What the conformance harness drives: an awaitable ``run(text)``."""

    def __init__(self, agent: Agent[Any]) -> None:
        self._agent = agent

    async def run(self, text: str) -> RunResult:
        # A proxy refusal raised here is typed (PIIDetected, BudgetExceeded, ...).
        async with typed_refusals():
            return await Runner.run(self._agent, text, run_config=_RUN_CONFIG)


def _instructions(_ctx: RunContextWrapper[Any], _agent: Agent[Any]) -> str:
    """Resolved on every turn. The run's correlation id reaches it without being
    passed in; logging it ties your logs to the gateway's and the spans'."""
    logger.info("answering", extra={"correlation_id": current_correlation_id()})
    order = lookup_order("A-1001")
    return f"You answer questions about an order. Order data: {order}"


def build(donkey: Donkey) -> StarterAgent:
    """Hand the governed model to an ``agents.Agent`` and return it."""
    agent: Agent[Any] = Agent(
        name="starter",
        instructions=_instructions,
        model=donkey.openai_agents.model(os.environ.get("AGENT_MODEL", "gpt-4o")),
    )
    return StarterAgent(agent)


@Donkey.agent(name="starter-agent", skills=["answer"])
async def handle(task: A2ATask) -> str:
    """Answer a question about an order."""
    with Donkey.from_env() as donkey:
        result = await build(donkey).run(task.input)
    return str(result.final_output)
