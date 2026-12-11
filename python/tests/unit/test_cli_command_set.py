"""The CLI's command set after the legacy quarantine (#730, ADR 0008 in docs/adr/).

Twelve commands are visible: ``init``, ``doctor``, ``mock``, ``dev``, ``test``, ``scan``
(#217), ``scaffold``, ``new`` (#2184, ``test_cli_new.py``, with the ``agent`` and
``mcp`` (#2194) sub-commands), ``publish`` (#218, unhidden by #1260,
``test_cli_publish.py``),
``verify`` (#1352, ``test_cli_verify.py``), ``expose`` and ``preflight`` (#226, #1279,
``test_cli_expose.py``). None is hidden: the verification-blocked ``status`` was
removed (#1962), because no reachability read behind it was ever verified. It and the
refused provisioning control plane's commands are unknown to typer, so they exit 2,
not 3.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from donkey_kit.cli import app

runner = CliRunner()


def test_visible_commands() -> None:
    commands = typer.main.get_command(app).commands
    visible = {name for name, command in commands.items() if not command.hidden}

    assert visible == {
        "init",
        "doctor",
        "mock",
        "dev",
        "test",
        "scan",
        "scaffold",
        "new",
        "publish",
        "verify",
        "expose",
        "preflight",
    }


def test_new_has_the_agent_and_mcp_starters() -> None:
    new = typer.main.get_command(app).commands["new"]

    assert set(new.commands) == {"agent", "mcp"}  # type: ignore[attr-defined]
    assert not [name for name, command in new.commands.items() if command.hidden]  # type: ignore[attr-defined]


def test_no_command_is_hidden() -> None:
    commands = typer.main.get_command(app).commands
    hidden = {name for name, command in commands.items() if command.hidden}

    assert hidden == set()


@pytest.mark.parametrize("page", ["quickstart.mdx", "feature-overview.mdx"])
def test_hand_written_command_lists_name_every_command(page: str) -> None:
    """The two hand-written command lists on the site can't drop or lag a command (#2191)."""
    text = (Path(__file__).parents[3] / "website" / "content" / page).read_text(encoding="utf-8")
    commands = typer.main.get_command(app).commands
    missing = [
        name
        for name, command in commands.items()
        if not command.hidden and not re.search(rf"`(donkey )?{name}[` ]", text)
    ]

    assert missing == []


@pytest.mark.parametrize(
    "command", ["status", "plan", "apply", "drift", "lint", "generate", "validate"]
)
def test_removed_commands_are_unknown(command: str) -> None:
    result = runner.invoke(app, [command])

    assert result.exit_code == 2
    assert "blocked on verification" not in result.output
