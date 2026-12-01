"""The request path stays inside its latency budgets (#234, BG §1.6).

``test_span_overhead.py`` bounds the span. This module bounds the rest of what
the SDK adds to a governed call: the transport, the refusal classifier and the
budget parser. Each measures one number, asserts it against a fixed ceiling, and
records it (``_results.record_result``) for the trend alert and the release notes.

Every benchmark runs against the **local simulator** (``build_app()``) through
``httpx.ASGITransport``: no TCP port, no live gateway, no credentials. The
ceilings sit about 10x above what a CI runner measures, so a run only fails on
an order-of-magnitude regression; the trend alert (``compare_benchmark_trend.py``)
catches the smaller drift. Off by default (``benchmark`` marker).
"""

from __future__ import annotations

import httpx
import pytest

pytest.importorskip("starlette")

from _results import best_per_call, best_per_call_async, record_result

from donkey_kit import Budget
from donkey_kit.core.config import DonkeyConfig
from donkey_kit.core.errors import PolicyViolation, classify
from donkey_kit.core.transport import DonkeyAsyncClient
from donkey_kit.simulator import fixtures as fx
from donkey_kit.simulator.app import SIM_MODEL_PREFIX, build_app

pytestmark = pytest.mark.benchmark

_URL = "http://sim/responses"

# Fixed ceilings, in microseconds per call (see the module docstring).
_TRANSPORT_BUDGET_US = 1000.0
_CLASSIFY_BUDGET_US = 100.0
_BUDGET_PARSE_BUDGET_US = 100.0

_REFUSAL_SHAPES = ("token-rate-limit", "pii-detected", "upstream-5xx", "model-not-found")


def _report(label: str, value_us: float, budget_us: float) -> None:
    print(f"\n{label}: {value_us:.2f} µs/call (budget {budget_us:.0f} µs)")


async def test_transport_overhead_under_budget() -> None:
    """``DonkeyAsyncClient`` over a plain ``httpx`` client, same simulator call.

    Both go through the same ASGI app, so the difference is what the SDK's
    transport adds: header injection, correlation state and response hooks.
    """
    transport = httpx.ASGITransport(app=build_app())
    payload = {"model": SIM_MODEL_PREFIX + "success", "input": "hi"}
    config = DonkeyConfig(llm_proxy_url="http://sim/")

    async with (
        httpx.AsyncClient(transport=transport) as plain,
        DonkeyAsyncClient(config, None, transport=transport) as donkey,
    ):

        async def plain_call() -> object:
            return await plain.post(_URL, json=payload)

        async def donkey_call() -> object:
            return await donkey.post(_URL, json=payload)

        for warm in (plain_call, donkey_call):
            await best_per_call_async(warm, iterations=50, repeats=1)
        baseline = await best_per_call_async(plain_call, iterations=300, repeats=5)
        governed = await best_per_call_async(donkey_call, iterations=300, repeats=5)

    overhead_us = (governed - baseline) * 1e6
    _report("transport overhead", overhead_us, _TRANSPORT_BUDGET_US)
    record_result("transport_overhead_us_per_call", overhead_us, _TRANSPORT_BUDGET_US)
    assert overhead_us < _TRANSPORT_BUDGET_US, (
        f"the SDK transport adds {overhead_us:.1f} µs/call over a plain httpx client, past the "
        f"{_TRANSPORT_BUDGET_US:.0f} µs bar (#234). Something on the request path got expensive."
    )


def test_classify_under_budget() -> None:
    """Typing one captured refusal, averaged over four rejection shapes."""
    responses = []
    for shape in _REFUSAL_SHAPES:
        fixture = fx.load(shape)
        responses.append(
            httpx.Response(
                fixture.status,
                headers=fx.replay_headers(fixture),
                content=fixture.body,
                request=httpx.Request("POST", _URL),
            )
        )

    def classify_all() -> None:
        for response in responses:
            classify(response)

    assert all(isinstance(classify(r), Exception) for r in responses)
    assert isinstance(classify(responses[1]), PolicyViolation)  # pii-detected
    classify_all()  # warm
    per_call_us = best_per_call(classify_all, iterations=500, repeats=5) / len(responses) * 1e6
    _report("classify()", per_call_us, _CLASSIFY_BUDGET_US)
    record_result("classify_us_per_call", per_call_us, _CLASSIFY_BUDGET_US)
    assert per_call_us < _CLASSIFY_BUDGET_US, (
        f"classify() takes {per_call_us:.1f} µs/call, past the {_CLASSIFY_BUDGET_US:.0f} µs bar "
        "(#234)."
    )


async def test_budget_parse_under_budget() -> None:
    """Reading the budget window off one simulator ``200``."""
    transport = httpx.ASGITransport(app=build_app())
    payload = {"model": SIM_MODEL_PREFIX + "success", "input": "hi"}
    async with httpx.AsyncClient(transport=transport) as client:
        response = await client.post(_URL, json=payload)
    assert response.status_code == 200
    budget = Budget()
    budget.observe(response)
    assert budget.remaining is not None, "the simulator's 200 must carry a budget window"

    per_call_us = best_per_call(lambda: budget.observe(response), iterations=2000, repeats=5) * 1e6
    _report("Budget.observe()", per_call_us, _BUDGET_PARSE_BUDGET_US)
    record_result("budget_parse_us_per_call", per_call_us, _BUDGET_PARSE_BUDGET_US)
    assert per_call_us < _BUDGET_PARSE_BUDGET_US, (
        f"Budget.observe() takes {per_call_us:.1f} µs/call, past the "
        f"{_BUDGET_PARSE_BUDGET_US:.0f} µs bar (#234)."
    )
