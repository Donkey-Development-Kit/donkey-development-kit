"""A second agent that asks the Order Support Agent where an order is.

It calls the agent through ``donkey.a2a.send()`` and handles the gateway's refusal:
a refused message is reported, never retried with the same content.
"""

from __future__ import annotations

from a2a.types import Message, Part, Role, SendMessageRequest

from donkey_kit import Donkey, DonkeyError

ORDER_SUPPORT = "com.example/order-support-agent/1.0.0"


def ask(question: str, *, message_id: str) -> SendMessageRequest:
    return SendMessageRequest(
        message=Message(message_id=message_id, role=Role.ROLE_USER, parts=[Part(text=question)])
    )


async def where_is(donkey: Donkey, question: str, *, message_id: str) -> str:
    """The Order Support Agent's answer, or a plain line when the gateway refuses the call."""
    try:
        response = await donkey.a2a.send(ORDER_SUPPORT, ask(question, message_id=message_id))
    except DonkeyError as refused:
        return f"refused: {type(refused).__name__}"
    task = response.task
    return "".join(part.text for artifact in task.artifacts for part in artifact.parts)
