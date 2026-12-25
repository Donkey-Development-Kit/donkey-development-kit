"""The compile-only httpx cap on the agent_framework locks (#2080, ADR 0039).

`agent-framework-declarative` (>=1.4.1) requires `httpx<0.29` (#1858). An
uncapped lock resolve backtracks `agent-framework` to 1.19.0, which the #1880
downgrade guard refuses. The cap lives on exactly the five combos that install
`agent_framework`, in `scripts/compile_constraints.py` only. These checks hold
that: the cap stays on those combos, and `pyproject.toml` never gains an
httpx ceiling (ADR 0007 rule 2, §8.4).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_PYTHON_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_PYTHON_ROOT / "scripts"))
import compile_constraints as cc  # noqa: E402

_CAPPED = (
    "agent-framework-middleware",
    "adapter-contract-agent_framework",
    "agent-framework-demo",
    "starter-templates-agent_framework",
    "support-triage-agent-framework-tutorial",
)
_CAP = "httpx<0.29"


def _combo(name: str) -> cc.Combo:
    matches = [combo for combo in cc._COMBOS if combo.name == name]
    assert len(matches) == 1, f"expected one combo named {name!r}, found {len(matches)}"
    return matches[0]


@pytest.mark.parametrize("name", _CAPPED)
def test_agent_framework_combo_carries_httpx_cap(name: str) -> None:
    assert _CAP in _combo(name).requirements


def test_cap_is_on_exactly_the_agent_framework_combos() -> None:
    capped = {combo.name for combo in cc._COMBOS if _CAP in combo.requirements}
    assert capped == set(_CAPPED)


def test_pyproject_carries_no_httpx_ceiling() -> None:
    pyproject = (_PYTHON_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "httpx<" not in pyproject
    assert "httpx<=" not in pyproject


def test_pins_read_a_hashed_lock_and_a_downgrade_in_it_is_seen() -> None:
    """The hashed `release` lock (#2113) keeps `--check` and the downgrade guard working."""
    hashed = "arrow==1.4.0 \\\n    --hash=sha256:" + "a" * 64 + "\n"
    older = "arrow==1.3.0 \\\n    --hash=sha256:" + "b" * 64 + "\n"
    assert cc._pins(hashed) == {"arrow": "1.4.0"}
    assert cc.find_downgrades(hashed, older) == [("arrow", "1.4.0", "1.3.0")]
