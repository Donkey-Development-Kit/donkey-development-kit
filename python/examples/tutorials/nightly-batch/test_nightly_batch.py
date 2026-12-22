"""End to end against `donkey mock`'s budget scenario: the batch paces, waits for the window
to reset, finishes unattended without taking a 429, and a rerun resumes instead of repeating.

No credentials, no gateway, no network beyond loopback.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from enrich import done_ids, enrich_all, records

from donkey_kit import Donkey

DONKEY = shutil.which("donkey") or "donkey"
# limit=200 with the happy-path cost (about 68 tokens a call) spends the window in three calls,
# so pacing has to act early. A two-second window keeps the reset wait short.
SCENARIO = "budget:limit=200,window=2s"
COUNT = 40


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    mock = subprocess.Popen(
        [DONKEY, "mock", "--port", str(port), "--scenario", SCENARIO],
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


def _run(out: Path) -> int:
    async def go() -> int:
        todo = [r for r in records(COUNT) if r["id"] not in done_ids(out)]
        async with Donkey.from_env() as donkey:
            return await enrich_all(donkey, todo, out)

    return asyncio.run(go())


def test_batch_paces_waits_and_finishes_unattended(gateway: str, tmp_path: Path) -> None:
    out = tmp_path / "enriched.jsonl"
    waits = _run(out)  # a 429 would have raised APIStatusError out of enrich_all

    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [r["id"] for r in rows] == [r["id"] for r in records(COUNT)]
    assert all(r["description"] for r in rows)
    assert waits >= 1, "the window should have been spent, so the loop must have waited"


def test_rerun_resumes_from_the_checkpoint(gateway: str, tmp_path: Path) -> None:
    out = tmp_path / "enriched.jsonl"
    _run(out)
    lines_before = out.read_text().splitlines()

    assert _run(out) == 0, "a finished checkpoint has nothing left to wait for"
    assert out.read_text().splitlines() == lines_before, "a rerun must not repeat the work"
