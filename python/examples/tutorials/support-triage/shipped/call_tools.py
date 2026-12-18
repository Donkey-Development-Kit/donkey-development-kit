"""Call the support tools through the gateway, as the triage agent does."""

from __future__ import annotations

import asyncio
import os
from typing import Any

from donkey_kit import Donkey, GovernanceCriteria


async def lookup(
    donkey: Donkey, customer_id: str, *, gateway: str = "", server: str = ""
) -> list[dict[str, Any]]:
    """Bind the support tools and look one customer up.

    `discover()` lists every governed MCP server in the org. Naming the gateway and
    the server keeps the agent to the one it needs, so another team's server (one
    that wants its own credential) is never listed.
    """
    criteria = GovernanceCriteria(require_gateways=[gateway]) if gateway else True
    tools = await donkey.tools.discover(governed=criteria)
    if server:
        tools = tools.filter(servers=[server])
    bound = {tool.name: tool for tool in await tools.langgraph()}
    print("bound", sorted(bound))
    reply: list[dict[str, Any]] = await bound["lookup_customer"].ainvoke(
        {"customer_id": customer_id}
    )
    return reply


async def main() -> None:
    group = os.environ["ANYPOINT_ORG_ID"]
    async with Donkey.from_env() as donkey:
        reply = await lookup(
            donkey,
            "C-1001",
            gateway=os.environ["TRIAGE_GATEWAY"],
            server=f"{group}/support-tools-demo/1.0.0",
        )
        print("lookup_customer", reply)


if __name__ == "__main__":
    asyncio.run(main())
