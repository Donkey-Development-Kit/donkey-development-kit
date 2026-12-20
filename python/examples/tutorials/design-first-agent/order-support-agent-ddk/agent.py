"""A2A agent "Order Support Agent" scaffolded from A2D with DDK, the Donkey Development Kit (donkey-kit).

DDK serves the agent on the official a2a-sdk: agent card at /.well-known/agent-card.json, JSON-RPC at /
(A2A v1.0). Every task runs governed: the caller's X-Correlation-Id is bound to the task, and LLM calls
through donkey.llm.client() go through the MuleSoft Agent Fabric LLM proxy with budget, identity and
telemetry. The agent logic is in implementation.py.

Docs: https://docs.donkey-kit.dev/a2a
"""
import os

import uvicorn
from donkey_kit import A2AResult, A2ATask, Donkey
from donkey_kit.a2a import build_app

import implementation

PORT = int(os.environ.get("PORT", "8083"))
PUBLIC_URL = os.environ.get("PUBLIC_URL", f"http://127.0.0.1:{PORT}/")

# Donkey() reads .donkey-kit.toml / environment; it needs no configuration to serve locally.
donkey = Donkey()


@donkey.agent(name="order-support-agent", skills=["order-status"])
async def handle(task: A2ATask) -> A2AResult:
    """Answers customer questions about their orders."""
    r = implementation.handle_message(task.input)
    if r.get("task"):
        # A full A2A task from the scenario: its text artifacts and data parts.
        texts, data = [], None
        for a in r["task"].get("artifacts") or []:
            for p in a.get("parts") or []:
                if isinstance(p.get("text"), str):
                    texts.append(p["text"])
                elif "data" in p and data is None:
                    data = p["data"]
        return A2AResult(text="\n".join(texts) or None, data=data)
    return A2AResult(text=r.get("text") or "")


app = build_app(handle, url=PUBLIC_URL, version="1.0.0", telemetry=os.environ.get("DONKEY_TELEMETRY", "0") == "1")

if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=PORT)
