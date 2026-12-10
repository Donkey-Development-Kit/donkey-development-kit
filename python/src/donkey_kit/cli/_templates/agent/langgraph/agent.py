"""A governed LangGraph agent: one tool, one model call.

Every model call goes through ``donkey.langgraph``, so the gateway's policies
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
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage, HumanMessage
from langchain_core.runnables import Runnable
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages

from donkey_kit import Donkey
from donkey_kit.a2a import A2ATask
from donkey_kit.core.telemetry import current_correlation_id
from donkey_kit.integrations.langgraph import typed_refusals

logger = logging.getLogger("agent")


@Donkey.tool(server="starter-mcp")
def lookup_order(order_id: str) -> dict[str, str]:
    """Look up an order by its ID. A stand-in: replace it with your own tool."""
    return {"order_id": order_id, "status": "shipped"}


class State(TypedDict):
    """The graph state. ``add_messages`` appends each turn to the list."""

    messages: Annotated[list[AnyMessage], add_messages]


class Agent:
    """What the conformance harness drives: an awaitable ``run(text)``."""

    # A `Runnable`, not `CompiledStateGraph[State]`: the compiled graph is only
    # generic from a later langgraph than this extra's floor.
    def __init__(self, graph: Runnable[Any, Any]) -> None:
        self._graph = graph

    async def run(self, text: str) -> dict[str, Any]:
        result: dict[str, Any] = await self._graph.ainvoke({"messages": [HumanMessage(text)]})
        return result


def build(donkey: Donkey) -> Agent:
    """Wire a one-node graph against ``donkey``'s governed transport."""
    model = donkey.langgraph.chat_model(os.environ.get("AGENT_MODEL", "gpt-4o"))

    async def answer(state: State) -> dict[str, Any]:
        # The run's correlation id reaches every node without being passed in the
        # state; logging it ties your logs to the gateway's and the spans'.
        logger.info("answering", extra={"correlation_id": current_correlation_id()})
        order = lookup_order("A-1001")
        prompt = [*state["messages"], HumanMessage(f"Order data: {order}")]
        # A proxy refusal raised here is typed (PIIDetected, BudgetExceeded, ...).
        with typed_refusals():
            reply = await model.ainvoke(prompt)
        return {"messages": [reply]}

    builder = StateGraph(State)
    builder.add_node("answer", answer)
    builder.set_entry_point("answer")
    builder.add_edge("answer", END)
    return Agent(builder.compile())


@Donkey.agent(name="starter-agent", skills=["answer"])
async def handle(task: A2ATask) -> str:
    """Answer a question about an order."""
    with Donkey.from_env() as donkey:
        result = await build(donkey).run(task.input)
    content = result["messages"][-1].content
    return content if isinstance(content, str) else str(content)
