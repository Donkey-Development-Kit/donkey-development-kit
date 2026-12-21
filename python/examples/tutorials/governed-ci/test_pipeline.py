"""Offline checks for the governed CI pipeline: no gateway, no credentials, no network.

Two halves. The workflow files a reader copies (workflows/pr.yml, workflows/release.yml)
are parsed and their gating asserted. The commands the pull-request workflow runs are then
run for real, and so is what makes them a gate: a failing conformance case exits non-zero.
The merge side (`donkey publish`, `donkey verify`) needs the sandbox org, so only its
refusal without credentials is exercised here.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml  # type: ignore[import-untyped]
from triage import build

from donkey_kit import Donkey, PIIDetected

HERE = Path(__file__).parent
REPO = HERE.parents[3]
# Inside the SDK checkout the shipped action is next to python/; a project copied out of it
# (a recording workspace, a template) has no action to compare against.
IN_SDK_CHECKOUT = HERE.parent.name == "tutorials" and HERE.parents[1].name == "examples"
DONKEY = shutil.which("donkey") or "donkey"
ORG = "00000000-0000-4000-8000-000000000000"


def _clean_env() -> dict[str, str]:
    """The pull-request job's environment: no Anypoint credentials, no gateway."""
    drop = ("ANYPOINT_", "DONKEY_")
    return {k: v for k, v in os.environ.items() if not k.startswith(drop)}


def _donkey(*args: str, cwd: Path = HERE) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [DONKEY, *args], cwd=cwd, env=_clean_env(), capture_output=True, text=True, timeout=300
    )


def _workflow(name: str) -> dict[Any, Any]:
    loaded: dict[Any, Any] = yaml.safe_load((HERE / "workflows" / name).read_text())
    return loaded


def _triggers(workflow: dict[Any, Any]) -> dict[str, Any]:
    # YAML 1.1 reads the bare key `on` as the boolean True.
    triggers: dict[str, Any] = workflow[True] if True in workflow else workflow["on"]
    return triggers


def _steps(workflow: dict[Any, Any], job: str) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = workflow["jobs"][job]["steps"]
    return steps


def _index(steps: list[dict[str, Any]], needle: str) -> int:
    for i, step in enumerate(steps):
        if needle in str(step.get("run", "")) or needle in str(step.get("uses", "")):
            return i
    raise AssertionError(f"no step runs or uses {needle!r}")


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """`donkey mock` with its pii_block scenario: every second request is refused."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    mock = subprocess.Popen(
        [DONKEY, "mock", "--port", str(port), "--scenario", "pii_block:every=2"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                httpx.get(url)
                break
            except httpx.TransportError:
                time.sleep(0.1)
        else:
            raise RuntimeError("donkey mock did not start")
        monkeypatch.setenv("DONKEY_LLM_PROXY_URL", url)
        monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_ID", "local")
        monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_SECRET", "local")
        yield url
    finally:
        mock.terminate()
        mock.wait(timeout=10)


def test_the_agent_drafts_a_reply_and_handles_the_pii_refusal(gateway: str) -> None:
    async def run() -> list[str]:
        outcomes: list[str] = []
        async with Donkey.from_env() as donkey:
            agent = build(donkey)
            for ticket in ("How do I invite a teammate?", "My SSN is 123-45-6789."):
                try:
                    await agent.run(f"Draft a one-line reply to: {ticket}")
                    outcomes.append("drafted")
                except PIIDetected:
                    outcomes.append("blocked")
        return outcomes

    assert asyncio.run(run()) == ["drafted", "blocked"]


# --- the workflow files ----------------------------------------------------------------


def test_pr_workflow_runs_the_gates_on_pull_requests_with_no_secrets() -> None:
    workflow = _workflow("pr.yml")
    assert list(_triggers(workflow)) == ["pull_request"]
    assert workflow["permissions"] == {"contents": "read"}
    assert "secrets." not in (HERE / "workflows" / "pr.yml").read_text().replace("# ", "")
    steps = _steps(workflow, "check")
    test_step = _index(steps, "donkey test --agent triage:build")
    plan_step = _index(steps, "donkey publish . --dry-run --json")
    assert test_step < plan_step
    assert "environment" not in workflow["jobs"]["check"]


def test_release_workflow_publishes_then_verifies_on_merge_to_main() -> None:
    workflow = _workflow("release.yml")
    assert _triggers(workflow) == {"push": {"branches": ["main"]}}
    job = workflow["jobs"]["release"]
    assert job["environment"] == "production"  # the credentials live here, nowhere else
    steps = _steps(workflow, "release")
    gate = _index(steps, "donkey test --agent triage:build")
    publish = _index(steps, "donkey-development-kit/action@")
    verify = _index(steps, "donkey verify .")
    assert gate < publish < verify
    assert str(steps[publish]["with"]["dry-run"]) == "false"


@pytest.mark.parametrize("name", ["pr.yml", "release.yml"])
def test_no_step_swallows_an_exit_code(name: str) -> None:
    workflow = _workflow(name)
    for job in workflow["jobs"].values():
        assert "continue-on-error" not in job
        for step in job["steps"]:
            assert "continue-on-error" not in step
            run = str(step.get("run", ""))
            assert "|| true" not in run and "set +e" not in run


@pytest.mark.skipif(
    not IN_SDK_CHECKOUT,
    reason="the project is outside the SDK checkout, so there is no shipped action to compare",
)
def test_the_action_step_uses_the_action_the_repository_ships() -> None:
    shipped: dict[str, Any] = yaml.safe_load((REPO / "action" / "action.yml").read_text())
    steps = _steps(_workflow("release.yml"), "release")
    step = steps[_index(steps, "donkey-development-kit/action@")]
    repository, _, ref = step["uses"].partition("@")
    assert repository == "Donkey-Development-Kit/donkey-development-kit/action"
    assert len(ref) == 40 and set(ref) <= set("0123456789abcdef"), "pin to a commit SHA"
    assert set(step["with"]) <= set(shipped["inputs"]), "an input the action does not have"
    assert {"client-id", "client-secret", "org-id", "dry-run"} <= set(step["with"])


@pytest.mark.skipif(shutil.which("actionlint") is None, reason="actionlint is not installed")
def test_actionlint_accepts_both_workflows() -> None:
    done = subprocess.run(
        ["actionlint", "-color=false", "workflows/pr.yml", "workflows/release.yml"],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout + done.stderr


# --- the pull-request side, run for real ------------------------------------------------


def test_donkey_test_passes_the_four_conformance_scenarios() -> None:
    done = _donkey("test", "--agent", "triage:build")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "Donkey conformance: 4 passed, 0 failed" in done.stdout


def test_a_regression_fails_conformance_and_the_exit_code_gates_the_job(tmp_path: Path) -> None:
    source = (HERE / "triage.py").read_text()
    # Drop the typed-refusal context: a PII refusal now surfaces as a generic error.
    broken = source.replace("with typed_refusals():", "if True:")
    assert broken != source
    (tmp_path / "regressed.py").write_text(broken)
    done = _donkey("test", "--agent", "regressed:build", cwd=tmp_path)
    assert done.returncode != 0, done.stdout + done.stderr
    assert "FAIL" in done.stdout
    assert "Swallows PII as a generic error" in done.stdout


def test_publish_dry_run_json_is_the_plan_the_docs_cite() -> None:
    done = _donkey("publish", ".", "--dry-run", "--json")
    assert done.returncode == 0, done.stdout + done.stderr
    plan = json.loads(done.stdout)
    assert plan["plan_format"] == 1
    assert plan["issues"] == []
    assets = {a["asset_id"]: a for a in plan["assets"]}
    assert sorted(assets) == ["support-tools", "support-triage"]
    assert assets["support-tools"]["type"] == "mcp"
    assert assets["support-tools"]["tools"] == ["lookup_customer"]
    assert assets["support-triage"]["type"] == "agent"
    assert assets["support-triage"]["protocol"] == "a2a_v1"
    for asset in plan["assets"]:
        assert asset["version"] == "1.0.0"
        assert asset["group_id"] == ORG
        assert asset["digest"].startswith("sha256:")


def test_the_plan_is_deterministic_so_an_unchanged_merge_publishes_nothing() -> None:
    first = json.loads(_donkey("publish", ".", "--dry-run", "--json").stdout)
    second = json.loads(_donkey("publish", ".", "--dry-run", "--json").stdout)
    assert first == second


def test_a_plan_with_an_issue_still_prints_the_document_and_exits_1(tmp_path: Path) -> None:
    shutil.copy(HERE / "triage.py", tmp_path / "triage.py")
    toml = (HERE / ".donkey-kit.toml").read_text().replace('version = "1.0.0"\n', "")
    (tmp_path / ".donkey-kit.toml").write_text(toml)
    done = _donkey("publish", ".", "--dry-run", "--json", cwd=tmp_path)
    assert done.returncode == 1
    plan = json.loads(done.stdout)
    assert plan["plan_format"] == 1
    assert [issue["kind"] for issue in plan["issues"]] == ["missing-version"]
    assert "missing-version" in done.stderr


# --- the merge side: only its refusal without credentials runs here ---------------------


@pytest.mark.parametrize("command", ["publish", "verify"])
def test_publish_and_verify_exit_2_without_credentials(command: str) -> None:
    done = _donkey(command, ".")
    assert done.returncode == 2, done.stdout + done.stderr
    assert "ANYPOINT_CLIENT_ID" in done.stderr + done.stdout
