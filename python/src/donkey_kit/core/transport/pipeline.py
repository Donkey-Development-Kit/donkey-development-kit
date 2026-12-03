"""The governed pipeline both clients share (BG §1.1, #728).

:class:`_GovernedPipeline` is the mixin under
:class:`~donkey_kit.core.transport.DonkeyAsyncClient` and
:class:`~donkey_kit.core.transport.DonkeyClient`. It holds the config, budget
and header names, stamps the per-send headers, runs the sans-IO retry decision
(:mod:`.policy`) with its log record, types a failed send, and settles the
final response: refusal, span attributes and substitution. Inside a
:func:`~donkey_kit.core.refusals.capture_refusals` block it also records each
send's typed outcome there (#969). The clients add
only what differs between them, which is how they wait and how they close.
Before #728 each client carried its own copy of all of this, and the two had
drifted.
"""

from __future__ import annotations

import logging
import ssl
from collections.abc import Mapping
from typing import TYPE_CHECKING, TypeAlias, TypedDict

import httpx

from ..budget import Budget
from ..config import DonkeyConfig
from ..errors import (
    AgentKilled,
    ConfigError,
    DonkeyError,
    GatewayUnavailable,
    ModelSubstituted,
    PolicyViolation,
    classify,
)
from ..reactions import RefusalHandlers
from ..refusals import capturing, record_outcome
from ..runledger import record_refusal
from ..telemetry import GenAiSpan
from .failures import _gateway_unavailable, _lifecycle_error
from .headers import (
    Origin,
    _apply_base_headers,
    _CheckedEndpoints,
    _request_correlation_id,
    _resolve_header_names,
    credential_headers,
    effective_cost_tags,
)
from .observe import _log_finish, _log_retry, _record_response, _ship_retry
from .policy import (
    Finish,
    Retry,
    RetryDecision,
    _mark_terminal,
    _request_model,
    _substitution_error,
    decide_retry,
    refusal,
)
from .unchecked_origin import _strip_governance_headers

if TYPE_CHECKING:
    from httpx._client import UseClientDefault
    from httpx._types import AuthTypes

__all__ = ["AsyncClientOptions", "ClientOptions", "SendOptions"]

_log = logging.getLogger(__name__)


#: One ``send()``'s ``(stream, auth, follow_redirects)``, reused by a re-send.
SendOptions: TypeAlias = "tuple[bool, AuthTypes | UseClientDefault | None, bool | UseClientDefault]"


class _CommonOptions(TypedDict, total=False):
    """The ``httpx`` constructor options a governed client passes through."""

    proxy: str | httpx.URL | httpx.Proxy
    verify: ssl.SSLContext | str | bool
    trust_env: bool
    limits: httpx.Limits
    base_url: str | httpx.URL
    headers: Mapping[str, str]
    follow_redirects: bool
    http2: bool


class AsyncClientOptions(_CommonOptions, total=False):
    """Extra ``httpx.AsyncClient`` options for a :class:`DonkeyAsyncClient`."""

    transport: httpx.AsyncBaseTransport
    mounts: Mapping[str, httpx.AsyncBaseTransport | None]


class ClientOptions(_CommonOptions, total=False):
    """Extra ``httpx.Client`` options for a :class:`DonkeyClient`."""

    transport: httpx.BaseTransport
    mounts: Mapping[str, httpx.BaseTransport | None]


class _GovernedPipeline(_CheckedEndpoints):
    """The IO-free halves of a governed send, shared by both clients."""

    _cfg: DonkeyConfig
    _budget: Budget | None
    _control_plane: bool
    _correlation_header: str
    _call_id_header: str
    _reactions: RefusalHandlers

    def _init_pipeline(
        self,
        cfg: DonkeyConfig,
        *,
        budget: Budget | None,
        control_plane: bool,
        origins: set[Origin] | None,
        reactions: RefusalHandlers | None = None,
    ) -> None:
        self._cfg = cfg
        # The ``donkey.on(...)`` handlers the ``_on_refusal`` hook runs (BG §2.1,
        # #208). A client built without them gets an empty set, so it reacts to
        # nothing: the control plane, and a standalone ``LLMClient``.
        self._reactions = reactions if reactions is not None else RefusalHandlers()
        self._control_plane = control_plane
        self._init_origins(
            cfg.control_plane_url if control_plane else cfg.llm_proxy_url,
            origins,
            credential_headers(cfg),
        )
        # The two correlation request-header NAMES, resolved once (config override
        # → UNVERIFIED placeholder). The one-time verification-discipline warning
        # for an un-overridden name fires here, at construction, not per request
        # (BG §1.1, #195).
        self._correlation_header, self._call_id_header = _resolve_header_names(cfg)
        # Optional in-band budget collaborator (BG §1.3, #185). When attached, the
        # response hook feeds it; when None the hook stays a byte-identical no-op,
        # so the control-plane token-fetch client tracks no budget.
        self._budget = budget

    def _stamp(self, request: httpx.Request) -> bool:
        """Stamp the per-send headers on every wire send, a redirect hop
        included, and report whether ``request`` may carry credentials. A request
        to an unchecked origin carries the correlation and call IDs only: its
        attribution, cost and cache headers are removed, not just its
        credentials (#1994)."""
        checked = self._guard(request)
        if not checked:
            _strip_governance_headers(self._cfg, request)
        _apply_base_headers(
            self._cfg,
            request,
            _request_correlation_id(request),
            correlation_header=self._correlation_header,
            ids_only=self._control_plane or not checked,
        )
        return checked

    def _decide(
        self,
        request: httpx.Request,
        response: httpx.Response,
        *,
        attempt: int,
        attempts: int,
        can_refresh: bool,
        gspan: GenAiSpan | None = None,
    ) -> RetryDecision:
        """The retry decision for one response, logged at DEBUG. A retry of a model
        call is also shipped as a log record joined to ``gspan`` (#1945)."""
        decision = decide_retry(
            self._cfg,
            request,
            response,
            attempt=attempt,
            attempts=attempts,
            can_refresh=can_refresh,
        )
        if isinstance(decision, Retry):
            _log_retry(request, response, attempt, attempts, decision)
            if gspan is not None:
                _ship_retry(
                    gspan,
                    request,
                    response,
                    attempt,
                    decision,
                    correlation_header=self._correlation_header,
                )
        elif isinstance(decision, Finish):
            _mark_terminal(response, decision)
            _log_finish(request, response, decision, attempts)
        return decision

    def _unreachable(self, request: httpx.Request, exc: httpx.TransportError) -> GatewayUnavailable:
        """A transport-level failure (DNS, refused, TLS, timeout) as the typed
        :class:`GatewayUnavailable`, carrying the ids already on the request (#379)."""
        typed = _gateway_unavailable(
            request,
            exc,
            correlation_header=self._correlation_header,
            call_id_header=self._call_id_header,
        )
        record_outcome(typed)
        return typed

    def _send_error(
        self, request: httpx.Request, exc: Exception, *, client_closed: bool
    ) -> GatewayUnavailable | ConfigError | None:
        """The typed error for a send that raised, or ``None`` to re-raise ``exc``.

        A transport-level failure never yields a response, so it is not retried
        (retries key off a status) and is not a governed refusal (#379). A closed
        client or event loop is a :class:`ConfigError` (#813)."""
        if isinstance(exc, httpx.TransportError):
            return self._unreachable(request, exc)
        if isinstance(exc, RuntimeError):
            typed = _lifecycle_error(
                request,
                exc,
                client_closed=client_closed,
                correlation_header=self._correlation_header,
                call_id_header=self._call_id_header,
            )
            if typed is not None:
                record_outcome(typed)
            return typed
        return None

    def _observe_kill(self, violation: PolicyViolation | None) -> bool:
        """Whether ``violation`` is the gateway's kill switch (BG §2.6, #220),
        handing it to the budget first so every ``pace()`` loop on it stops.
        Called once a send has settled and its span is closed. ``True`` means
        the client flushes spans next, so the kill's own span is exported
        before the agent exits; with telemetry off there are none to flush.
        The kill is never retried: :func:`~.policy.decide_retry` finishes on
        any 4xx, and ``_mark_terminal`` tells the provider SDK not to retry."""
        if not isinstance(violation, AgentKilled):
            return False
        if self._budget is not None:
            self._budget.observe_refusal(violation)
        return self._cfg.telemetry

    def _settle(
        self, request: httpx.Request, response: httpx.Response, gspan: GenAiSpan
    ) -> tuple[PolicyViolation | None, ModelSubstituted | None]:
        """Classify the final response once and record the span, after the
        response hook has fed the budget, so ``donkey.budget.remaining`` reflects
        the budget this response just fed (#185/#192). Returns the refusal for
        ``_on_refusal`` (#208) and the substitution to raise, if any (#309).
        Never raises: telemetry must not mask the caller's result."""
        try:
            violation = refusal(response)
        except Exception:  # noqa: BLE001 — classification must never break the request
            _log.debug("classifying the final response failed", exc_info=True)
            violation = None
        _record_response(
            gspan,
            request,
            response,
            self._budget,
            violation,
            correlation_header=self._correlation_header,
            cost_tags=effective_cost_tags(self._cfg),
        )
        substitution = _substitution_error(self._cfg, request, response)
        # The run ledger keeps every refusal on a model call, caught or not (#613).
        if _request_model(request) is not None:
            for outcome in (violation, substitution):
                if outcome is not None:
                    record_refusal(outcome)
        if capturing():
            _record_settled(response, substitution)
        return violation, substitution


def _record_settled(response: httpx.Response, substitution: ModelSubstituted | None) -> None:
    """Record a final response's typed outcome in the open refusal capture
    (#969): the substitution to raise, else the classified error of a non-2xx
    response, else ``None``, so a success clears an earlier failure in the same
    framework call. Never raises."""
    outcome: DonkeyError | None = substitution
    try:
        if outcome is None and response.status_code >= 400:
            outcome = classify(response)
    except Exception:  # noqa: BLE001 — classification must never break the request
        _log.debug("classifying the final response for the refusal capture failed", exc_info=True)
        return
    record_outcome(outcome)
