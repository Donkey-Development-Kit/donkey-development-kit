"""Support triage: the one small agent the governed CI pipeline checks and publishes."""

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

logger = logging.getLogger("triage")


@Donkey.tool(server="support-tools")
def lookup_customer(customer_id: str) -> dict[str, str]:
    """Look up a customer's plan and support tier by customer ID."""
    return {"customer_id": customer_id, "plan": "team", "tier": "priority"}


class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


class Triage:
    """What the conformance harness drives: an awaitable ``run(text)``."""

    def __init__(self, graph: Runnable[Any, Any]) -> None:
        self._graph = graph

    async def run(self, text: str) -> dict[str, Any]:
        result: dict[str, Any] = await self._graph.ainvoke({"messages": [HumanMessage(text)]})
        return result


def build(donkey: Donkey) -> Triage:
    model = donkey.langgraph.chat_model(os.environ.get("TRIAGE_MODEL", "gpt-4o"))

    async def draft(state: State) -> dict[str, Any]:
        logger.info("run: %s", current_correlation_id())
        customer = lookup_customer("C-1001")
        prompt = [*state["messages"], HumanMessage(f"Customer: {customer}")]
        with typed_refusals():
            reply = await model.ainvoke(prompt)
        return {"messages": [reply]}

    graph = StateGraph(State)
    graph.add_node("draft", draft)
    graph.set_entry_point("draft")
    graph.add_edge("draft", END)
    return Triage(graph.compile())


@Donkey.agent(name="support-triage", skills=["triage"])
async def handle(task: A2ATask) -> str:
    """Draft a one-line reply to a support ticket."""
    with Donkey.from_env() as donkey:
        result = await build(donkey).run(task.input)
    content = result["messages"][-1].content
    return content if isinstance(content, str) else str(content)
