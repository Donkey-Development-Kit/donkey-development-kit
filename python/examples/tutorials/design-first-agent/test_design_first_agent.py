"""End to end, offline: the scaffolded agent behind `donkey dev`, a second agent calling it.

The A2D extension wrote ``order-support-agent-ddk/``. Here its agent is served by
``donkey dev`` behind the simulated gateway ingress, the concierge agent calls it with
``donkey.a2a.send()``, and the refusals the docs show are handled. Publishing, verifying
and exposing need a real organization and are not run.
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from pathlib import Path

import httpx
import pytest

HERE = Path(__file__).resolve().parent
AGENT_DIR = HERE / "order-support-agent-ddk"
sys.path[:0] = [str(AGENT_DIR), str(HERE / "second-agent")]

# Before importing a2a: this process runs no OpenTelemetry exporter of its own.
os.environ.setdefault("OTEL_INSTRUMENTATION_A2A_SDK_ENABLED", "false")

import implementation  # noqa: E402
from concierge import ORDER_SUPPORT, where_is  # noqa: E402

from donkey_kit import Donkey  # noqa: E402
from donkey_kit._testing import a2a_discovery_scope  # noqa: E402
from donkey_kit.core.config import DonkeyConfig  # noqa: E402
from donkey_kit.registry.models import AgentHandle, AssetRef  # noqa: E402
from donkey_kit.tools.auth import ClientIdAuth  # noqa: E402

SEND = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "SendMessage",
    "params": {
        "message": {
            "messageId": "m1",
            "role": "ROLE_USER",
            "parts": [{"text": "Where is order A-1001?"}],
        }
    },
}

Serve = Callable[..., AbstractContextManager[str]]


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture
def serve() -> Iterator[Serve]:
    """Start `donkey dev agent:handle` in the scaffold's folder; yield its base URL."""
    started: list[subprocess.Popen[bytes]] = []

    def start(*scenarios: str) -> AbstractContextManager[str]:
        from contextlib import nullcontext

        port = _free_port()
        argv = ["donkey", "dev", "agent:handle", "--port", str(port)]
        for scenario in scenarios:
            argv += ["--scenario", scenario]
        process = subprocess.Popen(
            argv, cwd=AGENT_DIR, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        started.append(process)
        url = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                httpx.get(f"{url}/.well-known/agent-card.json").raise_for_status()
                return nullcontext(url)
            except httpx.TransportError:
                time.sleep(0.1)
        raise RuntimeError("donkey dev did not start")

    try:
        yield start
    finally:
        for process in started:
            process.terminate()
            process.wait(timeout=10)


def _donkey() -> Donkey:
    # No registry, no gateway: the outbound call goes where the test points it.
    return Donkey(DonkeyConfig(telemetry=False, allow_a2a_sdk_telemetry=True))


def _scope(donkey: Donkey, url: str) -> AbstractContextManager[None]:
    handle = AgentHandle(AssetRef.parse(ORDER_SUPPORT), f"{url}/")
    return a2a_discovery_scope(donkey, [handle], auth=ClientIdAuth("local", "local"))


def test_the_card_lists_the_design_skill(serve: Serve) -> None:
    with serve() as url:
        card = httpx.get(f"{url}/.well-known/agent-card.json").json()
    assert [skill["id"] for skill in card["skills"]] == ["order-status"]
    assert card["name"] == "order-support-agent"


def test_the_agent_answers_a_plain_a2a_request(serve: Serve) -> None:
    with serve() as url:
        reply = httpx.post(f"{url}/", headers={"A2A-Version": "1.0"}, json=SEND).json()
    text = reply["result"]["task"]["artifacts"][0]["parts"][0]["text"]
    assert text == "Order A-1001 shipped on Monday and arrives on Thursday."


def test_the_handler_logic_replaced_the_mock() -> None:
    assert "arrives on Thursday" in implementation.handle_message("Where is order A-1001?")["text"]
    assert implementation.handle_message("Where is order Z-9999?")["text"] == (
        "I can't find order Z-9999."
    )
    assert implementation.handle_message("hello")["state"] == "input-required"


def test_a_second_agent_calls_it_and_handles_the_pii_refusal(serve: Serve) -> None:
    async def run(url: str) -> list[str]:
        async with _donkey() as donkey:
            with _scope(donkey, url):
                return [
                    await where_is(donkey, "Where is order A-1001?", message_id="c1"),
                    await where_is(donkey, "Where is order A-1002?", message_id="c2"),
                    await where_is(donkey, "Where is order A-1001?", message_id="c3"),
                    await where_is(donkey, "Where is order A-1002?", message_id="c4"),
                ]

    with serve("pii_block:every=3") as url:
        answers = asyncio.run(run(url))
    assert answers == [
        "Order A-1001 shipped on Monday and arrives on Thursday.",
        "Order A-1002 is being packed and ships tomorrow.",
        "refused: ToolInvocationError",
        "Order A-1002 is being packed and ships tomorrow.",
    ]


def test_a_second_agent_handles_the_rate_limit_refusal(serve: Serve) -> None:
    async def run(url: str) -> list[str]:
        async with _donkey() as donkey:
            with _scope(donkey, url):
                return [
                    await where_is(donkey, "Where is order A-1001?", message_id=f"c{n}")
                    for n in range(3)
                ]

    with serve("request_limit:limit=2,window=60s") as url:
        answers = asyncio.run(run(url))
    assert answers[:2] == ["Order A-1001 shipped on Monday and arrives on Thursday."] * 2
    assert answers[2] == "refused: TokenBudgetExceeded"


def _donkey_cli(*args: str, org: str | None = None) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANYPOINT_")}
    if org is not None:
        env["ANYPOINT_ORG_ID"] = org
    return subprocess.run(
        ["donkey", *args], cwd=AGENT_DIR, env=env, capture_output=True, text=True, check=False
    )


def test_scan_finds_the_scaffolded_agent() -> None:
    result = _donkey_cli("scan", ".")
    assert result.returncode == 0
    assert "found 1 agent, 0 tools, 0 MCP servers" in result.stdout + result.stderr


def test_publish_dry_run_needs_a_group_id_then_plans_the_asset() -> None:
    missing = _donkey_cli("publish", ".", "--dry-run")
    assert missing.returncode == 1
    assert "missing-group-id" in missing.stdout + missing.stderr
    plan = _donkey_cli("publish", ".", "--dry-run", org="00000000-0000-4000-8000-000000000001")
    assert plan.returncode == 0
    assert "order-support-agent:1.0.0" in plan.stdout + plan.stderr
