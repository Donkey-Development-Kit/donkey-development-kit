"""Check a lock-refresh patch and apply it to the checkout (#1979).

``.github/workflows/lock-refresh.yml`` resolves the new lock, installs it and
regenerates the docs in a ``resolve`` job that holds no secret and only a
read-only token, and hands the result to the ``publish`` job as a patch
artifact. ``publish`` holds the write token and installs nothing, so the patch
is untrusted input there: this script is the only thing that reads it, and it
applies the patch only when

* every path it touches is a constraints file (``python/constraints/*.txt``) or
  one of the files the refresh regenerates (``classify_lock_refresh.is_derived``)
  with a text suffix, or ``.pre-commit-config.yaml``;
* no path is absolute or climbs out with ``..``;
* it changes text only: no binary hunk, no symlink, no executable bit, no mode
  change, no rename or copy;
* it is at most :data:`MAX_PATCH_BYTES` long;
* every constraints file it leaves behind still parses as ``name==version`` pins.

Whether the result may merge itself is a separate question, answered after the
commit by ``classify_lock_refresh.py``, which checks the derived files' content.

    python scripts/apply_lock_refresh.py <patch>

Exit 0 when the patch was applied (an empty patch applies nothing), 1 when it
was refused (each reason is printed), 2 on a git error. Paths are taken from the
repository root, so the working directory does not matter.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

from classify_lock_refresh import (
    CONSTRAINTS_DIR,
    DERIVED_SUFFIXES,
    PRE_COMMIT,
    UnparseableLock,
    is_derived,
    parse_pins,
)

#: A full refresh's patch is a few hundred kilobytes; llms-full.txt alone is ~1 MB.
MAX_PATCH_BYTES = 8 * 1024 * 1024
#: The only ``git apply --summary`` lines a refresh can produce: a regular text
#: file created or deleted (a page added to or dropped from the site's llms output).
_SUMMARY_OK = re.compile(r"^ (?:create|delete) mode 100644 \S")


def path_problem(path: str) -> str | None:
    """Why the patch may not touch ``path``; ``None`` when it may."""
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts or "\\" in path:
        return f"`{path}` is not a plain path inside the repository"
    if path.startswith(CONSTRAINTS_DIR):
        rest = path[len(CONSTRAINTS_DIR) :]
        if "/" in rest or not rest.endswith(".txt"):
            return f"`{path}` is not a constraints file"
        return None
    if path == PRE_COMMIT:
        return None
    if is_derived(path) and path.endswith(DERIVED_SUFFIXES):
        return None
    return f"`{path}` is not a file the lock refresh writes"


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stdout


def patch_problems(root: Path, patch: Path) -> list[str]:
    """Every reason the patch at ``patch`` may not be applied to ``root``."""
    size = patch.stat().st_size
    if size > MAX_PATCH_BYTES:
        return [f"the patch is {size} bytes, over the {MAX_PATCH_BYTES}-byte limit"]
    problems: list[str] = []
    # -z: NUL-separated records, paths never quoted. A binary hunk reads "-\t-\t".
    numstat = _git(root, "apply", "--numstat", "-z", str(patch))
    for record in filter(None, numstat.split("\0")):
        added, deleted, path = record.split("\t", 2)
        if added == "-" or deleted == "-":
            problems.append(f"`{path}` is a binary change")
        why = path_problem(path)
        if why:
            problems.append(why)
    for line in _git(root, "apply", "--summary", str(patch)).splitlines():
        if line.strip() and not _SUMMARY_OK.match(line):
            problems.append(f"the patch makes a change other than text edits: {line.strip()!r}")
    return problems


def lock_problems(root: Path, paths: list[str]) -> list[str]:
    """Why a constraints file the patch left behind is not a lock; empty when all parse."""
    problems: list[str] = []
    for path in paths:
        target = root / path
        if not path.startswith(CONSTRAINTS_DIR) or not target.is_file():
            continue
        try:
            parse_pins(target.read_text(encoding="utf-8"), path)
        except (UnparseableLock, UnicodeDecodeError) as exc:
            problems.append(str(exc))
    return problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("patch", type=Path, help="the patch the resolve job uploaded")
    args = parser.parse_args(argv)
    try:
        root = Path(_git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
        patch = args.patch.resolve()
        if patch.stat().st_size == 0:
            print("The patch is empty; nothing to apply.")
            return 0
        problems = patch_problems(root, patch)
        if problems:
            print("::error::refusing the lock-refresh patch:")
            print("\n".join(f"- {why}" for why in problems))
            return 1
        # From the root: run in a subdirectory, git apply skips paths outside it.
        _git(root, "apply", "--index", str(patch))
        touched = [p for p in _git(root, "diff", "--cached", "--name-only", "-z").split("\0") if p]
    except subprocess.CalledProcessError as exc:
        print(f"git failed: {exc.stderr or exc}", file=sys.stderr)
        return 2
    problems = lock_problems(root, touched)
    if problems:
        print("::error::the patched constraints files do not parse:")
        print("\n".join(f"- {why}" for why in problems))
        return 1
    print(f"Applied the lock-refresh patch: {len(touched)} files.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
