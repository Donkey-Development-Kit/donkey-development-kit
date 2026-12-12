"""The Dependabot security merge workflow keeps the properties ADR 0040 relies on (#2083).

``dependabot-security-merge.yml`` runs under ``pull_request_target``, which holds
a write token and runs with the base repository's secrets. The safety of that
rests on a few shape facts: it checks out the base only, never the PR head; no
step interpolates event data into a shell body; the token is scoped per job;
and its zizmor waiver is the one ``pr-labels.yml`` uses. This pins them, so a
later edit that breaks one fails CI rather than a merge.

Framework-free: it reads the workflow file only.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

_ROOT = Path(__file__).resolve().parents[3]
_WORKFLOW = _ROOT / ".github" / "workflows" / "dependabot-security-merge.yml"
_MAX_TIMEOUT_MINUTES = 30


def _load() -> dict[str, Any]:
    doc = yaml.safe_load(_WORKFLOW.read_text())
    assert isinstance(doc, dict)
    return doc


def _triggers(doc: dict[str, Any]) -> dict[str, Any]:
    # PyYAML reads the bare key `on` as the boolean True.
    triggers = doc.get("on", doc.get(True))
    assert isinstance(triggers, dict)
    return triggers


def _steps(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return list(doc["jobs"]["classify"]["steps"])


def test_it_is_a_pull_request_target_scoped_to_develop() -> None:
    trigger = _triggers(_load())["pull_request_target"]
    assert trigger["branches"] == ["develop"]
    assert set(trigger["types"]) <= {"opened", "reopened", "synchronize", "ready_for_review"}


def test_the_trigger_carries_the_same_zizmor_waiver_as_pr_labels() -> None:
    text = _WORKFLOW.read_text()
    assert "pull_request_target: # zizmor: ignore[dangerous-triggers]" in text
    labels = (_ROOT / ".github" / "workflows" / "pr-labels.yml").read_text()
    assert "pull_request_target: # zizmor: ignore[dangerous-triggers]" in labels


def test_the_top_level_grants_nothing_and_the_job_grants_only_what_arming_needs() -> None:
    doc = _load()
    assert doc["permissions"] == {}
    assert doc["jobs"]["classify"]["permissions"] == {
        "contents": "read",
        "pull-requests": "write",
    }


def test_the_job_only_runs_for_dependabot_and_is_bounded() -> None:
    job = _load()["jobs"]["classify"]
    assert job["if"] == "github.event.pull_request.user.login == 'dependabot[bot]'"
    assert 0 < job["timeout-minutes"] <= _MAX_TIMEOUT_MINUTES


def test_checkout_is_the_base_sha_and_keeps_no_credentials() -> None:
    checkout = next(
        s for s in _steps(_load()) if str(s.get("uses", "")).startswith("actions/checkout@")
    )
    assert checkout["with"]["ref"] == "${{ github.event.pull_request.base.sha }}"
    assert checkout["with"]["persist-credentials"] is False
    # Only the base is checked out: the PR head is never a checkout ref.
    assert "head" not in str(checkout["with"]["ref"])


def test_every_action_is_pinned_to_a_sha_with_a_version_comment() -> None:
    for step in _steps(_load()):
        uses = step.get("uses")
        if uses is None:
            continue
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", uses), uses
    text = _WORKFLOW.read_text()
    assert re.search(r"uses: actions/checkout@[0-9a-f]{40} # v\d+\.\d+\.\d+", text)


def test_no_run_body_interpolates_event_data() -> None:
    # Event values reach a shell only through env:, never through ${{ }} in run:.
    for step in _steps(_load()):
        run = step.get("run")
        if run is not None:
            assert "${{" not in run, step.get("name")


def test_the_classifier_is_run_from_the_base_checkout() -> None:
    runs = [s["run"] for s in _steps(_load()) if "run" in s]
    # No step sets a working directory, so the script path resolves from the repo root (#2257).
    assert "working-directory" not in _WORKFLOW.read_text()
    found = [m for r in runs for m in re.findall(r"python3 (\S*classify_dependabot_pr\.py)", r)]
    assert found
    for script in found:
        assert (_ROOT / script).is_file(), script


def test_auto_merge_is_armed_pinned_to_the_head_and_never_merged_directly() -> None:
    runs = "\n".join(s["run"] for s in _steps(_load()) if "run" in s)
    assert "gh pr merge" in runs
    assert "--auto --squash --match-head-commit" in runs
    assert "--disable-auto" in runs
    # The job arms auto-merge; it never performs a merge itself.
    assert "--admin" not in runs
