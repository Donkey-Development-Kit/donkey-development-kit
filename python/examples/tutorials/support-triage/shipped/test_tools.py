"""Offline checks for the shipped project: no gateway, no credentials, no network.

The server is exercised in memory over the real MCP protocol, the project is
scanned and planned for publication, and the agent's call path runs against the
simulated gateway catalog.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from call_tools import lookup
from tools import server

from donkey_kit import Donkey, PIIDetected

HERE = Path(__file__).parent
DONKEY = shutil.which("donkey") or "donkey"
OFFLINE_ENV = {**os.environ, "ANYPOINT_ORG_ID": "00000000-0000-4000-8000-000000000000"}


def test_the_server_lists_and_calls_its_tools() -> None:
    async def round_trip() -> tuple[list[str], Any]:
        listed = await server.list_tools()
        _, structured = await server.call_tool("lookup_customer", {"customer_id": "C-1001"})
        return sorted(tool.name for tool in listed), structured

    names, content = asyncio.run(round_trip())
    assert names == ["find_article", "lookup_customer"]
    assert content == {"customer_id": "C-1001", "plan": "team", "tier": "priority"}


def test_scan_finds_one_server_with_both_tools() -> None:
    done = subprocess.run(
        [DONKEY, "--json", "scan", "."], cwd=HERE, capture_output=True, text=True, check=True
    )
    servers = json.loads(done.stdout)["mcp_servers"]
    assert [(s["id"], sorted(s["tools"])) for s in servers] == [
        ("support-tools", ["find_article", "lookup_customer"])
    ]


def test_publish_dry_run_plans_one_asset_and_sends_nothing() -> None:
    done = subprocess.run(
        [DONKEY, "publish", "--dry-run", "."],
        cwd=HERE,
        env=OFFLINE_ENV,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "would publish 1 asset (dry run: nothing was sent)" in done.stdout


def test_the_agent_calls_the_tool_through_the_simulated_catalog() -> None:
    servers = {
        "acme/support-tools-demo/1.0.0": [{"name": "lookup_customer"}, {"name": "find_article"}]
    }

    def answer(name: str, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"content": [{"type": "text", "text": f"{name}:{arguments['customer_id']}"}]}

    async def call() -> list[dict[str, Any]]:
        async with Donkey() as donkey:
            with donkey.simulate_mcp("pii-request", servers=servers, call_tool=answer):
                with pytest.raises(PIIDetected):
                    await lookup(donkey, "C-1001", server="acme/support-tools-demo/1.0.0")
                return await lookup(donkey, "C-1001", server="acme/support-tools-demo/1.0.0")

    reply = asyncio.run(call())
    assert reply[0]["text"] == "lookup_customer:C-1001"
