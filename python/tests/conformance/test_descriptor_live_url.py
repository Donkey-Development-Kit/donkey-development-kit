"""``derive_descriptor(url, mode="auto:live")`` against a running MCP server (BG §2.5, #1251).

``local_gateway``-marked: a real streamable-HTTP MCP server is booted on a loopback
port and listed over the network, so it is deselected by default and needs the
``[local]`` and ``[mcp]`` extras. The protocol is the SDK's own on both majors
(docs/verified-apis.md §10): 1.x ``streamable_http_client`` + ``ClientSession``,
2.x ``mcp.Client`` over ``streamable_http_client``. The headers reach the server
through the SDK's HTTP client, so a server that demands a bearer token refuses a
call without it and lists the tools with it.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest

from donkey_kit.registry.introspect import derive_descriptor

pytestmark = pytest.mark.local_gateway

_TOKEN = "probe-token"


def _build_app() -> Any:
    """A one-tool streamable-HTTP app, gated on a bearer token, on either mcp major."""
    mcp = pytest.importorskip("mcp")
    if getattr(mcp, "Client", None) is not None:
        from mcp.server.mcpserver import MCPServer as Server
    else:
        from mcp.server.fastmcp import FastMCP as Server

    server = Server("ddk-descriptor-url-probe")

    @server.tool()
    def add(a: int, b: int) -> int:
        """Add two numbers."""
        return a + b

    inner = server.streamable_http_app()

    async def require_token(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            if headers.get(b"authorization") != f"Bearer {_TOKEN}".encode():
                await send({"type": "http.response.start", "status": 401, "headers": []})
                await send({"type": "http.response.body", "body": b""})
                return
        await inner(scope, receive, send)

    return require_token


@pytest.fixture(scope="module")
def mcp_url() -> Iterator[str]:
    uvicorn = pytest.importorskip("uvicorn")
    app = _build_app()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("the local MCP server did not start in time")
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        server.should_exit = True
        thread.join(timeout=10)


async def test_live_url_lists_the_tools_of_a_running_server(mcp_url: str) -> None:
    descriptor = await derive_descriptor(
        mcp_url, mode="auto:live", headers={"Authorization": f"Bearer {_TOKEN}"}
    )

    [tool] = descriptor["tools"]  # type: ignore[misc]
    assert tool["name"] == "add"
    assert tool["description"] == "Add two numbers."
    assert set(tool["inputSchema"]["properties"]) == {"a", "b"}


async def test_live_url_without_the_header_is_refused(mcp_url: str) -> None:
    # The server demands the bearer token: with no headers the SDK connects, gets
    # a 401 and raises, so no tool list is returned.
    with pytest.raises(Exception):  # noqa: B017 - the SDK's transport error, any type
        await derive_descriptor(mcp_url, mode="auto:live")


async def test_live_url_with_a_wrong_token_is_refused(mcp_url: str) -> None:
    with pytest.raises(Exception):  # noqa: B017 - the SDK's transport error, any type
        await derive_descriptor(
            mcp_url, mode="auto:live", headers={"Authorization": "Bearer wrong"}
        )
