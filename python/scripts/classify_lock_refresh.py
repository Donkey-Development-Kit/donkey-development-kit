"""Decide whether a lock-refresh commit may merge itself (#1925, ADR 0029, ADR 0031).

``.github/workflows/lock-refresh.yml`` recompiles every file in
``python/constraints/`` and commits the result on two branches. The manual lane
(``bot/lock-refresh``) carries the whole refresh, majors included, and a
maintainer merges it (ADR 0027 rule 4). The auto lane (``bot/lock-refresh-auto``)
carries only the pins that are safe to merge by themselves, and a bot arms
auto-merge on it only when this script approves the commit (ADR 0029, ADR 0031).
It approves only when every changed pin is a patch bump, or with ``--allow-minor``
(the auto lane) a patch or a stable minor bump:

* both versions are plain ``X.Y.Z`` with the same ``X.Y`` and a higher ``Z``;
* with ``--allow-minor``, a plain ``X.Y.Z`` with the same ``X``, ``X`` of 1 or
  more, and a higher ``Y``;
* ``X.Y`` is not ``0.0``, where every release may break;
* ``X`` is under 1000, since a calendar version (``2026.11.20``) says nothing
  about compatibility;
* no pre-release, post-release, dev release or local version on either side;
* no package is added to or removed from a file, and no file is added or removed;
* the release toolchain lock (``release-py3.11.txt``, ``lock-py3.11.txt``,
  ADR 0011 rule 3) is unchanged;
* nothing changed outside ``python/constraints/`` and the files the workflow
  regenerates from it;
* each of those regenerated files says only what the moved lock implies (#1979):
  ``.pre-commit-config.yaml`` is exactly :func:`sync_pre_commit_pins` of the
  base config and the head lint lock, and every other one is a modified text
  page (``.md``, ``.mdx``, ``.txt``) whose changed lines differ from the base
  only in version numbers, each new one a version some lock pin moved to. A
  path is not trusted because it is in the list;
* at least one pin moved.

A ``0.x`` minor is never approved, which is the convention for a breaking change
before 1.0. A diff that does not parse is not approved. The age a release must
have reached (7 days for a patch, 14 for a minor) is not checked here: this script
reads git only, and ``compile_constraints.py --auto-lane`` enforces it.

    python scripts/classify_lock_refresh.py [--base HEAD~1] [--head HEAD] [--allow-minor]

Exit 0 when the commit is eligible, 1 when it is not (each reason is printed), 2
on a git error. Paths are taken from the repository root, so the working
directory does not matter.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field

CONSTRAINTS_DIR = "python/constraints/"
#: The typecheck-and-lint job's lock: the ruff and import-linter the hooks run.
LINT_LOCK = "python/constraints/typecheck-and-lint-py3.11.txt"
PRE_COMMIT = ".pre-commit-config.yaml"
RELEASE_TOOLCHAIN = frozenset(
    {"python/constraints/release-py3.11.txt", "python/constraints/lock-py3.11.txt"}
)
# What lock-refresh.yml regenerates with the lock and adds to its commit. A
# change anywhere else is not a lock refresh.
DERIVED_FILES = frozenset({"python/README.md", "README.md", "ARCHITECTURE.md", PRE_COMMIT})
DERIVED_DIRS = ("docs/", "website/content/", "website/public/")
#: The derived pages are text; anything else under those directories (an image,
#: ``CNAME``, a script) is never something the refresh rewrites.
DERIVED_SUFFIXES = (".md", ".mdx", ".txt")

_PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+?)(?:\s+\\)?$")
_RELEASE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_CALENDAR_MAJOR = 1000
#: A version number as the derived pages print it (``1.2.24``, ``0.9.0``, ``2.0.0rc1``).
_VERSION_TOKEN = re.compile(r"(?<![\d.])\d+(?:\.\d+)+(?:[a-z]+\d+)*(?!\w)")
#: The ruff-pre-commit repo's `rev:` line (its tags are `v<ruff version>`).
_RUFF_REV = re.compile(
    r"^(\s*- repo: https://github\.com/astral-sh/ruff-pre-commit\n\s+rev: )v\S+$",
    re.MULTILINE,
)
#: The lint-imports hook's pinned dependency.
_IMPORT_LINTER_DEP = re.compile(r"(?<![\w-])(import-linter==)[^\s,\]]+")


class UnparseableLock(ValueError):
    """A constraints line is neither a comment nor ``name==version``."""


class PreCommitSyncError(RuntimeError):
    """The lint lock or `.pre-commit-config.yaml` lacks a pin the sync rewrites."""


@dataclass
class Verdict:
    """The classifier's answer and the reasons behind a refusal."""

    eligible: bool
    bumps: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def canonical(name: str) -> str:
    """The PEP 503 normalized form of a package name."""
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_pins(text: str, path: str) -> dict[str, str]:
    """Map each package pinned in a constraints file to its version."""
    pins: dict[str, str] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("--hash="):
            continue  # a hashed lock (#2113) puts each pin's hashes on continuation lines
        match = _PIN.match(line)
        if not match:
            raise UnparseableLock(f"{path}:{number}: not a `name==version` pin: {line!r}")
        pins[canonical(match[1])] = match[2]
    return pins


def is_patch_bump(old: str, new: str) -> bool:
    """True when ``old`` to ``new`` moves only the patch number of a semver release."""
    before, after = _RELEASE.match(old), _RELEASE.match(new)
    if not before or not after:
        return False
    major, minor, patch = (int(part) for part in before.groups())
    new_major, new_minor, new_patch = (int(part) for part in after.groups())
    if (major, minor) != (new_major, new_minor):
        return False
    if major >= _CALENDAR_MAJOR or (major, minor) == (0, 0):
        return False
    return new_patch > patch


def is_minor_bump(old: str, new: str) -> bool:
    """True when ``old`` to ``new`` raises the minor number of a stable 1.x or later release."""
    before, after = _RELEASE.match(old), _RELEASE.match(new)
    if not before or not after:
        return False
    major, minor, _patch = (int(part) for part in before.groups())
    new_major, new_minor, _new_patch = (int(part) for part in after.groups())
    return major == new_major and 1 <= major < _CALENDAR_MAJOR and new_minor > minor


def bump_kind(old: str, new: str) -> str | None:
    """``patch`` or ``minor`` when the auto lane may take ``old`` to ``new``, else ``None``."""
    if is_patch_bump(old, new):
        return "patch"
    if is_minor_bump(old, new):
        return "minor"
    return None


def _why_not_patch(old: str, new: str) -> str:
    before, after = _RELEASE.match(old), _RELEASE.match(new)
    if not before or not after:
        return "not a plain X.Y.Z release"
    old_parts = tuple(int(part) for part in before.groups())
    new_parts = tuple(int(part) for part in after.groups())
    if new_parts < old_parts:
        return "a downgrade"
    if old_parts[0] >= _CALENDAR_MAJOR:
        return "a calendar version"
    if old_parts[0] != new_parts[0]:
        return "a major bump"
    if old_parts[:2] == (0, 0):
        return "a 0.0.x release, where any bump may break"
    if old_parts[1] != new_parts[1]:
        return "a 0.x minor bump" if old_parts[0] == 0 else "a minor bump"
    return "not a patch bump"


def _lock_pin(lock_text: str, package: str) -> str:
    for line in lock_text.splitlines():
        if line.startswith(f"{package}=="):
            return line.split("==", 1)[1].strip()
    raise PreCommitSyncError(f"{package} is not pinned in {LINT_LOCK.rsplit('/', 1)[1]}")


def sync_pre_commit_pins(config_text: str, lint_lock_text: str) -> str:
    """Return ``config_text`` with its ruff and import-linter pins taken from the lock.

    Rewrites the ruff-pre-commit ``rev:`` to ``v<ruff pin>`` and the
    lint-imports hook's ``import-linter==`` dependency to the import-linter
    pin, and leaves every other byte alone (a YAML round trip would drop the
    comments). Raises :class:`PreCommitSyncError` when either pin or either
    line is missing, so a renamed hook fails the refresh instead of leaving the
    hooks behind the lock.
    """
    ruff = _lock_pin(lint_lock_text, "ruff")
    import_linter = _lock_pin(lint_lock_text, "import-linter")
    synced, revs = _RUFF_REV.subn(lambda m: f"{m.group(1)}v{ruff}", config_text)
    synced, deps = _IMPORT_LINTER_DEP.subn(lambda m: f"{m.group(1)}{import_linter}", synced)
    if revs != 1:
        raise PreCommitSyncError(
            f"expected one astral-sh/ruff-pre-commit `rev:` in {PRE_COMMIT}, found {revs}"
        )
    if deps != 1:
        raise PreCommitSyncError(f"expected one import-linter== pin in {PRE_COMMIT}, found {deps}")
    return synced


def is_derived(path: str) -> bool:
    """True when ``path`` is one of the files lock-refresh.yml regenerates with the lock."""
    return path in DERIVED_FILES or path.startswith(DERIVED_DIRS)


def moved_versions(
    before: Mapping[str, str | None], after: Mapping[str, str | None]
) -> frozenset[str]:
    """Every version a constraints file pins at the head and did not pin it at the base.

    The derived pages may print only these new versions. A file that does not
    parse contributes nothing (the caller reports it).
    """
    versions: set[str] = set()
    for path, new_text in after.items():
        if not path.startswith(CONSTRAINTS_DIR) or new_text is None:
            continue
        old_text = before.get(path)
        try:
            old_pins = parse_pins(old_text, path) if old_text is not None else {}
            new_pins = parse_pins(new_text, path)
        except UnparseableLock:
            continue
        versions.update(v for name, v in new_pins.items() if old_pins.get(name) != v)
    return frozenset(versions)


def derived_problems(
    path: str,
    old: str | None,
    new: str | None,
    *,
    versions: frozenset[str],
    lint_lock: str | None,
) -> list[str]:
    """Why the regenerated ``path`` is not what the moved lock implies; empty when it is.

    ``versions`` is :func:`moved_versions` of the same diff and ``lint_lock`` the
    head's typecheck-and-lint lock. The check is on content, not on the path:
    the pre-commit config must be exactly the sync of the base config, and a page
    may change only version numbers, each to one of ``versions``, line for line.
    """
    if path != PRE_COMMIT and not path.endswith(DERIVED_SUFFIXES):
        return [f"`{path}` is not a page the lock refresh regenerates"]
    if old is None or new is None:
        return [f"`{path}` was {'added' if old is None else 'removed'}, not regenerated"]
    if path == PRE_COMMIT:
        if lint_lock is None:
            return [f"`{path}` changed but the head has no `{LINT_LOCK}` to check it against"]
        try:
            expected = sync_pre_commit_pins(old, lint_lock)
        except PreCommitSyncError as exc:
            return [f"`{path}`: {exc}"]
        if new != expected:
            return [f"`{path}` changed beyond the ruff and import-linter pins of the lint lock"]
        return []
    old_lines, new_lines = old.split("\n"), new.split("\n")
    if len(old_lines) != len(new_lines):
        return [f"`{path}` gained or lost lines; a regenerated page only moves versions"]
    for number, (before_line, after_line) in enumerate(
        zip(old_lines, new_lines, strict=True), start=1
    ):
        if before_line == after_line:
            continue
        # Blank out every version: what is left must be the same line.
        if _VERSION_TOKEN.sub("\x00", before_line) != _VERSION_TOKEN.sub("\x00", after_line):
            return [f"`{path}:{number}` changed more than a version number"]
        pairs = zip(
            _VERSION_TOKEN.findall(before_line), _VERSION_TOKEN.findall(after_line), strict=True
        )
        stray = sorted({b for a, b in pairs if a != b and b not in versions})
        if stray:
            return [f"`{path}:{number}` names {', '.join(stray)}, a version no lock pin moved to"]
    return []


def classify(
    changed: list[str],
    before: Mapping[str, str | None],
    after: Mapping[str, str | None],
    *,
    allow_minor: bool = False,
    lint_lock: str | None = None,
) -> Verdict:
    """Classify one lock-refresh diff.

    Args:
        changed: every path the commit changed, from the repository root.
        before: each changed file's text at the base, or None if absent.
        after: the same at the head.
        allow_minor: also approve a stable minor bump (the auto lane, ADR 0031).
        lint_lock: the head's typecheck-and-lint lock, which a changed
            ``.pre-commit-config.yaml`` must follow. Defaults to ``after``'s copy.
    """
    reasons: list[str] = []
    # (package, old, new) -> files, so a pin repeated across files is one line.
    moved: dict[tuple[str, str, str], list[str]] = {}
    versions = moved_versions(before, after)
    head_lint_lock = after.get(LINT_LOCK) if lint_lock is None else lint_lock
    for path in sorted(changed):
        if not path.startswith(CONSTRAINTS_DIR):
            if not is_derived(path):
                reasons.append(f"`{path}` is not a file the lock refresh writes")
            else:
                reasons += derived_problems(
                    path,
                    before.get(path),
                    after.get(path),
                    versions=versions,
                    lint_lock=head_lint_lock,
                )
            continue
        if path in RELEASE_TOOLCHAIN:
            reasons.append(f"`{path}` is the release toolchain lock (ADR 0011 rule 3)")
            continue
        old_text, new_text = before.get(path), after.get(path)
        if old_text is None or new_text is None:
            reasons.append(f"`{path}` was {'added' if old_text is None else 'removed'}")
            continue
        try:
            old_pins, new_pins = parse_pins(old_text, path), parse_pins(new_text, path)
        except UnparseableLock as exc:
            reasons.append(str(exc))
            continue
        for name in sorted(old_pins.keys() - new_pins.keys()):
            reasons.append(f"{name} was removed from `{path}`")
        for name in sorted(new_pins.keys() - old_pins.keys()):
            reasons.append(f"{name} {new_pins[name]} was added to `{path}`")
        for name in sorted(old_pins.keys() & new_pins.keys()):
            if old_pins[name] != new_pins[name]:
                moved.setdefault((name, old_pins[name], new_pins[name]), []).append(path)

    bumps: list[str] = []
    for (name, old, new), files in sorted(moved.items()):
        where = f"{len(files)} file{'s' if len(files) != 1 else ''}"
        line = f"{name} {old} → {new} ({where})"
        bumps.append(line)
        if not (is_patch_bump(old, new) or (allow_minor and is_minor_bump(old, new))):
            reasons.append(f"{line}: {_why_not_patch(old, new)}")
    if not moved and not reasons:
        reasons.append("no pin moved")
    return Verdict(eligible=not reasons, bumps=bumps, reasons=reasons)


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",  # a page that is not UTF-8 is compared, and refused, as text
    ).stdout


def _show(rev: str, path: str) -> str | None:
    result = subprocess.run(
        ["git", "cat-file", "-e", f"{rev}:{path}"], capture_output=True, check=False
    )
    if result.returncode != 0:
        return None
    return _git("show", f"{rev}:{path}")


def classify_revisions(base: str, head: str, *, allow_minor: bool = False) -> Verdict:
    """Classify the commit range ``base..head`` of the current repository."""
    changed = [p for p in _git("diff", "--name-only", base, head, "--").splitlines() if p]
    # Every changed file the classifier may approve is read, so each is checked
    # on its content (#1979); a path outside the list is refused unread.
    readable = [
        p
        for p in changed
        if p.startswith(CONSTRAINTS_DIR)
        or p == PRE_COMMIT
        or (is_derived(p) and p.endswith(DERIVED_SUFFIXES))
    ]
    before = {path: _show(base, path) for path in readable}
    after = {path: _show(head, path) for path in readable}
    return classify(
        changed, before, after, allow_minor=allow_minor, lint_lock=_show(head, LINT_LOCK)
    )


def render(verdict: Verdict, *, allow_minor: bool = False) -> str:
    """The verdict as the Markdown the workflow puts in the PR body."""
    kinds = "a patch or a minor bump" if allow_minor else "a patch bump"
    lines = [
        f"**Auto-merge: eligible.** Every changed pin is {kinds} (ADR 0029, ADR 0031)."
        if verdict.eligible
        else "**Auto-merge: not eligible.** A maintainer merges this refresh (ADR 0029, ADR 0031):"
    ]
    lines += [f"- {reason}" for reason in verdict.reasons]
    if verdict.bumps:
        lines += ["", "<details><summary>Pins moved</summary>", ""]
        lines += [f"- {bump}" for bump in verdict.bumps]
        lines += ["", "</details>"]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="HEAD~1", help="the commit before the refresh")
    parser.add_argument("--head", default="HEAD", help="the refresh commit")
    parser.add_argument(
        "--allow-minor",
        action="store_true",
        help="also approve a stable minor bump: the auto lane's rule (ADR 0031)",
    )
    args = parser.parse_args(argv)
    try:
        verdict = classify_revisions(args.base, args.head, allow_minor=args.allow_minor)
    except subprocess.CalledProcessError as exc:
        print(f"git failed: {exc.stderr or exc}", file=sys.stderr)
        return 2
    print(render(verdict, allow_minor=args.allow_minor))
    return 0 if verdict.eligible else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
