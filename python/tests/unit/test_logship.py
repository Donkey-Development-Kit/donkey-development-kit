"""Structured log records over OTLP (#1945, ADR 0032).

The SDK ships a record at three points (a model call's outcome, a retry, an approval
event) when ``telemetry_logs`` opts in. These tests hold the issue's acceptance
criteria against a real OTLP/HTTP round trip: a local receiver decodes each
``ExportLogsServiceRequest`` the exporter sends, so what is asserted is what a
collector would see on the wire.

- off by default: no switch or no endpoint builds no provider and opens no connection;
- a record carries ``donkey.correlation_id`` and the trace and span id of its call;
- no credential and no message content reaches the exporter;
- a dead collector costs a request nothing and raises nothing;
- constructing a ``Donkey`` leaves the global logs provider and ``logging`` alone
  unless ``telemetry_install_global`` opts in (ADR 0010; subprocesses, like
  ``test_otlp_export.py``, because OTel lets the global be set exactly once).

The module needs the ``[otel]`` extra, so the base-only CI job skips it.
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import textwrap
import threading
import time
import warnings
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx
import pytest

pytest.importorskip("opentelemetry.sdk")
pytest.importorskip("opentelemetry.exporter.otlp.proto.http._log_exporter")

from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from donkey_kit import Donkey
from donkey_kit.core import logship, spanflush, telemetry
from donkey_kit.core.config import DonkeyConfig
from donkey_kit.core.errors import DonkeyError
from donkey_kit.core.transport import DonkeyAsyncClient, DonkeyClient

_URL = "https://proxy.example/chat/completions"
_SECRET = "csecret-SEEDED-0123456789abcdef"
_CFG = DonkeyConfig(
    llm_proxy_url="https://proxy.example/",
    llm_proxy_client_id="cid-logship",
    llm_proxy_client_secret=_SECRET,
    max_retries=0,
    telemetry_logs=True,
)
_PROMPT = "PROMPT-TEXT-never-shipped"
_COMPLETION = "COMPLETION-TEXT-never-shipped"
_PII_BODY = {"error": {"type": "pii_detected", "message": 'blocked: [{"pii_type": "EMAIL"}]'}}


# --- a local OTLP/HTTP receiver ---------------------------------------------------


@dataclass
class _Record:
    body: str
    severity: str
    attributes: dict[str, Any]
    trace_id: str
    span_id: str


@dataclass
class _Receiver:
    """Every OTLP/HTTP logs request the exporter sent, raw and decoded."""

    endpoint: str
    raw: list[bytes] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)

    def records(self) -> list[_Record]:
        """Flush DDK's provider, then decode every record received so far."""
        assert spanflush.flush_owned(timeout_millis=5000) is True
        out: list[_Record] = []
        for payload in self.raw:
            request = ExportLogsServiceRequest.FromString(payload)
            for resource_logs in request.resource_logs:
                for scope_logs in resource_logs.scope_logs:
                    out.extend(_record(entry) for entry in scope_logs.log_records)
        return out

    def wire(self) -> bytes:
        spanflush.flush_owned(timeout_millis=5000)
        return b"".join(self.raw)


def _value(any_value: Any) -> Any:
    kind = any_value.WhichOneof("value")
    if kind == "array_value":
        return [_value(item) for item in any_value.array_value.values]
    return getattr(any_value, kind) if kind else None


def _record(entry: Any) -> _Record:
    return _Record(
        body=entry.body.string_value,
        severity=entry.severity_text,
        attributes={kv.key: _value(kv.value) for kv in entry.attributes},
        trace_id=entry.trace_id.hex(),
        span_id=entry.span_id.hex(),
    )


@pytest.fixture
def receiver(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Receiver]:
    """A loopback OTLP/HTTP collector, with DDK's log export pointed at it."""
    received = _Receiver(endpoint="")

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            received.raw.append(self.rfile.read(length))
            received.paths.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-protobuf")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    received.endpoint = f"http://127.0.0.1:{server.server_address[1]}/v1/logs"
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", received.endpoint)
    monkeypatch.setattr(logship, "_host_provider_set", lambda: False)
    try:
        yield received
    finally:
        spanflush.flush_owned(timeout_millis=2000)
        provider = spanflush._owned_logs
        if provider is not None:
            provider.shutdown()
        server.shutdown()
        server.server_close()


@pytest.fixture
def spans(monkeypatch: pytest.MonkeyPatch) -> Iterator[InMemorySpanExporter]:
    provider = TracerProvider()
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(telemetry, "_tracer", lambda: provider.get_tracer("donkey_kit"))
    try:
        yield exporter
    finally:
        provider.shutdown()


def _ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": "gpt-4o",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": _COMPLETION}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
        },
    )


def _pii(request: httpx.Request) -> httpx.Response:
    return httpx.Response(403, json=_PII_BODY)


def _unavailable(request: httpx.Request) -> httpx.Response:
    return httpx.Response(503, headers={"Retry-After": "0"}, json={"error": "busy"})


_Handler = Callable[[httpx.Request], httpx.Response]


def _send(kind: str, handlers: list[_Handler], cfg: DonkeyConfig = _CFG) -> None:
    """One model call through a fresh governed client of ``kind``; a refusal's raise
    is swallowed, since the records are under test."""
    replies = iter(handlers)
    transport = httpx.MockTransport(lambda request: next(replies)(request))
    body = {"model": "gpt-4o", "messages": [{"role": "user", "content": _PROMPT}]}
    if kind == "sync":
        with DonkeyClient(cfg, transport=transport) as client:
            try:
                client.post(_URL, json=body)
            except DonkeyError:
                pass
        return

    async def run() -> None:
        async with DonkeyAsyncClient(cfg, None, transport=transport) as client:
            try:
                await client.post(_URL, json=body)
            except DonkeyError:
                pass

    asyncio.run(run())


KINDS = ["async", "sync"]


# --- off by default ----------------------------------------------------------------


def test_the_switch_is_off_by_default() -> None:
    assert DonkeyConfig().telemetry_logs is False


@pytest.mark.parametrize(
    "cfg",
    [DonkeyConfig(), DonkeyConfig(telemetry_logs=True, telemetry=False)],
    ids=["switch-off", "telemetry-off"],
)
def test_off_builds_nothing_even_with_an_endpoint(
    cfg: DonkeyConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:9")

    def _must_not_build() -> object:
        raise AssertionError("an exporter was built while log export is off")

    monkeypatch.setattr(logship, "_build_exporter", _must_not_build)
    logship.configure_log_export(cfg)
    assert logship.active() is False
    assert spanflush._owned_logs is None
    logship.emit(logship.EVENT_CALL, "ignored", {})  # a no-op, never a raise


def test_no_endpoint_builds_nothing_and_stays_silent() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert logship._build_provider(_CFG) is None
        logship.configure_log_export(_CFG)
    assert spanflush._owned_logs is None


def test_a_grpc_protocol_warns_once_and_stays_inert(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", "http://127.0.0.1:9")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_LOGS_PROTOCOL", "grpc")
    with pytest.warns(telemetry.TelemetryExportWarning, match="grpc"):
        assert logship._build_provider(_CFG) is None
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert logship._build_provider(_CFG) is None  # once per process


# --- the round trip ----------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
def test_a_model_call_ships_one_record_joined_to_its_span(
    kind: str, receiver: _Receiver, spans: InMemorySpanExporter
) -> None:
    logship.configure_log_export(_CFG)
    _send(kind, [_ok])

    (record,) = receiver.records()
    assert receiver.paths == ["/v1/logs"]
    (span,) = spans.get_finished_spans()
    context = span.get_span_context()
    assert record.trace_id == f"{context.trace_id:032x}"
    assert record.span_id == f"{context.span_id:016x}"
    assert record.severity == "INFO"
    attributes = record.attributes
    assert attributes["event.name"] == logship.EVENT_CALL
    assert attributes["gen_ai.request.model"] == "gpt-4o"
    assert attributes["http.response.status_code"] == 200
    assert attributes["donkey.policy.decision"] == telemetry.POLICY_DECISION_ALLOW
    # The join key is the span's own value, so the two never disagree.
    correlation_id = span.attributes[telemetry.DONKEY_CORRELATION_ID]
    assert attributes[telemetry.DONKEY_CORRELATION_ID] == correlation_id


@pytest.mark.parametrize("kind", KINDS)
def test_a_refusal_ships_a_warn_record(
    kind: str, receiver: _Receiver, spans: InMemorySpanExporter
) -> None:
    logship.configure_log_export(_CFG)
    _send(kind, [_pii])

    (record,) = receiver.records()
    assert record.severity == "WARN"
    assert record.attributes["donkey.policy.decision"] == telemetry.POLICY_DECISION_REFUSE
    assert record.attributes["http.response.status_code"] == 403
    assert "refused" in record.body


@pytest.mark.parametrize("kind", KINDS)
def test_a_retry_ships_its_own_record_on_the_same_span(
    kind: str, receiver: _Receiver, spans: InMemorySpanExporter
) -> None:
    logship.configure_log_export(_CFG)
    _send(kind, [_unavailable, _ok], cfg=replace(_CFG, max_retries=1))

    retry, call = receiver.records()
    assert retry.attributes["event.name"] == logship.EVENT_RETRY
    assert retry.severity == "WARN"
    assert retry.attributes["http.response.status_code"] == 503
    assert retry.attributes["donkey.retry.attempt"] == 1
    assert retry.attributes["donkey.retry.delay_ms"] == 0
    assert call.attributes["event.name"] == logship.EVENT_CALL
    assert (retry.trace_id, retry.span_id) == (call.trace_id, call.span_id)
    key = telemetry.DONKEY_CORRELATION_ID
    assert retry.attributes[key] == call.attributes[key]


def test_approval_events_ship_with_who_decided(receiver: _Receiver) -> None:
    logship.configure_log_export(_CFG)
    with Donkey(_CFG) as donkey:

        @donkey.tool(approval="required")
        def issue_refund(ticket_id: str) -> str:
            """Refund a ticket."""
            return ticket_id

        approvals: list[Any] = []
        for ticket in ("T-ARG-1", "T-ARG-2"):
            try:
                issue_refund(ticket)
            except DonkeyError as err:
                approvals.append(err.approval)  # type: ignore[attr-defined]
        donkey.approvals.resolve(approvals[0].id, approved_by="m.keller@example.com")
        donkey.approvals.reject(approvals[1].id, rejected_by="a.ops")

    records = receiver.records()
    by_event = {r.attributes["event.name"]: r for r in records}
    assert [r.attributes["event.name"] for r in records].count("donkey.approval.pending") == 2
    approved = by_event["donkey.approval.approved"]
    assert approved.severity == "INFO"
    # The approver is the audit fact, so it is not masked like other text.
    assert approved.attributes["donkey.approval.approved_by"] == "m.keller@example.com"
    assert approved.attributes["gen_ai.tool.name"] == "issue_refund"
    assert approved.attributes[telemetry.DONKEY_CORRELATION_ID] == approvals[0].correlation_id
    rejected = by_event["donkey.approval.rejected"]
    assert rejected.severity == "WARN"
    assert rejected.attributes["donkey.approval.rejected_by"] == "a.ops"
    assert b"T-ARG-" not in receiver.wire()  # the tool's arguments never ship


# --- redaction ---------------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
def test_no_credential_or_content_reaches_the_exporter(
    kind: str, receiver: _Receiver, spans: InMemorySpanExporter
) -> None:
    """The seeded client secret, the prompt and the completion stay off the wire,
    content capture on or off: a record never carries message text."""
    cfg = replace(_CFG, telemetry_capture_content=True)
    logship.configure_log_export(cfg)
    _send(kind, [_ok], cfg=cfg)
    _send(kind, [_pii], cfg=cfg)
    wire = receiver.wire()
    assert len(receiver.records()) == 2
    for needle in (_SECRET, _PROMPT, _COMPLETION, "cid-logship"):
        assert needle.encode() not in wire


def test_credential_shaped_text_is_masked_before_export(receiver: _Receiver) -> None:
    logship.configure_log_export(_CFG)
    token = "sk-SEEDEDSECRET0123456789abcdef"
    logship.emit(
        logship.EVENT_CALL,
        f"failed with Authorization: Bearer {token}",
        {
            "donkey.policy.type": f"api_key={token}",
            "donkey.policy.categories": [f"Bearer {token}"],
            telemetry.GEN_AI_PROMPT: _PROMPT,
            telemetry.GEN_AI_COMPLETION: _COMPLETION,
        },
    )
    (record,) = receiver.records()
    wire = receiver.wire()
    for needle in (token, _PROMPT, _COMPLETION):
        assert needle.encode() not in wire
    assert record.attributes["donkey.policy.type"] == "api_key=***"
    assert telemetry.GEN_AI_PROMPT not in record.attributes


# --- never in the way ------------------------------------------------------------


def test_an_unreachable_collector_never_blocks_or_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]  # bound, then closed: nothing listens here
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", f"http://127.0.0.1:{port}/v1/logs")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TIMEOUT", "1")
    monkeypatch.setattr(logship, "_host_provider_set", lambda: False)
    logship.configure_log_export(_CFG)
    provider = spanflush._owned_logs
    assert provider is not None
    try:
        started = time.perf_counter()
        for index in range(500):
            logship.emit(logship.EVENT_CALL, f"call {index}", {"donkey.correlation_id": "c"})
        elapsed = time.perf_counter() - started
        assert elapsed < 1.0, f"500 records took {elapsed:.3f}s with the collector down"
        assert spanflush.flush_owned(timeout_millis=3000) in (True, False)
    finally:
        provider.shutdown()


def test_a_failing_emit_never_raises(monkeypatch: pytest.MonkeyPatch, receiver: _Receiver) -> None:
    logship.configure_log_export(_CFG)

    def _boom(*_args: object) -> None:
        raise RuntimeError("exporter exploded")

    monkeypatch.setattr(logship, "_send", _boom)
    logship.emit(logship.EVENT_CALL, "x", {})


# --- the logs SDK version shim ---------------------------------------------------


def test_the_keyword_emit_form_gets_the_context_and_fields() -> None:
    seen: dict[str, Any] = {}

    class KeywordLogger:
        def emit(self, record: object = None, *, body: object = None, **fields: object) -> None:
            seen.update(fields, body=body, record=record)

    sentinel = object()
    logship._send(KeywordLogger(), "WARN", "b", {"k": "v"}, sentinel)
    assert seen["record"] is None
    assert seen["body"] == "b"
    assert seen["context"] is sentinel
    assert seen["severity_text"] == "WARN"
    assert seen["attributes"] == {"k": "v"}


def test_the_record_emit_form_is_detected() -> None:
    class RecordLogger:
        def emit(self, record: object) -> None:
            pass

    assert logship._takes_keywords(RecordLogger()) is False


# --- global state (ADR 0010, subprocesses) ---------------------------------------


def _run_probe(body: str, **env: str) -> str:
    child_env = {k: v for k, v in os.environ.items() if not k.startswith(("OTEL_", "DONKEY_"))}
    child_env.update(env)
    proc = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(body)],
        capture_output=True,
        text=True,
        env=child_env,
    )
    assert proc.returncode == 0, f"probe failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    return proc.stdout


_LOGS_ON = {
    "OTEL_EXPORTER_OTLP_LOGS_ENDPOINT": "http://127.0.0.1:9/v1/logs",
    "DONKEY_TELEMETRY_LOGS": "true",
}


def test_donkey_leaves_the_global_logs_provider_and_logging_alone() -> None:
    out = _run_probe(
        """
        import logging
        from opentelemetry import _logs
        from donkey_kit import Donkey
        from donkey_kit.core import logship

        # Importing the exporter's HTTP stack adds those libraries' own NullHandlers
        # (requests, urllib3); a handler that would capture or print is what counts.
        def handlers():
            loggers = [logging.root, *logging.Logger.manager.loggerDict.values()]
            return {
                id(h)
                for lg in loggers
                for h in getattr(lg, "handlers", [])
                if not isinstance(h, logging.NullHandler)
            }

        before, before_handlers = _logs.get_logger_provider(), handlers()
        level = logging.root.level
        Donkey.from_env()
        print("UNCHANGED", _logs.get_logger_provider() is before)
        print("HANDLERS", handlers() == before_handlers, logging.root.level == level)
        print("SCOPED", logship._scoped_logger is not None)
        """,
        **_LOGS_ON,
    )
    assert "UNCHANGED True" in out
    assert "HANDLERS True True" in out
    assert "SCOPED True" in out


def test_install_global_opt_in_installs_the_logs_provider() -> None:
    out = _run_probe(
        """
        from opentelemetry import _logs
        from opentelemetry.sdk._logs import LoggerProvider
        from donkey_kit import Donkey
        from donkey_kit.core import spanflush
        Donkey.from_env()
        provider = _logs.get_logger_provider()
        print("GLOBAL", isinstance(provider, LoggerProvider))
        print("KEPT", spanflush._owned_logs is provider)
        """,
        DONKEY_TELEMETRY_INSTALL_GLOBAL="true",
        **_LOGS_ON,
    )
    assert "GLOBAL True" in out
    assert "KEPT True" in out


def test_a_host_provider_set_after_donkey_receives_its_records() -> None:
    out = _run_probe(
        """
        from opentelemetry import _logs
        from opentelemetry.sdk._logs import LoggerProvider
        from opentelemetry.sdk._logs.export import SimpleLogRecordProcessor
        try:
            from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter as Memory
        except ImportError:
            from opentelemetry.sdk._logs.export import InMemoryLogExporter as Memory
        from donkey_kit import Donkey
        from donkey_kit.core import logship
        Donkey.from_env()
        exporter = Memory()
        host = LoggerProvider()
        host.add_log_record_processor(SimpleLogRecordProcessor(exporter))
        _logs.set_logger_provider(host)
        logship.emit(logship.EVENT_CALL, "after", {"donkey.correlation_id": "c-1"})
        (data,) = exporter.get_finished_logs()
        record = getattr(data, "log_record", data)
        print("EVENT", record.attributes["event.name"])
        """,
        **_LOGS_ON,
    )
    assert "EVENT donkey.call" in out


def test_without_the_switch_no_provider_is_built_in_a_fresh_process() -> None:
    out = _run_probe(
        """
        from donkey_kit import Donkey
        from donkey_kit.core import logship, spanflush
        Donkey.from_env()
        print("INERT", logship.active() is False and spanflush._owned_logs is None)
        """,
        OTEL_EXPORTER_OTLP_LOGS_ENDPOINT="http://127.0.0.1:9/v1/logs",
    )
    assert "INERT True" in out


def test_a_later_logs_off_client_keeps_an_earlier_clients_export_on() -> None:
    """The switch is process-wide, so building a logs-off client afterwards must not
    silence the records a logs-on client asked for (#2256)."""
    logship.configure_log_export(DonkeyConfig(telemetry_logs=True))
    assert logship.active() is True
    logship.configure_log_export(DonkeyConfig())
    assert logship.active() is True
