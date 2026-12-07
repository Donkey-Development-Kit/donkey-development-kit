"""Decide whether a Dependabot security PR may merge itself (#2083, ADR 0040).

Dependabot version updates are off (``.github/dependabot.yml``), so the only
Dependabot PRs are security updates. Renovate does not raise a transitive npm
fix (ADR 0028), so those arrive here, and until now a maintainer merged each one
by hand. ``.github/workflows/dependabot-security-merge.yml`` arms squash
auto-merge on a PR that this script approves, so ``ci-ok`` stays the gate and the
merge goes into ``develop`` only (ADR 0040, which amends ADR 0027 rule 4).

It approves only when all of these hold, and prints each reason it does not:

* the PR is open, opened by ``dependabot[bot]`` from a branch of this repository
  (``dependabot/npm_and_yarn/website/...``), and targets ``develop``;
* the only file it changes is ``website/package-lock.json``, modified in place:
  no ``package.json`` edit (a direct dependency is a maintainer's decision), no
  workflow, no file added, removed or renamed;
* the lock's packages are the same set before and after, and the root entry is
  untouched;
* every package that changed moved only its ``version``, ``resolved`` and
  ``integrity``, by a patch bump or a stable minor bump
  (:func:`classify_lock_refresh.bump_kind`: not a major, not a ``0.x`` minor, no
  pre-release, no downgrade, no calendar version);
* each changed entry's ``resolved`` is a ``registry.npmjs.org`` tarball for the
  new version, and its ``integrity`` is a ``sha512`` digest;
* at least one package moved.

Nothing here runs PR code. The workflow fetches the lock at the merge base and at
the PR head through the API, and this script only parses the two JSON files. A
diff that does not parse is not approved.

    python scripts/classify_dependabot_pr.py --pull pull.json --files files.tsv \\
        --base-lock base-lock.json --head-lock head-lock.json

``pull.json`` is ``gh api repos/<repo>/pulls/<n>``. ``files.tsv`` is one
``<status><TAB><filename>`` line per changed file. Exit 0 when the PR is
eligible, 1 when it is not (each reason is printed), 2 when an input is
unreadable.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from classify_lock_refresh import bump_kind

LOCK_PATH = "website/package-lock.json"
BOT_LOGIN = "dependabot[bot]"
BASE_BRANCH = "develop"
HEAD_PREFIX = "dependabot/npm_and_yarn/website/"
REGISTRY_PREFIX = "https://registry.npmjs.org/"
#: The only fields a bump may change on a lock entry.
MOVING_FIELDS = frozenset({"version", "resolved", "integrity"})


@dataclass
class Verdict:
    """The classifier's answer and the reasons behind a refusal."""

    eligible: bool
    bumps: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def check_pull(pull: dict[str, Any]) -> list[str]:
    """Reasons the PR itself is not one a bot may merge (empty when it is)."""
    reasons: list[str] = []
    user = pull.get("user") or {}
    if user.get("login") != BOT_LOGIN or user.get("type") != "Bot":
        reasons.append(f"not opened by {BOT_LOGIN}")
    if pull.get("state") != "open" or pull.get("draft"):
        reasons.append("not an open, ready PR")
    base = pull.get("base") or {}
    head = pull.get("head") or {}
    if base.get("ref") != BASE_BRANCH:
        reasons.append(f"base is {base.get('ref')!r}, not {BASE_BRANCH!r}")
    head_repo = (head.get("repo") or {}).get("full_name")
    if not head_repo or head_repo != (base.get("repo") or {}).get("full_name"):
        reasons.append("head branch is not in this repository")
    if not str(head.get("ref", "")).startswith(HEAD_PREFIX):
        reasons.append(f"head branch is not a Dependabot {HEAD_PREFIX}* branch")
    return reasons


def check_files(files_tsv: str) -> list[str]:
    """Reasons the changed files are not exactly an in-place edit of the lock."""
    rows = [line.split("\t", 1) for line in files_tsv.splitlines() if line.strip()]
    if any(len(row) != 2 for row in rows):
        return ["the changed-file list does not parse"]
    changed = [(row[0], row[1]) for row in rows]
    if changed != [("modified", LOCK_PATH)]:
        listing = ", ".join(f"{name} ({status})" for status, name in changed) or "no files"
        return [f"changes more than an edit of {LOCK_PATH}: {listing}"]
    return []


def _packages(text: str, which: str) -> dict[str, dict[str, Any]]:
    try:
        lock = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{which} lock is not JSON: {exc}") from exc
    packages = lock.get("packages") if isinstance(lock, dict) else None
    if not isinstance(packages, dict) or not all(isinstance(v, dict) for v in packages.values()):
        raise ValueError(f"{which} lock has no `packages` map (lockfileVersion 2 or 3)")
    return packages


def check_lock(base_text: str, head_text: str) -> tuple[list[str], list[str]]:
    """Compare two lock files: the bumps found and the reasons any change is not allowed."""
    try:
        base, head = _packages(base_text, "base"), _packages(head_text, "head")
    except ValueError as exc:
        return [], [str(exc)]
    reasons: list[str] = []
    bumps: list[str] = []
    if base.keys() != head.keys():
        added, removed = sorted(head.keys() - base.keys()), sorted(base.keys() - head.keys())
        if added:
            reasons.append(f"packages added: {', '.join(added)}")
        if removed:
            reasons.append(f"packages removed: {', '.join(removed)}")
    if base.get("") != head.get(""):
        reasons.append("the root entry changed")
    for key in sorted(base.keys() & (head.keys() - {""})):
        before, after = base[key], head[key]
        if before == after:
            continue
        name = key.rsplit("node_modules/", 1)[-1]
        other = sorted(
            f
            for f in (before.keys() | after.keys()) - MOVING_FIELDS
            if before.get(f) != after.get(f)
        )
        if other:
            reasons.append(f"{name}: changes {', '.join(other)}, not only version and digest")
            continue
        old, new = before.get("version"), after.get("version")
        if not isinstance(old, str) or not isinstance(new, str) or old == new:
            reasons.append(f"{name}: resolved or integrity changed without a version change")
            continue
        kind = bump_kind(old, new)
        if kind is None:
            reasons.append(f"{name}: {old} -> {new} is not a patch or stable minor bump")
            continue
        resolved, integrity = after.get("resolved"), after.get("integrity")
        tarball = f"/{name}/-/{name.rsplit('/', 1)[-1]}-{new}.tgz"
        if not (
            isinstance(resolved, str)
            and resolved.startswith(REGISTRY_PREFIX)
            and resolved.endswith(tarball)
        ):
            reasons.append(f"{name}: resolved is not the registry tarball for {new}")
            continue
        if not (isinstance(integrity, str) and integrity.startswith("sha512-")):
            reasons.append(f"{name}: integrity is not a sha512 digest")
            continue
        bumps.append(f"{name} {old} -> {new} ({kind})")
    if not bumps and not reasons:
        reasons.append("no package moved")
    return bumps, reasons


def classify(pull: dict[str, Any], files_tsv: str, base_lock: str, head_lock: str) -> Verdict:
    """Combine the PR, file and lock checks into one verdict."""
    reasons = check_pull(pull) + check_files(files_tsv)
    bumps, lock_reasons = check_lock(base_lock, head_lock)
    reasons += lock_reasons
    return Verdict(eligible=not reasons, bumps=bumps if not reasons else [], reasons=reasons)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0] if __doc__ else None)
    parser.add_argument("--pull", type=Path, required=True)
    parser.add_argument("--files", type=Path, required=True)
    parser.add_argument("--base-lock", type=Path, required=True)
    parser.add_argument("--head-lock", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        pull = json.loads(args.pull.read_text(encoding="utf-8"))
        files = args.files.read_text(encoding="utf-8")
        base_lock = args.base_lock.read_text(encoding="utf-8")
        head_lock = args.head_lock.read_text(encoding="utf-8")
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read an input: {exc}", file=sys.stderr)
        return 2
    if not isinstance(pull, dict):
        print("the pull request JSON is not an object", file=sys.stderr)
        return 2
    verdict = classify(pull, files, base_lock, head_lock)
    if verdict.eligible:
        print("eligible: " + "; ".join(verdict.bumps))
        return 0
    print("not eligible:")
    for reason in verdict.reasons:
        print(f"  - {reason}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
