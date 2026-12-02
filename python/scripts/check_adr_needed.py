"""Remind a PR that changes an ADR-governed file to answer the ADR question (#1950).

``docs/adr/README.md`` lists what needs an ADR: an ``ARCHITECTURE.md``
invariant, an import-linter contract, the API stability tiers and the dependency
policy. The PR template asks "ADR needed?" with a No and a Yes box, and until
now nothing read the answer. This script does, for the files that carry those
triggers:

- ``ARCHITECTURE.md`` (the invariants and the API tiers);
- ``docs/dependency-updates.md``, ``.github/renovate.json5`` and
  ``.github/dependabot.yml`` (the dependency policy, ADR 0007 and 0027);
- the ``[tool.importlinter]`` table of ``python/pyproject.toml``, compared as
  parsed TOML, so a dependency floor bump does not fire.

When the PR changes one of them it warns if neither box is ticked, if "No" is
ticked, or if "Yes" is ticked with no ``docs/adr/NNNN-*.md`` in the diff and none
named in the PR body. A description fix that matches what the code already does
needs no ADR, so the warning says to ignore it in that case.

It is a reminder, not a gate: it prints GitHub ``::warning`` annotations under
Actions and exits 0. ``--strict`` exits 1 when there is one.

    PR_BODY="$(gh pr view 1 --json body --jq .body)" \\
        python scripts/check_adr_needed.py --base origin/develop [--head HEAD]
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - 3.10 backfill
    import tomli as tomllib

_DEFAULT_ROOT = Path(__file__).resolve().parents[2]

_PYPROJECT = "python/pyproject.toml"

#: Files whose every change touches the ADR triggers. Keep the workflow's
#: ``paths:`` filter covering these and ``_PYPROJECT``.
POLICY_FILES: tuple[str, ...] = (
    "ARCHITECTURE.md",
    "docs/dependency-updates.md",
    ".github/renovate.json5",
    ".github/dependabot.yml",
)

_ADR_FILE = re.compile(r"^docs/adr/\d{4}-[^/]+\.md$")
_ADR_MENTION = re.compile(r"docs/adr/\d{4}-|\bADR[ -]?\d{4}\b", re.IGNORECASE)
_BOX = re.compile(r"^\s*[-*]\s*\[(?P<mark>[ xX])\]\s*(?P<answer>No|Yes)\b", re.MULTILINE)


@dataclass(frozen=True)
class Answer:
    """What the PR body says to the template's ADR question."""

    no: bool
    yes: bool


def parse_answer(body: str) -> Answer:
    """Which of the template's two boxes the body ticks."""
    ticked = {m["answer"] for m in _BOX.finditer(body) if m["mark"] in "xX"}
    return Answer(no="No" in ticked, yes="Yes" in ticked)


def importlinter_changed(base_toml: str | None, head_toml: str | None) -> bool:
    """Whether ``[tool.importlinter]`` differs between two ``pyproject.toml`` texts."""

    def table(text: str | None) -> object:
        if text is None:
            return None
        return tomllib.loads(text).get("tool", {}).get("importlinter")

    return bool(table(base_toml) != table(head_toml))


def triggers(changed: list[str], *, contracts_changed: bool) -> list[str]:
    """The ADR-governed files the PR changes."""
    found = [path for path in POLICY_FILES if path in changed]
    if contracts_changed:
        found.append(f"{_PYPROJECT} [tool.importlinter]")
    return found


def problem(found: list[str], changed: list[str], body: str) -> str | None:
    """What is wrong with the PR's ADR answer, or ``None`` when it is fine."""
    if not found:
        return None
    answer = parse_answer(body)
    adr_in_diff = any(_ADR_FILE.match(path) for path in changed)
    if answer.yes:
        if adr_in_diff or _ADR_MENTION.search(body):
            return None
        return "'Yes' is ticked, but no docs/adr/NNNN-*.md is in the diff or named in the body"
    if answer.no:
        return "'No' is ticked"
    return "neither the 'No' nor the 'Yes' box is ticked"


def changed_files(root: Path, base: str, head: str) -> list[str]:
    """``git diff --name-only base...head``: what the PR changed since it branched."""
    result = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...{head}"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def _show(root: Path, rev: str, path: str) -> str | None:
    """``path`` as of ``rev``, or ``None`` when it does not exist there."""
    result = subprocess.run(
        ["git", "show", f"{rev}:{path}"], cwd=root, capture_output=True, text=True, check=False
    )
    return result.stdout if result.returncode == 0 else None


def _merge_base(root: Path, base: str, head: str) -> str:
    result = subprocess.run(
        ["git", "merge-base", base, head], cwd=root, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def _report(found: list[str], why: str) -> None:
    files = ", ".join(found)
    message = (
        f"{files} changed, and {why}. An ADR is required for a change to an "
        "ARCHITECTURE.md invariant, an import-linter contract, the API stability tiers "
        "or the dependency policy (docs/adr/README.md). A description fix that matches "
        "what the code already does needs none: tick 'No' and ignore this."
    )
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::warning file={found[0].split(' ')[0]},title=adr-needed::{message}")
    else:
        print(f"adr-needed: {message}", file=sys.stderr)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        lines = [
            "## ADR reminder",
            "",
            f"This PR changes {', '.join(f'`{f}`' for f in found)}, and {why}.",
            "",
            "Answer the **ADR needed?** question in the PR body: tick 'Yes' and add or link "
            "`docs/adr/NNNN-<slug>.md`, or tick 'No' when the change only corrects a "
            "description (`docs/adr/README.md`).",
            "",
        ]
        with Path(summary).open("a", encoding="utf-8") as handle:
            handle.write("\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=_DEFAULT_ROOT)
    parser.add_argument("--base", required=True, help="git ref the PR is merged into")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--body-file", type=Path, help="the PR body; default: $PR_BODY")
    parser.add_argument("--strict", action="store_true", help="exit 1 on a reminder")
    args = parser.parse_args(argv)

    body = (
        args.body_file.read_text(encoding="utf-8")
        if args.body_file
        else os.environ.get("PR_BODY", "")
    )
    changed = changed_files(args.root, args.base, args.head)
    contracts = False
    if _PYPROJECT in changed:
        fork = _merge_base(args.root, args.base, args.head)
        contracts = importlinter_changed(
            _show(args.root, fork, _PYPROJECT), _show(args.root, args.head, _PYPROJECT)
        )
    found = triggers(changed, contracts_changed=contracts)
    why = problem(found, changed, body)
    if why is None:
        print("adr-needed: no ADR-governed file changed, or the PR answers the ADR question.")
        return 0
    _report(found, why)
    return 1 if args.strict else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
