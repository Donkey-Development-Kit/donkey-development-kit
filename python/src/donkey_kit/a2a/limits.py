"""The request-body cap shared by ``donkey.serve()`` and ``donkey dev`` (#1984).

The ``a2a-sdk``'s JSON-RPC dispatcher reads a whole request body with
``await request.json()``, so without a cap one large ``POST`` is buffered in
memory in full. :class:`BodyLimit` sits in front of the app :func:`build_app`
returns and answers a body over :data:`MAX_BODY_BYTES` with a ``413`` before the
SDK reads it. The simulated ingress behind ``donkey dev`` reads its bodies with
the same :func:`read_body`.

Framework isolation: plain ASGI over the stdlib, so the simulator imports it
without the ``[a2a]`` extra.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

__all__ = ["MAX_BODY_BYTES", "BodyLimit", "read_body", "replay_body", "send_too_large"]

_Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
_Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
_App = Callable[[MutableMapping[str, Any], _Receive, _Send], Awaitable[None]]

#: The largest request body a served agent reads (4 MiB), the simulator's bound.
MAX_BODY_BYTES = 4 * 1024 * 1024


def _declared_length(scope: MutableMapping[str, Any]) -> int | None:
    for key, value in scope.get("headers", []):
        if key.lower() == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None


async def read_body(scope: MutableMapping[str, Any], receive: _Receive, limit: int) -> bytes | None:
    """The request body, or ``None`` once it is over ``limit`` bytes. A declared
    ``content-length`` over the limit is refused before any byte is read, and a
    streamed body stops being read at the first chunk past it."""
    declared = _declared_length(scope)
    if declared is not None and declared > limit:
        return None
    chunks: list[bytes] = []
    size = 0
    while True:
        message = await receive()
        if message.get("type") != "http.request":
            break  # the client went away; the app sees an empty body
        chunk = message.get("body", b"")
        size += len(chunk)
        if size > limit:
            return None
        chunks.append(chunk)
        if not message.get("more_body", False):
            break
    return b"".join(chunks)


def replay_body(body: bytes, receive: _Receive) -> _Receive:
    """A ``receive`` that hands the app the already-read body, then defers to
    the real one (so the app still sees a disconnect)."""
    sent = False

    async def _receive() -> MutableMapping[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return _receive


async def send_too_large(send: _Send, *, limit: int, where: str) -> None:
    """Answer a plain-text ``413`` naming ``where`` the ``limit`` applies, and
    close the connection (the rest of the body is never read)."""
    body = f"request body over the {where} limit of {limit} bytes\n".encode()
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"text/plain; charset=utf-8"),
                (b"content-length", str(len(body)).encode("latin-1")),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class BodyLimit:
    """ASGI middleware: an HTTP request whose body is over :data:`MAX_BODY_BYTES`
    gets a ``413`` and never reaches ``app``. Every other scope (lifespan,
    websocket) passes straight through.

    Args:
        app: The ASGI app to protect.
    """

    def __init__(self, app: _App) -> None:
        self._app = app

    async def __call__(
        self, scope: MutableMapping[str, Any], receive: _Receive, send: _Send
    ) -> None:
        """Read the body up to the cap, then hand it to the app, or answer ``413``."""
        if scope.get("type") != "http":
            await self._app(scope, receive, send)
            return
        limit = MAX_BODY_BYTES
        body = await read_body(scope, receive, limit)
        if body is None:
            await send_too_large(send, limit=limit, where="donkey.serve()")
            return
        await self._app(scope, replay_body(body, receive), send)
