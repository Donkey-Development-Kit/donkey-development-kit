"""``donkey test``: run the conformance suite against your agent (BG §1.5)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys

import typer

from ._app import app

__all__ = ["test"]


@app.command(context_settings={"allow_extra_args": True, "ignore_unknown_options": True})
def test(
    ctx: typer.Context,
    agent: str | None = typer.Option(
        None,
        "--agent",
        metavar="MODULE:FACTORY",
        help="Import path to your agent factory, e.g. my.pkg:make_agent.",
    ),
) -> None:
    """Run the conformance suite against your agent.

    A front end to `pytest --donkey-conformance`. `--agent MODULE:FACTORY`
    becomes the plugin's `--donkey-agent`, any trailing pytest arguments pass
    straight through, and pytest's exit code is this command's, so it drops into
    CI unchanged. Needs the \\[test] extra; without pytest, it prints the install
    command and exits 1.
    """
    if importlib.util.find_spec("pytest") is None:
        typer.secho(
            "donkey test needs the [test] extra. Install it with:\n"
            '    pip install "donkey-kit[test]"',
            fg="yellow",
            err=True,
        )
        raise typer.Exit(1)

    argv = [sys.executable, "-m", "pytest", "--donkey-conformance"]
    if agent:
        argv += ["--donkey-agent", agent]
    argv += list(ctx.args)

    # The command is this interpreter running pytest; the extra arguments are the user's
    # own, typed on their own command line, and no shell is involved.
    completed = subprocess.run(argv, check=False)  # noqa: S603
    raise typer.Exit(completed.returncode)
