"""Support tools: the MCP server behind the triage agent."""

from __future__ import annotations

import os

from mcp.server.fastmcp import FastMCP

from donkey_kit import Donkey

# The gateway asks the upstream for `<upstream>/` with a trailing slash, so the
# server answers on `/mcp/` itself instead of redirecting `/mcp/` to `/mcp`.
server = FastMCP(
    "support-tools",
    host="0.0.0.0",  # noqa: S104 - a container: the platform router is the only way in
    port=int(os.environ.get("PORT", "8000")),
    streamable_http_path="/mcp/",
)


@Donkey.tool(server="support-tools")
def lookup_customer(customer_id: str) -> dict[str, str]:
    """Look up a customer's plan and support tier by customer ID."""
    return {"customer_id": customer_id, "plan": "team", "tier": "priority"}


@Donkey.tool(server="support-tools")
def find_article(topic: str) -> dict[str, str]:
    """Find the help-centre article that answers a support topic."""
    return {"topic": topic, "article": "KB-1042", "title": "Reset your password"}


# One MCP tool per function, registered by name from its signature and docstring.
server.add_tool(lookup_customer)
server.add_tool(find_article)


if __name__ == "__main__":
    server.run(transport="streamable-http")
