"""``donkey doctor`` — turn "why doesn't this work" into a thirty-second answer (#202).

One governed probe call, read through the BG §1.2 error taxonomy, tells the three
failures that look identical from the outside apart:

* **wrong URL / unreachable gateway** — a transport-level failure with no HTTP
  response, surfaced by the transport as :class:`GatewayUnavailable` (BG §1.2).
* **wrong credentials** — the gateway answered ``401``/``403`` →
  :class:`AuthError`.
* **credentials fine, model rejected** — the request got past auth and the
  provider passthrough rejected the model (the ``400``
  ``model_not_found`` shape, docs/verified-apis.md §4) → :class:`UpstreamRequestError`.

Two ``404`` shapes are read from the response itself, not its error type
(#896, ``src/donkey_kit/simulator/_fixtures/anypoint/azure_openai_routing/``):

* **no proxy on the base path** — an empty ``404`` with no ``x-llm-proxy-*``
  header. The gateway answered, but nothing is deployed at that path, so
  neither the credentials nor the model were checked.
* **``/responses`` not served on this route** — a ``404`` that carries the
  proxy's routing headers: the proxy accepted the credentials and routed the
  model, and the upstream (an Azure OpenAI route, docs/verified-apis.md §2) does not
  serve the Responses API. Doctor then makes one ``/chat/completions`` probe
  (docs/verified-apis.md §2, Chat Completions row) and reports the route as
  working if it answers.

Any other typed refusal confirms only what it proves (#1749). A model the
gateway refuses before any upstream call (:class:`ModelNotRoutable`) fails
the model and leaves the credentials not confirmed; an upstream failure
(:class:`UpstreamModelError`) fails the model. A policy refusal
(:class:`PolicyViolation`) is an INFO line and exits 0: it accepted the
credentials, but it names the model as routed only when the response carries
the routing header. Any other error fails a ``probe`` line and confirms
neither credentials nor model, so a refusal is never reported as a green model.

Every failure line prints the remediation string carried by the exception it
stands for, so the CLI and the taxonomy can never disagree (AC2, one source of
wording). The budget line always states ``observed_at`` staleness — the proxy
has no budget-query endpoint (upstream gap #2), so a budget is only ever as
fresh as the last response, and doctor never implies otherwise (AC3).

Before any request, doctor prints each endpoint's host and where it came from
(env, project file, local overlay, user file or default). An LLM-proxy endpoint
that may not receive the configured credentials (see
:meth:`DonkeyConfig.check_endpoints`) fails the ``config`` line, so the probe
never runs. When ``DONKEY_ALLOW_HTTP`` is on, a ``plain http`` line shows the value set.

Honest scope (verification discipline): the gateway's *allow-list* rejection (a model refused by
API Manager policy rather than missing at the provider) has no captured 403
shape yet, and enumerating the allowed alternatives needs the discovery
endpoint (upstream gap #3, out of scope per #202). So the model line diagnoses
the verified ``model_not_found`` passthrough and prints its remediation, but
does not list which other models are permitted.

A project that ``donkey new`` generated (or any project that declares a
``donkey-kit[<framework>]`` floor, or a ``donkey-kit`` and an ``mcp`` dependency
as ``donkey new mcp`` writes, next to a ``.donkey-kit.toml``) also gets its own
lines (#2196, #2245), read from the files in the project directory with no network
call: the declared floor against the installed ``donkey-kit`` (for an MCP server,
also its ``mcp`` floor against the installed ``mcp``), the ``.gitignore`` entry
that keeps ``.donkey-kit.local.toml`` out of git, and what ``scan``, ``publish``
and ``expose`` still need (the offline readiness of ``donkey scaffold``). A
workflow that is not ready is an INFO line, not a failure: a fresh starter is not
ready to publish by design.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import typer

from .. import __version__
from ..core._wire import LLM_PROVIDER_HEADER, LLM_PROXY_HEADER_PREFIX
from ..core.config import TOML_NAME, ConfigSource, DonkeyConfig
from ..core.endpoints import allow_http_enabled, allow_http_setting, host_of
from ..core.errors import (
    AuthError,
    ConfigError,
    DonkeyError,
    GatewayUnavailable,
    ModelNotRoutable,
    PolicyViolation,
    UpstreamModelError,
    UpstreamRequestError,
)
from ..integrations import ADAPTERS
from ._app import app
from ._files import overlay_ignored

if sys.version_info >= (3, 11):
    import tomllib
else:  # 3.10 has no stdlib tomllib; the [core] dep ``tomli`` backfills it.
    import tomli as tomllib

if TYPE_CHECKING:
    import httpx

    from ..core.budget import Budget

__all__ = [
    "DoctorCheck",
    "Level",
    "Probe",
    "ProbeResult",
    "doctor",
    "format_report",
    "has_failure",
    "run_diagnostics",
]

#: The three llm-proxy fields ``config`` reports on (mirrors ``validated(need="llm")``).
_LLM_FIELDS = ("llm_proxy_url", "llm_proxy_client_id", "llm_proxy_client_secret")


class Level(str, Enum):
    """Severity of one diagnosis. ``FAIL`` is the only level that makes ``donkey
    doctor`` exit non-zero, so it stays usable as a CI preflight (AC4)."""

    OK = "ok"
    FAIL = "fail"
    INFO = "info"
    SKIP = "skip"


#: Left-margin glyph per level; matches the report shape in #202.
_GLYPH = {Level.OK: "[ok]", Level.FAIL: "[!!]", Level.INFO: "[i] ", Level.SKIP: "[--]"}


@dataclass(frozen=True)
class DoctorCheck:
    """One line of the report: a named diagnosis, its level, a human detail, and
    (on a failure) the remediation lifted verbatim from the taxonomy."""

    name: str
    level: Level
    detail: str
    remediation: str | None = None


@dataclass(frozen=True)
class ProbeResult:
    """The outcome of the single governed probe call. ``error`` is ``None`` on a
    clean success; otherwise it is the typed :class:`DonkeyError` the taxonomy
    mapped the failure to. ``budget`` is the Donkey's budget window as it stood
    after the probe (unobserved if nothing came back). ``chat`` is the
    ``/chat/completions`` probe, made only when the proxy routed the model and
    the upstream answered ``/responses`` with ``404`` (#896)."""

    error: DonkeyError | None
    budget: Budget | None
    chat: ProbeResult | None = None


#: A probe takes the resolved config + the model to test and returns a
#: :class:`ProbeResult`. Injectable so the diagnosis logic is tested without a
#: live gateway; the default (:func:`_live_probe`) makes a real call.
Probe = Callable[[DonkeyConfig, str], ProbeResult]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _humanize(seconds: float) -> str:
    """Compact duration: ``42s`` / ``42m`` / ``2h`` / ``3d``. Sub-second and
    negative values collapse to ``0s`` so a stale-in-the-past reset never prints
    a minus sign."""
    s = int(max(0.0, seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    if s < 86400:
        return f"{s // 3600}h"
    return f"{s // 86400}d"


def _config_check(cfg: DonkeyConfig) -> tuple[DoctorCheck, bool]:
    """Resolve config without any network call and report llm-proxy completeness.
    Returns the check plus whether it's safe to probe (all required fields set)."""
    set_fields = [f for f in _LLM_FIELDS if getattr(cfg, f)]
    resolved = len(set_fields)
    labels = dict.fromkeys(str(cfg.source_of(f)) for f in set_fields)
    source = " + ".join(labels) or "nothing set"
    try:
        cfg.validated(need="llm")
    except ConfigError as exc:
        # The ConfigError message already lists every missing field AND the ways
        # to set them — that IS the remediation, one source of wording.
        return (
            DoctorCheck(
                "config",
                Level.FAIL,
                f"{source} ({resolved}/{len(_LLM_FIELDS)} llm fields)",
                remediation=str(exc),
            ),
            False,
        )
    return DoctorCheck("config", Level.OK, f"{source} ({resolved} fields)"), True


def _endpoint_detail(url: str, source: ConfigSource) -> str:
    return f"{host_of(url) or 'no host'} ({source})"


def _telemetry_endpoint(signal: str = "TRACES") -> tuple[str, str] | None:
    """The OTLP endpoint the SDK exports a signal (``TRACES`` or ``LOGS``) to, with the
    env var it came from.

    Reads the same variables and the same blank-is-unset rule as
    ``core/telemetry.py`` and ``core/logship.py``, so doctor reports the endpoint the
    exporter will use.
    """
    for name in (f"OTEL_EXPORTER_OTLP_{signal}_ENDPOINT", "OTEL_EXPORTER_OTLP_ENDPOINT"):
        value = os.environ.get(name, "").strip()
        if value:
            return name, value
    return None


def _telemetry_checks(cfg: DonkeyConfig) -> list[DoctorCheck]:
    """The span endpoint when set, and the log-record endpoint when log export is on
    (#1945): a second egress destination when it differs."""
    checks: list[DoctorCheck] = []
    signals = [("telemetry endpoint", "TRACES")]
    if cfg.telemetry and cfg.telemetry_logs:
        signals.append(("telemetry logs endpoint", "LOGS"))
    for label, signal in signals:
        found = _telemetry_endpoint(signal)
        if found is not None:
            name, url = found
            detail = f"{host_of(url) or 'no host'} (env {name})"
            checks.append(DoctorCheck(label, Level.INFO, detail))
    return checks


def _endpoint_checks(cfg: DonkeyConfig) -> list[DoctorCheck]:
    """One line per resolved endpoint: its host and where it came from. The
    probe only exercises the LLM proxy, so a control-plane problem is shown
    with its remediation but does not fail the report."""
    checks: list[DoctorCheck] = []
    if cfg.llm_proxy_url:
        checks.append(
            DoctorCheck(
                "llm endpoint",
                Level.INFO,
                _endpoint_detail(cfg.llm_proxy_url, cfg.source_of("llm_proxy_url")),
            )
        )
    remediation: str | None = None
    if cfg.client_id or cfg.client_secret:
        try:
            cfg.check_endpoints(need="control_plane")
        except ConfigError as exc:
            remediation = str(exc)
    # The host is base_url when it is set, otherwise the region's host, so the
    # label must come from whichever field supplied it (#2309).
    host_source = cfg.source_of("base_url") if cfg.base_url else cfg.source_of("region")
    checks.append(
        DoctorCheck(
            "control plane",
            Level.INFO,
            _endpoint_detail(cfg.control_plane_url, host_source),
            remediation,
        )
    )
    checks.extend(_telemetry_checks(cfg))
    if allow_http_enabled():
        checks.append(
            DoctorCheck(
                "plain http",
                Level.INFO,
                f"allowed to non-loopback hosts ({allow_http_setting()} in env)",
            )
        )
    return checks


#: Remediation for an empty 404: no proxy answers on the configured base path.
_UNSERVED_REMEDIATION = (
    "No proxy answers on this base path. Check that the path in "
    "DONKEY_LLM_PROXY_URL is the proxy's base path, with a trailing slash and "
    "no /v1, and that the proxy is Active in API Manager on a running gateway."
)

#: Remediation for a routed 404 on /responses: use Chat Completions instead.
_RESPONSES_REMEDIATION = (
    "This route's upstream does not serve the OpenAI Responses API. Call it "
    "with the Chat Completions API: client.chat.completions.create(...) on "
    "donkey.llm.client(), or a framework's chat-completions client."
)


def _not_found(err: DonkeyError | None) -> httpx.Response | None:
    """The 404 response behind ``err``, or ``None`` for any other outcome."""
    response = getattr(err, "response", None)
    return response if response is not None and response.status_code == 404 else None


def _proxy_headers_present(response: httpx.Response) -> bool:
    return any(k.lower().startswith(LLM_PROXY_HEADER_PREFIX) for k in response.headers)


def _unserved_base_path(err: DonkeyError | None) -> bool:
    """An empty 404 with no ``x-llm-proxy-*`` header: nothing is deployed at the
    configured base path (``reject.unserved-base-path``)."""
    response = _not_found(err)
    return response is not None and not response.content and not _proxy_headers_present(response)


def _route_not_served(err: DonkeyError | None) -> httpx.Response | None:
    """The 404 response when it carries the proxy's routing headers: the proxy
    routed the model and the upstream does not serve the path
    (``reject.responses-not-served``)."""
    response = _not_found(err)
    return response if response is not None and _proxy_headers_present(response) else None


def _probe_checks(result: ProbeResult) -> list[DoctorCheck]:  # noqa: C901
    """Turn one probe outcome into the gateway / credentials / model lines. A
    downstream diagnosis that can't be reached (credentials when the gateway is
    unreachable) is reported ``[--]`` not-checked rather than guessed."""
    err = result.error
    gateway = DoctorCheck("gateway", Level.OK, "reachable, responded")
    creds = DoctorCheck("credentials", Level.OK, "client_id accepted")
    model = DoctorCheck("model", Level.OK, "accepted by the proxy")

    if isinstance(err, GatewayUnavailable):
        # Origin only: ``base_url`` may be set by code outside the transport.
        where = _origin(err.base_url) or "the configured URL"
        gateway = DoctorCheck("gateway", Level.FAIL, f"unreachable — {where}", err.remediation)
        not_checked = "not checked — gateway unreachable"
        return [
            gateway,
            DoctorCheck("credentials", Level.SKIP, not_checked),
            DoctorCheck("model", Level.SKIP, not_checked),
        ]

    if isinstance(err, AuthError):
        creds = DoctorCheck("credentials", Level.FAIL, "rejected by the gateway", err.remediation)
        skipped = DoctorCheck("model", Level.SKIP, "not checked — credentials rejected")
        return [gateway, creds, skipped]

    # The model rejection is the provider passthrough (docs/verified-apis.md §4: 400
    # model_not_found), which classify() maps to UpstreamRequestError carrying
    # code/param. A 403 allow-list rejection has no captured shape yet (verification discipline) and
    # would surface as AuthError above — a known, documented limitation.
    if isinstance(err, UpstreamRequestError) and (
        err.code == "model_not_found" or err.param == "model"
    ):
        model = DoctorCheck(
            "model", Level.FAIL, str(err).split(": ", 1)[-1] or "rejected", _model_remediation(err)
        )
        return [gateway, creds, model]

    if _unserved_base_path(err):
        gateway = DoctorCheck(
            "gateway",
            Level.FAIL,
            "reachable, but no proxy on this base path (empty 404)",
            _UNSERVED_REMEDIATION,
        )
        not_checked = "not checked — no proxy on this base path"
        return [
            gateway,
            DoctorCheck("credentials", Level.SKIP, not_checked),
            DoctorCheck("model", Level.SKIP, not_checked),
        ]

    not_served = _route_not_served(err)
    if not_served is not None:
        provider = not_served.headers.get(LLM_PROVIDER_HEADER) or "upstream"
        responses = DoctorCheck(
            "responses",
            Level.INFO,
            f"/responses not served on this route (404 from the {provider} upstream)",
            _RESPONSES_REMEDIATION,
        )
        chat = result.chat
        if chat is None:
            model = DoctorCheck(
                "model", Level.SKIP, "not checked — /responses not served on this route"
            )
            return [gateway, creds, model, responses]
        if _route_not_served(chat.error) is not None:
            model = DoctorCheck(
                "model",
                Level.FAIL,
                "routed, but the upstream serves neither /responses nor /chat/completions",
                _RESPONSES_REMEDIATION,
            )
            return [gateway, creds, model, responses]
        checks = _probe_checks(chat)
        checks.append(responses)
        if chat.error is None:
            checks.append(DoctorCheck("chat completions", Level.OK, "served on this route"))
        return checks

    # The gateway's routing refused the model before any upstream call (a bare
    # name on a multi-provider proxy, no model, or an unrouted provider/ prefix:
    # docs/verified-apis.md §4 item 6). Those 400s carry no x-llm-proxy-* header
    # and were captured with working credentials only, so they don't show
    # whether the client_id was checked.
    if isinstance(err, ModelNotRoutable):
        unconfirmed = "not confirmed — the gateway refused the model before any upstream call"
        return [
            gateway,
            DoctorCheck("credentials", Level.SKIP, unconfirmed),
            DoctorCheck("model", Level.FAIL, f"not routable — {err}", err.remediation),
        ]

    # Past this point only a routing header proves the model was routed, and a
    # request that reached a provider passed the client_id check on its way.
    routed = _routed_to(err)
    if routed is not None:
        creds = DoctorCheck("credentials", Level.OK, "client_id accepted")
        model = DoctorCheck("model", Level.OK, f"routed to {routed}")
    elif err is not None:
        unconfirmed = f"not confirmed — the probe failed with {type(err).__name__}"
        creds = DoctorCheck("credentials", Level.SKIP, unconfirmed)
        model = DoctorCheck("model", Level.SKIP, unconfirmed)

    # A provider failure (5xx) means the model is not usable right now.
    if isinstance(err, UpstreamModelError):
        where = f"routed to {routed}, but" if routed else "not confirmed:"
        model = DoctorCheck(
            "model", Level.FAIL, f"{where} the upstream failed — {err}", err.remediation
        )
        return [gateway, creds, model]

    # A deliberate refusal: the proxy is working and governing the probe, so it
    # is reported on its own line and doesn't fail doctor. A refusal is decided
    # after the client_id check (the behavior #202 documents); whether the model
    # was routed depends on where the policy sits, so only a header says so.
    if isinstance(err, PolicyViolation):
        creds = DoctorCheck("credentials", Level.OK, "client_id accepted")
        if routed is None:
            model = DoctorCheck("model", Level.SKIP, "not confirmed — a policy refused the probe")
        return [gateway, creds, model, DoctorCheck("policy", Level.INFO, str(err), err.remediation)]

    # Any other failure is one doctor cannot read, so it confirms nothing it
    # didn't see and fails: the probe did not work.
    if err is not None:
        return [
            gateway,
            creds,
            model,
            DoctorCheck("probe", Level.FAIL, f"{type(err).__name__}: {err}", err.remediation),
        ]

    return [gateway, creds, model]


def _routed_to(err: DonkeyError | None) -> str | None:
    """The provider the proxy routed the probe to, from the error response's
    ``x-llm-proxy-llm-provider`` header, or ``None`` when it carries none."""
    headers = getattr(getattr(err, "response", None), "headers", None)
    value = headers.get(LLM_PROVIDER_HEADER) if headers is not None else None
    return value if isinstance(value, str) and value else None


def _model_remediation(err: UpstreamRequestError) -> str:
    """Prefer the exception's own remediation; UpstreamRequestError now carries a
    canonical one, so this is the single source of wording."""
    return getattr(err, "remediation", None) or (
        "The requested model was rejected by the proxy. Request it in API "
        "Manager, or choose a model this instance routes."
    )


def _budget_check(budget: Budget | None) -> DoctorCheck:
    """The budget line: remaining/limit, reset, and — always — how stale the
    reading is. Never implies live data (AC3): the proxy has no budget endpoint,
    so ``observed_at`` is the only truth about freshness."""
    if budget is None or budget.observed_at is None:
        return DoctorCheck(
            "budget", Level.INFO, "not yet observed — no call has returned a budget window"
        )
    ago = _humanize((_utcnow() - budget.observed_at).total_seconds())
    remaining = f"{budget.remaining:,}" if budget.remaining is not None else "?"
    limit = f"{budget.limit:,}" if budget.limit is not None else "?"
    parts = [f"{remaining} / {limit} remaining"]
    if budget.reset_at is not None:
        parts.append(f"resets in {_humanize((budget.reset_at - _utcnow()).total_seconds())}")
    parts.append(f"observed {ago} ago")
    return DoctorCheck("budget", Level.INFO, ", ".join(parts))


def _live_probe(cfg: DonkeyConfig, model: str) -> ProbeResult:
    """Make one real governed call and normalise every failure into a typed
    :class:`DonkeyError`. A transport failure is raised by our transport as
    :class:`GatewayUnavailable` (BG §1.2) but reaches here wrapped in the OpenAI
    SDK's ``APIConnectionError``; an HTTP error arrives as
    ``openai.APIStatusError``. :func:`_bridge` unwraps or classifies both."""
    from ..donkey import Donkey

    try:
        donkey = Donkey(cfg)
    except (ValueError, UnicodeError):
        # A host the HTTP stack cannot encode (``idna.IDNAError`` is a
        # ``UnicodeError``) fails client construction, before any request.
        return ProbeResult(_unusable_host(cfg), None)
    try:
        client = donkey.openai(sync=True)
        error = _attempt(
            lambda: client.responses.create(model=model, input="ping", max_output_tokens=16),
            cfg,
        )
        chat: ProbeResult | None = None
        if _route_not_served(error) is not None:
            # The proxy routed the model but the upstream has no /responses
            # (#896): try the other verified route once (docs/verified-apis.md §2).
            chat_error = _attempt(
                lambda: client.chat.completions.create(
                    model=model, messages=[{"role": "user", "content": "ping"}]
                ),
                cfg,
            )
            chat = ProbeResult(chat_error, donkey.budget)
        return ProbeResult(error, donkey.budget, chat)
    finally:
        donkey.close()


def _attempt(call: Callable[[], object], cfg: DonkeyConfig) -> DonkeyError | None:
    """Run one probe call; ``None`` on success, else the typed error."""
    try:
        call()
    except DonkeyError as exc:
        return exc
    except Exception as exc:  # noqa: BLE001 - bridge the raw client's errors
        return _bridge(exc, cfg)
    return None


def _bridge(exc: Exception, cfg: DonkeyConfig) -> DonkeyError:
    """Map a raw-client exception into the taxonomy. A typed error our transport
    raised inside ``send()`` (an outage, a closed client) arrives wrapped by the
    OpenAI SDK as ``APIConnectionError`` with the typed error on ``__cause__``
    (#813), so the cause chain is checked first. Otherwise: an HTTP error via
    :func:`classify`, a transport error into :class:`GatewayUnavailable`."""
    from ..core.errors import classify

    cause = exc.__cause__
    while cause is not None:
        if isinstance(cause, DonkeyError):
            return cause
        cause = cause.__cause__

    response = getattr(exc, "response", None)
    if response is not None:
        return classify(response)
    # Origin only, never ``str(exc)`` or the configured URL: either can carry
    # userinfo or a query secret (the GHSA-38r7 class). The normal transport path
    # also reports the origin alone (``core/transport/failures.py``).
    origin = _origin(cfg.llm_proxy_url)
    where = f" at {origin}" if origin else ""
    return GatewayUnavailable(
        f"The gateway could not be reached{where}.", base_url=origin, cause=exc
    )


def _origin(url: str | None) -> str | None:
    """``scheme://host[:port]`` of ``url``: no userinfo, path or query, so it is
    safe to print. ``None`` when the URL has no usable host."""
    if not url:
        return None
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    if not host:
        return None
    shown = f"[{host}]" if ":" in host else host
    if port is not None:
        shown = f"{shown}:{port}"
    return f"{parts.scheme}://{shown}" if parts.scheme else shown


def _unusable_host(cfg: DonkeyConfig) -> GatewayUnavailable:
    """The probe could not even build a client: report only the host problem."""
    host = host_of(cfg.llm_proxy_url or "")
    shown = f" {host!r}" if host else ""
    return GatewayUnavailable(
        f"The configured gateway host{shown} is not a valid host name.",
        base_url=_origin(cfg.llm_proxy_url),
    )


_DEPENDENCY = re.compile(
    r"^\s*donkey-kit(?![\w.-])\s*(?:\[(?P<extras>[^\]]*)\])?\s*(?P<spec>[^;]*)", re.IGNORECASE
)
#: The official MCP SDK, the one dependency of a ``donkey new mcp`` server (ADR 0042).
_MCP_DEPENDENCY = re.compile(
    r"^\s*mcp(?![\w.-])\s*(?:\[[^\]]*\])?\s*(?P<spec>[^;]*)", re.IGNORECASE
)
_FLOOR = re.compile(r">=\s*(?P<version>\d+(?:\.\d+)*)")
#: ``.gitignore`` lines that keep the local overlay (it holds credentials) out of git.
_OVERLAY_IGNORES = frozenset(
    {".donkey-kit.local.toml", "/.donkey-kit.local.toml", "*.local.toml", "/*.local.toml"}
)


@dataclass(frozen=True)
class _Project:
    """A generated project: the distribution name, its kind (the framework extra
    of a ``donkey new agent`` project, ``mcp`` for a ``donkey new mcp`` server),
    the ``donkey-kit`` floor and, for an MCP server, the ``mcp`` floor (``None``
    when it declares none)."""

    name: str
    kind: str
    floor: str | None
    mcp_floor: str | None = None


@dataclass(frozen=True)
class _Dependency:
    """One scanned requirement: its framework extras (``donkey-kit`` only) and floor."""

    frameworks: tuple[str, ...]
    floor: str | None


def _scan_dependencies(requirements: object) -> tuple[_Dependency | None, _Dependency | None]:
    """The ``donkey-kit`` and ``mcp`` requirements among ``requirements``, each
    ``None`` when absent."""
    known = {spec.extra for spec in ADAPTERS.values() if spec.conformance_tested}
    kit: _Dependency | None = None
    mcp: _Dependency | None = None
    for requirement in requirements if isinstance(requirements, list) else ():
        if not isinstance(requirement, str):
            continue
        if (match := _DEPENDENCY.match(requirement)) is not None:
            extras = {e.strip().lower() for e in (match["extras"] or "").split(",")}
            at_least = _FLOOR.search(match["spec"])
            kit = _Dependency(
                tuple(sorted(extras & known)), at_least["version"] if at_least else None
            )
        elif (match := _MCP_DEPENDENCY.match(requirement)) is not None:
            at_least = _FLOOR.search(match["spec"])
            mcp = _Dependency((), at_least["version"] if at_least else None)
    return kit, mcp


def _read_project(directory: Path) -> _Project | None:
    """The project in ``directory``, or ``None`` when it is not one.

    A project is a ``pyproject.toml`` beside a ``.donkey-kit.toml`` that depends
    on ``donkey-kit`` and either names a conformance-tested framework extra (a
    ``donkey new agent`` project) or also depends on ``mcp`` (a ``donkey new mcp``
    server). Anything unreadable is not a project: doctor never fails on a file
    it was not asked about."""
    try:
        data = tomllib.loads((directory / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    if not (directory / TOML_NAME).is_file():
        return None
    project = data.get("project")
    if not isinstance(project, dict):
        return None
    kit, mcp = _scan_dependencies(project.get("dependencies") or ())
    if kit is None or not (kit.frameworks or mcp is not None):
        return None
    name = str(project.get("name") or directory.name)
    if kit.frameworks:
        return _Project(name, kit.frameworks[0], kit.floor)
    return _Project(name, "mcp", kit.floor, mcp.floor if mcp else None)


def _release(version: str) -> tuple[int, ...] | None:
    """The numeric release segment of ``version`` (``0.5.1rc1`` is ``(0, 5, 1)``)."""
    match = re.match(r"\d+(?:\.\d+)*", version)
    return tuple(int(part) for part in match[0].split(".")) if match else None


def _is_prerelease(version: str) -> bool:
    """Whether ``version`` is an alpha, beta, release candidate or dev build (PEP 440)."""
    return bool(
        re.match(r"\d+(?:\.\d+)*[.\-_]?(?:a|b|c|rc|alpha|beta|pre|preview|dev)", version.lower())
    )


def _older(installed: str, floor: str) -> bool | None:
    """Whether ``installed`` does not satisfy ``>=floor``, or ``None`` when either
    has no readable release. A pre-release of the floor's own release sorts before
    it, so ``0.6.0rc1`` is older than ``>=0.6.0`` (#2282)."""
    have, want = _release(installed), _release(floor)
    if have is None or want is None:  # pragma: no cover - the regex guarantees digits
        return None
    width = max(len(have), len(want))
    pad = (0,) * width
    have, want = (have + pad)[:width], (want + pad)[:width]
    if have != want:
        return have < want
    return _is_prerelease(installed) and not _is_prerelease(floor)


def _requirement(project: _Project) -> str:
    """``donkey-kit`` with the project's extra, as its pyproject writes it."""
    return "donkey-kit" if project.kind == "mcp" else f"donkey-kit[{project.kind}]"


def _mcp_floor_check(project: _Project) -> DoctorCheck | None:
    """The ``mcp`` SDK floor of a ``donkey new mcp`` server against the installed
    ``mcp``; nothing for an agent project. An SDK that is not installed here is
    information, not a failure: the server may run in another environment."""
    if project.kind != "mcp":
        return None
    if project.mcp_floor is None:
        return DoctorCheck("mcp floor", Level.INFO, "the project declares no mcp version floor")
    try:
        installed = metadata.version("mcp")
    except metadata.PackageNotFoundError:
        return DoctorCheck(
            "mcp floor", Level.INFO, f"mcp>={project.mcp_floor}; mcp is not installed here"
        )
    older = _older(installed, project.mcp_floor)
    if older is None:  # pragma: no cover - the regex guarantees digits
        return DoctorCheck(
            "mcp floor", Level.INFO, f"mcp>={project.mcp_floor}, installed {installed}"
        )
    if older:
        return DoctorCheck(
            "mcp floor",
            Level.FAIL,
            f"installed mcp {installed} is older than the project's floor {project.mcp_floor}",
            f'upgrade it: pip install -U "mcp>={project.mcp_floor}"',
        )
    return DoctorCheck(
        "mcp floor", Level.OK, f"installed mcp {installed} meets >={project.mcp_floor}"
    )


def _floor_check(project: _Project) -> DoctorCheck:
    if project.floor is None:
        return DoctorCheck("floor", Level.INFO, "the project declares no donkey-kit version floor")
    older = _older(__version__, project.floor)
    if older is None:  # pragma: no cover - the regex guarantees digits
        return DoctorCheck(
            "floor", Level.INFO, f"donkey-kit>={project.floor}, installed {__version__}"
        )
    if older:
        return DoctorCheck(
            "floor",
            Level.FAIL,
            f"installed donkey-kit {__version__} is older than the project's floor {project.floor}",
            f'upgrade it: pip install -U "{_requirement(project)}>={project.floor}"',
        )
    return DoctorCheck(
        "floor", Level.OK, f"installed donkey-kit {__version__} meets >={project.floor}"
    )


def _gitignore_check(directory: Path) -> DoctorCheck:
    ignored = overlay_ignored(directory)
    if ignored is None:  # not in a git work tree: read the project's own .gitignore
        try:
            lines = (directory / ".gitignore").read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            lines = []
        ignored = bool(_OVERLAY_IGNORES & {line.strip() for line in lines})
    if ignored:
        return DoctorCheck("gitignore", Level.OK, ".donkey-kit.local.toml is ignored by git")
    return DoctorCheck(
        "gitignore",
        Level.FAIL,
        ".donkey-kit.local.toml is not in .gitignore, so credentials kept there could be committed",
        f"add the line /.donkey-kit.local.toml to {directory / '.gitignore'}",
    )


def _readiness_checks(directory: Path) -> list[DoctorCheck]:
    from ..registry.scaffold import build_scaffold

    result = build_scaffold(directory)
    readiness = result.readiness
    if not readiness.scan_valid or result.issues:
        count = len(result.issues)
        issue = result.issues[0] if result.issues else None
        detail = f"{count} issue{'s' * (count != 1)}" + (
            f", first {issue.path}:{issue.line} {issue.kind}: {issue.detail}" if issue else ""
        )
        return [DoctorCheck("scan", Level.FAIL, detail, "run `donkey scan` for the full list")]
    checks = [DoctorCheck("scan", Level.OK, "valid")]
    if readiness.publication is None:
        return [*checks, DoctorCheck("publish", Level.INFO, "no agent or MCP server found")]
    workflows = [("publish", readiness.publication)]
    workflows += [(f"expose {e.service}", e) for e in readiness.exposure]
    for name, entry in workflows:
        needs = ", ".join(f"[{m.table}] {m.key}" for m in entry.missing if m.required)
        detail = entry.status + (f", missing {needs}" if needs else "")
        level = Level.OK if entry.status == "ready" else Level.INFO
        checks.append(DoctorCheck(name, level, detail))
    return checks


def _project_checks(directory: Path) -> list[DoctorCheck]:
    """The generated-project lines for ``directory``; none when it is no project."""
    project = _read_project(directory)
    if project is None:
        return []
    label = "MCP server" if project.kind == "mcp" else project.kind
    mcp_floor = _mcp_floor_check(project)
    return [
        DoctorCheck("project", Level.INFO, f"{project.name} ({label}), read offline"),
        _floor_check(project),
        *([mcp_floor] if mcp_floor else []),
        _gitignore_check(directory),
        *_readiness_checks(directory),
    ]


def run_diagnostics(
    model: str,
    *,
    path: Path | None = None,
    probe: Probe | None = None,
    offline: bool = False,
) -> list[DoctorCheck]:
    """Run every check and return the report lines. ``probe`` defaults to a live
    governed call; tests inject a canned :class:`ProbeResult` to exercise each
    diagnosis without a gateway. ``path`` replaces the project config file.

    ``offline`` (#320) makes no outbound call at all: it reports the config and
    every resolved endpoint with where each came from, and marks the live checks
    as not run. An enclave operator runs it to see what the SDK will reach."""
    cfg = DonkeyConfig.resolve(path=path)
    config_check, can_probe = _config_check(cfg)
    checks = [config_check, *_endpoint_checks(cfg)]
    checks += _project_checks(path.parent if path is not None else Path.cwd())
    if offline:
        nc = "not checked — offline mode makes no network call"
        checks += [DoctorCheck(n, Level.SKIP, nc) for n in ("credentials", "gateway", "model")]
        checks.append(_budget_check(None))
        return checks
    if not can_probe:
        nc = "not checked — config check failed"
        checks += [DoctorCheck(n, Level.SKIP, nc) for n in ("credentials", "gateway", "model")]
        checks.append(_budget_check(None))
        return checks

    result = (probe or _live_probe)(cfg, model)
    checks += _probe_checks(result)
    checks.append(_budget_check(result.budget))
    return checks


def format_report(checks: list[DoctorCheck]) -> str:
    """Render the ``[ok] name  detail`` report, remediation indented under any
    failure — the exact shape #202 specifies."""
    width = max((len(c.name) for c in checks), default=0)
    lines: list[str] = []
    for c in checks:
        lines.append(f"{_GLYPH[c.level]} {c.name.ljust(width)}  {c.detail}")
        if c.remediation:
            lines.append(f"     remediation: {c.remediation}")
    return "\n".join(lines)


def has_failure(checks: list[DoctorCheck]) -> bool:
    """True if any check is a hard failure — the CI-preflight exit signal (AC4)."""
    return any(c.level is Level.FAIL for c in checks)


@app.command()
def doctor(
    ctx: typer.Context,
    model: str = typer.Option(
        "gpt-4o", "--model", help="model id to test against the proxy allow-list"
    ),
    as_json: bool = typer.Option(False, "--json", help="emit machine-readable JSON"),
    offline: bool = typer.Option(
        False,
        "--offline",
        help="make no network call: report the config and every resolved endpoint and its origin",
    ),
) -> None:
    """Diagnose governed access: config, credentials, gateway, model, budget.

    Makes one real governed call and reads its result to tell the three
    look-alike failures apart: a wrong URL (`GatewayUnavailable`), wrong
    credentials (`AuthError`), and credentials that work for a model the proxy
    rejects (`UpstreamRequestError`). Each failure prints the remediation the
    error carries. The budget line always says how old its reading is: the proxy
    has no budget endpoint, so doctor never implies live data.

    Exits non-zero if any check fails, so it works as a CI preflight. Needs the
    \\[llm] extra for the probe client; without it, doctor prints the install
    command and exits 1.
    """
    # The global --json (before the subcommand) and the local --json (after it)
    # are equivalent — either turns on machine-readable output.
    as_json = as_json or bool((ctx.obj or {}).get("json"))

    try:
        config_path = (ctx.obj or {}).get("config")
        checks = run_diagnostics(model, path=config_path, offline=offline)
    except ImportError as exc:  # openai (the [llm] extra) not installed
        typer.secho(
            "donkey doctor needs the [llm] extra for the probe client. Install it with:\n"
            '    pip install "donkey-kit[llm]"',
            fg="yellow",
            err=True,
        )
        raise typer.Exit(1) from exc
    except DonkeyError as exc:
        # A config/probe failure that escaped the taxonomy mapping: surface it
        # rather than crash with a traceback.
        typer.secho(str(exc), fg="red", err=True)
        raise typer.Exit(1) from exc

    if as_json:
        typer.echo(
            json.dumps(
                [
                    {
                        "name": c.name,
                        "level": c.level.value,
                        "detail": c.detail,
                        "remediation": c.remediation,
                    }
                    for c in checks
                ],
                indent=2,
            )
        )
    else:
        typer.echo(format_report(checks))

    if has_failure(checks):
        raise typer.Exit(1)
