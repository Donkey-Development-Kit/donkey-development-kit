"""Flush DDK's batched spans and log records when the gateway kills the agent (BG §2.6, #220).

Spans leave the process from a ``BatchSpanProcessor`` thread on a timer, so an
agent that exits straight after a kill can take its last spans with it, the
kill's own span among them. :func:`flush` hands them to the exporter first, so
the final state is observable. It covers both providers DDK's spans can ride:
the DDK-scoped one :func:`~donkey_kit.core.telemetry.configure_otlp_export`
keeps here, and the process-global one (a host's, or DDK's installed by
opt-in). Bounded, and best effort: telemetry never turns a stop into a crash.
The opt-in log records (#1945) ride a batch processor too, so their provider is
kept and flushed the same way.

:func:`flush_owned` is the public flush behind ``Donkey.flush_telemetry()``
(#954): it flushes only the providers DDK built, scoped or installed as the
global by opt-in, and leaves a host's provider to the host.

It sits below telemetry and imports nothing from core, so the transport can
reach it without telemetry exposing its provider.
"""

from __future__ import annotations

from typing import Any, TypeVar

__all__ = ["FLUSH_TIMEOUT_MILLIS", "flush", "flush_owned", "keep", "keep_logs"]

_Provider = TypeVar("_Provider")

#: The longest one provider's flush may hold up the caller.
FLUSH_TIMEOUT_MILLIS = 2_000

# The TracerProvider DDK built: the DDK-scoped one (telemetry keeps only its
# tracer, which cannot flush), or the one installed as the global by opt-in.
# Reset by `_reset_for_tests` below.
_owned: Any | None = None
# The LoggerProvider DDK built for log records (#1945), scoped or global by opt-in.
_owned_logs: Any | None = None


def keep(provider: _Provider) -> _Provider:
    """Remember the ``provider`` DDK built for :func:`flush` and
    :func:`flush_owned`, and return it."""
    global _owned
    _owned = provider
    return provider


def keep_logs(provider: _Provider) -> _Provider:
    """Remember the logs ``provider`` DDK built, like :func:`keep`, and return it."""
    global _owned_logs
    _owned_logs = provider
    return provider


def _force_flush(provider: object, timeout_millis: int) -> bool:
    """``provider.force_flush(timeout_millis)``, ``True`` for a provider that holds
    nothing (the API's placeholders), and ``False`` if the flush raises."""
    force_flush = getattr(provider, "force_flush", None)
    if force_flush is None:
        return True
    try:
        return bool(force_flush(timeout_millis))
    except Exception:  # noqa: BLE001 — telemetry never raises into the caller
        return False


def flush(timeout_millis: int = FLUSH_TIMEOUT_MILLIS) -> None:
    """Export every span and log record DDK's providers still hold, waiting up to
    ``timeout_millis`` for each. A no-op without ``[otel]``, and for the API's
    placeholder providers, which have no ``force_flush`` and hold nothing."""
    try:
        from opentelemetry import trace
    except ImportError:
        return
    providers: list[Any] = [trace.get_tracer_provider()]
    try:
        from opentelemetry import _logs

        providers.append(_logs.get_logger_provider())
    except ImportError:  # pragma: no cover — the logs API ships with the trace API
        pass
    for owned in (_owned, _owned_logs):
        if owned is not None and all(owned is not p for p in providers):
            providers.append(owned)
    for provider in providers:
        _force_flush(provider, timeout_millis)  # a failed export must not mask the kill


def flush_owned(timeout_millis: int = FLUSH_TIMEOUT_MILLIS) -> bool:
    """Export every span and log record the providers DDK built still hold, waiting
    up to ``timeout_millis`` for each. ``True`` once they are exported, or when DDK
    built no provider (no endpoint, telemetry off, a host's provider already set, or
    no ``[otel]``); ``False`` if a flush timed out or failed."""
    owned = [p for p in (_owned, _owned_logs) if p is not None]
    return all([_force_flush(p, timeout_millis) for p in owned])


def _reset_for_tests() -> None:
    """Forget the kept providers so no test's export config outlives it."""
    global _owned, _owned_logs
    _owned = None
    _owned_logs = None
