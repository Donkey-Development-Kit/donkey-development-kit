"""No credential reaches a log record, an exception, a span or CLI output (#2095).

CONTRIBUTING §3 says "Never log a header value, a request body, or an exception message
that could echo one". The rule is wider than logs: a credential that is sent on the wire
must not be readable back from anything the SDK writes about the request. This module
drives one scenario matrix through the real async and blocking transports
(``httpx.MockTransport``, real credentials in every field and in the auth provider) and
checks each place a secret could leak:

* every log record the package emits: message, ``args``, extras and traceback;
* every exception a failed call raises or ``classify`` builds: ``str``, ``repr``,
  ``args``, ``remediation``, ``__dict__``, and the whole ``__cause__`` /
  ``__context__`` traceback chain;
* every span: name, attributes, events (an exception event carries a stack trace)
  and status;
* ``donkey doctor`` output, text and JSON.

Each check first proves the credential really was on the wire, so an absence is not a
test that sent nothing. The surfaces the other tests already cover (``repr`` of config
and credential holders, PII values, cost tags) stay in ``test_sensitive_output.py``.

TypeScript parity: the Phase 5 port repeats this matrix against its own transport.
"""

from __future__ import annotations

import json
import logging
import traceback
from collections.abc import Callable, Iterator

import httpx
import pytest
from typer.testing import CliRunner

from donkey_kit.cli import app, doctor
from donkey_kit.cli.doctor import ProbeResult
from donkey_kit.core import telemetry
from donkey_kit.core.auth import StaticToken
from donkey_kit.core.config import DonkeyConfig
from donkey_kit.core.errors import DonkeyError, GatewayUnavailable, classify
from donkey_kit.core.transport import DonkeyAsyncClient, DonkeyClient, proxy_auth_headers

_BASE = "https://proxy.example/"
_CLIENT_ID = "cid-redaction-1a2b3c"
_CLIENT_SECRET = "csecret-redaction-4d5e6f"
_PROXY_KEY = "pkey-redaction-7a8b9c"
_CONTROL_SECRET = "cpsecret-redaction-0d1e2f"
_BEARER = "bearer-redaction-3a4b5c"
_SECRETS = (_CLIENT_ID, _CLIENT_SECRET, _PROXY_KEY, _CONTROL_SECRET, _BEARER)

#: The credentials that ride a request: the consumer-auth pair, the API-key slot and
#: the auth provider's token. (The control-plane secret never rides a data-plane request,
#: so it must not appear anywhere either.)
_ON_THE_WIRE = (_CLIENT_ID, _CLIENT_SECRET, _PROXY_KEY, _BEARER)
#: The blocking client takes no AuthProvider (sync_client.py), so it never sends the bearer.
_SYNC_ON_THE_WIRE = (_CLIENT_ID, _CLIENT_SECRET, _PROXY_KEY)


def _config() -> DonkeyConfig:
    return DonkeyConfig(
        client_id="cp-client-id-redaction",
        client_secret=_CONTROL_SECRET,
        llm_proxy_url=_BASE,
        llm_proxy_client_id=_CLIENT_ID,
        llm_proxy_client_secret=_CLIENT_SECRET,
        llm_proxy_key=_PROXY_KEY,
        # The key rides a request only when a header name is configured for it.
        llm_proxy_key_header="X-Donkey-Proxy-Key",
        max_retries=2,
        # A 502/503 on a model POST retries only when opted in (#728).
        retry_model_calls_on_gateway_errors=True,
    )


@pytest.fixture(autouse=True)
def _no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    """Retries sleep for the real backoff; the delay is still logged as computed."""

    async def _instant(_delay: float) -> None:
        return None

    monkeypatch.setattr("donkey_kit.core.transport.async_client.asyncio.sleep", _instant)
    monkeypatch.setattr("donkey_kit.core.transport.sync_client.time.sleep", lambda _delay: None)


class _Gateway:
    """A scripted proxy: per-path response sequences, and a record of what was sent."""

    def __init__(self) -> None:
        self.sent: list[httpx.Headers] = []
        self._calls: dict[str, int] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request.headers)
        path = request.url.path
        n = self._calls[path] = self._calls.get(path, 0) + 1
        if path == "/down":
            raise httpx.ConnectError("connection refused", request=request)
        if path == "/slow":
            raise httpx.ReadTimeout("timed out", request=request)
        statuses = {
            "/ok": [200],
            "/refresh": [401, 200],
            "/flaky": [503, 502, 200],
            "/exhaust": [503],
            "/denied": [403],
            "/bad": [400],
            "/missing": [404],
            "/limited": [429],
        }[path]
        return httpx.Response(statuses[min(n, len(statuses)) - 1], json={"error": "scripted"})

    def assert_credentials_were_sent(self, expected: tuple[str, ...] = _ON_THE_WIRE) -> None:
        wire = " ".join(v for headers in self.sent for v in headers.values())
        for value in expected:
            assert value in wire, f"{value!r} never reached the wire; the check proves nothing"


#: Paths answered with a response (the status is scripted per path) and paths that
#: fail at the transport, where the call raises instead.
_PATHS = ["/ok", "/refresh", "/flaky", "/exhaust", "/denied", "/bad", "/missing", "/limited"]
_RAISING = ["/down", "/slow"]


def _error_text(exc: BaseException) -> str:
    """Everything a handler could render from an exception, and its whole chain."""
    parts = ["".join(traceback.format_exception(exc))]
    seen: set[int] = set()
    link: BaseException | None = exc
    while link is not None and id(link) not in seen:
        seen.add(id(link))
        parts += [str(link), repr(link), repr(link.args)]
        if isinstance(link, DonkeyError):
            parts += [link.remediation, repr(vars(link))]
        link = link.__cause__ or link.__context__
    return "\n".join(parts)


async def _drive_async(gateway: _Gateway) -> list[str]:
    """Run every scenario on the async client; return all text the SDK produced for it."""
    cfg = _config()
    texts: list[str] = []
    async with DonkeyAsyncClient(
        cfg, StaticToken(_BEARER), transport=httpx.MockTransport(gateway)
    ) as client:
        for path in _PATHS:
            response = await client.post(
                f"{_BASE}{path.lstrip('/')}",
                json={"model": "gpt-4o"},
                headers=dict(proxy_auth_headers(cfg)),
            )
            if response.status_code >= 400:
                texts.append(_error_text(classify(response)))
        for path in _RAISING:
            with pytest.raises(Exception) as caught:
                await client.post(
                    f"{_BASE}{path.lstrip('/')}",
                    json={"model": "gpt-4o"},
                    headers=dict(proxy_auth_headers(cfg)),
                )
            texts.append(_error_text(caught.value))
    return texts


def _drive_sync(gateway: _Gateway) -> list[str]:
    """The blocking twin of :func:`_drive_async`."""
    cfg = _config()
    texts: list[str] = []
    with DonkeyClient(cfg, transport=httpx.MockTransport(gateway)) as client:
        for path in _PATHS:
            response = client.post(
                f"{_BASE}{path.lstrip('/')}",
                json={"model": "gpt-4o"},
                headers=dict(proxy_auth_headers(cfg)),
            )
            if response.status_code >= 400:
                texts.append(_error_text(classify(response)))
        for path in _RAISING:
            with pytest.raises(Exception) as caught:
                client.post(
                    f"{_BASE}{path.lstrip('/')}",
                    json={"model": "gpt-4o"},
                    headers=dict(proxy_auth_headers(cfg)),
                )
            texts.append(_error_text(caught.value))
    return texts


def _record_text(record: logging.LogRecord) -> str:
    """A record as every handler could render it: formatted, args, and extras."""
    extras = {k: v for k, v in vars(record).items() if k not in _STANDARD_RECORD_FIELDS}
    return "\n".join(
        [
            logging.Formatter().format(record),
            repr(record.args),
            repr(extras),
            record.exc_text or "",
        ]
    )


_STANDARD_RECORD_FIELDS = frozenset(
    logging.LogRecord("n", logging.INFO, "p", 1, "m", None, None).__dict__
) | {"message", "asctime"}


def _assert_clean(text: str, where: str) -> None:
    for value in _SECRETS:
        assert value not in text, f"{where} contains {value!r}"


# --- logs and exceptions ---------------------------------------------------------------


async def test_no_async_log_record_or_exception_carries_a_credential(
    caplog: pytest.LogCaptureFixture,
) -> None:
    gateway = _Gateway()
    with caplog.at_level(logging.DEBUG, logger="donkey_kit"):
        texts = await _drive_async(gateway)

    gateway.assert_credentials_were_sent()
    assert caplog.records, "the scenario must have produced records to check"
    for record in caplog.records:
        _assert_clean(_record_text(record), f"log record {record.name}: {record.getMessage()}")
    for text in texts:
        _assert_clean(text, "an exception")


def test_no_sync_log_record_or_exception_carries_a_credential(
    caplog: pytest.LogCaptureFixture,
) -> None:
    gateway = _Gateway()
    with caplog.at_level(logging.DEBUG, logger="donkey_kit"):
        texts = _drive_sync(gateway)

    gateway.assert_credentials_were_sent(_SYNC_ON_THE_WIRE)
    assert caplog.records, "the scenario must have produced records to check"
    for record in caplog.records:
        _assert_clean(_record_text(record), f"log record {record.name}: {record.getMessage()}")
    for text in texts:
        _assert_clean(text, "an exception")


def test_the_check_would_catch_a_leaking_record() -> None:
    """The matrix is only a gate if a leaking record fails it."""
    leaking = logging.LogRecord(
        "donkey_kit.core.transport", logging.DEBUG, "p", 1, "retry with %s", (_BEARER,), None
    )
    with pytest.raises(AssertionError, match="log record"):
        _assert_clean(_record_text(leaking), "log record")
    extra = logging.LogRecord("n", logging.DEBUG, "p", 1, "ok", None, None)
    extra.token = _CLIENT_SECRET  # an `extra={"token": ...}` field
    with pytest.raises(AssertionError):
        _assert_clean(_record_text(extra), "log record")


# --- spans -------------------------------------------------------------------------------


@pytest.fixture
def spans(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[], list[str]]]:
    pytest.importorskip("opentelemetry.sdk")
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    provider = TracerProvider()
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("donkey_kit.test")
    monkeypatch.setattr(telemetry, "_tracer", lambda: tracer)
    yield lambda: [span.to_json() for span in exporter.get_finished_spans()]
    provider.shutdown()


async def test_no_span_carries_a_credential(spans: Callable[[], list[str]]) -> None:
    gateway = _Gateway()
    await _drive_async(gateway)
    _drive_sync(gateway)

    gateway.assert_credentials_were_sent()
    exported = spans()
    assert exported, "the scenario must have produced spans to check"
    for dumped in exported:
        # Names, attributes, events (including exception stack traces) and status.
        json.loads(dumped)
        _assert_clean(dumped, "a span")


# --- CLI ---------------------------------------------------------------------------------


@pytest.mark.parametrize("args", [["doctor"], ["doctor", "--json"]], ids=["text", "json"])
def test_donkey_doctor_prints_no_credential(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pytest.TempPathFactory, args: list[str]
) -> None:
    monkeypatch.chdir(str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("DONKEY_LLM_PROXY_URL", _BASE)
    monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_ID", _CLIENT_ID)
    monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_SECRET", _CLIENT_SECRET)
    monkeypatch.setenv("DONKEY_LLM_PROXY_KEY", _PROXY_KEY)
    monkeypatch.setenv("ANYPOINT_CLIENT_SECRET", _CONTROL_SECRET)
    monkeypatch.setattr(
        doctor,
        "_live_probe",
        lambda _cfg, _model: ProbeResult(
            error=GatewayUnavailable("connection refused"), budget=None
        ),
    )

    result = CliRunner().invoke(app, args)

    assert result.output, "doctor must print a report to check"
    _assert_clean(result.output, "donkey doctor output")
    _assert_clean(repr(result.exception), "donkey doctor exception")
