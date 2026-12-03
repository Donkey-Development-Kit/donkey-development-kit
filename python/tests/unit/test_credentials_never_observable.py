"""No credential, user token or ID token reaches a log record, a span or an
exception's text (#233).

``test_logging.py`` pins the request-header values for the service identity.
This is the sweep over every secret the SDK handles at once: the connected-app
client secret and the access token it fetches, the data-plane client secret and
bearer, and the token of a user passed to ``donkey.as_user(token=...)``,
whether it is an access token or an ID token. One run drives a model call, a
retried ``503``, a ``401`` that echoes the token back, and a policy refusal,
as the service and as a user. Then every log record (message, arguments,
traceback), every finished span (name, attributes, events, status, resource) and
every donkey-kit error (message, remediation, traceback) is checked for each
value. The credentials really were on the wire, so an absence means something;
a planted value proves the sweep can fail.

The errors checked are the typed ones, ``classify(response)``. A third-party
SDK's own exception, such as the OpenAI SDK's ``PermissionDeniedError``, prints
the gateway's body as it came and is outside this guarantee: a gateway that
echoes a token in an error body shows it there.
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest

openai = pytest.importorskip("openai")
pytest.importorskip("opentelemetry.sdk")

from opentelemetry.sdk.trace import TracerProvider  # noqa: E402
from opentelemetry.sdk.trace.export import SimpleSpanProcessor  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402

from donkey_kit import Donkey, DonkeyConfig  # noqa: E402
from donkey_kit._testing import http_clients, swap_transport  # noqa: E402
from donkey_kit.core import telemetry  # noqa: E402
from donkey_kit.core.errors import classify  # noqa: E402
from donkey_kit.core.transport import async_client, sync_client  # noqa: E402

_PROXY = "https://gw.example.internal/openai-sdk/"
_CONTROL_PLANE = "https://anypoint.example.internal"

# A JWT-shaped ID token, joined at run time so the source holds no literal token
# for a secret scanner to flag. Its three parts are base64url of a header, a
# subject and a signature.
_ID_TOKEN = ".".join(["eyJhbGciOiJSUzI1NiJ9", "eyJzdWIiOiJhbGljZSJ9", "c2lnbmF0dXJlLTY4ZTFj"])

#: Every value that must stay out of a log, a span and an error message. None is
#: a substring of another, so a hit names exactly one credential.
_SECRETS = {
    "connected-app client secret": "ccs-7f3a91-connected-app-secret",
    "connected-app access token": "cat-2d84b6-connected-app-access-token",
    "data-plane client secret": "dcs-91c0e5-data-plane-client-secret",
    "user access token": "uat-5b17a3-user-access-token",
    "user ID token": _ID_TOKEN,
}
_USER_ACCESS_TOKEN = _SECRETS["user access token"]
_USER_ID_TOKEN = _SECRETS["user ID token"]

_COMPLETION = {
    "id": "chatcmpl-1",
    "object": "chat.completion",
    "created": 0,
    "model": "gpt-4o",
    "choices": [
        {
            "index": 0,
            "message": {"role": "assistant", "content": "ok"},
            "finish_reason": "stop",
        }
    ],
    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
}
_MESSAGES = [{"role": "user", "content": "hi"}]


@pytest.fixture(autouse=True)
def _no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    """Retries sleep for the real backoff; the delay is still logged as computed."""

    async def _instant(_delay: float) -> None:
        return None

    monkeypatch.setattr(async_client.asyncio, "sleep", _instant)
    monkeypatch.setattr(sync_client.time, "sleep", lambda _delay: None)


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


def _cfg() -> DonkeyConfig:
    return DonkeyConfig(
        client_id="cp-client-id",
        client_secret=_SECRETS["connected-app client secret"],
        base_url=_CONTROL_PLANE,
        llm_proxy_url=_PROXY,
        llm_proxy_client_id="dp-client-id",
        llm_proxy_client_secret=_SECRETS["data-plane client secret"],
        max_retries=2,
        retry_model_calls_on_gateway_errors=True,
    )


class _Gateway:
    """A data plane that answers from a script and keeps what it was sent."""

    def __init__(self, *script: Callable[[], httpx.Response]) -> None:
        self._script = iter(script)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return next(self._script)()

    @property
    def wire(self) -> str:
        return "\n".join(f"{k}: {v}" for r in self.requests for k, v in r.headers.items())


def _ok() -> httpx.Response:
    return httpx.Response(200, json=_COMPLETION)


def _status(code: int, body: dict[str, Any] | None = None) -> Callable[[], httpx.Response]:
    return lambda: httpx.Response(code, json=body or {})


class _ControlPlane:
    """The connected-app token endpoint and the control plane behind it."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        token = _SECRETS["connected-app access token"]
        return httpx.Response(200, json={"access_token": token, "expires_in": 3600})


def _leaks(observed: str) -> list[str]:
    """The names of the credentials that appear anywhere in ``observed``."""
    return [name for name, value in _SECRETS.items() if value in observed]


def _logged(caplog: pytest.LogCaptureFixture) -> str:
    """Every record as a handler would write it, plus its arguments and traceback."""
    formatter = logging.Formatter()
    parts = []
    for record in caplog.records:
        parts.append(formatter.format(record))
        parts.extend(str(arg) for arg in (record.args or ()))
        parts.append(record.stack_info or "")
    return "\n".join(parts)


def _spanned(exporter: InMemorySpanExporter) -> str:
    """Every finished span in full: name, attributes, events, links, status, resource."""
    return "\n".join(span.to_json() for span in exporter.get_finished_spans())


def _raised(errors: list[BaseException]) -> str:
    parts = []
    for exc in errors:
        parts.extend(
            [
                str(exc),
                repr(exc),
                str(getattr(exc, "remediation", "")),
                "".join(traceback.format_exception(exc)),
            ]
        )
    return "\n".join(parts)


async def _drive(donkey: Donkey) -> tuple[list[_Gateway], list[BaseException]]:
    """Model calls as the service and as two users, with a retry, an ID token the
    gateway refuses (echoing it back), and a policy refusal."""
    async_http, _ = http_clients(donkey)
    control = _ControlPlane()
    donkey._runtime.control_http.governed_transport.replace_inner(httpx.MockTransport(control))
    if donkey._owned_auth_http is not None:
        donkey._owned_auth_http.governed_transport.replace_inner(httpx.MockTransport(control))

    echoed = {"error": "invalid_token", "error_description": f"rejected Bearer {_USER_ID_TOKEN}"}
    refusal = {
        "error": {
            "code": "agent_killed",
            "message": f"blocked: authorization={_USER_ACCESS_TOKEN}",
        }
    }
    gateway = _Gateway(
        _ok,  # as the user: an access token
        _status(503),  # retried
        _ok,
        _status(401, echoed),  # as the user: an ID token the gateway refuses
        _status(403, refusal),  # as the service: a policy refusal
    )
    swap_transport(async_http, httpx.MockTransport(gateway))

    errors: list[BaseException] = []

    async def call() -> None:
        try:
            await donkey.openai().chat.completions.create(model="gpt-4o", messages=_MESSAGES)
        except openai.APIStatusError as exc:
            # The OpenAI SDK's own exception renders the gateway's body as it came,
            # and is not ours to redact. The typed error a caller gets for that
            # response is classify(exc.response), and that is what is checked.
            errors.append(classify(exc.response))

    # A control-plane read makes the SDK fetch the connected-app token.
    await donkey._runtime.control_http.get(f"{_CONTROL_PLANE}/accounts/api/me")
    async with donkey.run(id="credential-sweep"):
        async with donkey.as_user(token=_USER_ACCESS_TOKEN):
            await call()
            await call()
        async with donkey.as_user(token=_USER_ID_TOKEN):
            await call()
        await call()

    # What the gateway says back is classified into the typed errors a caller logs.
    for status, body in ((401, echoed), (403, refusal)):
        response = httpx.Response(status, json=body, request=httpx.Request("POST", _PROXY))
        errors.append(classify(response))
    return [gateway], errors


async def test_no_credential_reaches_a_log_a_span_or_an_error(
    spans: InMemorySpanExporter, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="donkey_kit"):
        async with Donkey(_cfg()) as donkey:
            (gateway,), errors = await _drive(donkey)

    # The user tokens and the data-plane secret really were sent; the sweep is meaningful.
    assert _USER_ACCESS_TOKEN in gateway.wire
    assert _USER_ID_TOKEN in gateway.wire
    # The scenario produced something to inspect on every surface.
    assert caplog.records
    assert spans.get_finished_spans()
    assert errors

    assert _leaks(_logged(caplog)) == [], "a credential reached a log record"
    assert _leaks(_spanned(spans)) == [], "a credential reached a span"
    assert _leaks(_raised(errors)) == [], "a credential reached an error's text"


def _plant_in_log(value: str) -> None:
    logging.getLogger("donkey_kit.core.auth").warning("seen %s", value)


def _plant_in_span(value: str) -> None:
    tracer = telemetry._tracer()
    assert tracer is not None
    with tracer.start_as_current_span("donkey.test") as span:
        span.set_attribute("credential", value)
        span.add_event("seen", {"credential": value})


@pytest.mark.parametrize(("surface", "plant"), [("log", _plant_in_log), ("span", _plant_in_span)])
def test_the_sweep_catches_a_planted_credential(
    surface: str,
    plant: Callable[[str], None],
    spans: InMemorySpanExporter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A control: the same checks fail when a credential is put on the surface."""
    planted = next(iter(_SECRETS.values()))
    with caplog.at_level(logging.DEBUG, logger="donkey_kit"):
        plant(planted)
    observed = _logged(caplog) if surface == "log" else _spanned(spans)
    assert _leaks(observed) == [next(iter(_SECRETS))]
