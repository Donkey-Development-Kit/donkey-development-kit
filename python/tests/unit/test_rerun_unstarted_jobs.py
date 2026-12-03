"""``scripts/rerun_unstarted_jobs.py`` and its workflow (#1966).

A hosted macOS job that never gets a runner is cancelled with ``runner_id`` 0 and
no steps, and fails ``ci-ok`` over a test that never ran. The workflow reruns such
a run; the script decides, so that a real failure, a cancelled run or a
``fail-fast`` sibling is never rerun.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "rerun_unstarted_jobs.py"
_ROOT: Path = _SCRIPT.parents[2]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ddk_rerun_unstarted_jobs", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


rerun = _load()

_needs_tree = pytest.mark.skipif(
    not (_ROOT / ".github" / "workflows").is_dir(), reason="needs the git checkout, not an sdist"
)

_NOT_ACQUIRED = [
    {
        "annotation_level": "failure",
        "message": "The job was not acquired by Runner of type hosted even after multiple attempts",
    },
    {
        "annotation_level": "notice",
        "message": "Due to capacity constraints, jobs targeting macOS arm64 runners may "
        "experience longer queue times.",
    },
]


def _job(
    job_id: int,
    name: str,
    conclusion: str,
    *,
    runner_id: int | None = 1000,
    steps: int = 3,
) -> dict[str, Any]:
    return {
        "id": job_id,
        "name": name,
        "conclusion": conclusion,
        "runner_id": runner_id,
        "steps": [{"name": f"step {n}"} for n in range(steps)],
    }


def _stuck(job_id: int = 7, name: str = "action-self-test (macos-15)") -> dict[str, Any]:
    return _job(job_id, name, "cancelled", runner_id=0, steps=0)


_OK = _job(1, "test (3.11)", "success")
_CI_OK = _job(2, "ci-ok", "failure")


def test_a_cell_that_never_got_a_runner_is_rerun() -> None:
    # The shape of PR #1924, run 46689385489, attempt 1.
    jobs = [_OK, _stuck(), _CI_OK]
    assert rerun.should_rerun(jobs, {7: _NOT_ACQUIRED}, aggregate="ci-ok")


def test_two_cells_that_never_got_a_runner_are_rerun_together() -> None:
    jobs = [_OK, _stuck(7), _stuck(8, "action-self-test (windows-latest)"), _CI_OK]
    assert rerun.should_rerun(jobs, {7: _NOT_ACQUIRED, 8: _NOT_ACQUIRED}, aggregate="ci-ok")


def test_a_real_failure_beside_a_stuck_cell_is_not_rerun() -> None:
    # Rerunning would repeat the real red and hide nothing.
    jobs = [_job(3, "typecheck-and-lint", "failure"), _stuck(), _CI_OK]
    assert not rerun.should_rerun(jobs, {7: _NOT_ACQUIRED}, aggregate="ci-ok")


def test_a_real_failure_alone_is_not_rerun() -> None:
    jobs = [_job(3, "test (3.11)", "failure"), _CI_OK]
    assert not rerun.should_rerun(jobs, {}, aggregate="ci-ok")


def test_a_job_cancelled_before_it_started_for_another_reason_is_not_rerun() -> None:
    # A fail-fast sibling, or a run cancelled by hand: no runner, no steps, but
    # no "not acquired" annotation.
    jobs = [_job(3, "test (3.12)", "failure"), _stuck(7, "test (3.13)"), _CI_OK]
    assert not rerun.should_rerun(jobs, {7: []}, aggregate="ci-ok")
    assert not rerun.should_rerun(jobs, {}, aggregate="ci-ok")


def test_a_failed_aggregate_alone_is_not_rerun() -> None:
    assert not rerun.should_rerun([_OK, _CI_OK], {}, aggregate="ci-ok")


def test_a_green_run_is_not_rerun() -> None:
    assert not rerun.should_rerun([_OK], {}, aggregate="ci-ok")


def test_a_skipped_job_is_not_a_failure_or_a_candidate() -> None:
    skipped = _job(9, "action-self-test (macos-15)", "skipped", runner_id=0, steps=0)
    assert rerun.candidates([skipped]) == []
    assert not rerun.should_rerun([skipped, _OK], {}, aggregate="ci-ok")


def test_a_job_that_ran_a_step_is_never_unstarted() -> None:
    ran = _job(7, "action-self-test (macos-15)", "cancelled", runner_id=0, steps=1)
    assert not rerun.ended_without_a_runner(ran)
    assert not rerun.should_rerun([ran, _CI_OK], {7: _NOT_ACQUIRED}, aggregate="ci-ok")


@pytest.mark.parametrize("runner_id", [0, None])
def test_a_missing_runner_id_means_no_runner(runner_id: int | None) -> None:
    assert rerun.ended_without_a_runner(_job(7, "x", "cancelled", runner_id=runner_id, steps=0))


def test_steps_may_be_a_count() -> None:
    job = {"id": 7, "name": "x", "conclusion": "cancelled", "runner_id": 0, "steps": 0}
    assert rerun.ended_without_a_runner(job)


def test_candidates_lists_the_jobs_that_ended_without_a_runner() -> None:
    assert rerun.candidates([_OK, _stuck(7), _CI_OK, _stuck(8)]) == [7, 8]


def test_read_jobs_takes_one_object_per_line_and_ignores_blank_lines() -> None:
    text = json.dumps(_OK) + "\n\n" + json.dumps(_CI_OK) + "\n"
    assert [job["id"] for job in rerun.read_jobs(text)] == [1, 2]


def test_the_cli_prints_candidates_and_decides_from_the_annotations_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    jobs_text = "\n".join(json.dumps(job) for job in [_OK, _stuck(), _CI_OK])
    annotations = tmp_path / "annotations"
    annotations.mkdir()

    monkeypatch.setattr(sys, "stdin", _Stdin(jobs_text))
    assert rerun.main(["candidates"]) == 0
    assert capsys.readouterr().out == "7\n"

    # No annotation file yet: not rerun.
    monkeypatch.setattr(sys, "stdin", _Stdin(jobs_text))
    assert rerun.main(["decide", "--annotations", str(annotations)]) == 1
    assert capsys.readouterr().out == "no rerun\n"

    (annotations / "7.json").write_text(json.dumps(_NOT_ACQUIRED), encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", _Stdin(jobs_text))
    assert rerun.main(["decide", "--annotations", str(annotations)]) == 0
    assert capsys.readouterr().out == "rerun\n"


class _Stdin:
    def __init__(self, text: str) -> None:
        self._text = text

    def read(self) -> str:
        return self._text


def _workflow() -> dict[Any, Any]:
    # `on:` loads as the boolean key True (YAML 1.1), so the key type is Any.
    path = _ROOT / ".github" / "workflows" / "rerun-unstarted-jobs.yml"
    loaded: dict[Any, Any] = yaml.safe_load(path.read_text("utf-8"))
    return loaded


@_needs_tree
def test_the_workflow_follows_the_ci_run_by_its_display_name() -> None:
    # workflow_run matches on the display name, so renaming `CI` would stop the
    # rerun silently.
    ci = yaml.safe_load((_ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8"))
    assert _workflow()[True] == {
        "workflow_run": {"workflows": [ci["name"]], "types": ["completed"]}
    }


@_needs_tree
def test_the_workflow_reruns_only_failed_runs_and_at_most_three_times() -> None:
    condition = _workflow()["jobs"]["rerun"]["if"]
    assert "github.event.workflow_run.conclusion == 'failure'" in condition
    assert "github.event.workflow_run.run_attempt < 4" in condition


@_needs_tree
def test_the_workflow_holds_only_the_scopes_the_rerun_needs() -> None:
    workflow = _workflow()
    assert workflow["permissions"] == {}
    assert workflow["jobs"]["rerun"]["permissions"] == {
        "actions": "write",
        "checks": "read",
        "contents": "read",
    }
    assert set(workflow["jobs"]) == {"rerun"}


@_needs_tree
def test_no_expression_reaches_a_run_body() -> None:
    # The branch name is outside text; it and every other `${{ }}` value reaches
    # the script through `env:`.
    for job in _workflow()["jobs"].values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", ""), step.get("name")


@_needs_tree
def test_the_workflow_runs_this_script() -> None:
    steps = _workflow()["jobs"]["rerun"]["steps"]
    runs = " ".join(step.get("run", "") for step in steps)
    assert "scripts/rerun_unstarted_jobs.py candidates" in runs
    assert "scripts/rerun_unstarted_jobs.py decide" in runs
    assert "rerun-failed-jobs" in runs


@_needs_tree
def test_the_workflow_leaves_a_run_the_branch_has_moved_past() -> None:
    # ci.yml cancels a superseded PR run through its concurrency group, so
    # rerunning an old run would cancel the newer one.
    run = next(s for s in _workflow()["jobs"]["rerun"]["steps"] if "run" in s)["run"]
    assert 'latest" != "$RUN_ID"' in run
