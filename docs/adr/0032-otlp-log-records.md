# ADR 0032: The SDK ships its own events as OTLP log records, opt-in, scoped and redacted

- **Status:** Accepted (2026-12-02, with #1945)
- **Date:** 2026-12-02
- **Issue:** #1945 (Phase 4). Builds on
  [ADR 0010](0010-no-hidden-global-side-effects.md) (no hidden global side
  effects) and the span export of BG §1.6.

## Context

DDK exports one OTel signal, spans. Teams whose pipeline is built on logs (a
SIEM, a log index with retention rules, an audit store) want the same facts as
records: which model call was allowed or refused, which call was retried, and
who approved which tool call. Today they get them only by scraping the
`donkey_kit` DEBUG lines, which are free text, carry no trace ids and are not a
contract.

OpenTelemetry's logs signal fits. OTLP is a standard protocol, so the export
needs no `_verify.blocked` guard (§0.3), but three things had to be checked
locally: the wire round trip, the shape of the logs SDK across the supported
range, and how a record joins its span. No vendor's acceptance of OTLP logs is
claimed.

## Decision

1. **Opt-in, off by default.** A new setting, `telemetry_logs`
   (`DONKEY_TELEMETRY_LOGS`), default `false`. Records export only when
   `telemetry` and `telemetry_logs` are on, `OTEL_EXPORTER_OTLP_LOGS_ENDPOINT`
   or `OTEL_EXPORTER_OTLP_ENDPOINT` is set, and the `[otel]` extra is
   installed. Otherwise no provider is built and nothing connects.
2. **Fixed events, not a logging bridge.** The SDK emits a record at three
   points, and nowhere else:
   - `donkey.call`: a model call's outcome, from the same place the span's
     response attributes are recorded (INFO when allowed, WARN when refused);
   - `donkey.call.retry`: each retry of a model call (WARN);
   - `donkey.approval.<outcome>`: each approval event, reusing the span event
     names (INFO for pending and approved, WARN for rejected, timed out and
     resume refused).

   No handler is attached to any `logging` logger, and the host application's
   logs are never captured. The kind rides the `event.name` attribute, because
   the `event_name` field exists only at the newest SDKs.
3. **The span's attribute names, so the two join.** A call record carries the
   span's own attributes (built by the same `build_genai_attributes`) plus
   `http.response.status_code`, and the trace and span id of its call, passed as
   an explicit context because a streamed call's span is never the current one.
   `donkey.correlation_id` is the join key across calls. New keys:
   `donkey.retry.attempt` and `donkey.retry.delay_ms`.
4. **Scoped, never global, like spans.** The `LoggerProvider` is DDK's own. It is
   made the global logs provider only with `telemetry_install_global` (one flag
   for both signals), and a provider the host set, before or after `Donkey()`,
   is ridden instead. The logger is resolved per record, as the tracer is.
5. **Redacted at one boundary.** Every string attribute and the body pass
   through `excerpt()` (credential shapes and emails masked, 256 characters).
   Prompt and completion text never ride a record, so `telemetry_capture_content`
   has no effect on logs; `gen_ai.prompt` and `gen_ai.completion` are dropped
   as a backstop. The approver identity rides as given, as on the approval span
   event, because who decided is the audit fact.
6. **Never in the way.** A `BatchLogRecordProcessor` with a bounded queue
   exports on its own thread, and `emit` never raises. `flush_telemetry()` and
   the kill-switch flush cover the logs provider too.
7. **HTTP only.** The `[otel]` extra ships the http/protobuf exporter. A gRPC
   protocol warns once with `TelemetryExportWarning` and stays inert, since the
   gRPC exporter would pull in `grpcio`.
8. **A shim, not a raised floor.** The logs SDK is private (`_logs`) and changed
   shape: up to 1.37 `Logger.emit` takes one SDK `LogRecord`; from 1.38 it takes
   keyword fields and the SDK `LogRecord` is gone. `logship` detects the form
   once per logger class. The `opentelemetry-sdk` floor stays at 1.24.

## Alternatives considered

- **A `logging.Handler` bridge** (OTel's `LoggingHandler` on `donkey_kit`).
  Rejected: the DEBUG lines are free text, not a contract, and a handler on the
  package logger is the global side effect ADR 0010 forbids.
- **gRPC as well.** Rejected for now: `grpcio` is heavy, and every collector
  that takes OTLP takes HTTP.
- **A second install-global flag for logs.** Rejected: one flag that means
  "DDK's providers become the global ones" is easier to reason about.
- **Content on records behind `telemetry_capture_content`.** Rejected: records
  feed log stores with wider access and longer retention than traces; content
  stays a span-only, opt-in choice.

## Consequences

- **The 0.4.0 surface grows by one setting.** The configuration reference,
  `donkey doctor --offline` (which names the logs endpoint as a second egress
  destination) and the telemetry page change with it.
- **Process-wide, last writer wins.** Like the span export, the switch is
  per process: a later `Donkey` built with `telemetry_logs` off turns records
  off for every client in the process.
- **A streamed call's record is written at response time.** It carries the
  decision and the gateway facts; token usage arrives later and stays on the
  span.
- **CrewAI is not covered.** Its native provider sends through its own
  transport, so its governed calls emit no records. No conformance scenario is
  added for that reason.
- **Verified locally, across the range.** `tests/unit/test_logship.py` decodes
  each `ExportLogsServiceRequest` at a loopback receiver: the round trip, the
  trace and span id join, a seeded secret and message text that never reach the
  wire, a dead collector that costs nothing, and the global state left alone
  (subprocesses). A smoke run of the same round trip passed at SDK 1.24, 1.26,
  1.28, 1.30 to 1.39, 1.42 and 1.45. At 1.33.x the SDK's batch processor
  returns nothing from `force_flush`, so `flush_telemetry()` reports `False`
  there although the records are exported; it is an upstream quirk of that
  release line and is recorded, not worked around.
- **Vendor ingest is not claimed.** Whether a given backend, Anypoint Monitoring
  included, accepts OTLP logs is outside this change and outside the docs.
