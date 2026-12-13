"""A governed MCP server: one tool, served by the official MCP SDK.

The server is the MCP SDK's own ``MCPServer`` (mcp 2.x, FastMCP's 2.x name).
The Donkey Development Kit adds no server API of its own: governance comes
from putting this server behind a gateway with ``donkey expose``.

* ``lookup_order`` is the one tool. ``@Donkey.tool(server="starter-mcp")``
  only records it, so ``donkey scan`` finds the tool and the ``starter-mcp``
  server without importing this file. Keep the ``server=`` ID and the
  ``MCPServer`` name the same.
* ``python server.py`` serves it over streamable HTTP at
  ``http://127.0.0.1:8000/mcp``.
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from donkey_kit import Donkey

server = MCPServer("starter-mcp")


@server.tool()
@Donkey.tool(server="starter-mcp")
def lookup_order(order_id: str) -> dict[str, str]:
    """Look up an order by its ID. A stand-in: replace it with your own tool."""
    return {"order_id": order_id, "status": "shipped"}


if __name__ == "__main__":
    server.run(transport="streamable-http")
