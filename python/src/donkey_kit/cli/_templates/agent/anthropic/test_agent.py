"""Offline checks. No gateway, no credentials, no network.

``run_conformance`` builds the agent against a fixture transport, so the four
scenarios (retries, PII refusal, correlation id, missing budget headers) run
without any real call.
"""

from __future__ import annotations

import asyncio

from donkey_kit.conformance import run_conformance

from agent import build, lookup_order


def test_lookup_order_returns_a_status() -> None:
    assert lookup_order("A-1")["status"] == "shipped"


def test_agent_passes_conformance() -> None:
    results = asyncio.run(run_conformance(build))
    failures = [f"{r.scenario}: {r.detail}" for r in results if r.status != "pass"]
    assert not failures, "\n".join(failures)
