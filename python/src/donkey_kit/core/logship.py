"""Structured log records over OTLP: the SDK's own events, opt-in (#1945, ADR 0032).

``DONKEY_TELEMETRY_LOGS`` turns on a second OTLP signal beside spans. The SDK emits a
record at fixed points (a model call's outcome, a retry, an approval event), each with
the span attributes of the same call, so a log and its span join by trace and span id and
by ``donkey.correlation_id`` with no mapping. It is **not** a bridge for the SDK's
free-text ``logging`` lines, and it never captures the host application's logs.

The rules, each enforced here rather than at the call sites:

* **Off, silent and inert by default.** With the switch off, no endpoint, or no ``[otel]``
  install, no provider is built and no connection is made.
* **Scoped, never global.** The provider is DDK's own. It is made the process-global
  logs provider only when ``telemetry_install_global`` opts in, and a provider the host
  already set is ridden instead (ADR 0010, #732). No handler is attached to any logger.
* **Redacted before export.** Every string value passes through
  :func:`~donkey_kit.core.excerpt.excerpt`, and prompt and completion text never ride a
  record at all, so ``telemetry_capture_content`` has no effect here.
* **Never in the way.** Export runs on a batch processor's thread behind a bounded
  queue, and :func:`emit` never raises, so an unreachable collector costs a request
  nothing.

The logs SDK is private to OpenTelemetry and changed shape between releases. ``emit``
detects which of its two ``Logger.emit`` forms it has, once per logger class.
"""

from __future__ import annotations

import inspect
import logging
import os
import time
from collections.abc import Mapping
from typing import Any

from . import spanflush
from .config import DonkeyConfig
from .excerpt import excerpt
from .telemetry import GEN_AI_COMPLETION, GEN_AI_PROMPT, TelemetryExportWarning

__all__ = [
    "ATTR_EVENT_NAME",
    "ATTR_HTTP_STATUS",
    "ATTR_RETRY_ATTEMPT",
    "ATTR_RETRY_DELAY_MS",
    "EVENT_CALL",
    "EVENT_RETRY",
    "active",
    "configure_log_export",
    "emit",
    "emit_approval",
]

_log = logging.getLogger(__name__)

#: The record kind, as the OTel ``event.name`` attribute. The same key works at every
#: SDK version, unlike the ``event_name`` field only the newest ``Logger.emit`` has.
ATTR_EVENT_NAME = "event.name"
ATTR_HTTP_STATUS = "http.response.status_code"
ATTR_RETRY_ATTEMPT = "donkey.retry.attempt"
ATTR_RETRY_DELAY_MS = "donkey.retry.delay_ms"

EVENT_CALL = "donkey.call"
EVENT_RETRY = "donkey.call.retry"
# Approval records reuse the span event names, ``donkey.approval.<outcome>``.
_APPROVAL_STOPPED = frozenset({"rejected", "timed_out", "resume_refused"})

# Message content is never shipped (module docstring); this is the backstop for a call
# site that passes it by mistake.
_NEVER_SHIPPED = frozenset({GEN_AI_PROMPT, GEN_AI_COMPLETION})
_VALUE_LIMIT = 256
# Who decided an approval is the audit fact itself (BG §1.7), so it rides as given, as on
# the approval span event; ``excerpt`` would mask an email-shaped approver.
_VERBATIM = frozenset({"donkey.approval.approved_by", "donkey.approval.rejected_by"})

# True once a Donkey with ``telemetry`` and ``telemetry_logs`` on has been built. Sticky:
# one provider serves the process, so a later client with logs off must not switch off
# the records an earlier client asked for (#2256).
_enabled = False
# Builds at most one provider per process (one exporter, one batch thread).
_configured = False
# The DDK-scoped provider's logger, set when no host provider and no opt-in took the global.
_scoped_logger: Any | None = None
_warned_missing_exporter = False
# ``Logger.emit`` takes keyword fields at the newest SDKs, one ``LogRecord`` at the floor.
_keyword_emit: dict[type, bool] = {}


def _reset_for_tests() -> None:
    """Drop the module state so no test's log export outlives it."""
    global _enabled, _configured, _scoped_logger, _warned_missing_exporter
    _enabled = False
    _configured = False
    _scoped_logger = None
    _warned_missing_exporter = False
    _keyword_emit.clear()


def _endpoint_configured() -> bool:
    """True iff a standard OTLP logs endpoint variable is set (blank is unset)."""
    return any(
        os.environ.get(name, "").strip()
        for name in ("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", "OTEL_EXPORTER_OTLP_ENDPOINT")
    )


def _protocol() -> str:
    raw = (
        os.environ.get("OTEL_EXPORTER_OTLP_LOGS_PROTOCOL")
        or os.environ.get("OTEL_EXPORTER_OTLP_PROTOCOL")
        or "http/protobuf"
    )
    return raw.strip().lower()


def _warn_missing_exporter(why: str) -> None:
    global _warned_missing_exporter
    if _warned_missing_exporter:
        return
    _warned_missing_exporter = True
    import warnings

    warnings.warn(
        f"DONKEY_TELEMETRY_LOGS is on and an OTLP endpoint is set, but {why}, so no log "
        "records will be exported.",
        TelemetryExportWarning,
        stacklevel=3,
    )


def _build_exporter() -> Any | None:
    """The OTLP/HTTP log exporter, or ``None`` after a one-time warning. It reads the
    endpoint, headers and timeout from the standard environment itself. Only HTTP is
    supported: gRPC would need ``grpcio``, which the ``[otel]`` extra leaves out."""
    protocol = _protocol()
    if protocol not in ("http/protobuf", "http/json", "http"):
        _warn_missing_exporter(f"the OTLP protocol {protocol!r} is not supported for logs")
        return None
    try:
        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
    except ImportError:
        _warn_missing_exporter(
            "the OTLP log exporter is not installed "
            "(pip install opentelemetry-exporter-otlp-proto-http)"
        )
        return None
    return OTLPLogExporter()


def _build_provider(config: DonkeyConfig) -> Any | None:
    """A ``LoggerProvider`` with the OTLP exporter behind a ``BatchLogRecordProcessor``,
    or ``None`` when export must stay inert. Touches no global state."""
    if not (config.telemetry and config.telemetry_logs and _endpoint_configured()):
        return None
    try:
        from opentelemetry.sdk._logs import LoggerProvider
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
    except ImportError:
        return None
    exporter = _build_exporter()
    if exporter is None:
        return None
    provider = LoggerProvider()
    provider.add_log_record_processor(BatchLogRecordProcessor(exporter))
    return provider


def _host_provider_set() -> bool:
    """True once anything has set the process-global ``LoggerProvider``; until then
    OpenTelemetry hands out a placeholder proxy. The proxy class is private, so it is
    matched by name."""
    from opentelemetry._logs import get_logger_provider

    return type(get_logger_provider()).__name__ != "ProxyLoggerProvider"


def configure_log_export(config: DonkeyConfig) -> None:
    """Wire the OTLP log exporter for this process, once. Called from ``Runtime.__init__``.

    Inert and silent unless ``telemetry`` and ``telemetry_logs`` are on and an OTLP
    endpoint is set. Then it builds a provider and:

    - if a host already set the global logs provider, drops it, and records ride the host's;
    - else, with ``telemetry_install_global``, installs it as the global provider;
    - else keeps it DDK-scoped and leaves the global provider unchanged."""
    global _enabled, _configured, _scoped_logger
    _enabled = _enabled or (config.telemetry and config.telemetry_logs)
    if _configured or not (config.telemetry and config.telemetry_logs):
        return
    provider = _build_provider(config)
    if provider is None:
        _log.debug("OTLP log export not installed (endpoint configured=%s)", _endpoint_configured())
        return
    _configured = True
    if _host_provider_set():
        provider.shutdown()  # so its batch thread does not linger unused
        _log.debug("OTLP log export: keeping the host's LoggerProvider; records ride it")
        return
    if config.telemetry_install_global:
        from opentelemetry._logs import set_logger_provider

        set_logger_provider(spanflush.keep_logs(provider))
        return
    _scoped_logger = spanflush.keep_logs(provider).get_logger("donkey_kit")


def _logger() -> Any | None:
    """The logger a record goes to, resolved per record like the span tracer: the host's
    global provider if one is set (even after ``Donkey()``), else the DDK-scoped one."""
    try:
        from opentelemetry import _logs
    except ImportError:
        return None
    if _host_provider_set():
        return _logs.get_logger("donkey_kit")
    return _scoped_logger


def active() -> bool:
    """Whether :func:`emit` might ship a record. A cheap guard so a call site builds its
    attributes only when the switch is on."""
    return _enabled


def _value(value: object) -> object:
    """``value`` as an OTLP attribute, strings redacted; ``None`` and the unsupported dropped."""
    if isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return excerpt(value, _VALUE_LIMIT)
    if isinstance(value, list | tuple):
        return [excerpt(item, _VALUE_LIMIT) for item in value if isinstance(item, str)]
    return None


def _attributes(event: str, attributes: Mapping[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {ATTR_EVENT_NAME: event}
    for key, raw in attributes.items():
        if key in _NEVER_SHIPPED:
            continue
        value = raw[:_VALUE_LIMIT] if key in _VERBATIM and isinstance(raw, str) else _value(raw)
        if value is not None:
            clean[key] = value
    return clean


def _takes_keywords(logger: Any) -> bool:
    kind = type(logger)
    if kind not in _keyword_emit:
        _keyword_emit[kind] = "body" in inspect.signature(logger.emit).parameters
    return _keyword_emit[kind]


def _send(
    logger: Any, severity: str, body: str, attributes: dict[str, Any], context: Any | None
) -> None:
    from opentelemetry import trace
    from opentelemetry._logs import SeverityNumber

    number = SeverityNumber[severity]
    if _takes_keywords(logger):
        # Newest SDKs: the trace and span ids come from ``context``, or the current span.
        logger.emit(
            timestamp=time.time_ns(),
            context=context,
            severity_number=number,
            severity_text=severity,
            body=body,
            attributes=attributes,
        )
        return
    # The floor: one ``LogRecord`` carrying the ids and the provider's resource.
    from opentelemetry.sdk._logs import LogRecord

    # Outside a span the ids are the invalid-context zeros, never ``None``: the OTLP
    # encoder at the 1.24 floor calls ``to_bytes`` on them and drops the whole batch.
    span_context = trace.get_current_span(context).get_span_context()
    logger.emit(
        LogRecord(
            timestamp=time.time_ns(),
            trace_id=span_context.trace_id,
            span_id=span_context.span_id,
            trace_flags=span_context.trace_flags,
            severity_text=severity,
            severity_number=number,
            body=body,
            resource=getattr(logger, "resource", None),
            attributes=attributes,
        )
    )


def emit(
    event: str,
    body: str,
    attributes: Mapping[str, Any],
    *,
    severity: str = "INFO",
    context: Any | None = None,
) -> None:
    """Ship one record: ``event`` (``event.name``), a one-line ``body`` and the
    ``attributes``, all redacted. ``severity`` is ``INFO`` or ``WARN``. ``context`` is the
    OTel context whose span the record joins; without it, the current span.

    A no-op unless the switch is on and a provider exists. Never raises: a failure here
    must not touch the call it describes."""
    if not _enabled:
        return
    try:
        logger = _logger()
        if logger is None:
            return
        body = excerpt(body, _VALUE_LIMIT)
        _send(logger, severity, body, _attributes(event, attributes), context)
    except Exception:  # noqa: BLE001 — telemetry must never break the request
        _log.debug("shipping a log record failed", exc_info=True)


def emit_approval(event: str, attributes: Mapping[str, Any]) -> None:
    """Ship one approval event, ``donkey.approval.<outcome>``: ``WARN`` when the outcome
    stopped the call (rejected, timed out, resume refused), else ``INFO``."""
    outcome = event.rsplit(".", 1)[-1]
    severity = "WARN" if outcome in _APPROVAL_STOPPED else "INFO"
    emit(event, f"tool approval {outcome}", attributes, severity=severity)
