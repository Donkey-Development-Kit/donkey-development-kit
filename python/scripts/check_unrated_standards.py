"""List team issues whose standards check is still unrated (#2078).

``check_issue_standards.py`` (#2022) labels a team issue ``standards/needs-rating``
and leaves the rating to a person or an agent. Nothing says so when that does not
happen: 29 issues filed in one batch stayed unrated until they were found by hand.

This script reads ``gh issue list --json ...`` on stdin and prints a Markdown list
of the issues that have carried the label for more than ``--days``, oldest first.
It prints nothing when there are none. The ``Unrated standards`` workflow writes
the list to the job summary. It is a reminder, not a gate, and it never edits,
labels or closes an issue.

    gh issue list --label standards/needs-rating --state open --limit 200 \\
        --json number,title,url,createdAt | python scripts/check_unrated_standards.py
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from typing import Any

#: Older than this and an unrated issue is listed (#2078).
UNRATED_DAYS = 2


def _parse(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def _cell(text: str) -> str:
    """One table-safe line: no pipe, no newline, no HTML or mention from the title."""
    flat = " ".join(text.split()).replace("|", "\\|")
    return flat.replace("<", "&lt;").replace(">", "&gt;").replace("@", "@\u200b")


def unrated(issues: list[dict[str, Any]], *, now: datetime, days: int) -> list[dict[str, Any]]:
    """The issues created more than ``days`` days before ``now``, oldest first."""
    cutoff = now - timedelta(days=days)
    old = [i for i in issues if _parse(i["createdAt"]) < cutoff]
    return sorted(old, key=lambda i: (_parse(i["createdAt"]), i["number"]))


def render(issues: list[dict[str, Any]], *, now: datetime, days: int) -> str:
    """The Markdown report, or an empty string when nothing is overdue."""
    if not issues:
        return ""
    rows = "\n".join(
        f"| [#{i['number']}]({i['url']}) | {(now - _parse(i['createdAt'])).days} "
        f"| {_cell(i['title'])} |"
        for i in issues
    )
    return (
        f"## {len(issues)} issue(s) still `standards/needs-rating` after {days} days\n\n"
        "Rate each one in a new comment that starts with `<!-- ddk-standards-rating -->`, "
        "then swap the label for `standards/rated`.\n\n"
        "| Issue | Days open | Title |\n|---|---|---|\n"
        f"{rows}\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--days", type=int, default=UNRATED_DAYS)
    parser.add_argument("--now", help="ISO timestamp to measure age from (tests)")
    args = parser.parse_args(argv)
    now = _parse(args.now) if args.now else datetime.now(timezone.utc)
    issues = json.load(sys.stdin)
    sys.stdout.write(render(unrated(issues, now=now, days=args.days), now=now, days=args.days))
    return 0


if __name__ == "__main__":
    sys.exit(main())
