"""``donkey new agent`` and ``donkey new mcp``: write a small, governed starter
project (#2184, epic #2183; #2194, epic #2193).

Every other command starts from code that already exists. ``new`` takes an empty
folder to a project the rest of the CLI accepts with no edits. For ``new agent``,
``donkey scan`` finds its agent and tool, ``donkey dev agent:handle`` serves it,
``donkey test --agent agent:build`` runs the conformance kit against the offline
simulator. For ``new mcp``, ``donkey scan`` finds its MCP server and tool, and
``donkey expose --dry-run`` plans putting the server behind a gateway once its
placeholders are filled in. The server is the official MCP SDK's own
``MCPServer`` (mcp 2.x): the SDK ships no MCP server API of its own (ADR 0042).

**Local files only.** The command never creates a remote resource, reads a
credential or opens a connection: ``donkey expose`` stays the one control-plane
write path (ADR 0015). Generating a project does not import the framework it
targets, so ``--help`` and a run need nothing beyond the ``[cli]`` extra.

``donkey new agent NAME --framework FW [--dir PATH] [--force] [--json]`` and
``donkey new mcp NAME [--dir PATH] [--force] [--json]`` write the starter into
``PATH/NAME`` (``PATH`` defaults to the current directory). The files come from
:mod:`._starter`, rendered deterministically. Then the declaration tables for
the services and tools are added to the project's
``.donkey-kit.toml`` by :func:`donkey_kit.registry.scaffold.build_scaffold`, the
same code ``donkey scaffold`` runs, and its offline readiness summary is
printed: what ``publish`` and ``expose`` still need. ``donkey scaffold`` itself
is unchanged.

Writes go through :mod:`._files`: nothing is written through a symlink, onto a
directory or onto a secret holder, and a file is published only once complete.
A target directory that holds anything is refused unless ``--force``; with
``--force`` files the starter provides are replaced and files it does not
provide are left alone, so ``--force`` is never a delete. The exceptions are a
``.gitignore``, which keeps the user's rules and gains the starter's missing
lines, and an authored ``.donkey-kit.toml``, which is kept. Every destination is
checked before the first write.

Exit codes, for both commands: 0 on success; 2 for a usage error (an invalid
NAME, a framework with no starter, a missing option); 1 for a refusal (an
unsafe or non-empty target, a write conflict, a starter that does not scan),
with nothing on stdout. The summary and next step go to stderr; ``--json``
prints one document on stdout.
"""

from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Any

import typer

from ..core.config import TOML_NAME
from ..registry.scaffold import build_scaffold
from . import _files, _starter
from ._app import app
from .scaffold import _summary
from .scaffold import _write as _write_scaffold

__all__ = ["NEW_FORMAT", "new_app"]

NEW_FORMAT = 1

new_app = typer.Typer(
    help="Generate a starter project (writes local files only).",
    no_args_is_help=True,
)
app.add_typer(new_app, name="new")


@new_app.command("agent")
def agent(
    ctx: typer.Context,
    name: str = typer.Argument(..., help="Project name: lowercase letters, digits, hyphens."),
    framework: str = typer.Option(
        ...,
        "--framework",
        "-f",
        metavar="FRAMEWORK",
        help="The agent framework to start from (the donkey-kit extra of that name).",
    ),
    directory: Path = typer.Option(
        Path("."),
        "--dir",
        metavar="PATH",
        help="The directory to create NAME in; the project is written to PATH/NAME.",
    ),
    force: bool = typer.Option(
        False, "--force", help="write into a non-empty NAME, replacing files the starter provides"
    ),
    as_json: bool = typer.Option(False, "--json", help="emit the result as one JSON document"),
) -> None:
    """Write a starter agent project for a supported framework (local files only)."""
    as_json = as_json or bool((ctx.obj or {}).get("json"))
    if problem := _starter.validate_name(name):
        _usage(problem)
    supported = _starter.frameworks()
    if framework not in supported:
        _usage(_unsupported(framework, supported))
    try:
        files = _starter.render(framework, name)
    except _starter.TemplateError as exc:  # a packaging bug, not the user's input
        _refuse(f"the {framework} starter is broken: {exc}")

    _generate(
        directory / name,
        files,
        force=force,
        as_json=as_json,
        label=framework,
        extra={"framework": framework},
        next_step="pip install -e . --group dev && donkey test --agent agent:build",
    )


@new_app.command("mcp")
def mcp(
    ctx: typer.Context,
    name: str = typer.Argument(..., help="Project name: lowercase letters, digits, hyphens."),
    directory: Path = typer.Option(
        Path("."),
        "--dir",
        metavar="PATH",
        help="The directory to create NAME in; the project is written to PATH/NAME.",
    ),
    force: bool = typer.Option(
        False, "--force", help="write into a non-empty NAME, replacing files the starter provides"
    ),
    as_json: bool = typer.Option(False, "--json", help="emit the result as one JSON document"),
) -> None:
    """Write a starter MCP server project on the official MCP SDK (local files only)."""
    as_json = as_json or bool((ctx.obj or {}).get("json"))
    if problem := _starter.validate_name(name):
        _usage(problem)
    try:
        files = _starter.render_mcp(name)
    except _starter.TemplateError as exc:  # a packaging bug, not the user's input
        _refuse(f"the MCP server starter is broken: {exc}")
    _generate(
        directory / name,
        files,
        force=force,
        as_json=as_json,
        label="mcp",
        extra={},
        next_step="pip install -e . --group dev && pytest",
    )


def _generate(
    target: Path,
    files: dict[str, str],
    *,
    force: bool,
    as_json: bool,
    label: str,
    extra: dict[str, Any],
    next_step: str,
) -> None:
    """Write ``files`` into ``target``, add its declaration tables, and report."""
    _check_target(target, force=force)
    for relative in files:
        _check_file(target / relative, target)
    written = _write_files(target, files)

    toml = target / TOML_NAME
    result = _write_scaffold(build_scaffold(target), toml)
    if as_json:
        document = {
            "new_format": NEW_FORMAT,
            "project": str(target),
            **extra,
            "files": written,
            "forced": force,
            "scaffold": result.to_dict(),
        }
        typer.echo(json.dumps(document, sort_keys=True, indent=2))
    else:
        typer.echo(f"created {target} ({label}): {len(written)} files", err=True)
        for relative in written:
            typer.echo(f"  {relative}", err=True)
        _summary(result, toml, dry_run=False, created=False)
        if not result.issues:
            typer.echo(f"next: cd {shlex.quote(str(target))} && {next_step}", err=True)
    raise typer.Exit(1 if result.issues else 0)


def _write_files(target: Path, files: dict[str, str]) -> list[str]:
    """Publish each file under ``target``; the relative paths written, sorted."""
    written: list[str] = []
    try:
        for relative, content in files.items():
            _publish(target / relative, content)
            written.append(relative)
    except (_files.UnsafeDestination, _files.WriteConflict) as exc:
        _refuse(str(exc), written=written, target=target)
    except OSError as exc:
        _refuse(f"{target} could not be written ({exc.strerror or exc})", written, target)
    return sorted(written)


def _merge_gitignore(existing: str, starter: str) -> str:
    """``existing`` with each of the starter's rules it lacks appended, in order."""
    have = {line.strip() for line in existing.splitlines()}
    missing = [line for line in starter.splitlines() if line.strip() and line.strip() not in have]
    if not missing:
        return existing
    joiner = "" if not existing or existing.endswith("\n") else "\n"
    return f"{existing}{joiner}" + "\n".join(missing) + "\n"


def _has_content(toml_text: str) -> bool:
    """Whether a project file holds anything but comments and blank lines."""
    return any(line.strip() and not line.strip().startswith("#") for line in toml_text.splitlines())


def _publish(destination: Path, content: str) -> None:
    """Create ``destination``, or update the regular file already there: a ``.gitignore``
    keeps the user's rules and gains the starter's missing lines, an authored project
    file is kept, and any other file is replaced (#2265)."""
    if destination.exists():
        before = destination.read_bytes()
        if destination.name == ".gitignore":
            content = _merge_gitignore(before.decode("utf-8", "replace"), content)
        elif destination.name == TOML_NAME and _has_content(before.decode("utf-8", "replace")):
            return
        _files.replace(destination, content, expected=before)
    else:
        _files.create_new(destination, content)


def _check_target(target: Path, *, force: bool) -> None:
    """Refuse a target that is not a usable project directory."""
    if target.is_symlink():
        _refuse(f"{target} is a symlink; a project is never written through one")
    if not target.exists():
        return
    if not target.is_dir():
        _refuse(f"{target} exists and is not a directory")
    if not force and any(target.iterdir()):
        _refuse(f"{target} is not empty; choose another name or pass --force")


def _check_file(destination: Path, target: Path) -> None:
    """Refuse an unsafe file destination before anything is written."""
    try:
        _files.check_destination(destination)
    except _files.UnsafeDestination as exc:
        _refuse(str(exc))
    # Ancestors of the project are the user's layout; a link inside it (a
    # sub-directory the starter would write through) is refused.
    parent = destination.parent
    while parent != target:
        if parent.is_symlink():
            _refuse(f"{parent} is a symlink; a project is never written through one")
        parent = parent.parent


def _unsupported(framework: str, supported: tuple[str, ...]) -> str:
    if not supported:
        return f"no starter template is available for {framework!r} yet"
    return f"no starter template for {framework!r}; supported: {', '.join(supported)}"


def _usage(message: str) -> None:
    typer.secho(message, fg="red", err=True)
    raise typer.Exit(2)


def _refuse(message: str, written: list[str] | None = None, target: Path | None = None) -> None:
    typer.secho(message, fg="red", err=True)
    if written and target is not None:
        typer.echo(f"  already written under {target}: {', '.join(sorted(written))}", err=True)
        typer.echo("the rest was not written", err=True)
    else:
        typer.echo("nothing written", err=True)
    raise typer.Exit(1)
