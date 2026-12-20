"""End to end, offline: `donkey dev` serves the triage agent behind the simulated
ingress, the router calls it with `donkey.a2a.send()`, and each refusal is handled."""

from __future__ import annotations

import asyncio
import json
import shutil
import socket
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from router import TRIAGE_REF, route
from triage_agent import TICKETS, handle, triage

from donkey_kit import Donkey
from donkey_kit._testing import a2a_discovery_scope
from donkey_kit.registry.models import AgentHandle, AssetRef
from donkey_kit.tools.auth import ClientIdAuth

HERE = Path(__file__).parent
DONKEY = shutil.which("donkey") or "donkey"
Ingress = Callable[..., str]


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    return port


@pytest.fixture
def ingress() -> Iterator[Ingress]:
    """Start `donkey dev triage_agent:handle` with the given scenarios; yield its URL."""
    procs: list[subprocess.Popen[bytes]] = []

    def start(*scenarios: str) -> str:
        port = _free_port()
        argv = [DONKEY, "dev", "triage_agent:handle"]
        argv += ["--port", str(port)]
        for scenario in scenarios:
            argv += ["--scenario", scenario]
        proc = subprocess.Popen(
            argv, cwd=HERE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        procs.append(proc)
        url = f"http://127.0.0.1:{port}/"
        for _ in range(100):
            try:
                httpx.get(url + ".well-known/agent-card.json").raise_for_status()
                break
            except httpx.HTTPError:
                time.sleep(0.1)
        else:
            raise RuntimeError("donkey dev did not start")
        return url

    yield start
    for proc in procs:
        proc.terminate()
        proc.wait(timeout=10)


def _route_via(url: str) -> list[str]:
    """Run the router with TRIAGE_REF pointed at the local ingress.

    On a real org the reference resolves through Agent Registry to the gateway
    that `donkey expose` fronts the agent with. Offline, the SDK's test seam
    points the same reference at the local simulated ingress instead."""

    async def run() -> list[str]:
        async with Donkey.from_env(allow_a2a_sdk_telemetry=True) as donkey:
            local = AgentHandle(AssetRef.parse(TRIAGE_REF), url)
            with a2a_discovery_scope(donkey, [local], auth=ClientIdAuth("local", "local")):
                return await route(donkey, TICKETS)

    return asyncio.run(run())


def test_the_card_is_generated_from_the_agent_marker(ingress: Ingress) -> None:
    url = ingress()
    card = httpx.get(url + ".well-known/agent-card.json").json()
    assert card["name"] == "support-triage"
    assert [skill["id"] for skill in card["skills"]] == ["triage", "draft-reply"]
    assert card["supportedInterfaces"][0]["url"] == url
    assert httpx.get(url + ".well-known/agent-card.json").headers["x-donkey-simulator"]


def test_the_router_gets_a_triaged_reply_for_every_ticket(ingress: Ingress) -> None:
    url = ingress()
    assert _route_via(url) == [
        "routed bug/high",
        "routed billing/high",
        "routed account/normal",
        "routed account/normal",
        "routed account/normal",
    ]


def test_the_pii_refusal_is_held_for_review(ingress: Ingress) -> None:
    url = ingress("pii_block:every=5")
    assert _route_via(url) == [
        "routed bug/high",
        "routed billing/high",
        "routed account/normal",
        "routed account/normal",
        "held",
    ]


def test_the_rate_refusal_is_deferred(ingress: Ingress) -> None:
    url = ingress("request_limit:limit=3,window=60s")
    assert _route_via(url) == [
        "routed bug/high",
        "routed billing/high",
        "routed account/normal",
        "deferred",
        "deferred",
    ]


def test_the_outbound_refusals_the_docs_show_are_handled() -> None:
    """The documented fault path: `simulate_a2a()` refuses the router's call."""

    async def run(capture: str) -> list[str]:
        async with Donkey.from_env(allow_a2a_sdk_telemetry=True) as donkey:
            with donkey.simulate_a2a(capture, agents=[TRIAGE_REF]):
                return await route(donkey, TICKETS[:2])

    assert asyncio.run(run("pii-send")) == ["held", "routed simulated reply"]
    assert asyncio.run(run("rate-send")) == ["deferred", "routed simulated reply"]


def test_a_refused_call_never_reaches_the_agent(ingress: Ingress) -> None:
    url = ingress("pii_block:every=1")
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "SendMessage",
        "params": {"message": {"messageId": "m", "role": "ROLE_USER", "parts": [{"text": "hi"}]}},
    }
    refused = httpx.post(url, json=body, headers={"A2A-Version": "1.0"})
    assert refused.status_code == 403
    assert refused.headers["x-donkey-simulator"] == "true"
    assert "triage" not in json.dumps(refused.json())


def test_scan_finds_the_agent_the_card_is_built_from() -> None:
    done = subprocess.run(
        [DONKEY, "--json", "scan", "."], cwd=HERE, capture_output=True, text=True, check=True
    )
    agents = json.loads(done.stdout)["agents"]
    assert [agent["name"] for agent in agents] == ["support-triage"]


def test_the_triage_rules_work_without_the_server() -> None:
    assert triage(TICKETS[1]) == ("billing", "high")
    assert triage("hello") == ("other", "normal")
    assert callable(handle)
