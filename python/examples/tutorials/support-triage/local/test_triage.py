"""End to end against `donkey mock`: every ticket is triaged and the PII refusal is handled."""

from __future__ import annotations

import asyncio
import socket
import subprocess
import time
from collections.abc import Iterator

import httpx
import pytest
from triage import triage_all

from donkey_kit import Donkey


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    mock = subprocess.Popen(
        ["donkey", "mock", "--port", str(port), "--scenario", "pii_block:every=5"],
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


def test_the_fifth_ticket_is_blocked_and_the_rest_are_drafted(gateway: str) -> None:
    async def run() -> list[str]:
        async with Donkey.from_env() as donkey:
            return await triage_all(donkey)

    assert asyncio.run(run()) == ["drafted"] * 4 + ["blocked"]
