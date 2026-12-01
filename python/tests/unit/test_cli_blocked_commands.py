"""The CLI's command set after the legacy quarantine (#730, ADR 0008 in docs/adr/).

Ten commands are visible: ``init``, ``doctor``, ``mock``, ``dev``, ``test``, ``scan``
(#217), ``publish`` (#218, unhidden by #1260, ``test_cli_publish.py``), ``verify``
(#1352, ``test_cli_verify.py``), ``expose`` and ``preflight`` (#226, #1279,
``test_cli_expose.py``). One is hidden: ``status`` (BG §2.5), which is
verification-blocked and exits 3 with a ``blocked on verification`` message (§0.3). The
refused provisioning control plane's commands were removed, so typer rejects
them as unknown (exit 2), not as blocked (exit 3).
"""

from __future__ import annotations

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
        "publish",
        "verify",
        "expose",
        "preflight",
    }


def test_hidden_commands_are_the_blocked_platform_ones() -> None:
    commands = typer.main.get_command(app).commands
    hidden = {name for name, command in commands.items() if command.hidden}

    assert hidden == {"status"}


def test_status_is_honestly_blocked() -> None:
    result = runner.invoke(app, ["status"])

    assert result.exit_code == 3
    assert "blocked on verification:" in result.output
    assert "docs.donkey-kit.dev/reference/unsupported-boundary" in result.output


@pytest.mark.parametrize("command", ["plan", "apply", "drift", "lint", "generate", "validate"])
def test_removed_control_plane_commands_are_unknown(command: str) -> None:
    result = runner.invoke(app, [command])

    assert result.exit_code == 2
    assert "blocked on verification" not in result.output
