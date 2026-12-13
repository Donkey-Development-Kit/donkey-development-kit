"""Check that one `donkey new` starter template still works (#2189, #2194, epic #2183).

The starters are real code against third-party frameworks, so a dependency
bump can break one without touching a line of this repo. This renders the
starter for one framework extra with the real command, then runs what a user
would, with no credentials and no network beyond the local simulator:

1. ``donkey new agent`` writes it, and ``donkey scaffold`` (run inside it) finds
   no issue;
2. the written tree equals the shipped template with the tokens filled in
   (rendered here again, not through the command's own renderer);
3. ``ruff`` and ``mypy --strict`` pass on the generated code;
4. the project's own tests pass;
5. ``donkey test --agent agent:build`` passes the conformance scenarios;
6. ``donkey scan`` finds exactly one agent and one tool;
7. ``donkey dev agent:handle`` can import its handler.

Run it with the framework's extra installed (``[<extra>,a2a,local,cli]``):

    python scripts/check_starter_templates.py langgraph

``mcp`` checks the ``donkey new mcp`` server starter instead (#2194), with
``[cli]`` and ``mcp>=2.0`` installed. It runs steps 1 to 4 (``mypy`` on
``server.py`` and ``test_server.py``), then checks that ``donkey scan`` finds
no agent, one tool and the one MCP server, that the SDK's own introspection
lists the tool over the MCP protocol in memory, and that once its placeholders
are filled ``donkey scaffold --expose`` reports it ready to expose: the offline
half of ``donkey expose --dry-run``, which then needs the control plane.
``--floors`` also checks that each dependency the generated project declares is
installed at exactly its floor (ADR 0007 rule 1), for the nightly floors leg.

It exits 1 and names every failed step. ``nox -s "starter-templates(<extra>)"``
is the same check in CI's environment.
"""

from __future__ import annotations

import argparse
import json
import os
import string
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from importlib import metadata
from pathlib import Path
from typing import Any

from packaging.requirements import Requirement
from packaging.version import Version

from donkey_kit import __version__
from donkey_kit.cli import _starter

PROJECT_NAME = "starter-check"
#: Environment variables that would let a run reach a real gateway or provider.
_CREDENTIAL_PREFIXES = ("DONKEY_", "ANYPOINT_", "OPENAI_", "ANTHROPIC_", "GOOGLE_", "AZURE_")
_CLI = "import sys; from donkey_kit.cli import app; sys.exit(app())"
#: The check that the generated project's own code is sound, not a style gate:
#: undefined names, unused imports, syntax errors.
_RUFF_RULES = "F,E4,E7,E9"
_STUB = ".donkey-kit.toml"
#: The template kind that is not a framework extra (#2194).
MCP = "mcp"
#: The server id the MCP starter declares with ``@Donkey.tool(server=...)``.
MCP_SERVER_ID = "starter-mcp"
#: What a user fills in before exposing: the deployment facts the stub leaves
#: as commented placeholders, so the gate can check the offline expose plan.
_MCP_FILLED = {
    "transport": "streamable-http",
    "endpoint": "https://starter-check.example.invalid/mcp",
    "version": "0.1.0",
}
_DERIVE = (
    "import asyncio, json, sys; sys.path.insert(0, '.'); "
    "from donkey_kit.registry.introspect import derive_descriptor; "
    "print(json.dumps(asyncio.run(derive_descriptor('server:server', mode='auto:live'))))"
)


def _offline_env() -> dict[str, str]:
    return {
        key: value for key, value in os.environ.items() if not key.startswith(_CREDENTIAL_PREFIXES)
    }


def _run(args: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(args),
        cwd=cwd,
        env=_offline_env(),
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )


def _donkey(*args: str) -> list[str]:
    return [sys.executable, "-c", _CLI, *args]


def expected_tree(extra: str, name: str = PROJECT_NAME) -> dict[str, str]:
    """The template for ``extra`` with its tokens filled, read straight from the files."""
    tokens = {"project_name": name, "donkey_kit_version": __version__}
    if extra == MCP:
        base = Path(str(_starter.mcp_template_root()))
    else:
        tokens["framework"] = extra
        base = Path(str(_starter.template_root() / extra))
    tree: dict[str, str] = {}
    for path in sorted(base.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            text = path.read_text(encoding="utf-8")
            tree[path.relative_to(base).as_posix()] = string.Template(text).substitute(tokens)
    return tree


def tree_differences(expected: dict[str, str], project: Path) -> list[str]:
    """How the written project differs from the template, one line each.

    ``.donkey-kit.toml`` is the template's stub plus the declaration tables
    ``donkey scaffold`` adds, so it must start with the stub, not equal it.
    """
    written = {
        path.relative_to(project).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(project.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }
    problems = [f"not written: {name}" for name in sorted(set(expected) - set(written))]
    problems += [f"not in the template: {name}" for name in sorted(set(written) - set(expected))]
    for name in sorted(set(expected) & set(written)):
        if name == _STUB:
            if not written[name].startswith(expected[name].rstrip("\n")):
                problems.append(f"{name} no longer starts with the template's stub")
        elif written[name] != expected[name]:
            problems.append(f"{name} differs from the template")
    return problems


def _scan_counts(document: dict[str, object]) -> tuple[int, int]:
    def count(key: str) -> int:
        found = document.get(key)
        return len(found) if isinstance(found, list) else -1

    return count("agents"), count("tools")


def _mcp_scan_problems(document: dict[str, object]) -> list[str]:
    """What is wrong with ``donkey scan``'s view of the MCP starter: one tool on one server."""
    problems: list[str] = []
    counts = _scan_counts(document)
    if counts != (0, 1):
        problems.append(f"donkey scan found (agents, tools) = {counts}, expected (0, 1)")
    servers = document.get("mcp_servers")
    ids = [s.get("id") for s in servers if isinstance(s, dict)] if isinstance(servers, list) else []
    if ids != [MCP_SERVER_ID]:
        problems.append(f"donkey scan found MCP servers {ids}, expected [{MCP_SERVER_ID!r}]")
    return problems


def floor_problems(dependencies: Sequence[str], installed: dict[str, str | None]) -> list[str]:
    """Each declared floor of the generated project that is not exactly what is installed.

    ``donkey-kit`` is the SDK under test, installed from the checkout, so it is
    not a floor this leg moves. A dependency without a ``>=`` floor is a problem:
    a starter declares floors, never ceilings (§8.4).
    """
    problems: list[str] = []
    for raw in dependencies:
        requirement = Requirement(raw)
        if requirement.name == "donkey-kit":
            continue
        floors = [spec.version for spec in requirement.specifier if spec.operator == ">="]
        others = [str(spec) for spec in requirement.specifier if spec.operator != ">="]
        if len(floors) != 1 or others:
            problems.append(f"{raw!r} is not a single >= floor")
            continue
        have = installed.get(requirement.name)
        if have is None:
            problems.append(f"{requirement.name} is not installed (floor {floors[0]})")
        elif Version(have) != Version(floors[0]):
            problems.append(f"{requirement.name} {have} is installed, not its floor {floors[0]}")
    return problems


def _installed(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def fill_placeholders(stub: str, values: dict[str, str]) -> str:
    """``stub`` with each commented ``# <key> = "<placeholder>"`` line set to its value."""
    lines = stub.splitlines(keepends=True)
    for key, value in values.items():
        at = [i for i, line in enumerate(lines) if line.startswith(f"# {key} = ")]
        if not at:
            raise ValueError(f"the scaffolded .donkey-kit.toml has no {key!r} placeholder")
        lines[at[0]] = f"{key} = {json.dumps(value)}\n"
    return "".join(lines)


def _failed(label: str, result: subprocess.CompletedProcess[str]) -> str:
    tail = (result.stdout + result.stderr).strip().splitlines()[-15:]
    return f"{label} exited {result.returncode}:\n    " + "\n    ".join(tail)


def check_mcp(workdir: Path, *, floors: bool = False) -> list[str]:
    """Every failed step for the ``donkey new mcp`` starter; empty when it passes."""
    problems: list[str] = []
    made = _run(_donkey("new", "mcp", PROJECT_NAME, "--dir", str(workdir), "--json"), workdir)
    project = workdir / PROJECT_NAME
    if made.returncode != 0:
        return [f"donkey new mcp exited {made.returncode}: {made.stderr.strip()}"]
    scaffold = json.loads(made.stdout).get("scaffold", {})
    if scaffold.get("issues"):
        problems.append(f"the generated .donkey-kit.toml has issues: {scaffold['issues']}")
    problems += tree_differences(expected_tree(MCP), project)

    python = sys.executable
    steps: list[tuple[str, list[str]]] = [
        (
            "ruff",
            [python, "-m", "ruff", "check", "--isolated", "--select", _RUFF_RULES, "."],
        ),
        ("mypy --strict", [python, "-m", "mypy", "--strict", "server.py", "test_server.py"]),
        ("the project's own tests", [python, "-m", "pytest", "-q", "-p", "no:cacheprovider"]),
    ]
    for label, argv in steps:
        result = _run(argv, project)
        if result.returncode != 0:
            problems.append(_failed(label, result))

    scanned = _run(_donkey("--json", "scan"), project)
    if scanned.returncode != 0:
        problems.append(f"donkey scan exited {scanned.returncode}: {scanned.stderr.strip()}")
    else:
        problems += _mcp_scan_problems(json.loads(scanned.stdout))

    derived = _run([python, "-c", _DERIVE], project)
    if derived.returncode != 0:
        problems.append(_failed("derive_descriptor('server:server', mode='auto:live')", derived))
    else:
        names = [tool.get("name") for tool in json.loads(derived.stdout).get("tools", [])]
        if names != ["lookup_order"]:
            problems.append(f"the MCP server lists tools {names}, expected ['lookup_order']")

    stub = project / _STUB
    try:
        filled = fill_placeholders(stub.read_text(encoding="utf-8"), _MCP_FILLED)
        stub.write_text(filled, encoding="utf-8")
    except ValueError as exc:
        problems.append(str(exc))
    else:
        planned = _run(
            _donkey("scaffold", "--expose", "--set", "expose.target=starter-gateway", "--json"),
            project,
        )
        if planned.returncode != 0:
            problems.append(_failed("donkey scaffold --expose", planned))
        else:
            problems += _expose_readiness_problems(json.loads(planned.stdout))

    if floors:
        declared = _project_dependencies(project / "pyproject.toml")
        problems += floor_problems(
            declared, {Requirement(raw).name: _installed(Requirement(raw).name) for raw in declared}
        )
    return problems


def _expose_readiness_problems(document: dict[str, Any]) -> list[str]:
    """What keeps the filled MCP starter from being ready to expose, offline."""
    readiness = document.get("readiness") or {}
    entries = readiness.get("exposure") or []
    status = {entry.get("service"): entry.get("status") for entry in entries}
    if status != {MCP_SERVER_ID: "ready"}:
        return [f"donkey scaffold --expose reports exposure {status}, expected ready"]
    return []


def _project_dependencies(pyproject: Path) -> list[str]:
    if sys.version_info >= (3, 11):
        import tomllib
    else:  # pragma: no cover - 3.10 backfill
        import tomli as tomllib
    with pyproject.open("rb") as fh:
        dependencies = tomllib.load(fh).get("project", {}).get("dependencies", [])
    return [str(raw) for raw in dependencies]


def check(extra: str, workdir: Path, *, floors: bool = False) -> list[str]:
    """Every failed step for ``extra``, each as one message; empty when it passes."""
    if extra == MCP:
        return check_mcp(workdir, floors=floors)
    problems: list[str] = []
    if extra not in _starter.frameworks():
        shipped = ", ".join([*_starter.frameworks(), MCP])
        return [f"{extra!r} has no starter template (shipped: {shipped})"]
    if floors:
        return ["--floors applies to the mcp starter only: check_floors.py covers the extras"]

    made = _run(
        _donkey("new", "agent", PROJECT_NAME, "-f", extra, "--dir", str(workdir), "--json"),
        workdir,
    )
    project = workdir / PROJECT_NAME
    if made.returncode != 0:
        return [f"donkey new agent exited {made.returncode}: {made.stderr.strip()}"]
    scaffold = json.loads(made.stdout).get("scaffold", {})
    if scaffold.get("issues"):
        problems.append(f"the generated .donkey-kit.toml has issues: {scaffold['issues']}")
    problems += tree_differences(expected_tree(extra), project)

    python = sys.executable
    steps: list[tuple[str, list[str]]] = [
        (
            "ruff",
            [python, "-m", "ruff", "check", "--isolated", "--select", _RUFF_RULES, "."],
        ),
        ("mypy --strict", [python, "-m", "mypy", "--strict", "agent.py", "test_agent.py"]),
        ("the project's own tests", [python, "-m", "pytest", "-q", "-p", "no:cacheprovider"]),
        ("donkey test --agent agent:build", _donkey("test", "--agent", "agent:build")),
        (
            "donkey dev agent:handle imports",
            [
                python,
                "-c",
                "import sys; sys.path.insert(0, '.'); import agent; assert callable(agent.handle)",
            ],
        ),
    ]
    for label, argv in steps:
        result = _run(argv, project)
        if result.returncode != 0:
            tail = (result.stdout + result.stderr).strip().splitlines()[-15:]
            problems.append(f"{label} exited {result.returncode}:\n    " + "\n    ".join(tail))

    scanned = _run(_donkey("--json", "scan"), project)
    if scanned.returncode != 0:
        problems.append(f"donkey scan exited {scanned.returncode}: {scanned.stderr.strip()}")
    else:
        counts = _scan_counts(json.loads(scanned.stdout))
        if counts != (1, 1):
            problems.append(f"donkey scan found (agents, tools) = {counts}, expected (1, 1)")
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "extra",
        help="the framework extra (a directory under cli/_templates/agent), or mcp",
    )
    parser.add_argument(
        "--floors",
        action="store_true",
        help="mcp only: also require each declared dependency installed at exactly its floor",
    )
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="starter-check-") as tmp:
        problems = check(args.extra, Path(tmp), floors=args.floors)
    if problems:
        print(f"starter template {args.extra!r} FAILED:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print(f"starter template {args.extra!r}: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
