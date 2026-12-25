"""Order support agent: discovers the governed Order Tools server and handles its refusals."""

from __future__ import annotations

import asyncio
import logging
import os
import re
from collections.abc import Sequence
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages

from donkey_kit import Donkey, PIIDetected, ToolNotInProfile
from donkey_kit.core.telemetry import current_correlation_id
from donkey_kit.integrations.langgraph import typed_refusals

logger = logging.getLogger("order_agent")

ORDER_ID = re.compile(r"\b[A-Z]-\d{4}\b")
HAND_OFF = "I cannot look that order up, so a person will follow up."


class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    order: dict[str, Any] | None
    refusal: str | None


class OrderAgent:
    def __init__(self, graph: Runnable[Any, Any]) -> None:
        self._graph = graph

    async def run(self, text: str) -> dict[str, Any]:
        """Return the reply, and the typed refusal's name when the tool call was refused."""
        state: dict[str, Any] = await self._graph.ainvoke(
            {"messages": [HumanMessage(text)], "order": None, "refusal": None}
        )
        reply = state["messages"][-1].content
        return {"reply": reply, "refusal": state["refusal"], "order": state["order"]}


def build(donkey: Donkey, tools: Sequence[BaseTool] = ()) -> OrderAgent:
    """Build the agent. `tools` are the bound tools from `donkey.tools.discover()`.

    With no tools it drafts from the model alone, which is the shape `donkey test` runs.
    """
    model = donkey.langgraph.chat_model(os.environ.get("ORDER_MODEL", "gpt-4o"))
    by_name = {tool.name: tool for tool in tools}

    async def lookup(state: State) -> dict[str, Any]:
        logger.info("run: %s", current_correlation_id())
        match = ORDER_ID.search(str(state["messages"][-1].content))
        if match is None or "lookup_order" not in by_name:
            return {}
        try:
            with typed_refusals():
                result = await by_name["lookup_order"].ainvoke({"order_id": match.group()})
        except (PIIDetected, ToolNotInProfile) as refused:
            return {"refusal": type(refused).__name__}
        return {"order": {"result": result}}

    async def draft(state: State) -> dict[str, Any]:
        facts = state["order"]["result"] if state["order"] else "no order details"
        prompt = [*state["messages"], HumanMessage(f"Order details: {facts}. Reply in one line.")]
        with typed_refusals():
            reply = await model.ainvoke(prompt)
        return {"messages": [reply]}

    async def hand_off(state: State) -> dict[str, Any]:
        return {"messages": [AIMessage(HAND_OFF)]}

    def route(state: State) -> str:
        return "hand_off" if state["refusal"] else "draft"

    graph = StateGraph(State)
    graph.add_node("lookup", lookup)
    graph.add_node("draft", draft)
    graph.add_node("hand_off", hand_off)
    graph.set_entry_point("lookup")
    graph.add_conditional_edges("lookup", route, {"draft": "draft", "hand_off": "hand_off"})
    graph.add_edge("draft", END)
    graph.add_edge("hand_off", END)
    return OrderAgent(graph.compile())


async def answer(donkey: Donkey, question: str, *, server: str = "") -> dict[str, Any]:
    """Discover the governed tools, bind the ones this agent needs and answer one question."""
    tools = await donkey.tools.discover()
    if server:
        tools = tools.filter(servers=[server])
    bound = await tools.langgraph()
    print("bound", sorted(tool.name for tool in bound))
    return await build(donkey, bound).run(question)


async def main() -> None:
    async with Donkey.from_env() as donkey:
        result = await answer(
            donkey,
            "Where is order A-1001?",
            server=f"{os.environ['ANYPOINT_ORG_ID']}/order-tools/1.0.0",
        )
        print(result["reply"])


if __name__ == "__main__":
    asyncio.run(main())
