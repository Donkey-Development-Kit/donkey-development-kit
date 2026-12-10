"""Check that one `donkey new agent` starter template still works (#2189, epic #2183).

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
from pathlib import Path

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
    tokens = {"project_name": name, "donkey_kit_version": __version__, "framework": extra}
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


def check(extra: str, workdir: Path) -> list[str]:
    """Every failed step for ``extra``, each as one message; empty when it passes."""
    problems: list[str] = []
    if extra not in _starter.frameworks():
        return [f"{extra!r} has no starter template (shipped: {', '.join(_starter.frameworks())})"]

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
    parser.add_argument("extra", help="the framework extra: a directory under cli/_templates/agent")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="starter-check-") as tmp:
        problems = check(args.extra, Path(tmp))
    if problems:
        print(f"starter template {args.extra!r} FAILED:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    print(f"starter template {args.extra!r}: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
