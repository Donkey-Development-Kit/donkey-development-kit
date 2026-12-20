"""
Implementation of the A2A agent "Order Support Agent".
handle_message answers from a small order table (fake data) in place of the A2D mock scenarios.

Skills advertised in the agent card:
  - Order status: Tell a customer where their order is.
"""

import re
from typing import Any

# Fake orders: the scaffold answered "A-1001" from the A2D mock scenario; now the logic is ours.
ORDERS = {
    "A-1001": "Order A-1001 shipped on Monday and arrives on Thursday.",
    "A-1002": "Order A-1002 is being packed and ships tomorrow.",
}

_ORDER_ID = re.compile(r"\b[A-Z]-\d{4}\b")


def handle_message(user_text: str) -> dict[str, Any]:
    """Answer to an incoming message (its first text part).

    Return {"state": "completed" | "working" | "input-required" | "failed" | ..., "text": "..."}
    or {"state": ..., "task": {...}} with a full A2A Task (its artifacts are sent back).
    """
    match = _ORDER_ID.search(user_text)
    if match is None:
        return {"state": "input-required", "text": "Which order? Send its number, like A-1001."}
    status = ORDERS.get(match.group())
    if status is None:
        return {"state": "completed", "text": f"I can't find order {match.group()}."}
    return {"state": "completed", "text": status}
