"""``tools/mcp.py``'s ``tools/list`` call and ``ToolSet.crewai()`` over fake modules (#221).

The real clients run in ``scripts/mcp_binding/`` (local servers) and
``bind_live.py`` (the gateway). Here ``mcp`` and ``crewai_tools`` are stand-ins in
``sys.modules``, so these run in every CI leg, with or without the packages.
"""

from __future__ import annotations

import asyncio
import sys
import threading
import time
import types
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest

from donkey_kit.core.errors import AuthError, ToolInvocationError
from donkey_kit.core.step_up import GatewayApprovalDenied, GatewayApprovalPending
from donkey_kit.registry.criteria import Check, GovernanceReport
from donkey_kit.registry.models import AssetRef, McpServerHandle
from donkey_kit.tools import mcp as mcp_module
from donkey_kit.tools import session as session_module
from donkey_kit.tools.auth import ClientIdAuth
from donkey_kit.tools.session import ToolSet

_GOVERNED = GovernanceReport(governed=True, checks=[Check("deployed", True, "ok")])


class _Tool:
    def __init__(self, name: str) -> None:
        self.name = name

    def model_dump(self, **_: Any) -> dict[str, object]:
        return {"name": self.name}


class _Page:
    def __init__(self, names: list[str], cursor: str | None) -> None:
        self.tools = [_Tool(n) for n in names]
        self.nextCursor = cursor


class _Params:
    def __init__(self, cursor: str) -> None:
        self.cursor = cursor


class _Endless(dict):  # type: ignore[type-arg]
    """``tools/list`` pages that each name a new next cursor, without end."""

    def __init__(self) -> None:
        super().__init__()
        self.asked = 0

    def __getitem__(self, cursor: object) -> _Page:
        self.asked += 1
        return _Page([f"t{self.asked}"], f"c{self.asked}")


class _Server:
    """What the fake ``mcp`` client talks to: pages of tools, or a refusal."""

    def __init__(self, pages: dict[str | None, _Page], *, status: int | None = None) -> None:
        self.pages = pages
        self.status = status
        self.reply_headers: dict[str, str] = {}
        self.body: bytes = b""
        self.headers: dict[str, str] = {}
        self.initialized = False
        self.stream: httpx.AsyncByteStream | None = None


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> _Server:
    """Install a fake ``mcp`` package whose client reaches one ``_Server``."""
    srv = _Server({None: _Page(["add"], "p2"), "p2": _Page(["lookup"], None)})

    @asynccontextmanager
    async def streamable_http_client(url: str, *, http_client: Any) -> AsyncIterator[Any]:
        srv.headers = dict(http_client.headers)
        if srv.status is not None:
            response = httpx.Response(
                srv.status,
                headers=srv.reply_headers,
                **({"stream": srv.stream} if srv.stream is not None else {"content": srv.body}),
                request=httpx.Request("POST", url),
            )
            for hook in http_client.event_hooks["response"]:
                await hook(response)
            raise RuntimeError("Server returned an error response")  # as mcp 2.x does
        yield ("read", "write")

    class ClientSession:
        def __init__(self, read: str, write: str) -> None:
            assert (read, write) == ("read", "write")

        async def __aenter__(self) -> ClientSession:
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        async def initialize(self) -> None:
            srv.initialized = True

        async def list_tools(self, params: _Params | None = None) -> _Page:
            return srv.pages[params.cursor if params else None]

    streamable = types.ModuleType("mcp.client.streamable_http")
    streamable.httpx = httpx  # type: ignore[attr-defined]
    streamable.streamable_http_client = streamable_http_client  # type: ignore[attr-defined]
    client = types.ModuleType("mcp.client")
    client.streamable_http = streamable  # type: ignore[attr-defined]
    mcp_types = types.ModuleType("mcp.types")
    mcp_types.PaginatedRequestParams = _Params  # type: ignore[attr-defined]
    mcp = types.ModuleType("mcp")
    mcp.ClientSession = ClientSession  # type: ignore[attr-defined]
    mcp.client = client  # type: ignore[attr-defined]
    mcp.types = mcp_types  # type: ignore[attr-defined]
    for name, module in {
        "mcp": mcp,
        "mcp.client": client,
        "mcp.client.streamable_http": streamable,
        "mcp.types": mcp_types,
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    return srv


# ---- list_tools ----------------------------------------------------------------


async def test_list_tools_follows_the_cursor_with_the_headers(server: _Server) -> None:
    tools = await mcp_module.list_tools(
        "https://gw.example.test/x/", {"client_id": "c"}, server="x"
    )
    assert tools == ({"name": "add"}, {"name": "lookup"})
    assert server.initialized
    assert server.headers["client_id"] == "c"


async def test_list_tools_refuses_an_endless_cursor(
    server: _Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A server that always has a next page is stopped at the page cap (#1983)."""
    monkeypatch.setattr(mcp_module, "_TOOL_PAGES_MAX", 5)
    server.pages = _Endless()

    with pytest.raises(ToolInvocationError, match="more than 5 pages") as info:
        await mcp_module.list_tools("https://gw.example.test/x/", {}, server="x")
    assert server.pages.asked == 5
    assert "pagination" in info.value.remediation


async def test_list_tools_refuses_a_repeated_cursor(server: _Server) -> None:
    """A cursor that cycles back is refused rather than followed again (#1983)."""
    server.pages = {None: _Page(["a"], "p2"), "p2": _Page(["b"], "p3"), "p3": _Page(["c"], "p2")}

    with pytest.raises(ToolInvocationError, match="repeated a tools/list cursor"):
        await mcp_module.list_tools("https://gw.example.test/x/", {}, server="x")


async def test_list_tools_refuses_too_many_tools(
    server: _Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mcp_module, "_TOOLS_MAX", 3)
    server.pages = {None: _Page(["a", "b"], "p2"), "p2": _Page(["c", "d"], None)}

    with pytest.raises(ToolInvocationError, match="more than 3 tools"):
        await mcp_module.list_tools("https://gw.example.test/x/", {}, server="x")


async def test_list_tools_reads_up_to_the_page_cap(
    server: _Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mcp_module, "_TOOL_PAGES_MAX", 2)

    tools = await mcp_module.list_tools("https://gw.example.test/x/", {}, server="x")

    assert tools == ({"name": "add"}, {"name": "lookup"})


@pytest.mark.parametrize("injected", [False, True])
@pytest.mark.parametrize(("status", "error"), [(403, AuthError), (502, ToolInvocationError)])
async def test_list_tools_maps_the_recorded_status(
    server: _Server, status: int, error: type[Exception], injected: bool
) -> None:
    server.status = status
    with pytest.raises(error, match=f"HTTP {status}"):
        await mcp_module.list_tools(
            "https://gw.example.test/x/",
            {},
            server="x",
            **(
                {"http_factory": lambda url, headers: httpx.AsyncClient(headers=headers)}
                if injected
                else {}
            ),
        )


@pytest.mark.parametrize("injected", [False, True])
async def test_list_tools_raises_a_ciba_pending_answer_typed(
    server: _Server, injected: bool
) -> None:
    # The OBO policy's CIBA 401 is not a credential failure (docs/verified-apis.md §4, #1320).
    server.status = 401
    server.reply_headers = {"content-type": "application/json", "retry-after": "5"}
    server.body = b'{"error":"authorization_pending","error_description":"in progress"}'
    with pytest.raises(GatewayApprovalPending) as info:
        await mcp_module.list_tools(
            "https://gw.example.test/x/",
            {},
            server="x",
            **(
                {"http_factory": lambda url, headers: httpx.AsyncClient(headers=headers)}
                if injected
                else {}
            ),
        )
    assert info.value.retry_after == 5.0


@pytest.mark.parametrize("injected", [False, True])
@pytest.mark.parametrize("mode", ["large", "trickle", "compressed", "broken"])
async def test_discovery_error_reads_are_bounded_and_close_streams(
    server: _Server, monkeypatch: pytest.MonkeyPatch, mode: str, injected: bool
) -> None:
    monkeypatch.setattr(mcp_module, "_ERROR_BODY_TIMEOUT", 0.02)

    class Stream(httpx.AsyncByteStream):
        reads = 0
        closed = False

        async def __aiter__(self) -> AsyncIterator[bytes]:
            while True:
                self.reads += 1
                if self.reads > 10:
                    raise AssertionError("unbounded error read")
                if mode == "trickle":
                    await asyncio.sleep(0.01)
                if mode == "broken":
                    raise httpx.ReadError("broken stream")
                yield b"x" * (128 * 1024 if mode == "large" else 1)

        async def aclose(self) -> None:
            self.closed = True

    stream = Stream()
    server.status = 403
    server.stream = stream
    if mode == "compressed":
        server.reply_headers = {"content-encoding": "gzip"}
    with pytest.raises(AuthError, match="HTTP 403"):
        await mcp_module.list_tools(
            "https://gw.example.test/x/",
            {},
            server="x",
            **(
                {"http_factory": lambda url, headers: httpx.AsyncClient(headers=headers)}
                if injected
                else {}
            ),
        )
    assert stream.closed
    assert stream.reads == 0 if mode == "compressed" else stream.reads <= 3


async def test_oversized_buffered_step_up_body_is_not_classified(server: _Server) -> None:
    server.status = 401
    server.reply_headers = {"content-type": "application/json"}
    server.body = b'{"error":"authorization_pending","padding":"' + b"x" * (64 * 1024) + b'"}'
    with pytest.raises(AuthError, match="HTTP 401"):
        await mcp_module.list_tools("https://gw.example.test/x/", {}, server="x")


@pytest.mark.parametrize("mode", ["stall", "compressed", "large", "broken", "complete"])
@pytest.mark.parametrize("binding", [False, True])
@pytest.mark.parametrize("scheduler_delay", [0.0, 0.15])
async def test_error_cleanup_shares_the_deadline_without_task_leaks(
    server: _Server,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    binding: bool,
    scheduler_delay: float,
) -> None:
    monkeypatch.setattr(mcp_module, "_ERROR_BODY_TIMEOUT", 0.01)
    before = asyncio.all_tasks()
    waits: list[tuple[float, float]] = []
    wait_for = asyncio.wait_for

    async def timed_wait(awaitable: Any, timeout: float) -> Any:
        waits.append((asyncio.get_running_loop().time(), timeout))
        return await wait_for(awaitable, timeout)

    monkeypatch.setattr(asyncio, "wait_for", timed_wait)
    # The watchdog allows runner scheduling delays; the recorded budgets below
    # prove the shared deadline without racing two overdue timeout callbacks (#1709).
    watchdog = 1.0

    class Stream(httpx.AsyncByteStream):
        closing = False
        close_cancelled = False

        async def __aiter__(self) -> AsyncIterator[bytes]:
            if mode == "stall":
                await asyncio.Event().wait()
            if mode == "broken":
                raise httpx.ReadError("broken stream")
            yield b"x" * (128 * 1024 if mode == "large" else 1)

        async def aclose(self) -> None:
            self.closing = True
            if scheduler_delay:
                # Exceed the original 100 ms watchdog, as a descheduled CI runner can.
                asyncio.get_running_loop().call_soon(time.sleep, scheduler_delay)
            try:
                await asyncio.Event().wait()
            finally:
                self.close_cancelled = True

    stream = Stream()
    headers = {"content-encoding": "gzip"} if mode == "compressed" else {}
    server.status, server.stream, server.reply_headers = 403, stream, headers
    started = asyncio.get_running_loop().time()
    if binding:
        async with mcp_module.client_factory("https://gw.example.test/x/", {})() as client:
            response = httpx.Response(
                403,
                headers=headers,
                stream=stream,
                request=httpx.Request("POST", "https://gw.example.test/x/"),
            )
            with pytest.raises(httpx.HTTPStatusError, match="403"):
                await asyncio.wait_for(client.event_hooks["response"][0](response), watchdog)
    else:
        with pytest.raises(AuthError, match="HTTP 403"):
            await asyncio.wait_for(
                mcp_module.list_tools("https://gw.example.test/x/", {}, server="x"), watchdog
            )
    assert asyncio.get_running_loop().time() - started < watchdog
    assert waits[0][1] == watchdog
    assert len(waits) == (2 if mode == "compressed" else 3)
    assert all(0 <= timeout <= 0.01 for _, timeout in waits[1:])
    if mode != "compressed":
        # Close gets what the read left unused plus its reserve, never a new deadline.
        # Compare the recorded budgets, not a second clock reading: a delay between the
        # product's clock read and the wrapper's failed this on loaded runners (#1897).
        _, read_timeout = waits[1]
        _, close_timeout = waits[2]
        cleanup_budget = min(mcp_module._ERROR_BODY_TIMEOUT / 5, 0.05)  # mirrors mcp.py
        assert close_timeout <= read_timeout + cleanup_budget + 1e-6
    if mode != "stall":
        assert stream.closing
    assert not stream.closing or stream.close_cancelled
    assert asyncio.all_tasks() <= before


@pytest.mark.parametrize("encoding", ["identity", "gzip"])
async def test_error_cleanup_starts_the_close_when_the_deadline_is_spent(
    server: _Server, monkeypatch: pytest.MonkeyPatch, encoding: str
) -> None:
    # A zero budget once made `wait_for` cancel the close before it ran (#1785).
    monkeypatch.setattr(mcp_module, "_ERROR_BODY_TIMEOUT", 0.0)

    class Stream(httpx.AsyncByteStream):
        closing = False

        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield b"error"

        async def aclose(self) -> None:
            self.closing = True
            await asyncio.Event().wait()

    stream = Stream()
    response = httpx.Response(
        403,
        headers={"content-encoding": encoding},
        stream=stream,
        request=httpx.Request("POST", "https://gw.example.test/x/"),
    )
    before = asyncio.all_tasks()
    with pytest.raises(httpx.HTTPStatusError, match="403"):
        await asyncio.wait_for(mcp_module._read_error(response), 1.0)
    assert stream.closing
    assert asyncio.all_tasks() <= before


@pytest.mark.parametrize("during_close", [False, True])
async def test_error_read_cancellation_does_not_wait_for_stalled_cleanup(
    server: _Server, monkeypatch: pytest.MonkeyPatch, during_close: bool
) -> None:
    monkeypatch.setattr(mcp_module, "_ERROR_BODY_TIMEOUT", 5.0)
    reading = asyncio.Event()

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            if not during_close:
                reading.set()
                await asyncio.Event().wait()
            yield b"error"

        async def aclose(self) -> None:
            reading.set()
            await asyncio.Event().wait()

    response = httpx.Response(
        403, stream=Stream(), request=httpx.Request("POST", "https://gw.example.test/x/")
    )
    before = asyncio.all_tasks()
    task = asyncio.create_task(mcp_module._read_error(response))
    await reading.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 0.1)
    assert asyncio.all_tasks() <= before


@pytest.mark.parametrize("injected", [False, True])
async def test_list_tools_raises_a_ciba_denial_typed(server: _Server, injected: bool) -> None:
    server.status = 403
    server.reply_headers = {"content-type": "application/json"}
    server.body = b'{"error":"access_denied","error_description":"denied"}'
    with pytest.raises(GatewayApprovalDenied):
        await mcp_module.list_tools(
            "https://gw.example.test/x/",
            {},
            server="x",
            **(
                {"http_factory": lambda url, headers: httpx.AsyncClient(headers=headers)}
                if injected
                else {}
            ),
        )


async def test_without_mcp_listing_says_what_to_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "mcp.client.streamable_http", None)
    with pytest.raises(ImportError, match=r"pip install 'donkey-kit\[mcp\]'"):
        await mcp_module.list_tools("https://gw.example.test/x/", {}, server="x")


def _refused(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://gw.example.test/x/")
    return httpx.HTTPStatusError(
        "refused", request=request, response=httpx.Response(status, request=request)
    )


class _Group(Exception):
    """An ``ExceptionGroup`` look-alike (Python 3.10 has none built in)."""

    def __init__(self, *exceptions: BaseException) -> None:
        super().__init__("task group")
        self.exceptions = exceptions


def test_status_is_read_from_inside_a_task_group_or_a_cause() -> None:
    # mcp 1.x raises the httpx error inside a task group's exception group.
    grouped = _Group(ValueError("other"), _refused(401))
    assert mcp_module._status(grouped) == 401
    try:
        raise RuntimeError("wrapped") from _refused(400)
    except RuntimeError as exc:
        assert mcp_module._status(exc) == 400
    assert mcp_module._status(RuntimeError("no response")) is None


# ---- ToolSet.crewai() ----------------------------------------------------------


class _Adapter:
    """A stand-in for ``crewai_tools.MCPServerAdapter``, recording what it got."""

    made: list[_Adapter] = []
    stopped: list[str] = []

    def __init__(self, params: Mapping[str, Any], *tool_names: str) -> None:
        self.params = dict(params)
        self.names = tool_names
        self.tools = [f"{params['url']}#{n}" for n in tool_names]
        _Adapter.made.append(self)

    def stop(self) -> None:
        _Adapter.stopped.append(self.params["url"])


@pytest.fixture
def crewai_tools(monkeypatch: pytest.MonkeyPatch) -> type[_Adapter]:
    _Adapter.made, _Adapter.stopped = [], []
    module = types.ModuleType("crewai_tools")
    module.MCPServerAdapter = _Adapter  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "crewai_tools", module)

    async def fake_list(url: str, headers: Mapping[str, str], *, server: str) -> Any:
        return ({"name": "add"}, {"name": "lookup"})

    monkeypatch.setattr(session_module, "list_tools", fake_list)
    return _Adapter


def _toolset(*asset_ids: str) -> ToolSet:
    return ToolSet(
        [
            McpServerHandle(
                ref=AssetRef("com.acme", a, "1.0.0"),
                endpoint_url=f"https://gw.example.test/{a}/",
                governance=_GOVERNED,
            )
            for a in asset_ids
        ],
        _auth=ClientIdAuth("cid", "secret"),
    )


async def test_crewai_binds_one_adapter_per_server_and_stops_them(
    crewai_tools: type[_Adapter],
) -> None:
    ts = _toolset("inv-a", "inv-b").filter(deny=["inv-b__*", "inv-a__lookup"])
    async with ts.crewai() as tools:  # inv-b has no tool left, so no adapter
        assert tools == ["https://gw.example.test/inv-a/#add"]
        assert _Adapter.stopped == []
    (adapter,) = crewai_tools.made
    assert callable(adapter.params.pop("httpx_client_factory"))  # #1415
    assert adapter.params == {
        "url": "https://gw.example.test/inv-a/",
        "transport": "streamable-http",
        "headers": {"client_id": "cid", "client_secret": "secret"},
    }
    assert adapter.names == ("add",)
    assert _Adapter.stopped == ["https://gw.example.test/inv-a/"]


async def test_crewai_stops_the_adapters_when_the_block_raises(
    crewai_tools: type[_Adapter],
) -> None:
    with pytest.raises(RuntimeError, match="agent failed"):
        async with _toolset("inv-a").crewai():
            raise RuntimeError("agent failed")
    assert _Adapter.stopped == ["https://gw.example.test/inv-a/"]


async def test_one_failing_stop_does_not_skip_the_other_adapters(
    crewai_tools: type[_Adapter], monkeypatch: pytest.MonkeyPatch
) -> None:
    real_stop = _Adapter.stop

    def stop(self: _Adapter) -> None:
        real_stop(self)
        if self.params["url"].endswith("inv-b/"):
            raise RuntimeError("stop failed")

    monkeypatch.setattr(_Adapter, "stop", stop)
    with pytest.raises(RuntimeError, match="stop failed"):
        # Distinct tool names, or the set refuses two servers with the same one.
        ts = _toolset("inv-a", "inv-b").filter(deny=["inv-a__lookup", "inv-b__add"])
        async with ts.crewai():
            pass
    assert sorted(_Adapter.stopped) == [
        "https://gw.example.test/inv-a/",
        "https://gw.example.test/inv-b/",
    ]


async def test_cancelling_a_startup_stops_the_adapter_being_built(
    crewai_tools: type[_Adapter], monkeypatch: pytest.MonkeyPatch
) -> None:
    started, release = threading.Event(), threading.Event()
    real_init = _Adapter.__init__

    def slow_init(self: _Adapter, params: Mapping[str, Any], *names: str) -> None:
        started.set()
        release.wait(5)
        real_init(self, params, *names)

    monkeypatch.setattr(_Adapter, "__init__", slow_init)

    async def run() -> None:
        async with _toolset("inv-a").crewai():
            pass

    task = asyncio.ensure_future(run())
    while not started.is_set():
        await asyncio.sleep(0.01)
    task.cancel()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    for _ in range(200):  # the worker thread stops it once built
        if _Adapter.stopped:
            break
        await asyncio.sleep(0.01)
    assert _Adapter.stopped == ["https://gw.example.test/inv-a/"]


async def test_without_crewai_tools_binding_says_what_to_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "crewai_tools", None)
    with pytest.raises(ImportError, match=r"crewai-tools\[mcp\]"):
        async with _toolset("inv-a").crewai():
            pass
