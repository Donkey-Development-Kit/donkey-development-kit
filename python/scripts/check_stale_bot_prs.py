"""List dependency-bot PRs that have been open too long (#1951).

Renovate merges its own patch, minor and digest PRs once ``ci-ok`` is green
(ADR 0027), and the lock-refresh auto lane does the same (ADR 0031), so an
eligible bot PR is gone within a day of opening. One that is still open after
ten days is stuck: a red or missing ``ci-ok``, a conflict, auto-merge that was
never armed, or a PR that needs a person (a major, or the manual lock-refresh
lane). Nothing said so. The Dependency Dashboard lists the PRs but notifies
nobody.

This script reads ``gh pr list --json ...`` on stdin and prints a Markdown
report of the bot PRs older than ``--days``, with each one's age, whether
auto-merge is armed, the state of ``ci-ok`` and the likely cause. It prints
nothing when no bot PR is stale. The ``Stale bot PRs`` workflow turns the report
into one tracking issue and closes that issue when the report is empty.

    gh pr list --state open --limit 200 --json \\
        number,title,url,author,createdAt,headRefName,isDraft,mergeable,\\
autoMergeRequest,statusCheckRollup | python scripts/check_stale_bot_prs.py

A bot PR is one whose author is a bot, or whose branch is a lock-refresh branch
(``bot/lock-refresh``, ``bot/lock-refresh-auto``): those are opened with an app
token, whose author GitHub does not always flag as a bot.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

#: Older than this and a bot PR is reported (ADR 0027 phase 2, #1951).
STALE_DAYS = 10

_LOCK_REFRESH_PREFIX = "bot/lock-refresh"
_MANUAL_LANE = "bot/lock-refresh"
_REQUIRED_CHECK = "ci-ok"

_FAILED = {"FAILURE", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"}


@dataclass(frozen=True)
class StalePr:
    """One bot PR past the age limit, and what is holding it."""

    number: int
    title: str
    url: str
    age_days: int
    armed: bool
    ci_ok: str
    cause: str


def is_bot_pr(pr: dict[str, Any]) -> bool:
    """Whether a bot opened ``pr``."""
    author = pr.get("author") or {}
    branch = str(pr.get("headRefName") or "")
    return bool(author.get("is_bot")) or branch.startswith(_LOCK_REFRESH_PREFIX)


def ci_ok_state(rollup: list[dict[str, Any]] | None) -> str:
    """The latest ``ci-ok`` result: ``pass``, ``fail``, ``pending``, ``skipped`` or ``missing``."""
    state = "missing"
    for check in rollup or []:
        if check.get("name") == _REQUIRED_CHECK:  # a check run
            if check.get("status") != "COMPLETED":
                state = "pending"
            elif check.get("conclusion") in ("SUCCESS", "NEUTRAL"):
                state = "pass"
            elif check.get("conclusion") == "SKIPPED":
                state = "skipped"
            else:
                state = "fail"
        elif check.get("context") == _REQUIRED_CHECK:  # a commit status
            raw = check.get("state")
            state = "pass" if raw == "SUCCESS" else "pending" if raw == "PENDING" else "fail"
    return state


def _cause(pr: dict[str, Any], ci_ok: str, armed: bool) -> str:
    if pr.get("mergeable") == "CONFLICTING":
        return "merge conflict: rebase it, or close it and let the bot reopen"
    if ci_ok == "fail":
        return "`ci-ok` is red: fix the failure, or close the PR"
    if ci_ok == "missing":
        return "`ci-ok` never reported: CI did not run on this head"
    if ci_ok in ("pending", "skipped"):
        return f"`ci-ok` is {ci_ok}: check the run"
    if armed:
        return "green and armed but still open: check the branch rules"
    branch = str(pr.get("headRefName") or "")
    if branch == _MANUAL_LANE:
        return "the manual lock-refresh lane: it needs a maintainer (ADR 0031)"
    if "major" in str(pr.get("title") or "").lower() or "-major-" in branch:
        return "a major update: a bot never merges it, so it needs a maintainer"
    return "green, but auto-merge is not armed: arm it or merge it"


def stale_prs(prs: list[dict[str, Any]], *, now: datetime, days: int = STALE_DAYS) -> list[StalePr]:
    """The bot PRs open for more than ``days`` days, oldest first."""
    limit = now - timedelta(days=days)
    found: list[StalePr] = []
    for pr in prs:
        if not is_bot_pr(pr):
            continue
        created = datetime.fromisoformat(str(pr["createdAt"]).replace("Z", "+00:00"))
        if created >= limit:
            continue
        armed = pr.get("autoMergeRequest") is not None
        ci_ok = ci_ok_state(pr.get("statusCheckRollup"))
        found.append(
            StalePr(
                number=int(pr["number"]),
                title=str(pr.get("title") or ""),
                url=str(pr.get("url") or ""),
                age_days=(now - created).days,
                armed=armed,
                ci_ok=ci_ok,
                cause=_cause(pr, ci_ok, armed),
            )
        )
    return sorted(found, key=lambda item: (-item.age_days, item.number))


def _cell(text: str) -> str:
    """``text`` safe inside a Markdown table cell."""
    return " ".join(text.replace("|", "\\|").split())


def render(found: list[StalePr], *, days: int = STALE_DAYS) -> str:
    """The Markdown report, or an empty string when nothing is stale."""
    if not found:
        return ""
    lines = [
        f"{len(found)} dependency-bot PR(s) have been open for more than {days} days. "
        "An eligible bot PR merges itself within a day of opening (ADR 0027, ADR 0031), "
        "so each of these is stuck.",
        "",
        "| PR | Title | Age | Auto-merge | `ci-ok` | Likely cause |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in found:
        lines.append(
            f"| [#{item.number}]({item.url}) | {_cell(item.title)} | {item.age_days} d | "
            f"{'armed' if item.armed else 'not armed'} | {item.ci_ok} | {_cell(item.cause)} |"
        )
    lines += [
        "",
        "This issue is kept by the `Stale bot PRs` workflow "
        "(`.github/workflows/stale-bot-prs.yml`, #1951). It updates every week "
        "and closes when the list is empty.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--days", type=int, default=STALE_DAYS)
    parser.add_argument("--now", help="the current time, ISO 8601 (default: now, UTC)")
    args = parser.parse_args(argv)

    now = (
        datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        if args.now
        else datetime.now(timezone.utc)
    )
    prs = json.load(sys.stdin)
    sys.stdout.write(render(stale_prs(prs, now=now, days=args.days), days=args.days))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
