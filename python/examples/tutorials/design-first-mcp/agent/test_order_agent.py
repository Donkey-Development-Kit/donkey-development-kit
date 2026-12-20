"""End to end against `donkey mock` and a simulated gateway catalog: the refusals are handled."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import httpx
import pytest
from order_agent import HAND_OFF, answer

from donkey_kit import Donkey

HERE = Path(__file__).parent
SERVER_DIR = HERE.parent / "order-tools-fastmcp-ddk"
DONKEY = shutil.which("donkey") or "donkey"
GROUP = "00000000-0000-4000-8000-000000000000"
REF = f"{GROUP}/order-tools/1.0.0"
CATALOG = {REF: [{"name": "lookup_order"}, {"name": "list_orders"}]}
OFFLINE_ENV = {"PATH": os.environ["PATH"], "HOME": "/nonexistent", "ANYPOINT_ORG_ID": GROUP}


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
        monkeypatch.setenv("ANYPOINT_ORG_ID", GROUP)
        yield url
    finally:
        mock.terminate()
        mock.wait(timeout=10)


def order_tool(name: str, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
    text = json.dumps({"order_id": arguments["order_id"], "status": "shipped"})
    return {"content": [{"type": "text", "text": text}]}


def ask(capture: str, *questions: str) -> list[dict[str, Any]]:
    """Answer each question through the simulated catalog; the first tool call is refused."""

    async def run() -> list[dict[str, Any]]:
        async with Donkey.from_env() as donkey:
            replies: list[dict[str, Any]] = []
            with donkey.simulate_mcp(capture, servers=CATALOG, call_tool=order_tool):
                for question in questions:
                    replies.append(await answer(donkey, question, server=REF))
            return replies

    return asyncio.run(run())


@pytest.mark.parametrize(
    ("capture", "refusal"), [("abac-denied", "ToolNotInProfile"), ("pii-request", "PIIDetected")]
)
def test_a_refused_tool_call_is_handed_off_not_raised(
    gateway: str, capture: str, refusal: str
) -> None:
    first, second = ask(capture, "Where is order A-1001?", "Where is order A-1002?")
    assert first["refusal"] == refusal
    assert first["reply"] == HAND_OFF
    assert first["order"] is None
    # The refusal was one call: the next question goes through.
    assert second["refusal"] is None
    assert second["order"] is not None
    assert second["reply"] != HAND_OFF


def test_the_agent_is_a_governed_langgraph_agent(gateway: str) -> None:
    done = subprocess.run(
        [DONKEY, "test", "--agent", "order_agent:build"],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_server_project_scans_publishes_dry_and_stops_without_credentials() -> None:
    scan = subprocess.run(
        [DONKEY, "--json", "scan", "."],
        cwd=SERVER_DIR,
        capture_output=True,
        text=True,
        check=True,
    )
    servers = json.loads(scan.stdout)["mcp_servers"]
    assert [(s["id"], sorted(s["tools"])) for s in servers] == [
        ("order-tools", ["list_orders", "lookup_order"])
    ]
    dry = subprocess.run(
        [DONKEY, "publish", "--dry-run", "."],
        cwd=SERVER_DIR,
        env=OFFLINE_ENV,
        capture_output=True,
        text=True,
    )
    assert dry.returncode == 0, dry.stdout + dry.stderr
    assert f"{GROUP}:order-tools:1.0.0" in dry.stdout
    assert "would publish 1 asset (dry run: nothing was sent)" in dry.stdout
    # The live steps have no control-plane credentials here: they stop with exit 2.
    for command in (["preflight", "--service", "order-tools"], ["verify", "."]):
        live = subprocess.run(
            [DONKEY, *command], cwd=SERVER_DIR, env=OFFLINE_ENV, capture_output=True, text=True
        )
        assert live.returncode == 2, live.stdout + live.stderr
        assert "ANYPOINT_CLIENT_ID" in live.stderr
