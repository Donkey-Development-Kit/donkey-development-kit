"""The customer-facing conformance suite runs green against a real Google ADK app
(BG §1.8, #1959).

The in-process customer harness (``donkey_kit.conformance``, #191) — the same one
a team runs against its own agent with
``pytest --donkey-conformance --donkey-agent=...`` — pointed at the shipped
example's ``build`` factory (``examples/adk/main.py``). It drives a real
``google.adk`` ``LlmAgent`` through ``InMemoryRunner.run_async`` (one governed
turn with the ``on_model_error_callback`` bridging proxy refusals to typed
errors), not a bare model call, so a green run here is the acceptance evidence
that ADK meets the bar of the third deep adapter (after LangGraph and the OpenAI
Agents SDK, #1164).

No docker and no network: the harness swaps a fixture transport onto the
``Donkey`` it builds the agent against, replaying the same captured refusal
bytes ``classify()`` is tested against. Skipped where the ``adk`` extra is absent
(CI sets ``DONKEY_CONTRACT_EXTRA=adk`` to turn that skip into a failure).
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
# means none is exempt. Neither is the internal-only approval_round_trip
# (tests/conformance/suite.py): the adapter maps it onto needs_approval (#213).
_EXPECTED_SCENARIOS = {
    "retries_token_budget",
    "swallows_pii_as_generic",
    "correlation_id_propagated",
    "works_without_budget_headers",
}


def _load_example_build() -> Any:
    """Import the shipped example's ``build`` factory by file path (examples are
    not an installed package), so conformance runs against the real example."""
    example = Path(__file__).resolve().parents[2] / "examples" / "adk" / "main.py"
    spec = importlib.util.spec_from_file_location("ddk_example_adk", example)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Registered before exec, the same as the real `--donkey-agent=module:build`
    # import path.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.build


def _adk_installed() -> bool:
    # find_spec on a dotted name imports the parent first, so it raises rather
    # than returning None when no `google` namespace package is installed at all.
    try:
        return importlib.util.find_spec("google.adk") is not None
    except ModuleNotFoundError:
        return False


async def test_adk_example_passes_conformance() -> None:
    if not _adk_installed():
        if os.environ.get("DONKEY_CONTRACT_EXTRA") == "adk":
            pytest.fail("google-adk is not installed but DONKEY_CONTRACT_EXTRA=adk")
        pytest.skip("google-adk is not installed (the adk extra)")
    build = _load_example_build()

    results = await run_conformance(build)

    by_name = {r.scenario: r for r in results}
    assert set(by_name) == _EXPECTED_SCENARIOS
    failures = [f"{r.scenario}: {r.detail}" for r in results if r.status != "pass"]
    assert not failures, "conformance scenarios did not pass:\n" + "\n".join(failures)
