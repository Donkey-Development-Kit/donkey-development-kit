"""The SDK's own MCP client calls: ``tools/list`` for a ``ToolSet``'s descriptors (#221).

Opened only after the governance guard (ADR 0017), with the binding's credential
headers, over the official ``mcp`` package's streamable-HTTP client: the
baseline ``scripts/mcp_binding/probe_mcp_sdk.py`` round-trips (docs/verified-apis.md
§9). ``mcp`` 1.x builds that client on ``httpx`` and 2.x on ``httpx2``; the same
call works on both. The package is imported here, inside the functions, so
``import donkey_kit`` never needs it.

:func:`client_factory` and :func:`open_transport` build the HTTP client the
framework bindings in ``tools/session.py`` hand their framework's MCP client
(#1415): it sends the credential only to the server's origin, as the governed
clients do (``core/transport/headers.py``).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from typing import Any

from ..core.errors import AuthError, ToolInvocationError, classify
from ..core.step_up import GatewayApprovalDenied, GatewayApprovalPending
from ..core.transport.headers import CREDENTIAL_HEADERS, origin_of, strip_credential_headers

__all__ = ["client_factory", "list_tools", "open_session", "open_transport"]

MCP_INSTALL = "pip install 'donkey-kit[mcp]'"

#: The ``mcp`` transports' default timeouts, in seconds (``create_mcp_http_client``):
#: the read timeout is long because a server may hold a response stream open.
_TIMEOUT = 30.0
_READ_TIMEOUT = 300.0
_ERROR_BODY_CAP = 64 * 1024
_ERROR_BODY_TIMEOUT = 5.0
#: ``asyncio.wait_for`` cancels a coroutine before it starts when its timeout is
#: zero, so a spent deadline would skip the close entirely (#1785). Any positive
#: budget lets the close begin and stops it at its first suspension.
_CLOSE_START_BUDGET = 1e-6
#: The most ``tools/list`` pages, and tools, one listing reads (#1983). A server
#: past either, or one that repeats a cursor, is refused rather than followed.
_TOOL_PAGES_MAX = 100
_TOOLS_MAX = 10_000


def _streamable() -> Any:  # noqa: ANN401
    try:
        import mcp.client.streamable_http as streamable
    except ImportError as exc:
        raise ImportError(
            f"Binding a ToolSet needs the MCP Python SDK. Install it with: {MCP_INSTALL}"
        ) from exc
    return streamable


def _status(exc: BaseException) -> int | None:
    """The HTTP status of the first response error inside ``exc``, which the
    ``mcp`` 1.x client raises inside a task group. ``mcp`` 2.x raises an
    ``MCPError`` without the response instead; ``open_session`` records the
    status for that case."""
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    if isinstance(status, int):
        return status
    for inner in getattr(exc, "exceptions", ()) or ():
        found = _status(inner)
        if found is not None:
            return found
    cause = exc.__cause__ or exc.__context__
    return _status(cause) if cause is not None and cause is not exc else None


async def _read_error(response: Any) -> None:  # noqa: ANN401, C901
    """Buffer only complete, identity-encoded errors within the byte/time bounds."""
    if response.status_code < 400:
        return
    streamable = _streamable()
    http_lib = getattr(streamable, "httpx2", None) or streamable.httpx
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _ERROR_BODY_TIMEOUT
    cleanup_budget = min(_ERROR_BODY_TIMEOUT / 5, 0.05)
    refused = response.headers.get("content-encoding", "identity").lower() != "identity"

    async def read() -> bytes:
        head: list[bytes] = []
        size = 0
        async for chunk in response.stream:
            size += len(chunk)
            if size > _ERROR_BODY_CAP:
                response.raise_for_status()
            head.append(chunk)
        return b"".join(head)

    content: bytes | None = None
    try:
        if not refused:
            if response.is_stream_consumed:
                refused = len(response.content) > _ERROR_BODY_CAP
                if not refused:
                    return
            else:
                content = await asyncio.wait_for(
                    read(), max(0.0, deadline - loop.time() - cleanup_budget)
                )
    except (asyncio.TimeoutError, http_lib.TransportError, http_lib.HTTPStatusError):
        refused = True

    # Cleanup shares the total deadline, including compressed/oversized refusals.
    # Cancellation is not caught: never delay it behind a stalled close operation.
    try:
        close = response.stream.aclose if content is not None and not refused else response.aclose
        await asyncio.wait_for(close(), max(_CLOSE_START_BUDGET, deadline - loop.time()))
    except Exception:  # noqa: BLE001 -- best-effort cleanup must retain the HTTP status
        refused = True
    if refused:
        response.request.extensions.pop("donkey_mcp_binding", None)
        response.raise_for_status()
    if content is not None:
        response.stream = http_lib.ByteStream(content)
        await response.aread()


@asynccontextmanager
async def open_session(
    url: str,
    headers: Mapping[str, str],
    *,
    errors: list[Any] | None = None,
    http_factory: Callable[..., Any] | None = None,
) -> AsyncIterator[Any]:
    """An initialized ``mcp.ClientSession`` to ``url``, sending ``headers`` on
    every request. Each HTTP error response the server answers with is appended
    to ``errors``. Only complete identity-encoded bodies within 64 KiB and a
    five-second deadline are retained for classification; otherwise only the
    status and headers are retained."""
    streamable = _streamable()
    from mcp import ClientSession

    async def record(response: Any) -> None:  # noqa: ANN401
        index = len(errors) if errors is not None else 0
        if errors is not None and response.status_code >= 400:
            # Retain the status even when buffering fails, but never classify a
            # partial, compressed or oversized envelope as a typed step-up answer.
            errors.append(
                http_lib.Response(
                    response.status_code,
                    headers=response.headers,
                    request=response.request,
                    content=b"",
                )
            )
        await _read_error(response)
        if errors is not None and response.status_code >= 400:
            errors[index] = response

    http_lib = getattr(streamable, "httpx2", None) or streamable.httpx
    # The default client carries the same 30 s connect and 300 s read as the binding's
    # factory: ``mcp`` uses a client it is handed as-is (#2261).
    http = (
        http_factory(url, headers)
        if http_factory
        else http_lib.AsyncClient(
            headers=dict(headers), timeout=http_lib.Timeout(_TIMEOUT, read=_READ_TIMEOUT)
        )
    )
    http.event_hooks.setdefault("response", []).append(record)
    async with (
        http,
        streamable.streamable_http_client(url, http_client=http) as streams,
        ClientSession(streams[0], streams[1]) as session,
    ):
        await session.initialize()
        yield session


def client_factory(url: str, credentials: Mapping[str, str]) -> Callable[..., Any]:
    """An ``mcp`` HTTP-client factory, ``(headers, timeout, auth) -> AsyncClient``,
    for a binding to ``url`` that sends ``credentials`` (#1415).

    Its clients (``httpx`` on ``mcp`` 1.x, ``httpx2`` on 2.x) do not follow
    redirects, and a request hook strips the ``credentials`` names and
    :data:`~donkey_kit.core.transport.headers.CREDENTIAL_HEADERS` from any
    request to another origin than ``url``'s. ``mcp`` 1.30 and 2.3 follow a
    redirect within the origin themselves; an earlier ``mcp`` builds its client
    with ``follow_redirects=True``, and httpx keeps every header but
    ``Authorization`` on a hop to another origin.

    ``mcp`` is imported when the framework calls the factory, not before.
    """
    origin = origin_of(url)
    names = CREDENTIAL_HEADERS | {name.lower() for name in credentials}

    async def guard(request: Any) -> None:  # noqa: ANN401
        if origin_of(str(request.url)) != origin:
            strip_credential_headers(request, names)
            request.extensions.pop("donkey_mcp_binding", None)
        else:
            request.extensions["donkey_mcp_binding"] = True

    async def read_error(response: Any) -> None:  # noqa: ANN401
        if response.status_code < 400 or origin_of(str(response.request.url)) != origin:
            return
        await _read_error(response)

    def build(
        headers: Mapping[str, str] | None = None,
        timeout: Any = None,  # noqa: ANN401
        auth: Any = None,  # noqa: ANN401
    ) -> Any:  # noqa: ANN401
        streamable = _streamable()
        http_lib = getattr(streamable, "httpx2", None) or streamable.httpx
        return http_lib.AsyncClient(
            headers=dict(headers or {}),
            timeout=timeout or http_lib.Timeout(_TIMEOUT, read=_READ_TIMEOUT),
            auth=auth,
            follow_redirects=False,
            event_hooks={"request": [guard], "response": [read_error]},
        )

    return build


@asynccontextmanager
async def open_transport(
    url: str,
    headers: Mapping[str, str],
    *,
    http_factory: Callable[..., Any] | None = None,
) -> AsyncIterator[Any]:
    """The streamable-HTTP streams to ``url`` over a :func:`client_factory`
    client sending ``headers``, closed with the transport, for a framework that
    takes a transport rather than a client (Strands). An injected factory's
    client is also owned here, including failed entry and cancellation."""
    streamable = _streamable()
    factory = http_factory or client_factory(url, headers)
    async with (
        factory(headers=headers) as http,
        streamable.streamable_http_client(url, http_client=http) as streams,
    ):
        yield streams


async def list_tools(
    url: str,
    headers: Mapping[str, str],
    *,
    server: str,
    http_factory: Callable[..., Any] | None = None,
) -> tuple[dict[str, object], ...]:
    """Every tool ``url`` lists, as ``tools/list`` JSON (``name``, ``description``,
    ``inputSchema``), following ``nextCursor``.

    Raises:
        GatewayApprovalPending: The gateway is waiting for the user's CIBA approval (#1320).
        GatewayApprovalDenied: The user denied that approval.
        AuthError: The gateway refused the credential (401 or 403).
        ToolInvocationError: The server could not be reached or refused the call,
            or its listing does not end: more than 100 pages or 10,000 tools,
            or a repeated cursor (#1983).
    """
    tools: list[dict[str, object]] = []
    errors: list[Any] = []
    _streamable()
    from mcp.types import PaginatedRequestParams

    try:
        async with open_session(
            url, headers, errors=errors, **({"http_factory": http_factory} if http_factory else {})
        ) as session:
            unbounded = await _list_pages(session, PaginatedRequestParams, tools)
    except ImportError:
        raise
    except Exception as exc:  # the mcp client wraps HTTP errors in task groups
        if errors:
            # A CIBA step-up answer is a 401/403 too, but the credential was accepted: raise
            # it typed, so the caller neither drops the credential nor retries at once (#1320).
            step_up = classify(errors[0])
            if isinstance(step_up, (GatewayApprovalPending, GatewayApprovalDenied)):
                raise step_up from exc
        status = _status(exc) or (errors[0].status_code if errors else None)
        if status in (401, 403):
            raise AuthError(
                f"The gateway refused the credential when listing the tools of {server} "
                f"(HTTP {status}).",
            ) from exc
        detail = f"HTTP {status}" if status is not None else f"{type(exc).__name__}: {exc}"
        raise ToolInvocationError(f"Listing the tools of {server} failed ({detail}).") from exc
    # Raised once the session is closed, so the mcp client's task group cannot wrap it.
    if unbounded is not None:
        raise ToolInvocationError(
            f"Listing the tools of {server} stopped: the server {unbounded}.",
            remediation=(
                f"A governed server lists at most {_TOOLS_MAX} tools over {_TOOL_PAGES_MAX} "
                "tools/list pages, each with a new cursor. Fix the server's pagination, "
                "or split its tools across servers."
            ),
        )
    return tuple(tools)


async def _list_pages(
    session: Any,  # noqa: ANN401
    params_type: Callable[..., Any],
    tools: list[dict[str, object]],
) -> str | None:
    """Append every ``tools/list`` page to ``tools``, following ``nextCursor``
    within the bounds (#1983). ``None`` when the listing ended, else what the
    server did past them."""
    cursor: str | None = None
    seen: set[str] = set()
    for _ in range(_TOOL_PAGES_MAX):
        listed = await session.list_tools(params=params_type(cursor=cursor) if cursor else None)
        tools.extend(
            t.model_dump(by_alias=True, exclude_none=True, mode="json") for t in listed.tools
        )
        if len(tools) > _TOOLS_MAX:
            return f"lists more than {_TOOLS_MAX} tools"
        cursor = getattr(listed, "next_cursor", None) or getattr(listed, "nextCursor", None)
        if not cursor:
            return None
        if cursor in seen:
            return "repeated a tools/list cursor"
        seen.add(cursor)
    return f"lists its tools over more than {_TOOL_PAGES_MAX} pages"
