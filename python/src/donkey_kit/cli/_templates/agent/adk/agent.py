"""A governed Google ADK agent: one tool, one model call.

Every model call goes through ``donkey.adk``, so the gateway's policies reach
this agent and a refusal comes back as a typed error, not a generic one.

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

from google.adk.agents import LlmAgent
from google.adk.runners import InMemoryRunner
from google.genai import types

from donkey_kit import Donkey, typed_refusals
from donkey_kit.a2a import A2ATask
from donkey_kit.core.telemetry import current_correlation_id

logger = logging.getLogger("agent")

_APP_NAME = "starter"
_USER_ID = "user"


@Donkey.tool(server="starter-mcp")
def lookup_order(order_id: str) -> dict[str, str]:
    """Look up an order by its ID. A stand-in: replace it with your own tool."""
    return {"order_id": order_id, "status": "shipped"}


def _typed_refusal(
    callback_context: object,  # noqa: ARG001 - ADK callback protocol
    llm_request: object,  # noqa: ARG001 - ADK callback protocol
    error: Exception,
) -> None:
    """ADK's ``on_model_error_callback``: raise a gateway refusal as its typed
    error (PIIDetected, BudgetExceeded, ...). ADK's runner would otherwise
    re-raise a generic error and drop the cause. Any other error passes through."""
    typed = typed_refusals().resolve(error)
    if typed is not None:
        raise typed from error


def _instruction(_ctx: object) -> str:
    """Resolved on every turn."""
    order = lookup_order("A-1001")
    return f"You answer questions about an order, briefly. Order data: {order}"


class StarterAgent:
    """What the conformance harness drives: an awaitable ``run(text)``."""

    def __init__(self, runner: InMemoryRunner) -> None:
        self._runner = runner

    async def run(self, text: str) -> Any:  # noqa: ANN401 - ADK's final event
        # The run's correlation id reaches this code without being passed in;
        # logging it ties your logs to the gateway's and the spans'.
        logger.info("answering", extra={"correlation_id": current_correlation_id()})
        session = await self._runner.session_service.create_session(
            app_name=_APP_NAME, user_id=_USER_ID
        )
        message = types.Content(role="user", parts=[types.Part(text=text)])
        last_event = None
        async for event in self._runner.run_async(
            user_id=_USER_ID, session_id=session.id, new_message=message
        ):
            last_event = event
        return last_event


def build(donkey: Donkey) -> StarterAgent:
    """Hand the governed model to an ``LlmAgent`` and return the agent."""
    agent = LlmAgent(
        name=_APP_NAME,
        model=donkey.adk.model(os.environ.get("AGENT_MODEL", "gpt-4o")),
        instruction=_instruction,
        on_model_error_callback=_typed_refusal,
    )
    return StarterAgent(InMemoryRunner(agent=agent, app_name=_APP_NAME))


@Donkey.agent(name="starter-agent", skills=["answer"])
async def handle(task: A2ATask) -> str:
    """Answer a question about an order."""
    with Donkey.from_env() as donkey:
        event = await build(donkey).run(task.input)
    parts = getattr(getattr(event, "content", None), "parts", None) or []
    return " ".join(str(p.text) for p in parts if getattr(p, "text", None)).strip()
