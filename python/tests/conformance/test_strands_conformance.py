"""The customer-facing conformance suite runs green against a real Strands app
(BG §1.8, #1960).

The in-process customer harness (``donkey_kit.conformance``, #191) — the same one
a team runs against its own agent with
``pytest --donkey-conformance --donkey-agent=...`` — pointed at the shipped
example's ``build`` factory (``examples/strands/main.py``). It drives a real
``strands.Agent`` through ``Agent.invoke_async`` (one governed turn, the proxy
refusal mapped to a typed error), not a bare model call, so a green run here is
the acceptance evidence that Strands meets the bar of the fourth deep adapter
(after LangGraph, the OpenAI Agents SDK and Google ADK, #1164, #1959).

No docker and no network: the harness swaps a fixture transport onto the
``Donkey`` it builds the agent against, replaying the same captured refusal
bytes ``classify()`` is tested against. Skipped where the ``strands`` extra is
absent (CI sets ``DONKEY_CONTRACT_EXTRA=strands`` to turn that skip into a
failure).
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from typing import Any

import pytest

from donkey_kit.conformance import run_conformance

# The four public scenarios, all expected to pass: full-transport injection
# means none is exempt. The internal-only approval_round_trip is not among them
# (tests/conformance/suite.py).
_EXPECTED_SCENARIOS = {
    "retries_token_budget",
    "swallows_pii_as_generic",
    "correlation_id_propagated",
    "works_without_budget_headers",
}


def _load_example_build() -> Any:
    """Import the shipped example's ``build`` factory by file path (examples are
    not an installed package), so conformance runs against the real example."""
    example = Path(__file__).resolve().parents[2] / "examples" / "strands" / "main.py"
    spec = importlib.util.spec_from_file_location("ddk_example_strands", example)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Registered before exec, the same as the real `--donkey-agent=module:build`
    # import path.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.build


async def test_strands_example_passes_conformance() -> None:
    if importlib.util.find_spec("strands") is None:
        if os.environ.get("DONKEY_CONTRACT_EXTRA") == "strands":
            pytest.fail("strands-agents is not installed but DONKEY_CONTRACT_EXTRA=strands")
        pytest.skip("strands-agents is not installed (the strands extra)")
    build = _load_example_build()

    results = await run_conformance(build)

    by_name = {r.scenario: r for r in results}
    assert set(by_name) == _EXPECTED_SCENARIOS
    failures = [f"{r.scenario}: {r.detail}" for r in results if r.status != "pass"]
    assert not failures, "conformance scenarios did not pass:\n" + "\n".join(failures)
