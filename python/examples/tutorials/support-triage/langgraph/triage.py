"""Support triage with LangGraph: a tool, a refusal handler and spans, governed by DDK."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage, HumanMessage
from langchain_core.runnables import Runnable
from langgraph.graph import StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from donkey_kit import Donkey, PIIDetected
from donkey_kit.core import RefusalContext
from donkey_kit.core.telemetry import current_correlation_id
from donkey_kit.integrations.langgraph import typed_refusals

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


class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


async def prepare(state: State) -> dict[str, Any]:
    logger.info("run: %s", current_correlation_id())
    return {}


class Triage:
    def __init__(self, graph: Runnable[Any, Any]) -> None:
        self._graph = graph

    async def run(self, text: str) -> dict[str, Any]:
        result: dict[str, Any] = await self._graph.ainvoke({"messages": [HumanMessage(text)]})
        return result


def build(donkey: Donkey) -> Triage:
    model = donkey.langgraph.chat_model(os.environ.get("TRIAGE_MODEL", "gpt-4o"))
    model_with_tools = model.bind_tools([lookup_customer])

    async def call_model(state: State) -> dict[str, Any]:
        with typed_refusals():
            reply = await model_with_tools.ainvoke(state["messages"])
        return {"messages": [reply]}

    graph = StateGraph(State)
    graph.add_node("prepare", prepare)
    graph.add_node("call_model", call_model)
    graph.add_node("tools", ToolNode([lookup_customer]))
    graph.set_entry_point("prepare")
    graph.add_edge("prepare", "call_model")
    graph.add_conditional_edges("call_model", tools_condition)
    graph.add_edge("tools", "call_model")
    return Triage(graph.compile())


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
