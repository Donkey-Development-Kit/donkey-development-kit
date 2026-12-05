"""The OpenSSF Scorecard workflow reports to the Security tab and nowhere else (#2093).

It runs on the default branch (Scorecard scores that branch only), weekly and on
demand. It never runs on a pull request, publishes nothing to the OpenSSF API, and
only its analysis job may write security events.

Framework-free: it reads the workflow file only.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

_PATH = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "scorecard.yml"


def _workflow() -> dict[str, Any]:
    if not _PATH.is_file():
        pytest.skip("not a repo checkout (no .github/workflows/scorecard.yml)")
    loaded = yaml.safe_load(_PATH.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_it_runs_on_the_default_branch_weekly_and_on_demand_only() -> None:
    triggers = _workflow()[True]  # PyYAML reads the bare key `on` as the boolean True
    assert set(triggers) == {"schedule", "push", "workflow_dispatch"}
    assert triggers["push"] == {"branches": ["develop"]}
    assert len(triggers["schedule"]) == 1


def test_only_the_analysis_job_writes_security_events_and_nothing_publishes() -> None:
    workflow = _workflow()
    assert workflow["permissions"] == {}
    jobs = workflow["jobs"]
    assert jobs["analysis"]["permissions"]["security-events"] == "write"
    assert "id-token" not in jobs["analysis"]["permissions"]
    assert jobs["alert"]["permissions"] == {"issues": "write"}
    (scorecard,) = [
        s for s in jobs["analysis"]["steps"] if str(s.get("uses", "")).startswith("ossf/scorecard")
    ]
    assert scorecard["with"]["publish_results"] is False
    assert scorecard["with"]["results_format"] == "sarif"


def test_the_failure_alert_follows_the_cron_convention() -> None:
    # docs/ci.md convention 4: a cron workflow opens or updates one tracking issue.
    alert = _workflow()["jobs"]["alert"]
    assert alert["needs"] == ["analysis"]
    assert alert["if"] == "failure()"
