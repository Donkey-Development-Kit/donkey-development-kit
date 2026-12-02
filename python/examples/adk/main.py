"""Google ADK support-triage demo — Scenario A, end to end, no gateway (BG §1.8, #1959).

The third deep adapter's worked demo, the counterpart of
``examples/langgraph/main.py`` and ``examples/openai_agents/main.py``:
``pip install`` to a drafted reply against the **local simulator only** — no
Anypoint credentials, no real gateway — through ADK's own
``InMemoryRunner.run_async``. Two things live here:

* :func:`build` — a conformance-able agent factory. Given a :class:`Donkey`, it
  hands the governed ``LiteLlm`` to an ``LlmAgent`` and returns an object with an
  awaitable ``run(text)``. This is exactly the shape the customer-facing
  conformance plugin drives
  (``pytest --donkey-conformance --donkey-agent=examples.adk.main:build``), and
  the SDK's own ``tests/conformance/test_adk_conformance.py`` runs the four
  scenarios against it.
* :func:`main` — the runnable Scenario-A demo (see below). Timed in CI (the
  ``adk-demo`` job) so the documented first-run experience can never silently rot.
  ``--live`` keeps the older check against a real proxy: it only constructs the
  native model object from your environment.

What Scenario A demonstrates:

* **Runs with no gateway.** :func:`_boot_simulator` boots the local gateway
  simulator (BG §1.4) in-process on an ephemeral port; the SDK points at it via
  ``DONKEY_LLM_PROXY_URL``. The simulator ignores auth, so the credentials are
  throwaway placeholders.
* **PII masking branch.** The simulator runs the ``pii_block:every=5`` scenario
  (#188): every 5th model call (here ``POST /chat/completions``, the route
  LiteLLM calls) is served the ``pii-detected`` 403. The demo triages five
  support tickets, so the fifth — which we deliberately fill with an SSN — is
  blocked. The agent's ``on_model_error_callback`` re-raises LiteLLM's generic
  error as the typed ``PIIDetected``. (Honest note: the simulator triggers on the
  *count*, not by scanning content — it is a fixture replay, not a PII detector.
  The gateway does the real detection; here the SSN just makes the blocked ticket
  read true.)
* **Spans to a local OTLP collector.** :class:`~examples.adk.collector.
  LocalOTLPCollector` (bundled, the same stdlib receiver the other demos use)
  terminates OTLP/HTTP on a local port. Setting ``OTEL_EXPORTER_OTLP_ENDPOINT`` to
  it lights up the SDK's zero-config export (#194) — every governed call's span
  flows over the wire and is counted, refusals included. ADK emits its own spans
  on the same provider once the demo installs it globally, so the tally is a
  floor of one per governed call, not an exact count.
* **Correlation reaches the agent.** :class:`RunnerAgent` logs
  ``current_correlation_id()`` without it ever being passed through the run; the
  run id bound with ``donkey.run(id=…)`` shows up there for free. Every model
  request carries it too, on the shared transport.

Status: docs/verified-apis.md §2 records the proxy contract (base URL,
client_id/secret auth, the ``/chat/completions`` route LiteLLM calls) and §8
records the ``LiteLlm`` constructor and its kwargs. ``LlmAgent`` and
``InMemoryRunner`` are the framework's own classes and ``run_async`` is its
documented API — the SDK builds the model; everything after is the framework's
own runtime.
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
from donkey_kit.integrations.adk import model

if TYPE_CHECKING:
    from google.adk.runners import Runner

    from .collector import LocalOTLPCollector

logger = logging.getLogger("examples.adk")

_APP_NAME = "triage"
_USER_ID = "support"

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


def _typed_refusal(
    callback_context: object,  # noqa: ARG001 - ADK callback protocol
    llm_request: object,  # noqa: ARG001 - ADK callback protocol
    error: Exception,
) -> None:
    """ADK's ``on_model_error_callback``: raise a proxy refusal as the typed error.

    LiteLLM reports the gateway's rejection as its own error. The gateway's HTTP
    response sits on that error or on its cause chain, and ``classify()`` turns it
    into ``PIIDetected``, ``TokenBudgetExceeded`` and the rest. The callback runs
    where the model call failed, before ADK's ``Runner`` re-raises the error and
    drops that chain. An error with no gateway response behind it passes through."""
    seen: set[int] = set()
    current: BaseException | None = error
    response = None
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        candidate = getattr(current, "response", None)
        if getattr(candidate, "status_code", 0) >= 400:
            response = candidate
        current = current.__cause__ or current.__context__
    if response is not None:
        raise classify(response) from error


class RunnerAgent:
    """Minimal agent surface the conformance harness drives: an awaitable
    ``run(text)`` that sends one turn through ADK's ``Runner``."""

    def __init__(self, runner: Runner) -> None:
        self._runner = runner

    async def run(self, text: str) -> object:
        from google.genai import types

        logger.info("runner: calling the model", extra={"correlation_id": current_correlation_id()})
        session = await self._runner.session_service.create_session(
            app_name=_APP_NAME, user_id=_USER_ID
        )
        message = types.Content(role="user", parts=[types.Part(text=text)])
        last_event = None
        async for event in self._runner.run_async(
            user_id=_USER_ID, session_id=session.id, new_message=message
        ):
            last_event = event
        return last_event


def build(donkey: Donkey) -> RunnerAgent:
    """Hand the governed ``LiteLlm`` to an ``LlmAgent`` and return an agent that
    makes one call through ``InMemoryRunner.run_async``."""
    from google.adk.agents import LlmAgent
    from google.adk.runners import InMemoryRunner

    agent = LlmAgent(
        name=_APP_NAME,
        model=donkey.adk.model(os.environ.get("DEMO_MODEL", "gpt-4o")),
        instruction="Reply briefly.",
        on_model_error_callback=_typed_refusal,
    )
    return RunnerAgent(InMemoryRunner(agent=agent, app_name=_APP_NAME))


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


def _draft_text(event: object) -> str:
    """The agent's final text, truncated so the demo output stays one line per
    ticket."""
    parts = getattr(getattr(event, "content", None), "parts", None) or []
    text = " ".join(str(p.text) for p in parts if getattr(p, "text", None)).strip()
    return text if len(text) <= 80 else text[:77] + "…"


async def _triage(donkey: Donkey) -> int:
    """Run the five tickets through the agent, printing a draft for each and the
    typed refusal for the PII-laden one. Returns the number of tickets blocked."""
    agent = build(donkey)
    blocked = 0
    for i, ticket in enumerate(TICKETS, start=1):
        # A run id per ticket; it reaches the runner's log line via the contextvar.
        async with donkey.run(id=f"ticket-{i}"):
            try:
                event = await agent.run(f"Draft a one-line support reply to: {ticket}")
            except PIIDetected as refusal:
                blocked += 1
                print(f"  ticket {i}: BLOCKED by policy — PIIDetected ({refusal.policy})")
                continue
        print(f"  ticket {i}: {_draft_text(event)}")
    return blocked


def _collector_cls() -> type[LocalOTLPCollector]:
    """Import the bundled collector. Relative import when run as a package module
    (``python -m examples.adk.main``); a by-path fallback when this file is run
    directly as a script, so both entry points work. ``build()`` never needs it,
    so keeping this out of the module top lets the conformance harness load
    ``main.py`` by file path without dragging the collector in."""
    try:
        from .collector import LocalOTLPCollector
    except ImportError:
        import importlib.util
        from pathlib import Path

        spec = importlib.util.spec_from_file_location(
            "ddk_example_adk_collector", Path(__file__).with_name("collector.py")
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        loaded: type[LocalOTLPCollector] = module.LocalOTLPCollector
        return loaded
    return LocalOTLPCollector


def _quiet_expected_refusal_noise() -> None:
    """Keep the demo's output to the story it tells.

    The fifth ticket is refused on purpose. ADK logs that as an ERROR with a full
    traceback and LiteLLM prints a "Give Feedback / Get Help" banner for it, which
    reads as a crash in a first-run demo. The refusal is already reported, typed,
    by :func:`_triage`; a real failure still fails the demo through its own
    assertions below, so this hides no result."""
    import litellm

    litellm.suppress_debug_info = True
    logging.getLogger("google_adk").setLevel(logging.CRITICAL)


def _demo() -> int:
    logging.basicConfig(level=logging.WARNING)
    # LiteLLM fetches its model price map from GitHub on import unless told to use
    # the copy it ships. The demo is offline, so use the shipped copy. Set before
    # LiteLLM is imported (the adapter imports it lazily, on the first model()).
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    _quiet_expected_refusal_noise()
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
    # A regression that breaks either fails the CI ``adk-demo`` job.
    if blocked < 1:
        raise SystemExit("expected the PII-laden ticket to be blocked, none were")
    if spans < len(TICKETS):
        raise SystemExit(
            f"expected a span per governed call (>= {len(TICKETS)}), collector saw {spans}"
        )

    print(f"\nDone in {time.perf_counter() - started:.2f}s — no gateway, no credentials.")
    return 0


def _live() -> int:
    """Construct the native model against the proxy named in the environment."""
    try:
        DonkeyConfig.from_env().validated(need="llm")
    except ConfigError as e:
        print(e)
        return 0

    model_id = os.environ.get("DEMO_MODEL", "gpt-4o")

    try:
        m = model(model_id)
    except (ImportError, ConfigError) as e:
        print(e)
        return 0

    print(f"Constructed native object: {type(m).__module__}.{type(m).__name__}")
    print("Run build(donkey) for the governed call through the framework's own entry point.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    return _live() if "--live" in args else _demo()


if __name__ == "__main__":
    raise SystemExit(main())
