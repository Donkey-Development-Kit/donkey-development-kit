"""Anthropic SDK support-triage demo: Scenario A, end to end, no gateway (BG §1.8, #2136).

The sixth deep adapter's worked demo, the counterpart of
``examples/langgraph/main.py``, ``examples/openai_agents/main.py``,
``examples/adk/main.py``, ``examples/strands/main.py`` and
``examples/agent_framework/main.py``: ``pip install`` to a drafted reply against the
**local simulator only** — no Anthropic credentials, no real gateway — through the
native ``AsyncAnthropic.messages.create``. Two things live here:

* :func:`build` — a conformance-able agent factory. Given a :class:`Donkey`, it
  builds the governed ``AsyncAnthropic`` (``donkey.anthropic.client()``) and returns
  an object with an awaitable ``run(text)``. This is exactly the shape the
  customer-facing conformance plugin drives
  (``pytest --donkey-conformance --donkey-agent=examples.anthropic.main:build``),
  and the SDK's own ``tests/conformance/test_anthropic_conformance.py`` runs the
  four public scenarios against it.
* :func:`main` — the runnable Scenario-A demo (see below). Timed in CI (the
  ``anthropic-demo`` job) so the documented first-run experience can never silently
  rot. ``--live`` keeps the check against a real proxy: it only constructs the
  native client from your environment.

What Scenario A demonstrates:

* **Runs with no gateway.** :func:`_boot_simulator` boots the local gateway
  simulator (BG §1.4) in-process on an ephemeral port; the SDK points at it via
  ``DONKEY_LLM_PROXY_URL``. The simulator ignores auth, so the credentials are
  throwaway placeholders. It serves the native Anthropic ingress
  (``POST …/v1/messages``), which is the route this client calls.
* **PII masking branch.** The simulator runs the ``pii_block:every=5`` scenario
  (#188), which counts every model route it serves. The demo triages five support
  tickets, so the fifth — which we deliberately fill with an SSN — is blocked, and
  :class:`MessagesAgent` ends the run with the typed ``PIIDetected`` instead of the
  SDK's ``APIStatusError``. (Honest note: the simulator triggers on the *count*, not
  by scanning content — it is a fixture replay, not a PII detector. The gateway does
  the real detection; here the SSN just makes the blocked ticket read true.)
* **Spans to a local OTLP collector.** :class:`~examples.anthropic.collector.
  LocalOTLPCollector` (bundled, the same stdlib receiver the other demos use)
  terminates OTLP/HTTP on a local port. Setting ``OTEL_EXPORTER_OTLP_ENDPOINT`` to
  it lights up the SDK's zero-config export (#194) — every governed call's span
  flows over the wire and is counted, refusals included.
* **Correlation reaches the agent.** The agent logs ``current_correlation_id()``
  without it ever being passed through the run; the run id bound with
  ``donkey.run(id=…)`` shows up there for free. Every request carries it too, on
  the shared transport.
* **Not streamed.** The demo makes one non-streamed ``messages.create`` per ticket,
  so each refusal is a single, typed, end-of-run error.

Async only: there is no governed sync ``anthropic.Anthropic`` (#736), so the demo
runs its tickets on an event loop.

Status: docs/verified-apis.md §2 records the native Anthropic route (a
``Format=Anthropic`` proxy serves ``POST /<base-path>/v1/messages``) and §8 records
the client class. ``messages.create`` is the SDK's own API; the SDK builds the
client and the transport, and everything after is Anthropic's own runtime.
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import sys
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from donkey_kit import Donkey, DonkeyConfig, PIIDetected
from donkey_kit.core.errors import ConfigError, classify
from donkey_kit.core.telemetry import current_correlation_id
from donkey_kit.integrations.anthropic import client

if TYPE_CHECKING:
    from anthropic import AsyncAnthropic

    from .collector import LocalOTLPCollector

logger = logging.getLogger("examples.anthropic")

# Five support tickets. The fifth carries an SSN so the blocked call — the
# ``pii_block:every=5`` scenario fires on the 5th model call — reads as a real
# PII refusal rather than an arbitrary one.
TICKETS: tuple[str, ...] = (
    "The mobile app crashes when I tap Export on the reports screen.",
    "I was charged twice for my October subscription — can you refund one?",
    "How do I invite a teammate to my workspace?",
    "The password-reset email never arrives; I checked spam.",
    "Please update my account: my SSN is 123-45-6789 and DOB 1985-02-14.",
)


class MessagesAgent:
    """Minimal agent surface the conformance harness drives: an awaitable
    ``run(text)`` that sends one turn through ``messages.create`` and returns the
    native ``Message``."""

    def __init__(self, anthropic_client: AsyncAnthropic, model_id: str) -> None:
        self._client = anthropic_client
        self._model_id = model_id

    async def run(self, text: str) -> object:
        from anthropic import APIStatusError

        logger.info(
            "messages: calling the model",
            extra={"correlation_id": current_correlation_id()},
        )
        try:
            return await self._client.messages.create(
                model=self._model_id,
                max_tokens=256,
                system="Reply briefly.",
                messages=[{"role": "user", "content": text}],
            )
        except APIStatusError as exc:
            # The gateway's refusal rides on the SDK's error; classify() types it,
            # so a PII refusal reaches the caller as PIIDetected, not APIStatusError.
            raise classify(exc.response) from exc


def build(donkey: Donkey) -> MessagesAgent:
    """Build the governed ``AsyncAnthropic`` from ``donkey`` and return an agent
    that makes one call through ``client.messages.create``. A proxy refusal is
    raised as the typed error (``PIIDetected``, ``TokenBudgetExceeded``, …), and a
    budget ``429`` is sent once, not retried."""
    model_id = os.environ.get("DEMO_MODEL", "claude-haiku-4-5-20251001")
    return MessagesAgent(donkey.anthropic.client(), model_id)


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port: int = sock.getsockname()[1]
    sock.close()
    return port


def _boot_simulator(scenarios: list[str]) -> tuple[str, Callable[[], None]]:
    """Boot the local gateway simulator with ``scenarios`` on an ephemeral port
    in a daemon thread. Returns its base URL and a shutdown callable. Mirrors the
    quickstart's boot (#203); the only addition is passing a scenario set."""
    import uvicorn

    from donkey_kit.simulator import SimulatorConfig, build_app
    from donkey_kit.simulator.scenarios import parse_scenarios

    config = SimulatorConfig(scenarios=parse_scenarios(scenarios))
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(build_app(config), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.time() + 10.0
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=5.0)
        raise RuntimeError("local gateway simulator did not start within 10s")

    def _shutdown() -> None:
        server.should_exit = True
        thread.join(timeout=10.0)

    return f"http://127.0.0.1:{port}", _shutdown


def _flush_spans() -> None:
    """Force the batch span processor to export now, so the collector has the
    spans before we read its tally (a no-op if export was never configured)."""
    from opentelemetry import trace

    provider = trace.get_tracer_provider()
    flush = getattr(provider, "force_flush", None)
    if callable(flush):
        flush()


def _reply_text(message: object) -> str:
    """The reply's text blocks, joined. A native ``Message`` carries its text in
    ``content``; tool-use or other blocks are skipped."""
    blocks = getattr(message, "content", None) or []
    return " ".join(
        str(getattr(block, "text", "")) for block in blocks if getattr(block, "type", "") == "text"
    )


def _draft_text(message: object) -> str:
    """The agent's reply text, truncated so the demo output stays one line per
    ticket."""
    text = " ".join(_reply_text(message).split())
    return text if len(text) <= 80 else text[:77] + "…"


async def _triage(donkey: Donkey) -> int:
    """Run the five tickets through the agent, printing a draft for each and the
    typed refusal for the PII-laden one. Returns the number of tickets blocked."""
    blocked = 0
    for i, ticket in enumerate(TICKETS, start=1):
        # A fresh agent per ticket keeps each turn independent of the last (no
        # carried conversation), and a run id per ticket reaches the agent's log
        # line via the contextvar.
        agent = build(donkey)
        async with donkey.run(id=f"ticket-{i}"):
            try:
                result = await agent.run(f"Draft a one-line support reply to: {ticket}")
            except PIIDetected as refusal:
                blocked += 1
                print(f"  ticket {i}: BLOCKED by policy — PIIDetected ({refusal.policy})")
                continue
        print(f"  ticket {i}: {_draft_text(result)}")
    return blocked


def _collector_cls() -> type[LocalOTLPCollector]:
    """Import the bundled collector. Relative import when run as a package module
    (``python -m examples.anthropic.main``); a by-path fallback when this file is
    run directly as a script, so both entry points work. ``build()`` never needs
    it, so keeping this out of the module top lets the conformance harness load
    ``main.py`` by file path without dragging the collector in."""
    try:
        from .collector import LocalOTLPCollector
    except ImportError:
        import importlib.util
        from pathlib import Path

        spec = importlib.util.spec_from_file_location(
            "ddk_example_anthropic_collector", Path(__file__).with_name("collector.py")
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        loaded: type[LocalOTLPCollector] = module.LocalOTLPCollector
        return loaded
    return LocalOTLPCollector


def _demo() -> int:
    logging.basicConfig(level=logging.WARNING)
    started = time.perf_counter()

    with _collector_cls()() as collector:
        # Zero-config export (#194): setting the standard endpoint is all it
        # takes — Donkey.from_env() builds the OTLP exporter for us. By default
        # that exporter stays DDK-scoped and the global provider is left alone
        # (#732); this demo opts in to the global install only because it
        # flushes through trace.get_tracer_provider() before reading the tally.
        os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = collector.endpoint
        os.environ["DONKEY_TELEMETRY_INSTALL_GLOBAL"] = "true"

        base_url, shutdown = _boot_simulator(["pii_block:every=5"])
        # The simulator ignores auth; these are throwaway placeholders, never
        # real credentials. from_env() still requires the header pair to exist.
        os.environ["DONKEY_LLM_PROXY_URL"] = base_url
        os.environ.setdefault("DONKEY_LLM_PROXY_CLIENT_ID", "local")
        os.environ.setdefault("DONKEY_LLM_PROXY_CLIENT_SECRET", "local")

        try:
            print("Triaging 5 support tickets (no gateway, simulator only):")
            with Donkey.from_env() as donkey:
                blocked = asyncio.run(_triage(donkey))
                print("\nBudget remaining:", donkey.budget.remaining, "tokens")
            _flush_spans()
        finally:
            shutdown()

        spans = collector.sink.span_count
        print(f"Spans exported to the local OTLP collector: {spans}")
        if collector.sink.span_names:
            print("  span names:", sorted(set(collector.sink.span_names)))

    # The demo is its own smoke test: the PII-laden ticket must be blocked, and
    # every governed call — the refusal included — must put a span on the wire.
    # A regression that breaks either fails the CI ``anthropic-demo`` job.
    if blocked < 1:
        raise SystemExit("expected the PII-laden ticket to be blocked, none were")
    if spans < len(TICKETS):
        raise SystemExit(
            f"expected a span per governed call (>= {len(TICKETS)}), collector saw {spans}"
        )

    print(f"\nDone in {time.perf_counter() - started:.2f}s — no gateway, no credentials.")
    return 0


def _live() -> int:
    """Construct the native ``AsyncAnthropic`` against the proxy named in the
    environment. Async only (#736): there is no sync client to construct."""
    try:
        DonkeyConfig.from_env().validated(need="llm")
    except ConfigError as e:
        print(e)
        return 0

    try:
        c = client()
    except (ImportError, ConfigError) as e:
        print(e)
        return 0

    print(f"Constructed native object: {type(c).__module__}.{type(c).__name__}")
    print(
        "A Format=Anthropic proxy serves the native Messages route at "
        "POST /<base-path>/v1/messages (docs/verified-apis.md §2, #304). Run build(donkey) "
        "for the governed messages.create call through the SDK's own surface."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    return _live() if "--live" in args else _demo()


if __name__ == "__main__":
    raise SystemExit(main())
