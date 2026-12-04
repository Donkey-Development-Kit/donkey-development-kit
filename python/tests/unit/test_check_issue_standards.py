"""``scripts/check_issue_standards.py``: the issue standards check from #2022.

Every new or edited issue gets one sticky comment. The team sees a table of
categories to rate, everyone else a short note with only the actionable items.
The script is a keyword net: it never reads the network and never echoes a
matched credential back into the public comment.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_issue_standards.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ddk_check_issue_standards", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the script's dataclasses look their module up
    spec.loader.exec_module(module)
    return module


cis = _load()

_DONE = "## Done when\n- [ ] it works\n"
_FAKE_KEY = "sk-" + "a1B2c3D4e5F6g7H8i9J0"
# Built at runtime so gitleaks does not read the test's own fixtures as a leak.
_FAKE_SECRET = "Zq8vK2mP9" + "xLw4NtR"


def _cats(result: object) -> set[str]:
    return {f.category for f in result.findings}  # type: ignore[attr-defined]


def _team(title: str, body: str = _DONE) -> object:
    return cis.check(title, body, team=True)


@pytest.mark.parametrize(
    ("category", "body"),
    [
        ("security", "This is a remote code execution in the transport."),
        ("security", "See CVE-2026-1234 for the details."),
        ("security", "headers: Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123456789"),
        ("refusals", "Enforce the policy in the SDK, client-side policy enforcement."),
        ("refusals", "Add an approval queue for tool calls."),
        ("refusals", "Ship our own A2A protocol implementation."),
        ("layering", "Add a new top-level module for caching."),
        ("layering", "Relax the import-linter contract for core."),
        ("api", "Rename the public class Foo and remove the old name."),
        ("api", "This is a breaking change to __all__."),
        ("verification", "Call the new endpoint the gateway exposes."),
        ("verification", "Send the X-Some-Header on every request."),
        ("lockstep", "Add a new CLI flag to donkey doctor."),
        ("dependencies", "Add a new dependency on requests."),
        ("dependencies", "Pin httpx to below 1.0, an upper pin."),
        ("dependencies", "The library is AGPL licensed."),
    ],
)
def test_category_fires(category: str, body: str) -> None:
    assert category in _cats(_team("Something", f"{body}\n{_DONE}"))


@pytest.mark.parametrize(
    "body",
    [
        "The cache keeps the last response for one minute.",
        "Improve the docstring of ``Donkey.llm``.",
        "Fix a typo in the quickstart.",
    ],
)
def test_plain_issue_has_no_findings(body: str) -> None:
    assert cis.check("Typo", f"{body}\n{_DONE}", team=True).findings == ()


def test_anypoint_control_plane_wording_is_not_a_refusal() -> None:
    body = f"Update the control-plane header note on the CrewAI page.\n{_DONE}"
    assert "refusals" not in _cats(_team("Docs", body))
    assert "refusals" in _cats(_team("Docs", f"Build a provisioning control plane.\n{_DONE}"))


def test_placeholder_values_are_not_credentials() -> None:
    body = (
        "client_secret: <your-secret>\npassword=********\ntoken: $TOKEN\napi_key = redacted-value"
    )
    assert "security" not in _cats(cis.check("x", body, team=False))


@pytest.mark.parametrize(
    "body",
    [
        f"key {_FAKE_KEY}",
        f"client_secret: {_FAKE_SECRET}",
        "-----BEGIN RSA PRIVATE KEY-----",
        "ghp_" + "a" * 30,
    ],
)
def test_pasted_credentials_are_flagged(body: str) -> None:
    result = cis.check("x", body, team=False)
    assert result.flagged


def test_credential_inside_an_html_comment_is_still_flagged() -> None:
    assert cis.check("x", f"<!-- {_FAKE_KEY} -->\nhello", team=False).flagged


def test_html_comments_are_not_scanned_by_the_other_rules() -> None:
    body = "<!-- a new dependency, a breaking change -->\nPlain text.\n" + _DONE
    assert cis.check("x", body, team=True).findings == ()


def test_form_boilerplate_is_not_scanned() -> None:
    body = (
        "### Before you file\n\n- [x] I read the endpoint docs and the breaking change policy\n\n"
        "### The problem\n\nIt is slow.\n"
    )
    assert cis.check("Slow", body, team=True).findings == ()


def test_credential_is_never_echoed() -> None:
    body = f"token = {_FAKE_KEY}\nclient_secret: {_FAKE_SECRET}\n"
    for team in (True, False):
        out = cis.render(cis.check("x", body, team=team))
        assert _FAKE_KEY not in out
        assert _FAKE_SECRET not in out


def test_team_table_lists_every_category_unrated() -> None:
    out = cis.render(_team("x"))
    assert out.startswith(cis.MARKER)
    assert out.count(cis.UNRATED) == len(cis.CATEGORIES)
    for c in cis.CATEGORIES:
        assert f"| {c.name} |" in out


def test_team_missing_done_when_is_flagged_unless_it_is_a_form_issue() -> None:
    assert "completeness" in _cats(cis.check("x", "just text", team=True))
    form = "### Before you file\n\n- [x] ok\n\n### The problem\n\nSlow.\n"
    assert "completeness" not in _cats(cis.check("x", form, team=True))


def test_bug_form_with_empty_fields_nudges_everyone() -> None:
    body = (
        "### SDK version\n\n_No response_\n\n### What happened\n\nBoom.\n\n"
        "### Steps to reproduce\n\n1. run it\n\n"
        "### `donkey --json doctor` output\n\n_No response_\n"
    )
    out = cis.render(cis.check("Bug", body, team=False))
    assert "the SDK version" in out
    assert "doctor" in out
    assert "steps to reproduce" not in out


def test_community_note_has_only_actionable_items_and_no_table() -> None:
    body = f"Add a new dependency, a breaking change.\n{_FAKE_KEY}\n"
    out = cis.render(cis.check("x", body, team=False))
    assert cis.AUTO_MARKER in out
    assert cis.UNRATED not in out
    assert "dependency" not in out
    assert "pull request" not in out.lower()


def test_community_issue_with_nothing_to_flag_gets_no_comment() -> None:
    result = cis.check("Typo", "Fix a typo in the quickstart.", team=False)
    assert cis.render(result) == ""
    assert cis.decide(result, None)[0] == "skip"


def test_community_note_is_resolved_once_fixed() -> None:
    result = cis.check("Typo", "Fix a typo.", team=False)
    out = cis.render(result, had_comment=True)
    assert "nothing left to flag" in out
    assert cis.decide(result, f"{cis.MARKER}\n{cis.AUTO_MARKER}\nold note")[0] == "update"


def test_decide_creates_then_labels_a_team_issue() -> None:
    action, comment, labels = cis.decide(_team("x"), None)
    assert action == "create"
    assert comment.startswith(cis.MARKER)
    assert labels == (cis.LABEL_NEEDS_RATING,)


def test_decide_flags_a_security_finding_and_only_a_security_finding() -> None:
    assert (
        cis.LABEL_FLAGGED in cis.decide(cis.check("x", f"{_FAKE_KEY}\n{_DONE}", team=True), None)[2]
    )
    assert cis.LABEL_FLAGGED not in cis.decide(_team("x"), None)[2]
    assert cis.decide(cis.check("x", _FAKE_KEY, team=False), None)[2] == (cis.LABEL_FLAGGED,)


def test_decide_updates_an_unrated_comment_when_the_issue_changes() -> None:
    old = cis.render(_team("x"))
    action, comment, labels = cis.decide(
        cis.check("x", f"a new dependency\n{_DONE}", team=True), old
    )
    assert action == "update"
    assert labels == ()
    assert comment != old


def test_decide_keeps_an_identical_comment() -> None:
    old = cis.render(_team("x"))
    assert cis.decide(_team("x"), old)[0] == "keep"


def test_decide_never_overwrites_a_rating() -> None:
    rated = cis.render(_team("x")).replace(cis.UNRATED, "✅ fine", 1)
    assert not cis.fresh(rated)
    assert cis.decide(cis.check("x", f"a breaking change\n{_DONE}", team=True), rated) == (
        "keep",
        "",
        (),
    )


def test_header_text_never_contains_the_unrated_token() -> None:
    # fresh() counts the token: prose that repeated it would freeze every comment.
    assert cis.render(_team("x")).count(cis.UNRATED) == len(cis.CATEGORIES)


def test_every_rule_names_a_known_category() -> None:
    assert {r.category for r in cis.RULES} <= {c.id for c in cis.CATEGORIES}
    assert {"security", "completeness"} <= {c.id for c in cis.CATEGORIES}


def test_cli_writes_the_decision_files(tmp_path: Path) -> None:
    issue = tmp_path / "issue.json"
    issue.write_text(
        json.dumps({"title": "Add X", "body": _DONE, "authorAssociation": "MEMBER"}),
        encoding="utf-8",
    )
    out = tmp_path / "out"
    assert cis.main(["--json-in", str(issue), "--out-dir", str(out)]) == 0
    assert (out / "action.txt").read_text(encoding="utf-8").strip() == "create"
    assert (out / "labels.txt").read_text(encoding="utf-8").split() == [cis.LABEL_NEEDS_RATING]
    assert (out / "comment.md").read_text(encoding="utf-8").startswith(cis.MARKER)


def test_cli_treats_a_non_member_as_community(tmp_path: Path) -> None:
    issue = tmp_path / "issue.json"
    issue.write_text(
        json.dumps({"title": "Typo", "body": "Fix a typo.", "authorAssociation": "NONE"}),
        encoding="utf-8",
    )
    out = tmp_path / "out"
    assert cis.main(["--json-in", str(issue), "--out-dir", str(out)]) == 0
    assert (out / "action.txt").read_text(encoding="utf-8").strip() == "skip"
    assert (out / "comment.md").read_text(encoding="utf-8") == ""


def test_cli_dry_run_prints_the_comment(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    body = tmp_path / "body.md"
    body.write_text(_DONE, encoding="utf-8")
    assert cis.main(["--file", str(body), "--title", "Add X"]) == 0
    assert capsys.readouterr().out.startswith(cis.MARKER)


def test_the_footer_points_to_the_rating_comment_not_the_table() -> None:
    # #2053: a user token cannot edit the bot comment, so ratings are a separate comment
    # and the table keeps refreshing. The footer must not say a rating freezes it.
    comment = cis.render(_team("Add X"), had_comment=False)
    assert "<!-- ddk-standards-rating -->" in comment
    assert "stops updating itself" not in comment
    assert "keeps refreshing" in comment


def test_a_rated_issue_is_not_given_the_needs_rating_label_again() -> None:
    # #2078: the label is only added on create, so an edit after rating cannot bring it back.
    existing = cis.render(_team("Add X"), had_comment=False)
    _, _, labels = cis.decide(_team("Add X, edited", "## Done when\n- [ ] changed\n"), existing)
    assert cis.LABEL_NEEDS_RATING not in labels
