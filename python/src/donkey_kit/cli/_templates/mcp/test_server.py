"""Offline checks. No gateway, no credentials, no network.

``mcp.Client(server)`` connects to the server in memory, so the test lists and
calls the tool over the real MCP protocol without opening a port.
"""

from __future__ import annotations

import asyncio
from typing import Any

from mcp import Client

from server import lookup_order, server


def test_lookup_order_returns_a_status() -> None:
    assert lookup_order("A-1")["status"] == "shipped"


def test_the_server_lists_and_calls_its_tool() -> None:
    async def round_trip() -> tuple[list[str], bool, Any]:
        async with Client(server) as client:
            listed = await client.list_tools()
            result = await client.call_tool("lookup_order", {"order_id": "A-1001"})
        return [tool.name for tool in listed.tools], result.is_error, result.structured_content

    names, is_error, content = asyncio.run(round_trip())
    assert names == ["lookup_order"]
    assert not is_error
    assert content == {"order_id": "A-1001", "status": "shipped"}
