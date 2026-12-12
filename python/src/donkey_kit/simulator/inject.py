"""In-process refusal injection for ``donkey.simulate()`` (#190, BG §1.5).

The in-process sibling of the donkey mock server (BG §1.4): instead of a TCP
server, it swaps a fixture-returning transport onto a live ``DonkeyAsyncClient``
/ ``DonkeyClient`` for the next N calls, so a unit test can drive the refusal
branch of an agent with **no network and no server**. It replays the **same
captured fixtures** ``core.errors.classify()`` and the simulator app are tested
against, so the injected refusal is the real shape — and it asserts that
round-trip at enter time ("same files, both fail together", BG §1.4 / BG §1.5).

Framework isolation (the layered architecture): this module imports only ``httpx``, the
framework-free ``core.errors`` taxonomy and ``core.classifier`` registry, and the
sibling fixtures loader — never
a web framework — so it is safe on the base import path. It is a dev-only
simulator sibling, kept out of the five production layers by the import-linter
contract; ``donkey.py`` (the orchestrator) imports it lazily inside
:meth:`Donkey.simulate`.
"""

from __future__ import annotations

import contextlib
import weakref
from collections.abc import Iterator, Sequence
from typing import Any, cast

import httpx

from .._testing import SwappableClient, swap_transport, transport_of
from ..core.classifier import classify as _registry
from ..core.errors import (
    AgentKilled,
    AuthError,
    ContentSafetyBlocked,
    DonkeyError,
    ModelNotRoutable,
    PIIDetected,
    PolicyViolation,
    PromptInjectionBlocked,
    RequestRateLimitExceeded,
    TokenBudgetExceeded,
    UpstreamModelError,
    UpstreamRequestError,
    classify,
)
from ..core.step_up import GatewayApprovalDenied, GatewayApprovalPending
from ..core.wallet import WalletExhausted
from .app import SIMULATOR_HEADER
from .fixtures import Fixture, load, replay_headers

__all__ = ["resolve_fixture", "simulate"]

# Exception type -> the fixture shape whose captured bytes classify() maps back
# to that exception. The inverse of the simulator's model-id sentinel table; the
# classify() round-trip asserted in :func:`resolve_fixture` proves the mapping still
# holds. Keys are matched by EXACT type (a base and its subclass map to different
# shapes), so ``PolicyViolation`` selects the generic content-moderation shape
# while its subclasses select their specific captures.
#
# ``PromptInjectionBlocked`` maps to the injection-protection shape; the
# Regex-Prompt-Guard shape (#289) also classifies to it but is not the injected
# representative. ``ContentSafetyBlocked`` maps to the documented content-safety
# shape (#289); an *undiscriminated* moderation 4xx still falls through to the
# generic ``PolicyViolation`` (the "content-moderation" shape).
_EXC_TO_SHAPE: dict[type[DonkeyError], str] = {
    TokenBudgetExceeded: "token-rate-limit",
    RequestRateLimitExceeded: "request-rate-limit",
    WalletExhausted: "wallet-exhausted",
    PIIDetected: "pii-detected",
    PromptInjectionBlocked: "injection-protection",
    ContentSafetyBlocked: "content-safety",
    AgentKilled: "agent-killed",
    GatewayApprovalPending: "ciba-pending",
    GatewayApprovalDenied: "ciba-denied",
    UpstreamRequestError: "model-not-found",
    ModelNotRoutable: "model-not-routable",
    UpstreamModelError: "upstream-5xx",
    AuthError: "client-id-missing",
    PolicyViolation: "content-moderation",
}


class _Countdown:
    """A shared refusal budget. One instance is shared by every target client in
    a single ``simulate()`` block, so ``times`` counts calls across the async and
    sync surfaces together — 'the next N calls through a Donkey'."""

    def __init__(self, remaining: int) -> None:
        self.remaining = remaining

    def take(self) -> bool:
        if self.remaining > 0:
            self.remaining -= 1
            return True
        return False


class _FixtureTransport(httpx.AsyncBaseTransport, httpx.BaseTransport):
    """Fronts a wrapped transport, returning the fixture for the first ``times``
    *logical* calls, then delegating so call N+1 proceeds normally.

    Implements both the sync and async transport protocols so one instance can
    front either a ``DonkeyClient`` or a ``DonkeyAsyncClient``.

    ``times`` counts logical calls, not wire sends: the SDK's own retry loop
    re-sends the *same* ``httpx.Request`` object, and a retryable injected shape
    (503) would otherwise burn one count per retry. Remembering the served
    request means the whole retry sequence of one logical call
    consumes exactly one count.
    """

    def __init__(self, inner: Any, fixture: Fixture, countdown: _Countdown) -> None:  # noqa: ANN401
        self._inner = inner
        self._fixture = fixture
        self._countdown = countdown
        # The requests we served, so their retries stay served without decrementing the
        # shared countdown again. Held weakly, by the object: an ``id()`` is reused once
        # the request is collected (#2267), and a mark in ``request.extensions`` would be
        # copied onto a rewritten request a refusal handler sends as a new call.
        self._served: weakref.WeakSet[httpx.Request] = weakref.WeakSet()

    def _should_serve(self, request: httpx.Request) -> bool:
        if request in self._served:
            return True  # a retry of an already-counted logical call
        if self._countdown.take():
            self._served.add(request)
            return True
        return False

    def _build(self, request: httpx.Request) -> httpx.Response:
        headers = replay_headers(self._fixture)
        if self._fixture.content_type is not None:
            headers["content-type"] = self._fixture.content_type
        # BG §1.4 honesty rule: a simulated refusal is identifiable as simulated
        # in a log/trace, never mistakable for a real gateway response.
        headers[SIMULATOR_HEADER] = "true"
        return httpx.Response(
            status_code=self._fixture.status,
            headers=headers,
            content=self._fixture.body,
            request=request,
        )

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self._should_serve(request):
            return self._build(request)
        # ``_inner`` is Any (it is either transport kind; this instance only ever
        # gets the matching one), so the delegated result needs a cast.
        return cast(httpx.Response, self._inner.handle_request(request))

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self._should_serve(request):
            return self._build(request)
        return cast(httpx.Response, await self._inner.handle_async_request(request))


def resolve_fixture(error: type[DonkeyError]) -> Fixture:
    """Resolve the requested exception type to the fixture that classify() maps
    back to it, asserting that round-trip. Raises ``TypeError`` for a non-error
    type and ``ValueError`` for an unmapped one (verification discipline: no silent miss)."""
    if not (isinstance(error, type) and issubclass(error, DonkeyError)):
        raise TypeError(f"simulate() expects a DonkeyError subclass, got {error!r}. {_supported()}")
    shape = _EXC_TO_SHAPE.get(error)
    if shape is None:
        registered = _registered_fixture(error)
        if registered is not None:
            return registered
        raise ValueError(
            f"simulate() cannot inject {error.__name__}: no captured fixture or "
            f"classify.register() entry maps back to it via classify(). {_supported()}"
        )
    fixture = load(shape)
    # 'Same files, both fail together': the injected bytes MUST classify() back
    # to the requested type, or the fixture and the taxonomy have drifted apart.
    built = httpx.Response(
        status_code=fixture.status,
        headers={
            **replay_headers(fixture),
            **({"content-type": fixture.content_type} if fixture.content_type else {}),
        },
        content=fixture.body,
    )
    classified = classify(built)
    if not isinstance(classified, error):
        raise AssertionError(  # pragma: no cover — a drift guard, not a runtime path
            f"simulate() fixture {shape!r} classifies to {type(classified).__name__}, "
            f"not the requested {error.__name__}; the fixture and classify() have drifted."
        )
    return fixture


def _registered_fixture(error: type[DonkeyError]) -> Fixture | None:
    """The response a ``classify.register()`` entry for ``error`` describes
    (#210), when one classifies back to it. A registered type has no capture:
    the spec's own synthesised example is its fixture, the same response the
    registration checks ran through the built-in rules. ``None`` when no entry
    raises ``error``, or each one ties with another registration."""
    for reg in _registry.registered():
        if reg.raises is not error:
            continue
        if reg.status == 200:
            continue  # Successful HTTP responses bypass transport refusal hooks.
        example = reg.example()
        if isinstance(classify(example), error):
            return Fixture(
                shape=f"registered:{error.__name__}",
                status=example.status_code,
                headers={
                    name: value
                    for name, value in example.headers.items()
                    if name not in ("content-type", "content-length")
                },
                body=example.content,
                content_type=example.headers.get("content-type"),
                verbatim_headers=True,
            )
    if any(reg.raises is error and reg.status == 200 for reg in _registry.registered()):
        raise ValueError(
            f"simulate() cannot inject {error.__name__}: HTTP 200 JSON-RPC examples "
            "require explicit jsonrpc_refusal() matching, not transport injection."
        )
    return None


def _supported() -> str:
    names = ", ".join(sorted(e.__name__ for e in _EXC_TO_SHAPE))
    return f"Supported: {names}, or a type registered with classify.register()."


@contextlib.contextmanager
def simulate(
    clients: Sequence[SwappableClient],
    error: type[DonkeyError],
    *,
    times: int = 1,
) -> Iterator[None]:
    """Swap a fixture-returning transport onto each client for the next ``times``
    calls, restoring every client's previous transport on exit (even on error).

    ``clients`` share one countdown, so ``times`` counts calls across them
    together. Nesting composes: an inner block wraps the outer block's transport
    and restores it on exit.
    """
    if times < 1:
        raise ValueError(f"times must be >= 1, got {times}")
    fixture = resolve_fixture(error)
    countdown = _Countdown(times)
    restore: list[tuple[SwappableClient, Any]] = []
    try:
        for client in clients:
            previous = transport_of(client)
            swap_transport(client, _FixtureTransport(previous, fixture, countdown))
            restore.append((client, previous))
        yield
    finally:
        # Restore in reverse so composed swaps unwind cleanly.
        for client, previous in reversed(restore):
            swap_transport(client, previous)
