"""The workflows' aggregate jobs cover every other job (#755, docs/ci.md).

`ci-ok` is the one required status check, so a job missing from its `needs:`
is a job whose failure no longer blocks a merge. The nightly `alert` job opens
the tracking issue, so a job missing from its `needs:` fails silently again.
Both lists are hand-maintained; this check catches the drift.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any

import pytest
import yaml

_WORKFLOWS = Path(__file__).resolve().parents[3] / ".github" / "workflows"


def _workflow(name: str) -> dict[str, Any]:
    path = _WORKFLOWS / name
    if not path.is_file():
        pytest.skip(f"not a repo checkout (no .github/workflows/{name})")
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(workflow, dict)
    return workflow


def _needs(job: dict[str, Any]) -> set[str]:
    needs = job["needs"]
    return {needs} if isinstance(needs, str) else set(needs)


@pytest.mark.parametrize(
    ("workflow", "aggregate"),
    [
        ("ci.yml", "ci-ok"),
        ("nightly-matrix.yml", "alert"),
        ("lock-refresh.yml", "alert"),
        ("framework-release-watch.yml", "alert"),
    ],
)
def test_aggregate_job_needs_every_other_job(workflow: str, aggregate: str) -> None:
    jobs = _workflow(workflow)["jobs"]
    assert _needs(jobs[aggregate]) == set(jobs) - {aggregate}


def test_ci_ok_reports_even_when_a_dependency_failed() -> None:
    # Without `always()` a failed dependency skips ci-ok, and a skipped
    # required check counts as passing.
    assert _workflow("ci.yml")["jobs"]["ci-ok"]["if"] == "always()"


def test_the_action_self_test_is_a_ci_job_that_skips_off_its_paths() -> None:
    # #1442: a workflow with a `paths:` filter reports nothing when it is
    # filtered out, so the self-test is a ci.yml job (ci-ok needs it, above).
    # #1930: a step-level no-op still made its macOS cell wait for a runner,
    # and one that never came failed ci-ok, so an ubuntu job decides first and
    # the self-test is skipped, requesting no runner, when the PR leaves the
    # action and the SDK alone. A skipped job passes ci-ok.
    assert not (_WORKFLOWS / "action-self-test.yml").exists()
    jobs = _workflow("ci.yml")["jobs"]
    scope, test = jobs["action-self-test-scope"], jobs["action-self-test"]
    assert scope["runs-on"] == "ubuntu-latest"
    assert scope["outputs"] == {"run": "${{ steps.scope.outputs.run }}"}
    check = next(step for step in scope["steps"] if step.get("id") == "scope")
    for path in ("action/", "python/src/", "python/pyproject", "workflows/ci"):
        assert path in check["run"]
    assert "pull_request" in check["run"]  # pushes always run it
    assert _needs(test) == {"action-self-test-scope"}
    assert test["if"] == "needs.action-self-test-scope.outputs.run == 'true'"
    # No step re-checks the scope: the job is skipped whole, or it all runs.
    assert not [s for s in test["steps"] if "if" in s or s.get("id") == "scope"]
    assert test["strategy"]["matrix"]["os"] == ["ubuntu-latest", "macos-15", "windows-latest"]


def test_ci_runs_on_pushes_to_develop() -> None:
    # PyYAML reads the bare `on:` key as the boolean True.
    triggers = _workflow("ci.yml")[True]
    assert set(triggers["push"]["branches"]) == {"main", "develop"}


def test_nightly_alert_is_the_only_job_that_writes_issues() -> None:
    workflow = _workflow("nightly-matrix.yml")
    assert workflow["permissions"] == {"contents": "read"}
    alert = workflow["jobs"]["alert"]
    assert alert["if"] == "failure()"
    assert alert["permissions"] == {"issues": "write"}
    others = {k: v for k, v in workflow["jobs"].items() if k != "alert"}
    assert not [k for k, v in others.items() if "permissions" in v]


def test_lock_refresh_follows_the_nightly_by_its_display_name() -> None:
    # workflow_run matches on the display name, so renaming `Nightly matrix`
    # would stop the lock refresh silently (#763).
    nightly = _workflow("nightly-matrix.yml")["name"]
    triggers = _workflow("lock-refresh.yml")[True]
    assert triggers["workflow_run"] == {"workflows": [nightly], "types": ["completed"]}
    assert "workflow_dispatch" in triggers


def test_lock_refresh_runs_only_after_a_green_nightly_on_develop() -> None:
    condition = _workflow("lock-refresh.yml")["jobs"]["resolve"]["if"]
    for clause in (
        "github.event.workflow_run.conclusion == 'success'",
        "github.event.workflow_run.head_branch == 'develop'",
    ):
        assert clause in condition


def test_lock_refresh_write_scopes_stay_on_their_own_jobs() -> None:
    workflow = _workflow("lock-refresh.yml")
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    assert jobs["resolve"]["permissions"] == {"contents": "read"}
    assert jobs["publish"]["permissions"] == {"contents": "write", "pull-requests": "write"}
    assert jobs["alert"]["if"] == "failure()"
    assert jobs["alert"]["permissions"] == {"issues": "write"}
    assert set(jobs) == {"resolve", "publish", "alert"}


def _lock_refresh_steps(job: str = "publish") -> list[dict[str, Any]]:
    steps = _workflow("lock-refresh.yml")["jobs"][job]["steps"]
    assert isinstance(steps, list)
    return steps


def test_the_lock_refresh_job_that_runs_the_new_lock_holds_no_secret() -> None:
    # #1979: the resolve job installs and imports what a fresh resolve pulled
    # in, so nothing in it may reach a secret or a write token, and its
    # checkout leaves no credentials behind.
    job = _workflow("lock-refresh.yml")["jobs"]["resolve"]
    text = yaml.safe_dump(job)
    assert "secrets." not in text
    assert "github.token" not in text
    assert "create-github-app-token" not in text
    assert "GH_TOKEN" not in text
    (checkout,) = [s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")]
    assert checkout["with"]["persist-credentials"] is False
    runs = "\n".join(s.get("run", "") for s in job["steps"])
    assert "pip install -e" in runs  # it is the job that runs the new lock
    for write in ("git push", "gh pr", "git commit"):
        assert write not in runs


def test_the_lock_refresh_job_that_holds_the_token_installs_nothing() -> None:
    # #1979: publish runs only the repository's stdlib scripts from develop and
    # treats the resolve job's artifact as data: it is checked before the
    # token exists, and nothing from it is executed.
    steps = _lock_refresh_steps()
    commands = [
        line.strip() for s in steps for line in s.get("run", "").splitlines() if line.strip()
    ]
    for install in ("pip ", "npm ", "npx ", "uv ", "node ", "python -m pip"):
        assert not [c for c in commands if c.startswith(install)], install
    # The only Python it runs: this repository's stdlib scripts.
    pythons = sorted({m for c in commands for m in re.findall(r"(?:^|[$(;&|] *)python3? (\S+)", c)})
    assert pythons == ["scripts/apply_lock_refresh.py", "scripts/classify_lock_refresh.py"]
    uses = [s["uses"].split("@", 1)[0] for s in steps if "uses" in s]
    assert uses == [
        "actions/checkout",
        "actions/setup-python",
        "actions/download-artifact",
        "actions/create-github-app-token",
    ]
    names = [s.get("id") or s.get("uses", "").split("@", 1)[0] for s in steps]
    # The patch is checked and applied before the token is minted.
    assert names.index("apply") < names.index("app-token")
    (apply,) = [s for s in steps if s.get("id") == "apply"]
    assert 'python scripts/apply_lock_refresh.py "$in/lock-refresh.patch"' in apply["run"]
    # A resolve run from an older develop is not applied on top of a newer one.
    assert '[ "$base" != "$(git rev-parse HEAD)" ]' in apply["run"]
    (download,) = [s for s in steps if s.get("uses", "").startswith("actions/download-artifact@")]
    assert download["with"]["path"].startswith("${{ runner.temp }}")
    publish = _workflow("lock-refresh.yml")["jobs"]["publish"]
    assert publish["needs"] == ["resolve"]
    (checkout,) = [s for s in steps if s.get("uses", "").startswith("actions/checkout@")]
    assert checkout["with"] == {"ref": "develop", "persist-credentials": False}


def test_the_lock_refresh_artifact_is_one_patch_per_lane() -> None:
    resolve = _lock_refresh_steps("resolve")
    (upload,) = [s for s in resolve if s.get("uses", "").startswith("actions/upload-artifact@")]
    assert upload["with"]["name"] == "lock-refresh-${{ matrix.lane }}"
    (download,) = [
        s
        for s in _lock_refresh_steps()
        if s.get("uses", "").startswith("actions/download-artifact@")
    ]
    assert download["with"]["name"] == "lock-refresh-${{ matrix.lane }}"
    (write,) = [s for s in resolve if "lock-refresh.patch" in s.get("run", "")]
    assert "git diff --cached --no-ext-diff --no-textconv --no-renames" in write["run"]


def test_lock_refresh_mints_the_app_token_only_when_the_app_is_configured() -> None:
    # ADR 0029: the bot identity is a GitHub App, scoped to what the job writes.
    (token,) = [s for s in _lock_refresh_steps() if s.get("id") == "app-token"]
    assert token["uses"].startswith("actions/create-github-app-token@")
    assert token["if"] == ("vars.LOCK_BOT_CLIENT_ID != '' && steps.apply.outputs.changed == 'true'")
    assert token["with"] == {
        "client-id": "${{ vars.LOCK_BOT_CLIENT_ID }}",
        "private-key": "${{ secrets.LOCK_BOT_PRIVATE_KEY }}",
        "permission-contents": "write",
        "permission-pull-requests": "write",
    }


def test_lock_refresh_arms_auto_merge_only_with_the_app_and_an_eligible_diff() -> None:
    (step,) = [s for s in _lock_refresh_steps() if "gh pr merge" in s.get("run", "")]
    env, script = step["env"], step["run"]
    assert env["GH_TOKEN"].startswith("${{ steps.app-token.outputs.token ||")
    # A personal LOCK_REFRESH_TOKEN never arms a merge: only the app token does.
    assert env["AUTO_MERGE"] == "${{ steps.app-token.outputs.token != '' }}"
    assert (
        "python scripts/classify_lock_refresh.py --base HEAD~1 --head HEAD --allow-minor" in script
    )
    disarm = script.index("--disable-auto")
    push = script.index("git push --force")
    arm = script.index("--auto --squash --match-head-commit")
    assert disarm < push < arm, "disarm before the push, arm only after it"
    # ADR 0031: only the auto lane arms; the manual lane is never classified or armed.
    assert '[ "$LANE" = "auto" ] && [ "$status" -eq 0 ] && [ "$AUTO_MERGE" = "true" ]' in script
    assert script.count("--auto --squash") == 1
    # The classifier's own failure fails the job, so the alert job fires.
    assert '[ "$status" -gt 1 ]' in script


def test_lock_refresh_runs_one_matrix_leg_per_lane() -> None:
    # ADR 0031: the manual lane keeps `bot/lock-refresh`, the auto lane has its own
    # branch, and one failing leg must not cancel the other.
    jobs = _workflow("lock-refresh.yml")["jobs"]
    resolve, job = jobs["resolve"], jobs["publish"]
    assert resolve["strategy"]["fail-fast"] is False
    assert resolve["strategy"]["matrix"] == {"lane": ["manual", "auto"]}
    assert job["strategy"]["fail-fast"] is False
    legs = {leg["lane"]: leg for leg in job["strategy"]["matrix"]["include"]}
    assert {lane: leg["branch"] for lane, leg in legs.items()} == {
        "manual": "bot/lock-refresh",
        "auto": "bot/lock-refresh-auto",
    }
    assert legs["manual"]["title"] != legs["auto"]["title"]
    assert job["env"] == {
        "LANE": "${{ matrix.lane }}",
        "BRANCH": "${{ matrix.branch }}",
        "TITLE": "${{ matrix.title }}",
    }


def test_lock_refresh_compiles_the_auto_lane_with_its_own_mode() -> None:
    compiles = {
        s["if"]: s["run"]
        for s in _lock_refresh_steps("resolve")
        if s.get("run", "").startswith("python scripts/compile_constraints.py")
    }
    assert compiles == {
        "matrix.lane == 'manual'": "python scripts/compile_constraints.py",
        "matrix.lane == 'auto'": "python scripts/compile_constraints.py --auto-lane",
    }


def test_framework_release_watch_alert_is_the_only_job_that_writes_issues() -> None:
    # #1066: `alert` closes stale issues even when nothing is new, so it runs
    # always(), and it is the one job with a write scope. `ai-review` (#1067)
    # restates the read-only default on itself.
    workflow = _workflow("framework-release-watch.yml")
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    assert jobs["alert"]["if"] == "always()"
    assert jobs["alert"]["permissions"] == {"contents": "read", "issues": "write"}
    others = {
        k: v.get("permissions", {"contents": "read"}) for k, v in jobs.items() if k != "alert"
    }
    assert others == {k: {"contents": "read"} for k in others}


def test_framework_release_watch_dry_runs_write_nothing() -> None:
    # Every step that calls `gh` with the write token is skipped on a PR
    # (#1066) and on a replay of a past release (#1067).
    steps = _workflow("framework-release-watch.yml")["jobs"]["alert"]["steps"]
    writers = [s for s in steps if "GH_TOKEN" in s.get("env", {})]
    assert writers
    for step in writers:
        assert "github.event_name != 'pull_request'" in step["if"], step["name"]
    for step in writers[:-1]:  # the failure tracker still reports a broken replay
        assert "!inputs.replay" in step["if"], step["name"]


def _ai_review() -> dict[str, Any]:
    return _workflow("framework-release-watch.yml")["jobs"]["ai-review"]


def test_ai_review_is_the_only_job_on_the_ai_review_environment() -> None:
    # #1067: ANTHROPIC_API_KEY is an `ai-review` environment secret, so this is
    # the one job that can read it.
    found = []
    for path in sorted(_WORKFLOWS.glob("*.y*ml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        for name, job in workflow.get("jobs", {}).items():
            environment = job.get("environment")
            if isinstance(environment, dict):
                environment = environment.get("name")
            if environment == "ai-review":
                found.append((path.name, name))
    assert found == [("framework-release-watch.yml", "ai-review")]


def test_ai_review_never_runs_on_a_pull_request() -> None:
    condition = _ai_review()["if"]
    assert "github.event_name != 'pull_request'" in condition
    # The environment admits only develop: skip, not fail, anywhere else.
    assert "github.ref == 'refs/heads/develop'" in condition


def test_ai_review_is_read_only_bounded_and_advisory() -> None:
    job = _ai_review()
    assert job["permissions"] == {"contents": "read"}
    assert job["timeout-minutes"] == 15
    assert job["strategy"]["fail-fast"] is False
    assert job["needs"] == ["detect"]  # beside `evaluate`, not after it
    (step,) = [s for s in job["steps"] if str(s.get("uses", "")).startswith("anthropics/")]
    assert step["continue-on-error"] is True


def _review_args() -> dict[str, list[str]]:
    (step,) = [s for s in _ai_review()["steps"] if str(s.get("uses", "")).startswith("anthropics/")]
    text = re.sub(r"\$\{\{\s*(.*?)\s*\}\}", r"<\1>", step["with"]["claude_args"])
    args = shlex.split(text)
    return {f: v.split(",") for f, v in zip(args[::2], args[1::2], strict=True)}


def test_ai_review_tools_are_read_and_fetch_only() -> None:
    flags = _review_args()
    allowed = flags["--allowedTools"]
    assert {t.split("(")[0] for t in allowed} == {"Read", "Grep", "Glob", "WebFetch"}
    # WebFetch is scoped to the hosts the release notes are on, never bare.
    assert all(t.startswith("WebFetch(domain:") for t in allowed if t.startswith("WebFetch"))
    denied = set(flags["--disallowedTools"])
    assert {"Bash", "Edit", "Write", "MultiEdit", "NotebookEdit", "WebSearch"} <= denied
    assert "Read(//proc/**)" in denied  # the key is in the process environment
    assert flags["--setting-sources"] == ["user"]  # no in-repo settings widen this
    assert flags["--json-schema"] == ["<steps.prompt.outputs.schema>"]
    assert flags["--model"] == ["<env.MODEL>"]
    assert _ai_review()["env"]["MODEL"] == "claude-sonnet-5-5"


def test_ai_review_key_is_an_environment_secret_only() -> None:
    # The step that reads the key is on the environment job, and no other job
    # in the watch names it.
    jobs = _workflow("framework-release-watch.yml")["jobs"]
    for name, job in jobs.items():
        text = yaml.safe_dump(job)
        assert ("ANTHROPIC_API_KEY" in text) == (name == "ai-review"), name


def test_evaluate_installs_unaged_releases_with_no_secret_or_write_token() -> None:
    # ADR 0027: `evaluate` installs a release the lock does not take yet, which
    # may be a poisoned upload nobody has caught. It must hold nothing to steal.
    workflow = _workflow("framework-release-watch.yml")
    evaluate = workflow["jobs"]["evaluate"]
    assert workflow["permissions"] == {"contents": "read"}  # the job inherits exactly this
    assert "permissions" not in evaluate
    assert "environment" not in evaluate  # an environment is how a job gets secrets
    text = yaml.safe_dump(evaluate)
    assert "secrets." not in text
    assert "github.token" not in text
    assert "GH_TOKEN" not in text
    checkouts = [
        s for s in evaluate["steps"] if str(s.get("uses", "")).startswith("actions/checkout")
    ]
    assert checkouts
    assert all(s["with"]["persist-credentials"] is False for s in checkouts)


def test_framework_release_watch_matches_the_script_paths_it_runs() -> None:
    triggers = _workflow("framework-release-watch.yml")[True]
    assert set(triggers["pull_request"]["paths"]) == {
        ".github/workflows/framework-release-watch.yml",
        "python/scripts/check_framework_releases.py",
        "python/scripts/review_framework_release.py",
    }
    assert {"package", "replay"} <= set(triggers["workflow_dispatch"]["inputs"])
    assert triggers["schedule"] == [{"cron": "30 5 * * *"}]


def test_a_piped_run_body_sets_pipefail() -> None:
    """A step's default shell has no ``pipefail``, so ``cmd | tee`` hides ``cmd``'s
    failure. Any ``run:`` body that pipes into ``tee`` must set it (#2258)."""
    if not _WORKFLOWS.is_dir():
        pytest.skip("not a repo checkout (no .github/workflows)")
    offenders: list[str] = []
    for path in sorted(_WORKFLOWS.glob("*.yml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_name, job in (workflow.get("jobs") or {}).items():
            for step in job.get("steps") or []:
                run = step.get("run")
                if not isinstance(run, str) or not re.search(r"\|\s*tee\b", run):
                    continue
                if step.get("shell") != "bash" and not re.search(r"set\s+-\w*o\s+pipefail", run):
                    offenders.append(f"{path.name}:{job_name}:{step.get('name')}")
    assert not offenders, offenders
