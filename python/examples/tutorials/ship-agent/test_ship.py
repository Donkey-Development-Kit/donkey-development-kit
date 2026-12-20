"""Offline checks for the ship-agent tutorial: no gateway, no credentials, no network.

The agent runs against `donkey mock`. The ship steps that need no platform run for
real in a scratch copy of the project: scan, scaffold (twice) and publish --dry-run.
The real `publish` and `verify` need a sandbox org and are not run here.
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

import httpx
import pytest
from agent import triage

from donkey_kit import Donkey

HERE = Path(__file__).parent
DONKEY = shutil.which("donkey") or "donkey"
ORG = "00000000-0000-4000-8000-000000000000"
SETS = [
    "publication.version=1.0.0",
    "mcp_servers.support-tools.transport=streamable-http",
    "mcp_servers.support-tools.endpoint=https://support-tools.example.com/mcp",
    "agents.support-triage.protocol=a2a_v1",
    "agents.support-triage.endpoint=https://triage.example.com",
]


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    mock = subprocess.Popen(
        [DONKEY, "mock", "--port", str(port)],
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


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """The agent as the reader has it, before any ship step: just the code."""
    shutil.copy(HERE / "agent.py", tmp_path / "agent.py")
    return tmp_path


def donkey(project: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "ANYPOINT_ORG_ID": ORG}
    done = subprocess.run(
        [DONKEY, *args], cwd=project, env=env, capture_output=True, text=True, check=False
    )
    if check:
        assert done.returncode == 0, done.stdout + done.stderr
    return done


def test_the_agent_answers_through_the_gateway(gateway: str) -> None:
    async def run() -> str:
        async with Donkey.from_env() as client:
            return await triage(client, "The mobile app crashes when I tap Export.")

    assert asyncio.run(run())


def test_scan_finds_the_agent_and_its_tool(project: Path) -> None:
    done = donkey(project, "--json", "scan", ".")
    found = json.loads(done.stdout)
    assert [a["name"] for a in found["agents"]] == ["support-triage"]
    assert [(s["id"], sorted(s["tools"])) for s in found["mcp_servers"]] == [
        ("support-tools", ["lookup_customer"])
    ]


def test_scan_says_the_transport_is_undeclared_before_scaffold(project: Path) -> None:
    done = donkey(project, "scan", ".")
    assert "transport undeclared" in done.stdout
    assert "found 1 agent, 1 tool, 1 MCP server" in done.stdout


def test_publish_dry_run_before_scaffold_names_the_missing_version(project: Path) -> None:
    done = donkey(project, "publish", "--dry-run", ".", check=False)
    assert done.returncode == 1
    assert "missing-version" in done.stdout + done.stderr


def test_scaffold_writes_the_declarations_and_a_second_run_changes_nothing(project: Path) -> None:
    sets = [arg for value in SETS for arg in ("--set", value)]
    first = donkey(project, "scaffold", *sets)
    assert "created" in first.stderr and "5 tables" in first.stderr
    assert "publish: ready" in first.stderr
    written = (project / ".donkey-kit.toml").read_bytes()
    assert written == (HERE / ".donkey-kit.toml").read_bytes()

    again = donkey(project, "scaffold")
    assert "nothing to add to" in again.stderr
    assert (project / ".donkey-kit.toml").read_bytes() == written


def test_publish_dry_run_plans_two_assets_and_is_stable(project: Path) -> None:
    donkey(project, "scaffold", *[a for v in SETS for a in ("--set", v)])
    first = donkey(project, "publish", "--dry-run", ".")
    again = donkey(project, "publish", "--dry-run", ".")
    assert "would publish 2 assets (dry run: nothing was sent)" in first.stdout
    assert f"{ORG}:support-tools:1.0.0" in first.stdout
    assert f"{ORG}:support-triage:1.0.0" in first.stdout
    # Same code and declarations, same digests: a publish of this plan is `unchanged`.
    assert again.stdout == first.stdout


def test_the_committed_declarations_are_publish_ready() -> None:
    done = donkey(HERE, "publish", "--dry-run", ".")
    assert "would publish 2 assets" in done.stdout


def test_publish_without_credentials_is_refused_before_anything_is_sent(project: Path) -> None:
    donkey(project, "scaffold", *[a for v in SETS for a in ("--set", v)])
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANYPOINT_")}
    env["ANYPOINT_ORG_ID"] = ORG
    done = subprocess.run(
        [DONKEY, "publish", "."], cwd=project, env=env, capture_output=True, text=True, check=False
    )
    assert done.returncode == 2, done.stdout + done.stderr
