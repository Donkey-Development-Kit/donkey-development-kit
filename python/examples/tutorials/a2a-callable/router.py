"""A second agent that routes tickets by calling the support-triage agent."""

from __future__ import annotations

import asyncio

from a2a.types import Message, Part, Role, SendMessageRequest, SendMessageResponse

from donkey_kit import Donkey, TokenBudgetExceeded
from donkey_kit.experimental import ToolInvocationError

# The triage agent's Exchange reference. On a real org this resolves through
# Agent Registry to the gateway URL `donkey expose` printed.
TRIAGE_REF = "acme/support-triage/1.0.0"


def reply_text(response: SendMessageResponse) -> str:
    """The text of the completed task's artifacts, or of a direct message."""
    if response.WhichOneof("payload") == "task":
        parts = [part for artifact in response.task.artifacts for part in artifact.parts]
    else:
        parts = list(response.message.parts)
    return " ".join(part.text for part in parts if part.text)


async def route(donkey: Donkey, tickets: tuple[str, ...], ref: str = TRIAGE_REF) -> list[str]:
    """Send each ticket to the triage agent and report what happened to it."""
    outcomes: list[str] = []
    for i, ticket in enumerate(tickets, start=1):
        request = SendMessageRequest(
            message=Message(
                message_id=f"ticket-{i}", role=Role.ROLE_USER, parts=[Part(text=ticket)]
            )
        )
        try:
            response = await donkey.a2a.send(ref, request)
            outcomes.append(f"routed {reply_text(response).split(':')[0]}")
        except TokenBudgetExceeded:
            outcomes.append("deferred")
        except ToolInvocationError:
            outcomes.append("held")
        print(f"  ticket-{i}: {outcomes[-1]}")
    return outcomes


async def main() -> None:
    from triage_agent import TICKETS

    async with Donkey.from_env() as donkey:
        await route(donkey, TICKETS)


if __name__ == "__main__":
    asyncio.run(main())
