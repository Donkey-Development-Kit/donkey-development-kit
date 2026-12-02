"""``scripts/check_stale_bot_prs.py``: the stale bot PR report from #1951.

A dependency-bot PR that is still open after ten days is stuck, because an
eligible one merges itself (ADR 0027, ADR 0031). The script lists them with the
likely cause; the workflow turns the list into one tracking issue.
"""

from __future__ import annotations

import importlib.util
import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_stale_bot_prs.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ddk_check_stale_bot_prs", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the script's dataclasses look their module up
    spec.loader.exec_module(module)
    return module


stale = _load()

_ROOT: Path = _SCRIPT.parents[2]
_needs_tree = pytest.mark.skipif(
    not (_ROOT / ".github" / "workflows").is_dir(), reason="needs the git checkout, not an sdist"
)

_NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


def _created(days: float) -> str:
    return (_NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ci_ok(conclusion: str | None, status: str = "COMPLETED") -> list[dict[str, Any]]:
    return [
        {
            "__typename": "CheckRun",
            "name": "test (3.11)",
            "status": "COMPLETED",
            "conclusion": "SUCCESS",
        },
        {"__typename": "CheckRun", "name": "ci-ok", "status": status, "conclusion": conclusion},
    ]


def _pr(
    number: int = 1,
    *,
    days: float = 11,
    bot: bool = True,
    branch: str = "renovate/actions-foo-1.x",
    title: str = "ci(deps): Update foo",
    armed: bool = True,
    rollup: list[dict[str, Any]] | None = None,
    mergeable: str = "MERGEABLE",
) -> dict[str, Any]:
    return {
        "number": number,
        "title": title,
        "url": f"https://github.com/o/r/pull/{number}",
        "author": {"login": "app/renovate" if bot else "tommasobolis", "is_bot": bot},
        "createdAt": _created(days),
        "headRefName": branch,
        "isDraft": False,
        "mergeable": mergeable,
        "autoMergeRequest": {"mergeMethod": "SQUASH"} if armed else None,
        "statusCheckRollup": _ci_ok("SUCCESS") if rollup is None else rollup,
    }


def _found(*prs: dict[str, Any]) -> list[Any]:
    found: list[Any] = stale.stale_prs(list(prs), now=_NOW)
    return found


def test_a_bot_pr_past_the_limit_is_reported_with_its_age() -> None:
    (item,) = _found(_pr(7, days=11.5))
    assert (item.number, item.age_days, item.armed) == (7, 11, True)


def test_a_young_bot_pr_a_human_pr_and_exactly_ten_days_are_not() -> None:
    assert _found(_pr(days=3)) == []
    assert _found(_pr(days=40, bot=False)) == []
    assert _found(_pr(days=10)) == []


@pytest.mark.parametrize("branch", ["bot/lock-refresh", "bot/lock-refresh-auto"])
def test_a_lock_refresh_branch_counts_as_a_bot_pr_whoever_the_author_is(branch: str) -> None:
    assert [i.number for i in _found(_pr(5, bot=False, branch=branch))] == [5]


def test_oldest_first_then_by_number() -> None:
    items = _found(_pr(9, days=11), _pr(3, days=30), _pr(2, days=11))
    assert [i.number for i in items] == [3, 2, 9]


@pytest.mark.parametrize(
    ("rollup", "expected"),
    [
        (None, "missing"),
        ([], "missing"),
        ([{"name": "test", "status": "COMPLETED", "conclusion": "SUCCESS"}], "missing"),
        (_ci_ok("SUCCESS"), "pass"),
        (_ci_ok("FAILURE"), "fail"),
        (_ci_ok("CANCELLED"), "fail"),
        (_ci_ok("SKIPPED"), "skipped"),
        (_ci_ok(None, status="IN_PROGRESS"), "pending"),
        ([{"context": "ci-ok", "state": "SUCCESS"}], "pass"),
        ([{"context": "ci-ok", "state": "PENDING"}], "pending"),
        ([{"context": "ci-ok", "state": "FAILURE"}], "fail"),
    ],
)
def test_ci_ok_state(rollup: list[dict[str, Any]] | None, expected: str) -> None:
    assert stale.ci_ok_state(rollup) == expected


def test_a_rerun_takes_the_latest_ci_ok() -> None:
    assert stale.ci_ok_state(_ci_ok("FAILURE") + _ci_ok("SUCCESS")) == "pass"


@pytest.mark.parametrize(
    ("pr", "fragment"),
    [
        (_pr(mergeable="CONFLICTING"), "merge conflict"),
        (_pr(rollup=_ci_ok("FAILURE")), "`ci-ok` is red"),
        (_pr(rollup=[]), "never reported"),
        (_pr(rollup=_ci_ok(None, status="QUEUED")), "`ci-ok` is pending"),
        (_pr(armed=True), "green and armed"),
        (_pr(armed=False, branch="bot/lock-refresh", bot=False), "manual lock-refresh lane"),
        (_pr(armed=False, title="ci(deps): Update foo to v2 (major)"), "a major update"),
        (_pr(armed=False), "auto-merge is not armed"),
    ],
)
def test_the_likely_cause(pr: dict[str, Any], fragment: str) -> None:
    (item,) = _found(pr)
    assert fragment in item.cause


def test_a_conflict_outranks_a_red_ci_ok() -> None:
    (item,) = _found(_pr(mergeable="CONFLICTING", rollup=_ci_ok("FAILURE")))
    assert "merge conflict" in item.cause


def test_the_report_is_empty_when_nothing_is_stale() -> None:
    assert stale.render([]) == ""


def test_the_report_is_a_table_with_one_row_per_pr() -> None:
    text = stale.render(_found(_pr(7, days=12), _pr(8, days=20, armed=False)))
    assert text.startswith("2 dependency-bot PR(s) have been open for more than 10 days.")
    rows = [line for line in text.splitlines() if line.startswith("| [#")]
    assert [r.split("|")[1].strip() for r in rows] == [
        "[#8](https://github.com/o/r/pull/8)",
        "[#7](https://github.com/o/r/pull/7)",
    ]
    assert "| not armed |" in rows[0] and "| armed |" in rows[1]


def test_a_pipe_in_a_title_cannot_break_the_table() -> None:
    text = stale.render(_found(_pr(title="update a | b\nand c")))
    (row,) = [line for line in text.splitlines() if line.startswith("| [#")]
    assert "update a \\| b and c" in row
    assert "| armed | pass | green and armed but still open" in row


def test_main_reads_stdin_and_prints_nothing_when_all_is_well(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("[]"))
    assert stale.main(["--now", _NOW.isoformat()]) == 0
    assert capsys.readouterr().out == ""


def test_main_reports_a_stale_pr_and_honours_days(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = json.dumps([_pr(4, days=5)])
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    assert stale.main(["--now", _NOW.isoformat()]) == 0
    assert capsys.readouterr().out == ""
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload))
    assert stale.main(["--now", _NOW.isoformat(), "--days", "3"]) == 0
    assert "[#4]" in capsys.readouterr().out


def _workflow() -> dict[Any, Any]:
    # `on:` loads as the boolean key True (YAML 1.1), so the key type is Any.
    path = _ROOT / ".github" / "workflows" / "stale-bot-prs.yml"
    loaded: dict[Any, Any] = yaml.safe_load(path.read_text("utf-8"))
    return loaded


@_needs_tree
def test_the_workflow_runs_weekly_with_per_job_permissions() -> None:
    workflow = _workflow()
    assert workflow[True]["schedule"] == [{"cron": "0 8 * * 1"}]  # `on:` parses as True
    assert "workflow_dispatch" in workflow[True]
    assert workflow["permissions"] == {}
    jobs = workflow["jobs"]
    assert jobs["watch"]["permissions"] == {
        "contents": "read",
        "issues": "write",
        "pull-requests": "read",
    }
    assert set(jobs) == {"watch", "alert"}


@_needs_tree
def test_the_failure_alert_follows_convention_four() -> None:
    # docs/ci.md convention 4: a scheduled workflow ends with an `if: failure()` job.
    alert = _workflow()["jobs"]["alert"]
    assert alert["if"] == "failure()"
    assert alert["needs"] == ["watch"]
    assert alert["permissions"] == {"issues": "write"}


@_needs_tree
def test_no_expression_reaches_a_run_body() -> None:
    # Every `${{ }}` is bound to `env:` first; a run body only reads shell variables.
    for job in _workflow()["jobs"].values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", ""), step.get("name")


@_needs_tree
def test_the_workflow_runs_this_script_and_is_not_in_ci_ok() -> None:
    steps = _workflow()["jobs"]["watch"]["steps"]
    assert any("scripts/check_stale_bot_prs.py" in s.get("run", "") for s in steps)
    ci = (_ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    assert "stale-bot-prs" not in ci
