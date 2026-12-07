"""Post a standards check on every new or edited issue (#2022).

``.github/workflows/issue-standards.yml`` runs this on ``issues`` events. The
script reads one issue (title, body, author association), looks for the places
where the request touches a DDK standard, and renders one sticky comment:

- for the team (``OWNER``, ``MEMBER``, ``COLLABORATOR``), a table of the
  categories below, each with what the keyword net detected and an unrated cell
  for a maintainer or an agent to fill in;
- for everyone else, a short note with only the actionable items (a pasted
  credential, a vulnerability-shaped report, missing bug-template fields), or
  nothing at all when there is nothing to say.

The detector is a keyword net, not a judge: it finds candidates, a person
decides. It never reads the network and never echoes a matched credential back.
Public references only: the comment is public, so it names no internal tooling.

    python scripts/check_issue_standards.py --file body.md --title "Add X"
    python scripts/check_issue_standards.py --json-in issue.json --out-dir out
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

MARKER = "<!-- ddk-standards-check -->"
#: Present in comments the script may rewrite on every edit (community notes).
AUTO_MARKER = "<!-- ddk-standards-check:auto -->"
UNRATED = "_to rate_"
TEAM_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})

LABEL_NEEDS_RATING = "standards/needs-rating"
LABEL_FLAGGED = "standards/flagged"

_ADVISORY_URL = (
    "https://github.com/Donkey-Development-Kit/donkey-development-kit/security/advisories/new"
)


@dataclass(frozen=True)
class Category:
    """One row of the team table."""

    id: str
    name: str
    reference: str


CATEGORIES: tuple[Category, ...] = (
    Category("security", "Security and secrets", "SECURITY.md"),
    Category("refusals", "Refusals (the do-not-build list)", "ARCHITECTURE.md"),
    Category("layering", "Layering and ADRs", "ARCHITECTURE.md, docs/adr/README.md"),
    Category("api", "API stability and breaking changes", "ARCHITECTURE.md (API tiers)"),
    Category("verification", "Verification discipline", "docs/verified-apis.md"),
    Category("lockstep", "Cross-surface lockstep and docs", "CONTRIBUTING.md"),
    Category("dependencies", "Dependencies and licenses", "docs/dependency-updates.md"),
    Category("completeness", "Issue completeness", "CONTRIBUTING.md"),
)
_CATEGORY_IDS = frozenset(c.id for c in CATEGORIES)

#: "all" findings reach community authors; "team" findings only the team table.
_ALL = "all"
_TEAM = "team"


@dataclass(frozen=True)
class Finding:
    """One thing the keyword net noticed."""

    category: str
    text: str
    audience: str = _TEAM


@dataclass(frozen=True)
class Rule:
    """A regex over the issue text and the finding it raises."""

    category: str
    pattern: re.Pattern[str]
    text: str
    audience: str = _TEAM


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


#: Credential shapes. Run on the raw body (an HTML comment still ships the text).
#: A placeholder value (``<...>``, ``***``, ``$VAR``, ``redacted``) does not count.
_PLACEHOLDER = r"(?!<|\*|\$|\{|\.\.\.|x{3}|your|redacted|changeme|example|none|null|true|false)"
_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    _rx(
        r"\b(client[_-]?secret|api[_-]?key|password|secret|token)\b[\"']?\s*[:=]\s*[\"']?"
        + _PLACEHOLDER
        + r"[^\s\"'<>,;]{8,}"
    ),
)

_SECRET_TEXT = (
    "Looks like a credential was pasted. Treat it as exposed: rotate it first, then edit "
    "the issue to remove it (the edit history keeps the old text, so rotating matters more)."
)

RULES: tuple[Rule, ...] = (
    Rule(
        "security",
        _rx(
            r"\bCVE-\d{4}-\d+|\bRCE\b|remote code execution|\bvulnerabilit(?:y|ies)\b"
            r"|\bexploit(?:able)?\b|auth(?:entication|orization)? bypass"
            r"|privilege escalation|\bSSRF\b|\bXSS\b|path traversal|injection bypass"
        ),
        "Reads like a security report. If it is one, please report it privately instead: "
        f"{_ADVISORY_URL}",
        _ALL,
    ),
    Rule(
        "refusals",
        _rx(
            r"client[- ]side (?:polic(?:y|ies)|guardrails?|semantic cach\w*)"
            r"|enforce\w* (?:the )?polic(?:y|ies) (?:in|inside|on) the (?:client|sdk|agent)"
        ),
        "Asks for client-side policy enforcement or caching: the platform owns it, "
        "the SDK makes it reachable and typed.",
    ),
    Rule(
        "refusals",
        _rx(
            r"(?:provisioning|declarative) control[- ]plane"
            r"|control[- ]plane (?:for|to) provision\w*"
            r"|declarative provisioning|approval (?:ui|queue|workflow|dashboard)"
            r"|eval(?:uation)? (?:framework|harness)|(?:embedded|in-process) gateway"
            r"|gateway in (?:the )?(?:agent )?process|kill[- ]switch|trusted agent identity"
            r"|(?:own|custom|home-?grown) a2a (?:protocol|implementation)"
            r"|re-?implement\w* (?:the )?(?:agent scanners?|a2a)"
        ),
        "Touches the do-not-build list (control plane, approval UI, eval framework, "
        "in-process gateway, Kill Switch, Trusted Agent Identity, own A2A): "
        "check ARCHITECTURE.md before proposing code.",
    ),
    Rule(
        "layering",
        _rx(
            r"import[- ]linter|lint-imports|layer(?:ed|ing)? (?:architecture|contract)"
            r"|new top-level (?:module|package)"
            r"|\bcore\b[^.\n]{0,40}\b(?:import|depend)\w*[^.\n]{0,40}"
            r"\b(?:langgraph|langchain|openai|crewai|llamaindex|autogen)"
        ),
        "Touches the layer contracts: a new module or a changed contract needs an ADR "
        "in the same PR.",
    ),
    Rule(
        "api",
        _rx(
            r"breaking change|__all__|stability tier|donkey_kit\.experimental"
            r"|\b(?:rename|remove|drop|deprecate)\w*\b[^.\n]{0,60}"
            r"\b(?:public|export\w*|symbol|class|function|method|parameter|kwarg|argument|api)\b"
        ),
        "May change the public API: name the stability tier and the deprecation path, "
        "and mark breaking changes.",
    ),
    Rule(
        "verification",
        _rx(
            r"\bendpoints?\b|\bx-[a-z0-9]+(?:-[a-z0-9]+)+\b|\bunverified\b|blocked on verification"
        ),
        "Names an endpoint or header: cite its evidence in docs/verified-apis.md "
        "and never guess one (section 0.3).",
    ),
    Rule(
        "lockstep",
        _rx(
            r"\bnew (?:public )?(?:function|class|parameter|argument|kwarg|flag|option"
            r"|cli command|subcommand|adapter|extra)\b"
            r"|\bdonkey (?:init|doctor|mock|test|dev|scan|publish|verify|expose|preflight)\b"
        ),
        "A capability on several surfaces changes on all of them together "
        "(SDK, website/, docs/verified-apis.md, README), or the gap is recorded.",
    ),
    Rule(
        "dependencies",
        _rx(
            r"\b(?:new|add\w*|requir\w*)\b[^.\n]{0,40}"
            r"\b(?:dependency|dependencies|package|library)\b"
            r"|upper (?:pin|bound)|\bceilings?\b|pin(?:ned)? (?:to|below)\b"
            r"|\bpinning\b|\bpydantic\b"
        ),
        "Touches dependencies: extras are floors, never ceilings, and the base install "
        "stays small (docs/dependency-updates.md).",
    ),
    Rule(
        "dependencies",
        _rx(r"\b(?:a|l)?gpl\b|\bsspl\b|\bbsl\b"),
        "Names a copyleft license: the dependency-review job denies GPL and AGPL.",
    ),
)

_HEADING = re.compile(r"^###\s+(.+?)\s*$", re.MULTILINE)
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_EMPTY_VALUES = frozenset({"", "_no response_", "n/a", "none"})
_BOILERPLATE = "Before you file"

#: Bug-form fields worth a friendly nudge when they arrive empty.
_BUG_FIELDS = (
    ("SDK version", "the SDK version"),
    ("Steps to reproduce", "steps to reproduce"),
    ("`donkey --json doctor` output", "the `donkey --json doctor` output"),
)


def sections(body: str) -> dict[str, str]:
    """Issue-form sections keyed by their ``###`` heading, content stripped."""
    found = list(_HEADING.finditer(body))
    out: dict[str, str] = {}
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(body)
        out[m.group(1)] = body[m.end() : end].strip()
    return out


def _scan_text(title: str, body: str) -> str:
    """The text the rules read: no HTML comments and no form boilerplate."""
    stripped = _HTML_COMMENT.sub("", body)
    found = list(_HEADING.finditer(stripped))
    parts = [title, stripped[: found[0].start()] if found else stripped]
    parts += [v for k, v in sections(stripped).items() if k != _BOILERPLATE]
    return "\n".join(parts)


@dataclass(frozen=True)
class Result:
    """What the keyword net found, plus who the author is."""

    team: bool
    findings: tuple[Finding, ...]

    def by_category(self, category: str) -> tuple[str, ...]:
        """The finding texts of one category, in order."""
        return tuple(f.text for f in self.findings if f.category == category)

    @property
    def flagged(self) -> bool:
        """Whether a security finding fired."""
        return any(f.category == "security" for f in self.findings)


def check(title: str, body: str | None, *, team: bool) -> Result:
    """Run every rule over one issue. Pure: no network, no clock."""
    raw = body or ""
    text = _scan_text(title, raw)
    findings: list[Finding] = []
    # The raw body: a credential inside an HTML comment is still published.
    if any(p.search(f"{title}\n{raw}") for p in _SECRET_PATTERNS):
        findings.append(Finding("security", _SECRET_TEXT, _ALL))
    for rule in RULES:
        if rule.pattern.search(text):
            findings.append(Finding(rule.category, rule.text, rule.audience))
    secs = sections(_HTML_COMMENT.sub("", raw))
    if "What happened" in secs:  # the bug form
        missing = [
            label
            for key, label in _BUG_FIELDS
            if secs.get(key, "").strip().lower() in _EMPTY_VALUES
        ]
        if missing:
            findings.append(
                Finding(
                    "completeness",
                    f"The bug form is missing {', '.join(missing)}: it speeds up triage.",
                    _ALL,
                )
            )
    if team and _BOILERPLATE not in secs and not re.search(r"done when", text, re.IGNORECASE):
        findings.append(
            Finding("completeness", "No **Done when** list: the issue is the plan.", _TEAM)
        )
    deduped = dict.fromkeys(findings)
    return Result(team=team, findings=tuple(deduped))


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def render(result: Result, *, had_comment: bool = False) -> str:
    """The sticky comment, or ``""`` when a community issue has nothing to flag.

    ``had_comment`` says a note is already posted, so an issue that was fixed
    gets a resolved note instead of silence.
    """
    if result.team:
        return _render_team(result)
    shown = [f for f in result.findings if f.audience == _ALL]
    if not shown:
        if not had_comment:
            return ""
        return (
            f"{MARKER}\n{AUTO_MARKER}\n## Thanks for the report\n\n"
            "The automated check has nothing left to flag.\n"
        )
    items = "\n".join(f"- {f.text}" for f in shown)
    return (
        f"{MARKER}\n{AUTO_MARKER}\n## Thanks for the report\n\n"
        f"A quick automated check found something worth a look:\n\n{items}\n\n"
        "This note updates itself when you edit the issue.\n"
    )


def _render_team(result: Result) -> str:
    rows = []
    for c in CATEGORIES:
        detected = "<br>".join(f"⚠️ {_cell(t)}" for t in result.by_category(c.id)) or "–"
        rows.append(f"| {c.name} | {detected} | {UNRATED} | {_cell(c.reference)} |")
    table = "\n".join(rows)
    return (
        f"{MARKER}\n## DDK standards check\n\n"
        "Automated and keyword-based: it finds candidates, a person decides. Rate each category "
        "with ✅ (conforms), ⚠️ (differs: needs a maintainer's go in this issue before any edit), "
        "❌ (breaks a standard: propose a conforming alternative) or n/a, with one line of why, "
        "in a new comment that starts with `<!-- ddk-standards-rating -->`. This table is "
        "written by a bot and keeps refreshing when the issue is edited, so its rating "
        "cells stay empty.\n\n"
        "| Category | Detected automatically | Rating | Reference |\n|---|---|---|---|\n"
        f"{table}\n"
    )


def fresh(existing: str) -> bool:
    """Whether an existing comment may be rewritten (no human rating in it yet)."""
    if AUTO_MARKER in existing:
        return True
    return existing.count(UNRATED) == len(CATEGORIES)


def decide(result: Result, existing: str | None) -> tuple[str, str, tuple[str, ...]]:
    """Return ``(action, comment, labels)``.

    ``action`` is ``create``, ``update``, ``keep`` (a human rated it) or ``skip``
    (nothing to say). ``labels`` are added to the issue.
    """
    if existing is not None and not fresh(existing):
        return "keep", "", ()
    comment = render(result, had_comment=existing is not None)
    labels: list[str] = []
    if result.team and existing is None:
        labels.append(LABEL_NEEDS_RATING)
    if result.flagged:
        labels.append(LABEL_FLAGGED)
    if existing is None:
        return ("create" if comment else "skip"), comment, tuple(labels)
    if comment.strip() == existing.strip():
        return "keep", "", ()
    return "update", comment, tuple(labels)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument(
        "--json-in", type=Path, help="`gh issue view --json title,body,authorAssociation`"
    )
    src.add_argument("--file", type=Path, help="an issue body, for a local dry run")
    parser.add_argument("--title", default="", help="with --file")
    parser.add_argument(
        "--community", action="store_true", help="with --file: render the community note"
    )
    parser.add_argument(
        "--existing-comment", type=Path, help="the body of the comment already posted"
    )
    parser.add_argument(
        "--out-dir", type=Path, help="write comment.md, labels.txt, action.txt here"
    )
    args = parser.parse_args(argv)

    if args.json_in:
        issue = json.loads(args.json_in.read_text(encoding="utf-8"))
        title, body = issue.get("title") or "", issue.get("body") or ""
        team = issue.get("authorAssociation") in TEAM_ASSOCIATIONS
    else:
        title, body, team = args.title, args.file.read_text(encoding="utf-8"), not args.community
    existing = args.existing_comment.read_text(encoding="utf-8") if args.existing_comment else None

    action, comment, labels = decide(check(title, body, team=team), existing)
    if args.out_dir is None:
        sys.stdout.write(comment)
        return 0
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "comment.md").write_text(comment, encoding="utf-8")
    (args.out_dir / "labels.txt").write_text(
        "".join(f"{lab}\n" for lab in labels), encoding="utf-8"
    )
    (args.out_dir / "action.txt").write_text(action + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
