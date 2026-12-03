"""Request checks for the SDK's own local HTTP listeners.

``donkey.serve()``, ``donkey dev``, ``donkey mock`` and the conformance
``gateway`` fixture each run an HTTP listener that authenticates no caller. A
web page in the developer's browser can still reach a listener on loopback,
either by DNS rebinding (a hostile name re-resolved to ``127.0.0.1``) or with a
cross-origin form or ``fetch`` POST. :func:`guard_listener` wraps an ASGI app
and refuses those requests before the app sees them:

* **Host.** On a request that arrived over loopback (the ASGI
  ``scope["server"]`` address, the connection's local end, is loopback, or the
  server did not report one), the ``Host`` header must name a loopback host
  (``localhost``, ``127.0.0.0/8``, ``::1``), Docker Desktop's
  ``host.docker.internal``, or one of the ``allowed_hosts``. A rebinding page
  sends its own name, so it gets a ``400``. This holds on a ``0.0.0.0`` bind
  too, for the connections that come in over loopback. A request that arrived
  on another interface could already reach the listener directly (binding one
  emits a warning), and a gateway in front of it may send any ``Host``, so the
  check does not apply there.
* **Origin.** Over loopback, a request other than ``GET``, ``HEAD`` or
  ``OPTIONS`` that carries an ``Origin`` header must come from a loopback origin
  or one of the ``allowed_hosts``; any other origin, ``null`` included, gets a
  ``403``. Browsers send ``Origin`` on every cross-origin ``POST``.
* **JSON body.** With ``json_post``, every ``POST`` must declare
  ``Content-Type: application/json`` (or an ``application/*+json`` type);
  anything else gets a ``415``. A browser can only send such a request
  cross-origin after a CORS preflight, which these listeners never grant. This
  check applies on every interface.

Framework-free: a plain ASGI wrapper over the stdlib. Nothing here authenticates
a caller; it only keeps a browser from driving a local listener.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Awaitable, Callable, Iterable, MutableMapping
from typing import Any, Protocol
from urllib.parse import urlsplit

from .endpoints import is_loopback_host

__all__ = ["guard_listener", "host_allowed"]

_Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
_Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]

# Names a rebinding page cannot serve from: each resolves locally, never through
# a domain an attacker controls. Docker Desktop resolves host.docker.internal to
# the host for containers, so a local gateway container can reach the listener.
_LOCAL_NAMES = frozenset({"host.docker.internal"})
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class _ASGIApp(Protocol):
    async def __call__(
        self, scope: MutableMapping[str, Any], receive: _Receive, send: _Send
    ) -> None: ...


def _host_name(value: str) -> str | None:
    """The host of a ``Host`` header value (``name``, ``name:port``, ``[v6]:port``),
    lower-cased, or ``None`` when it does not parse."""
    try:
        parts = urlsplit(f"http://{value.strip()}")
        parts.port  # noqa: B018 - validates the port; raises ValueError when malformed
    except ValueError:
        return None
    if parts.path or parts.query or parts.fragment or parts.username is not None:
        return None
    return parts.hostname or None


def host_allowed(host: str | None, allowed_hosts: Iterable[str] = ()) -> bool:
    """Whether ``host`` (already parsed, no port) may address a loopback listener."""
    if not host:
        return False
    host = host.lower().rstrip(".")
    return (
        is_loopback_host(host)
        or host in _LOCAL_NAMES
        or host in {h.lower().rstrip(".") for h in allowed_hosts}
    )


def _origin_host(value: str) -> str | None:
    try:
        parts = urlsplit(value.strip())
        parts.port  # noqa: B018 - validates the port; raises ValueError when malformed
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None  # "null" and every opaque origin
    return parts.hostname or None


def _is_json(content_type: str) -> bool:
    media = content_type.split(";", 1)[0].strip().lower()
    return media == "application/json" or (
        media.startswith("application/") and media.endswith("+json")
    )


def _on_loopback(scope: MutableMapping[str, Any]) -> bool:
    server = scope.get("server")
    if not server:
        return True  # unknown bind: hold the request to the stricter rule
    address = str(server[0])
    try:
        mapped = ipaddress.ip_address(address.strip("[]"))
    except ValueError:
        return is_loopback_host(address)
    if isinstance(mapped, ipaddress.IPv6Address) and mapped.ipv4_mapped is not None:
        return mapped.ipv4_mapped.is_loopback  # ::ffff:127.0.0.1 on a dual-stack bind
    return mapped.is_loopback


async def _refuse(send: _Send, status: int, detail: str) -> None:
    body = f"{detail}\n".encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"text/plain; charset=utf-8"),
                (b"content-length", str(len(body)).encode("latin-1")),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})


class _Guard:
    def __init__(self, app: _ASGIApp, allowed_hosts: frozenset[str], json_post: bool) -> None:
        self._app = app
        self._allowed = allowed_hosts
        self._json_post = json_post

    def _refusal(self, scope: MutableMapping[str, Any]) -> tuple[int, str] | None:
        headers: dict[str, str] = {}
        for key, value in scope.get("headers", []):
            headers.setdefault(key.decode("latin-1").lower(), value.decode("latin-1"))
        method = str(scope.get("method", "")).upper()
        if _on_loopback(scope):
            if not host_allowed(_host_name(headers.get("host", "")), self._allowed):
                return 400, "Invalid Host header for a local listener"
            origin = headers.get("origin")
            if (
                origin is not None
                and method not in _SAFE_METHODS
                and not host_allowed(_origin_host(origin), self._allowed)
            ):
                return 403, "Cross-origin requests are not accepted by a local listener"
        if self._json_post and method == "POST" and not _is_json(headers.get("content-type", "")):
            return 415, "POST bodies must be sent with Content-Type: application/json"
        return None

    async def __call__(
        self, scope: MutableMapping[str, Any], receive: _Receive, send: _Send
    ) -> None:
        if scope.get("type") == "http":
            refusal = self._refusal(scope)
            if refusal is not None:
                await _refuse(send, *refusal)
                return
        await self._app(scope, receive, send)


def guard_listener(
    app: _ASGIApp, *, allowed_hosts: Iterable[str] = (), json_post: bool = False
) -> _ASGIApp:
    """Wrap ``app`` with the module's Host, Origin and (with ``json_post``)
    JSON content-type checks. ``allowed_hosts`` are host names, without a port,
    accepted besides the loopback ones, such as the host of the URL an agent
    card advertises. A bind-all address (``0.0.0.0``, ``::``) names no host a
    client sends, so it is dropped. Every other scope type (lifespan) passes
    through."""
    allowed = frozenset(
        name
        for h in allowed_hosts
        if (name := h.strip().strip("[]").lower().rstrip(".")) and not _unspecified(name)
    )
    return _Guard(app, allowed, json_post)


def _unspecified(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_unspecified
    except ValueError:
        return False
