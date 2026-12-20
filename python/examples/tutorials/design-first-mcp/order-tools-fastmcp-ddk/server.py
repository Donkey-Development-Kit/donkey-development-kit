"""The Order Tools MCP server: FastMCP serving the functions in implementation.py."""

from __future__ import annotations

import os

from implementation import list_orders, lookup_order
from mcp.server.fastmcp import FastMCP

# The gateway asks the upstream for `<upstream>/` with a trailing slash, so the
# server answers on `/mcp/` itself instead of redirecting `/mcp/` to `/mcp`.
server = FastMCP(
    "order-tools",
    host="127.0.0.1",
    port=int(os.environ.get("PORT", "8082")),
    streamable_http_path="/mcp/",
)

# One MCP tool per function, registered by name from its signature and docstring.
server.add_tool(lookup_order)
server.add_tool(list_orders)


if __name__ == "__main__":
    server.run(transport="streamable-http")
