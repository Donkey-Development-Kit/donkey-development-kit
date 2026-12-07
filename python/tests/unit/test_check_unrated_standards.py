"""``scripts/check_unrated_standards.py``: the unrated standards report from #2078.

A team issue gets ``standards/needs-rating`` and waits for a person or an agent to
rate it. The script lists the ones that have waited too long; the workflow writes
the list to its job summary and never touches an issue.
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

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_unrated_standards.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ddk_check_unrated_standards", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


unrated = _load()

_ROOT: Path = _SCRIPT.parents[2]
_needs_tree = pytest.mark.skipif(
    not (_ROOT / ".github" / "workflows").is_dir(), reason="needs the git checkout, not an sdist"
)
_NOW = datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc)


def _issue(number: int, age_days: float, title: str = "tutorial: x") -> dict[str, Any]:
    created = (_NOW - timedelta(days=age_days)).isoformat().replace("+00:00", "Z")
    return {
        "number": number,
        "title": title,
        "url": f"https://github.com/o/r/issues/{number}",
        "createdAt": created,
    }


def test_only_issues_older_than_the_limit_are_listed_oldest_first() -> None:
    issues = [_issue(3, 5), _issue(2, 1), _issue(1, 9)]
    listed = unrated.unrated(issues, now=_NOW, days=2)
    assert [i["number"] for i in listed] == [1, 3]


def test_nothing_overdue_renders_nothing() -> None:
    assert unrated.render(unrated.unrated([_issue(1, 1)], now=_NOW, days=2), now=_NOW, days=2) == ""
    assert unrated.render([], now=_NOW, days=2) == ""


def test_the_report_names_each_issue_with_its_age() -> None:
    report = unrated.render(unrated.unrated([_issue(7, 4)], now=_NOW, days=2), now=_NOW, days=2)
    assert "[#7](https://github.com/o/r/issues/7) | 4 |" in report
    assert "1 issue(s) still `standards/needs-rating` after 2 days" in report


def test_a_title_cannot_break_the_table_or_ping_anyone() -> None:
    nasty = "a | b\n<script>@someone"
    report = unrated.render([_issue(9, 5, nasty)], now=_NOW, days=2)
    row = next(line for line in report.splitlines() if "[#9]" in line)
    assert "<script>" not in row
    assert "\\|" in row
    assert "@someone" not in row


def test_cli_reads_stdin_and_prints_the_report(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps([_issue(4, 6)])))
    assert unrated.main(["--now", _NOW.isoformat()]) == 0
    assert "[#4]" in capsys.readouterr().out


def _workflow() -> dict[Any, Any]:
    path = _ROOT / ".github" / "workflows" / "unrated-standards.yml"
    loaded: dict[Any, Any] = yaml.safe_load(path.read_text("utf-8"))
    return loaded


@_needs_tree
def test_the_watch_job_is_daily_and_read_only() -> None:
    workflow = _workflow()
    assert workflow[True]["schedule"] == [{"cron": "0 9 * * *"}]  # `on:` parses as True
    assert "workflow_dispatch" in workflow[True]
    assert workflow["permissions"] == {}
    watch = workflow["jobs"]["watch"]
    assert watch["permissions"] == {"contents": "read", "issues": "read"}
    assert set(workflow["jobs"]) == {"watch", "alert"}


@_needs_tree
def test_the_failure_alert_follows_convention_four() -> None:
    alert = _workflow()["jobs"]["alert"]
    assert alert["if"] == "failure()"
    assert alert["needs"] == ["watch"]
    assert alert["permissions"] == {"issues": "write"}


@_needs_tree
def test_no_expression_reaches_a_run_body() -> None:
    for job in _workflow()["jobs"].values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", ""), step.get("name")


@_needs_tree
def test_the_workflow_runs_this_script_and_is_not_in_ci_ok() -> None:
    steps = _workflow()["jobs"]["watch"]["steps"]
    assert any("scripts/check_unrated_standards.py" in s.get("run", "") for s in steps)
    ci = (_ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    assert "unrated-standards" not in ci
