"""The complexity ceiling in ``pyproject.toml`` rejects a new tangled function (#2091).

C901 is only a gate if a function over the ceiling fails it. These tests run ruff with
the project's own configuration over a function written to be just over, and just
under, the ceiling, so a change that raised ``max-complexity`` or dropped C901 from
``select`` fails here rather than silently loosening every later review.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

if sys.version_info >= (3, 11):
    import tomllib
else:  # 3.10 has no stdlib tomllib; the [core] dep ``tomli`` backfills it.
    import tomli as tomllib

_PYTHON_DIR = Path(__file__).resolve().parents[2]


def _branchy(branches: int) -> str:
    """A function with ``branches`` ifs, so McCabe complexity ``branches + 1``."""
    body = "\n".join(f"    if x == {i}:\n        return {i}" for i in range(branches))
    return f'def f(x: int) -> int:\n    """Branch on x."""\n{body}\n    return -1\n'


def _ceiling() -> int:
    config = tomllib.loads((_PYTHON_DIR / "pyproject.toml").read_text(encoding="utf-8"))
    return int(config["tool"]["ruff"]["lint"]["mccabe"]["max-complexity"])


def _flagged(source: str, filename: str) -> bool:
    """True when ruff reports C901 for ``source`` as if it lived at ``filename``."""
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--config",
            str(_PYTHON_DIR / "pyproject.toml"),
            "--select",
            "C901",
            "--stdin-filename",
            str(_PYTHON_DIR / filename),
            "-",
        ],
        input=source,
        capture_output=True,
        text=True,
        check=False,
    )
    return "C901" in done.stdout


_SRC_FILE = "src/donkey_kit/_probe.py"


def test_the_ceiling_is_the_ruff_default_and_c901_is_selected() -> None:
    config = tomllib.loads((_PYTHON_DIR / "pyproject.toml").read_text(encoding="utf-8"))

    assert _ceiling() == 10
    assert "C901" in config["tool"]["ruff"]["lint"]["select"]


def test_a_new_function_over_the_ceiling_fails_the_gate() -> None:
    # `ceiling` ifs make complexity ceiling + 1.
    assert _flagged(_branchy(_ceiling()), _SRC_FILE)


def test_a_function_at_the_ceiling_passes() -> None:
    assert not _flagged(_branchy(_ceiling() - 1), _SRC_FILE)


def test_the_baseline_noqa_is_how_an_old_function_stays_over_the_ceiling() -> None:
    source = _branchy(_ceiling()).replace(
        "def f(x: int) -> int:", "def f(x: int) -> int:  # noqa: C901"
    )

    assert not _flagged(source, _SRC_FILE)


@pytest.mark.parametrize("filename", ["tests/unit/_probe.py", "scripts/_probe.py"])
def test_tests_and_scripts_are_not_held_to_the_ceiling(filename: str) -> None:
    assert not _flagged(_branchy(_ceiling() + 5), filename)
