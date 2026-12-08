"""Classify a develop -> main promotion as ``docs-only`` or ``full`` (#2128).

A promotion whose entire diff is docs or video content ships nothing a
consumer installs: the wheel is built from ``python/src/donkey_kit`` only.
Such a promotion can skip the TestPyPI publish and the acceptance run.

Anything else is ``full``. So is an empty diff, an unknown ref, or any git
failure: when in doubt, run the gate.

Usage::

    python scripts/release_scope.py [--base origin/main] [--head origin/develop] [--repo .]

Prints exactly one word on stdout and exits 0. A warning, if any, goes to stderr.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Iterable, Sequence

DOCS_ONLY = "docs-only"
FULL = "full"

_DOC_DIRS = ("website/", "docs/")


def _is_docs_path(path: str) -> bool:
    if path.startswith(_DOC_DIRS):
        return True
    # A root-level Markdown file (README.md, CONTRIBUTING.md) is docs.
    return "/" not in path and path.endswith(".md")


def classify(paths: Iterable[str]) -> str:
    """Return ``docs-only`` when every path is docs or video, else ``full``."""
    changed = list(paths)
    if not changed:
        return FULL
    return DOCS_ONLY if all(_is_docs_path(p) for p in changed) else FULL


def changed_paths(base: str, head: str, repo: str) -> list[str]:
    """List the files ``head`` adds beyond ``base``. Raises on any git failure.

    ``--no-renames`` reports both sides of a rename, so moving a Python file
    into ``website/`` still counts as a code change.
    """
    result = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", f"{base}...{head}"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--head", default="origin/develop")
    parser.add_argument("--repo", default=".")
    args = parser.parse_args(argv)

    try:
        paths = changed_paths(args.base, args.head, args.repo)
    except (subprocess.CalledProcessError, OSError, ValueError) as exc:
        # ValueError covers UnicodeDecodeError from undecodable git output.
        detail = getattr(exc, "stderr", "") or str(exc)
        print(
            f"release_scope: could not diff {args.base}...{args.head}; "
            f"defaulting to full: {detail.strip()}",
            file=sys.stderr,
        )
        paths = []
        verdict = FULL
    else:
        if not paths:
            print(
                f"release_scope: empty diff {args.base}...{args.head}; defaulting to full",
                file=sys.stderr,
            )
        verdict = classify(paths)

    print(verdict)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
