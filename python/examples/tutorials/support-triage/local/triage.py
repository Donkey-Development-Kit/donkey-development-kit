"""Support triage: a two-node LangGraph agent, governed by DDK."""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage, HumanMessage
from langchain_core.runnables import Runnable
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages

from donkey_kit import Donkey, PIIDetected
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

    async def call_model(state: State) -> dict[str, Any]:
        with typed_refusals():
            reply = await model.ainvoke(state["messages"])
        return {"messages": [reply]}

    graph = StateGraph(State)
    graph.add_node("prepare", prepare)
    graph.add_node("call_model", call_model)
    graph.set_entry_point("prepare")
    graph.add_edge("prepare", "call_model")
    graph.add_edge("call_model", END)
    return Triage(graph.compile())


async def triage_all(donkey: Donkey) -> list[str]:
    agent = build(donkey)
    outcomes: list[str] = []
    for i, ticket in enumerate(TICKETS, start=1):
        async with donkey.run(id=f"ticket-{i}"):
            try:
                await agent.run(f"Draft a one-line reply to: {ticket}")
                outcomes.append("drafted")
                print(f"  ticket {i}: drafted")
            except PIIDetected as refusal:
                outcomes.append("blocked")
                print(f"  ticket {i}: BLOCKED by policy, PIIDetected ({refusal.policy})")
    return outcomes


async def main() -> None:
    logging.basicConfig(format="  %(message)s")
    logger.setLevel(logging.INFO)
    async with Donkey.from_env() as donkey:
        await triage_all(donkey)
        print("budget remaining:", donkey.budget.remaining, "tokens")


if __name__ == "__main__":
    asyncio.run(main())
