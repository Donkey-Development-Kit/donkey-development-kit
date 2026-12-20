"""Order Tools: the tool functions of the A2D "Order Tools" MCP design.

Each function is declared as a tool of the `order-tools` server with the DDK tool
decorator, so `donkey scan` finds it without running this file. The design's mock
scenarios answered before there was any logic; the bodies below are the logic.
"""

from __future__ import annotations

from donkey_kit import Donkey

# Fake data: three orders, as the design's mock scenarios used.
ORDERS: dict[str, dict[str, str]] = {
    "A-1001": {"status": "shipped", "carrier": "Parcelway", "eta": "2026-12-03"},
    "A-1002": {"status": "processing", "carrier": "Parcelway", "eta": "2026-12-09"},
    "A-1003": {"status": "delivered", "carrier": "Northbound", "eta": "2026-11-28"},
}


@Donkey.tool(server="order-tools")
def lookup_order(order_id: str) -> dict[str, str]:
    """Look up an order's status, carrier and delivery date by order ID."""
    order = ORDERS.get(order_id)
    if order is None:
        return {"order_id": order_id, "status": "unknown"}
    return {"order_id": order_id, **order}


@Donkey.tool(server="order-tools")
def list_orders(status: str) -> list[str]:
    """List the IDs of the orders that have a given status."""
    return sorted(oid for oid, order in ORDERS.items() if order["status"] == status)
