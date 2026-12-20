"""Offline checks of the Order Tools server: in memory, over the real MCP protocol."""

from __future__ import annotations

import asyncio
from typing import Any

from implementation import lookup_order
from server import server

from donkey_kit import registered_tools


def test_the_server_lists_and_calls_its_tools() -> None:
    async def round_trip() -> tuple[list[str], Any]:
        listed = await server.list_tools()
        _, structured = await server.call_tool("lookup_order", {"order_id": "A-1001"})
        return sorted(tool.name for tool in listed), structured

    names, content = asyncio.run(round_trip())
    assert names == ["list_orders", "lookup_order"]
    assert content == {
        "order_id": "A-1001",
        "status": "shipped",
        "carrier": "Parcelway",
        "eta": "2026-12-03",
    }


def test_an_unknown_order_says_so() -> None:
    assert lookup_order("Z-9999") == {"order_id": "Z-9999", "status": "unknown"}


def test_the_tools_are_registered_with_ddk() -> None:
    names = {spec.name for spec in registered_tools()}
    assert {"lookup_order", "list_orders"} <= names
