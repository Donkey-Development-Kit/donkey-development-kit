"""LastCall — the gateway's own metadata about the most recent governed model
call, read from the response (#362, BG §1.1).

On a refusal, :class:`~donkey_kit.core.errors.DonkeyError` already hands the
developer these ids (the upstream provider's ``request_id`` and the two
client-sent correlation/call ids). On a ``200`` the same information was thrown on the
floor: consumed internally by :class:`~donkey_kit.core.budget.Budget`, turned
into an OTel span attribute that needs a backend to read, or dropped. So
"which gateway instance served this, and what id do I quote in a ticket?" was
answerable after a failure and unanswerable after a success. This record closes
that asymmetry — one named container, populated on every governed model call
from the docs/verified-apis.md §3 response headers, reachable at ``donkey.last_call``.

**One container, defined once (#362).** #307 (cached/reasoning token counts) and
#309 (gateway routing + fallback) each sketched a *different* accessor for the
same single HTTP response (``donkey.budget.last_usage`` and
``donkey.last_routing``). Both add their fields to :class:`LastCall` rather than
inventing a parent — this module owns the container; those issues own their
field groups.

**Concurrency scope: contextvar, not instance (hazard #2).** ``Budget`` gets
away with instance-scoped last-write-wins state because a token window genuinely
is one shared resource — any recent observation is a valid observation. "The
last call" is not like that: under the parallel fan-out ``donkey.run()``
encourages, two concurrent calls race and an instance attribute would return
whichever landed last, which is *worse* than nothing because it looks
authoritative. So the record lives in a :class:`~contextvars.ContextVar`. A
framework-spawned ``asyncio`` task copies the current context at creation, so a
model call inside it sets *its own* task's record and never clobbers a sibling's
(and never leaks back to the parent that scattered the tasks). Each task reads
the call it actually made. This matches how ``core.telemetry`` already scopes the
correlation id. The one exception is a framework that spawns a task for a
*single* call, such as LangChain's ``ainvoke`` (#850). There the caller made the
call, so an adapter opens a :class:`LastCallBridge` for it: the record reaches
the caller, and nothing written after the call ends does.

**Three honest states (hazard #3).** A bare ``request_id is None`` is a lie of
omission on the adapters where the SDK does not own the transport (ADK ``model()``, CrewAI,
LlamaIndex, MS Agent Framework — see
:attr:`donkey_kit.integrations._base.Adapter.observes_last_call`).
A developer there would read ``None`` as "the gateway sent no id" when the truth
is the SDK never saw the response at all. So the record carries a
:class:`LastCallStatus`: ``OBSERVED`` (a governed response populated it),
``UNOBSERVED`` (no governed model call has returned in this context yet), and
``UNAVAILABLE`` (this surface structurally cannot be observed). The conformance
suite asserts the exemption rather than skipping it.

**The gateway correlation id is deliberately absent (hazard #1).** The response
``x-correlation-id`` is the gateway's own value; per #300 it is NOT confirmed to
be an echo of the id the client sent (the captured value is a dash-formatted
UUID, while ``new_correlation_id()`` returns un-dashed ``uuid4().hex``). Naming
it ``correlation_id`` here would collide with the run id on ``DonkeyError`` and
bake that ambiguity into the public API, so the field is not added until #300
lands and settles the semantics under an unambiguous name.

Every field traces to the docs/verified-apis.md §3 "Gateway identity on response" row
(``responses.success.headers.txt``), so this is a consumption task,
not a verification one: no ``_verify.Unverified(...)`` guard, no
``UnverifiedValueWarning``. Unparseable or absent headers leave a field ``None``
and never raise on the caller's request path (verification discipline).
"""

from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING

from ._response import ResponseLike
from ._verify import SEMANTIC_CACHE_SCORE_HEADER, SEMANTIC_CACHE_STATUS_HEADER
from ._wire import (
    AMZN_REQUEST_ID_HEADER,
    ANTHROPIC_REQUEST_ID_HEADER,
    APIM_REQUEST_ID_HEADER,
    DECORATOR_OPERATION_HEADER,
    LLM_MODEL_HEADER,
    LLM_PROVIDER_HEADER,
    REQUEST_ID_HEADER,
    ROUTING_FALLBACK_HEADER,
    ROUTING_TYPE_HEADER,
    SEMANTIC_ROUTING_SUCCESS_HEADER,
)

if TYPE_CHECKING:
    import httpx

__all__ = [
    "DECORATOR_OPERATION_HEADER",
    "LLM_MODEL_HEADER",
    "LLM_PROVIDER_HEADER",
    "REQUEST_ID_HEADER",
    "REQUEST_ID_HEADERS",
    "ROUTING_FALLBACK_HEADER",
    "ROUTING_TYPE_HEADER",
    "SEMANTIC_ROUTING_SUCCESS_HEADER",
    "UNOBSERVED",
    "LastCall",
    "LastCallBridge",
    "LastCallStatus",
    "current_last_call",
    "is_cache_hit",
    "is_fallback",
    "is_substitution",
    "observe_last_call",
    "observe_usage",
    "open_last_call_bridge",
    "parse_usage",
    "provider_vendor",
    "request_id",
    "routing_fallback",
    "semantic_cache",
    "semantic_routing",
    "unavailable",
    "usage_from_response",
    "usage_mapping",
]

# docs/verified-apis.md §3. The request
# id is the UPSTREAM PROVIDER's own id, passed through by the gateway unchanged —
# NOT a value the gateway mints, so the header NAME differs by provider and there
# is no single header that is present on every route (#542):
#   * ``x-request-id``     — OpenAI's own id (Azure OpenAI also sends it);
#   * ``x-amzn-requestid`` — Amazon Bedrock (which sends NO ``x-request-id``);
#   * ``apim-request-id``  — Azure OpenAI's APIM-side id;
#   * ``request-id``       — Anthropic's own id (``req_…``) on the native
#     ``Format=Anthropic`` ingress, which sends no ``x-request-id`` (#827).
# So it is resolved from an ordered fallback list, failing open to ``None`` when
# none is present (verification discipline). This is the id a provider's support
# team needs; the gateway-side join key is instead ``x-correlation-id`` (the id
# the client sent, echoed back — see ``core.telemetry``). It is the SAME value
# ``classify()`` surfaces as ``DonkeyError.request_id`` on a refusal, so the
# success and refusal paths report it on identical terms.
# ``x-envoy-decorator-operation`` encodes the API-instance id and environment id
# as ``api-instance-<instanceId>.<environmentId>.svc``.
REQUEST_ID_HEADERS: tuple[str, ...] = (
    REQUEST_ID_HEADER,
    AMZN_REQUEST_ID_HEADER,
    APIM_REQUEST_ID_HEADER,
    ANTHROPIC_REQUEST_ID_HEADER,
)

# docs/verified-apis.md §3 "Gateway identity on response"
# (``responses.success.headers.txt``). The gateway states what it did
# with the request: which provider/model actually served it, whether that was a
# routing FALLBACK (the "Enhanced Resilience for Intelligent Routing" failover),
# and the routing strategy. All four are consumed here on the success path
# (#309) — a substitution the developer did not choose is otherwise invisible.
# ``LLM_PROVIDER_HEADER`` is also the SOLE source of ``gen_ai.system`` on the
# span. The names are defined in ``core/_wire``.

# docs/verified-apis.md §3 semantic-routing row
# (``python/src/donkey_kit/simulator/_fixtures/anypoint/semantic_routing/``, #589/#590). A
# SEMANTIC-routing proxy (``routing_type == "Semantic"``) additionally states
# WHICH topic the prompt matched and how confident the match was, in a single
# prose header. The four routing headers above are emitted identically to
# model-based routing; this one is semantic-only (absent on a model-based proxy).
# The verified message format is:
#   Request successfully matched '<topic>' topic (Provider: <p>, Model: <m>). Score: <0.xx>.
# The topic and score are the entire point of semantic routing — they explain
# the routing decision that ``routing_type == "Semantic"`` alone leaves opaque
# (#590). Parsed for :attr:`LastCall.matched_topic` / :attr:`LastCall.routing_score`;
# the prose is tolerated with two independent patterns so a drift in the
# provider/model portion never loses the topic or the score (verification discipline).
# The name (``SEMANTIC_ROUTING_SUCCESS_HEADER``) is defined in ``core/_wire``.

# docs/verified-apis.md §2 "Semantic caching"
# (``python/tests/fixtures/anypoint/semantic_cache/``, #587/#588). A proxy fronted
# by the semantic-caching policy states its outcome on every response: the STATUS
# — one of ``hit`` / ``miss`` / ``bypass`` / ``no-store`` — and, on a ``hit``
# ONLY, the similarity SCORE (a four-dp string, e.g. ``0.9518``; absent on
# miss/bypass/no-store). A ``hit`` is a byte-identical verbatim replay with NO
# provider round-trip, so the status is also the SDK's zero-spend signal (there is
# no ``total_cost`` body field — #588). The header names are defined in
# ``core/_verify`` (the whole caching header contract has one home) and parsed
# onto :attr:`LastCall.cache_status` / :attr:`LastCall.cache_score`, each failing
# open to ``None`` on an absent/garbage value (verification discipline).
_CACHE_STATUSES = frozenset({"hit", "miss", "bypass", "no-store"})

# ``api-instance-90648222.00000000-0000-4000-8000-9be3001e93bf.svc`` → instance
# ``90648222`` + environment ``00000000-…`` (a UUID; it carries dashes but no
# dots, so a plain three-way split on ``.`` is unambiguous). An unrecognised
# shape matches nothing and yields ``(None, None)`` — never a guess (verification discipline).
_DECORATOR_RE = re.compile(r"^api-instance-(?P<instance>[^.]+)\.(?P<env>[^.]+)\.svc$")

# Two INDEPENDENT patterns over the verified ``x-llm-proxy-semantic-routing-success``
# prose (``Request successfully matched '<topic>' topic (Provider: <p>, Model:
# <m>). Score: <0.xx>.``). Parsing topic and score separately — rather than one
# rigid full-message regex — means a drift in the provider/model portion the SDK
# does not consume never costs us the topic or the score. Each fails open to
# ``None`` (verification discipline); the topic is the single-quoted value before
# ``topic``, the score the trailing float after ``Score:``.
_SEMANTIC_TOPIC_RE = re.compile(r"matched\s+'(?P<topic>[^']*)'\s+topic")
_SEMANTIC_SCORE_RE = re.compile(r"Score:\s*(?P<score>[0-9]*\.?[0-9]+)")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class LastCallStatus(str, Enum):
    """Why :class:`LastCall` fields are (or are not) populated — so a ``None``
    is never ambiguous between "the gateway said nothing" and "the SDK never saw
    the response" (hazard #3). ``str``-valued so it prints and logs cleanly."""

    #: A governed model response populated this record.
    OBSERVED = "observed"
    #: No governed model call has returned in this context yet (a cold read).
    UNOBSERVED = "unobserved"
    #: This adapter surface cannot be observed — the SDK does not own its
    #: transport (the framework builds its own client) or was handed only
    #: ``default_headers`` — so no response ever reaches the record here.
    #: Distinct from a mere cold read.
    UNAVAILABLE = "unavailable"


def _parse_decorator_operation(raw: str | None) -> tuple[str | None, str | None]:
    """``(api_instance_id, environment_id)`` from ``x-envoy-decorator-operation``,
    or ``(None, None)`` when the header is absent or not in the verified
    ``api-instance-<id>.<env>.svc`` shape. Never raises (verification discipline)."""
    if raw is None:
        return None, None
    m = _DECORATOR_RE.match(raw.strip())
    if m is None:
        return None, None
    return m["instance"], m["env"]


def _parse_fallback(raw: str | None) -> bool | None:
    """The routing-fallback flag from ``x-llm-proxy-routing-fallback``, or ``None``
    when the header is absent (a non-proxy / simulated response) or carries an
    unrecognised value. VERIFIED values are the literal strings ``"true"`` /
    ``"false"``; anything else is treated as unknown (``None``) rather than
    guessed, so a bare ``None`` never masquerades as a definitive ``False``
    (verification discipline)."""
    if raw is None:
        return None
    token = raw.strip().lower()
    if token == "true":
        return True
    if token == "false":
        return False
    return None


def _parse_semantic_routing(raw: str | None) -> tuple[str | None, float | None]:
    """``(matched_topic, routing_score)`` from ``x-llm-proxy-semantic-routing-success``,
    or ``(None, None)`` when the header is absent (a model-based / non-proxy /
    simulated response) or unparseable. Topic and score are matched independently
    so a partial format drift still recovers whichever it can; a score that is
    present but not a valid float yields ``None`` for the score alone. Never raises
    (verification discipline)."""
    if raw is None:
        return None, None
    topic_match = _SEMANTIC_TOPIC_RE.search(raw)
    topic = topic_match["topic"] if topic_match is not None else None
    score_match = _SEMANTIC_SCORE_RE.search(raw)
    score: float | None = None
    if score_match is not None:
        try:
            score = float(score_match["score"])
        except ValueError:  # matched digits that float() still rejects — stay None
            score = None
    return topic, score


def _parse_cache_status(raw: str | None) -> str | None:
    """The semantic-cache status from ``x-semantic-cache-status``, normalised to
    one of :data:`_CACHE_STATUSES` (``hit`` / ``miss`` / ``bypass`` / ``no-store``),
    or ``None`` when the header is absent (a non-cached / non-proxy / simulated
    response) or carries an unrecognised value. Matched case-insensitively on the
    trimmed token; an unknown value is treated as no signal rather than guessed
    (verification discipline). Never raises."""
    if raw is None:
        return None
    token = raw.strip().lower()
    return token if token in _CACHE_STATUSES else None


def _parse_cache_score(raw: str | None) -> float | None:
    """The similarity score from ``x-semantic-cache-score`` as a float, or ``None``
    when the header is absent (present on a ``hit`` only) or not a valid float.
    Never raises (verification discipline)."""
    if raw is None:
        return None
    try:
        return float(raw.strip())
    except ValueError:
        return None


def provider_vendor(provider: str | None) -> str | None:
    """The vendor in a provider header: ``mulesoft:openai`` → ``openai`` (#1405)."""
    return None if provider is None else provider.partition(":")[2] or provider


def is_substitution(
    requested_model: str | None, served_model: str | None, served_provider: str | None
) -> bool:
    """True iff the gateway served a different model than the one requested.

    The served model comes WITHOUT the ``provider/`` prefix (#586), so when the
    requested prefix (split on the FIRST ``/``) names the served vendor
    (:func:`provider_vendor`, case-insensitive) or no provider header came
    (``llm-gw-v2``, #1405), only the remainder is compared. A missing model is no
    claim. Shared by :attr:`LastCall.substituted` and ``on_model_substitution``."""
    if requested_model is None or served_model is None or requested_model == served_model:
        return False
    prefix, sep, model = requested_model.partition("/")
    if sep and prefix.lower() == (provider_vendor(served_provider) or prefix).lower():
        return model != served_model
    return True


def request_id(response: ResponseLike) -> str | None:
    """The upstream provider's request id for a response, resolved from the first
    present of :data:`REQUEST_ID_HEADERS` (``x-request-id``, then
    ``x-amzn-requestid``, then ``apim-request-id``, then Anthropic's
    ``request-id``), or ``None`` when the gateway passed none through (#542, #827).

    The gateway does not mint its own per-response id; it forwards the upstream
    provider's, and the header name differs by provider — Bedrock sends only
    ``x-amzn-requestid``, so a bare ``x-request-id`` read is ``None`` on those
    routes. This single resolver is shared by :meth:`LastCall.from_response` and
    :func:`donkey_kit.core.errors.classify` so the success and refusal paths agree.
    Never raises (verification discipline)."""
    for name in REQUEST_ID_HEADERS:
        if (value := response.headers.get(name)) is not None:
            return value
    return None


def routing_fallback(response: httpx.Response) -> bool | None:
    """The tri-state routing-fallback flag for a response: ``True`` / ``False``
    when the gateway stated it, ``None`` when the header is absent (non-proxy /
    simulated) or unrecognised. This is the value that lands on
    :attr:`LastCall.fallback` and the span, where ``False`` is a meaningful
    observation distinct from ``None``."""
    return _parse_fallback(response.headers.get(ROUTING_FALLBACK_HEADER))


def semantic_routing(response: httpx.Response) -> tuple[str | None, float | None]:
    """The ``(matched_topic, routing_score)`` a semantic-routing proxy stated for
    this response (``x-llm-proxy-semantic-routing-success``), or ``(None, None)``
    on a model-based / non-proxy / simulated response. These are the values that
    land on :attr:`LastCall.matched_topic` / :attr:`LastCall.routing_score` and the
    span. Shared by :meth:`LastCall.from_response` and ``core/transport/`` so the
    record and the span read the header identically (one definition, #590)."""
    return _parse_semantic_routing(response.headers.get(SEMANTIC_ROUTING_SUCCESS_HEADER))


def semantic_cache(response: httpx.Response) -> tuple[str | None, float | None]:
    """The ``(cache_status, cache_score)`` a semantic-caching proxy stated for this
    response (``x-semantic-cache-status`` / ``x-semantic-cache-score``), or
    ``(None, None)`` on a non-cached / non-proxy / simulated response. These are
    the values that land on :attr:`LastCall.cache_status` / :attr:`LastCall.cache_score`
    and the span. Shared by :meth:`LastCall.from_response` and ``core/transport/``
    so the record and the span read the headers identically (one definition, #587)."""
    return (
        _parse_cache_status(response.headers.get(SEMANTIC_CACHE_STATUS_HEADER)),
        _parse_cache_score(response.headers.get(SEMANTIC_CACHE_SCORE_HEADER)),
    )


def is_cache_hit(response: httpx.Response) -> bool:
    """True iff the gateway definitively marked this response as a semantic-cache
    ``hit`` (``x-semantic-cache-status: hit``). A hit is a verbatim replay with no
    provider round-trip, so :class:`~donkey_kit.core.budget.Budget` uses this to
    keep a hit from advancing the token-rate window — the zero-spend-on-hit signal
    derived from the status, since a hit carries no ``total_cost`` body field
    (#587/#588). An absent or unrecognised status is *not* a hit."""
    return _parse_cache_status(response.headers.get(SEMANTIC_CACHE_STATUS_HEADER)) == "hit"


def is_fallback(response: httpx.Response) -> bool:
    """True iff the gateway definitively marked this response as a routing
    FALLBACK. Used by the transport's retry predicate: a response the gateway
    already failed over must not be additionally retried by the SDK, or an outage
    the gateway handled gets a second recovery layer stacked on top (#309, #183).
    An absent or unrecognised header is *not* a fallback, so this definitive-
    ``True``-only reading is safe to gate a retry decision on."""
    return routing_fallback(response) is True


# --- per-call usage token counts (#307, BG §1.3) ----------------------------
# docs/verified-apis.md §3 (``responses.success.body.json``): the gateway returns
# token counts in the response BODY's ``usage`` object, not a header. So unlike
# the identity fields these are parsed from the parsed JSON body, and only for a
# buffered 2xx — a streaming body carries its
# usage in a terminal SSE event read later (filled by :func:`observe_usage`), and
# a refusal carries none. The six fields, and why cached/reasoning matter:
#   * ``cached_tokens`` — input tokens served from the prompt cache, typically
#     billed at a fraction of the normal rate;
#   * ``cache_write_tokens`` — input tokens written INTO the cache this call;
#   * ``reasoning_tokens`` — output tokens spent on reasoning the developer never
#     sees. A reasoning model can spend most of its output here, so reading only
#     ``total_tokens`` draws the wrong conclusion about both cost and latency.
# All three wire shapes are read so the raw client, the deep LangGraph adapter,
# any OpenAI-compatible call and a native Gemini call populate identically: the
# Responses API (``input_tokens`` + ``input_tokens_details``), Chat Completions
# (``prompt_tokens`` + ``prompt_tokens_details``), and Gemini's ``usageMetadata``
# (``promptTokenCount`` / ``candidatesTokenCount`` / ``totalTokenCount`` /
# ``cachedContentTokenCount`` / ``thoughtsTokenCount``; LIVE, #540/#691). Gemini's
# ``totalTokenCount`` already includes the thoughts, so it is taken as reported.
# Anthropic's Messages API (native ``Format=Anthropic`` ingress, #827) shares the
# Responses API's ``input_tokens`` / ``output_tokens`` keys but carries its cache
# counts flat, as ``cache_read_input_tokens`` / ``cache_creation_input_tokens``,
# and reports no total. Its ``input_tokens`` EXCLUDES both cache counts, while
# OpenAI's ``input_tokens`` / ``prompt_tokens`` includes ``cached_tokens``; every
# count is taken as reported, so a cost rollup across providers must add
# Anthropic's cache counts back in to compare like with like.
_USAGE_FIELDS = (
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "cached_tokens",
    "cache_write_tokens",
    "reasoning_tokens",
)


def _first_int(mapping: dict[str, object], *keys: str) -> int | None:
    """The first key present as an ``int`` (``bool`` excluded — it subclasses
    ``int``), else ``None``. Absent/garbage is ``None``, never ``0`` (verification discipline)."""
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def _usage_details(usage: dict[str, object], *keys: str) -> dict[str, object]:
    """The first present nested ``*_tokens_details`` sub-object as a dict, else an
    empty dict — so a missing details block reads as "no cached/reasoning signal"
    rather than raising."""
    for key in keys:
        details = usage.get(key)
        if isinstance(details, dict):
            return details
    return {}


def parse_usage(usage: object) -> dict[str, int | None]:
    """The six token counts from a ``usage`` mapping, as a ``{field: int | None}``
    dict keyed by :data:`_USAGE_FIELDS`.

    Handles the Responses API (``input_tokens`` / ``input_tokens_details`` /
    ``output_tokens_details``), Chat Completions (``prompt_tokens`` /
    ``prompt_tokens_details`` / ``completion_tokens_details``), Gemini
    ``usageMetadata`` (flat camelCase counts) and Anthropic Messages (flat
    ``cache_read_input_tokens`` / ``cache_creation_input_tokens``) shapes. A non-dict
    ``usage`` (absent, ``None``, wrong type) yields all-``None`` — an absent count
    is ``None``, never ``0`` (the same honesty rule ``Budget`` applies to an
    unobserved window). Never raises (verification discipline)."""
    if not isinstance(usage, dict):
        return {
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "cached_tokens": None,
            "cache_write_tokens": None,
            "reasoning_tokens": None,
        }
    input_details = _usage_details(usage, "input_tokens_details", "prompt_tokens_details")
    output_details = _usage_details(usage, "output_tokens_details", "completion_tokens_details")
    cached = _first_int(input_details, "cached_tokens")
    cache_write = _first_int(input_details, "cache_write_tokens")
    reasoning = _first_int(output_details, "reasoning_tokens")
    return {
        "input_tokens": _first_int(usage, "input_tokens", "prompt_tokens", "promptTokenCount"),
        "output_tokens": _first_int(
            usage, "output_tokens", "completion_tokens", "candidatesTokenCount"
        ),
        "total_tokens": _first_int(usage, "total_tokens", "totalTokenCount"),
        "cached_tokens": cached
        if cached is not None
        else _first_int(usage, "cachedContentTokenCount", "cache_read_input_tokens"),
        "cache_write_tokens": cache_write
        if cache_write is not None
        else _first_int(usage, "cache_creation_input_tokens"),
        "reasoning_tokens": reasoning
        if reasoning is not None
        else _first_int(usage, "thoughtsTokenCount"),
    }


def _body_usage(body: dict[str, object]) -> object:
    """A response body's usage object: OpenAI's ``usage``, else Gemini's
    ``usageMetadata``."""
    usage = body.get("usage")
    return usage if usage is not None else body.get("usageMetadata")


def usage_mapping(obj: object) -> dict[str, object] | None:
    """The ``usage`` mapping from a parsed SSE ``data:`` object, or ``None``.

    Handles Chat Completions (top-level ``usage``), the Responses API (``usage``
    nested under ``response``, as the terminal ``response.completed`` event
    carries it), Gemini (top-level ``usageMetadata`` on each chunk) and Anthropic
    Messages (``usage`` nested under ``message`` on ``message_start`` — the only
    event carrying ``input_tokens`` — then top-level on ``message_delta``, #827).
    Feeds the streaming scanner, which then :func:`parse_usage` it."""
    if not isinstance(obj, dict):
        return None
    usage = _body_usage(obj)
    for key in ("response", "message"):
        if isinstance(usage, dict):
            break
        nested = obj.get(key)
        usage = nested.get("usage") if isinstance(nested, dict) else None
    return usage if isinstance(usage, dict) else None


def usage_from_response(response: httpx.Response) -> dict[str, int | None]:
    """The six usage counts from a buffered 2xx JSON body's ``usage`` object, or
    all-``None`` when the response is non-2xx, streaming/unread, non-JSON, or
    carries no ``usage``. Never raises on the caller's request path (verification discipline) — a
    streaming body's ``.json()`` raises ``ResponseNotRead``, which is caught and
    treated as "no usage here" (it arrives later via :func:`observe_usage`)."""
    if response.status_code // 100 != 2:
        return parse_usage(None)
    try:
        body = response.json()
    except Exception:  # noqa: BLE001 — streaming/unread/invalid body: no usage
        return parse_usage(None)
    if not isinstance(body, dict):
        return parse_usage(None)
    return parse_usage(_body_usage(body))


@dataclass(frozen=True)
class LastCall:
    """What the gateway said about the most recent governed model call
    (docs/verified-apis.md §3, #362).

    Reached at ``donkey.last_call``. Immutable: each governed response replaces
    the context's record wholesale rather than mutating in place, so a reader
    always sees one internally-consistent call. The gateway-identity fields land
    here now; #307 (usage tokens) and #309 (routing/fallback) add theirs to this
    same type.
    """

    status: LastCallStatus
    #: The upstream provider's own request id, passed through by the gateway
    #: (``x-request-id`` / ``x-amzn-requestid`` / ``apim-request-id`` /
    #: ``request-id``, #542, #827) —
    #: quote it to the provider's support team. ``None`` when the gateway forwarded
    #: none. Mirrors :attr:`DonkeyError.request_id` on the refusal path; the
    #: gateway-side join key is instead the run ``correlation_id``.
    request_id: str | None = None
    #: The API Manager instance id that served the call (from the decorator op).
    api_instance_id: str | None = None
    #: The environment id that served the call (from the decorator op).
    environment_id: str | None = None
    #: When the record was observed (freshness), UTC. ``None`` unless OBSERVED.
    observed_at: datetime | None = None
    #: For UNAVAILABLE, the adapter surface(s) that cannot observe; else ``None``.
    surface: str | None = None
    # --- gateway routing & fallback (docs/verified-apis.md §3, #309) -------
    #: The model the caller ASKED for (from the request body). The reference
    #: point for :attr:`substituted`; ``None`` when the request carried none.
    requested_model: str | None = None
    #: The provider the gateway actually routed to (``x-llm-proxy-llm-provider``).
    served_provider: str | None = None
    #: The model the gateway actually served (``x-llm-proxy-llm-model``). After a
    #: routing fallback this may differ from :attr:`requested_model`.
    served_model: str | None = None
    #: The routing strategy the gateway applied (``x-llm-proxy-routing-type``,
    #: e.g. ``"ModelBased"``).
    routing_type: str | None = None
    #: Whether the gateway performed a routing FALLBACK. ``None`` when the header
    #: is absent (non-proxy / simulated response) — distinct from a definitive
    #: ``False`` ("no fallback occurred").
    fallback: bool | None = None
    #: On a SEMANTIC-routing proxy, the topic the prompt matched (from
    #: ``x-llm-proxy-semantic-routing-success``, #590). ``None`` on a model-based
    #: proxy (the header is semantic-only) or when the message did not parse.
    matched_topic: str | None = None
    #: On a SEMANTIC-routing proxy, the similarity score of the matched topic
    #: (a bare ``0.xx`` float). ``None`` on a model-based proxy or when the score
    #: did not parse — never guessed.
    routing_score: float | None = None
    # --- per-call usage token counts (#307), from the response BODY's ``usage``.
    # ``None`` (never ``0``) when unobserved or absent; on a stream they land once
    # the terminal SSE event is scanned (:func:`observe_usage`), not at record time.
    #: Prompt/input tokens billed for this call. As the provider reports it:
    #: OpenAI's count includes ``cached_tokens``, Anthropic's excludes both
    #: ``cached_tokens`` and ``cache_write_tokens`` (#827).
    input_tokens: int | None = None
    #: Completion/output tokens produced by this call (includes ``reasoning_tokens``).
    output_tokens: int | None = None
    #: Total tokens the gateway attributed to this call.
    total_tokens: int | None = None
    #: Input tokens served from the prompt cache (billed at the cached rate).
    cached_tokens: int | None = None
    #: Input tokens written into the prompt cache this call.
    cache_write_tokens: int | None = None
    #: Output tokens spent on model reasoning the developer never sees.
    reasoning_tokens: int | None = None
    # --- semantic-cache outcome (docs/verified-apis.md §2, #587) ------------
    #: What the gateway's semantic-caching policy did with this request
    #: (``x-semantic-cache-status``): ``"hit"`` / ``"miss"`` / ``"bypass"`` /
    #: ``"no-store"``. ``None`` on a proxy with no caching policy (the header is
    #: absent) or a simulated response — distinct from any of the four states.
    cache_status: str | None = None
    #: On a cache ``hit``, the similarity score of the matched entry
    #: (``x-semantic-cache-score``, a float). ``None`` on miss/bypass/no-store
    #: (the header is hit-only) or when the score did not parse — never guessed.
    cache_score: float | None = None

    @property
    def observed(self) -> bool:
        """True iff a governed response actually populated this record."""
        return self.status is LastCallStatus.OBSERVED

    @property
    def substituted(self) -> bool:
        """True iff the gateway served a *different* model than the one requested
        — a silent model substitution the developer's cost model, token
        assumptions and evaluation are otherwise blind to (#309). Requires both
        the requested and served model to be known; a missing either side is not
        a substitution claim. A ``provider/`` prefix naming :attr:`served_provider`
        is not a difference — see :func:`is_substitution` (#586)."""
        return is_substitution(self.requested_model, self.served_model, self.served_provider)

    @property
    def cache_hit(self) -> bool:
        """True iff the gateway served this call from its semantic cache
        (:attr:`cache_status` == ``"hit"``) — a verbatim replay with no provider
        round-trip. The zero-spend read a cost rollup uses to exclude a hit's
        replayed ``usage`` from fresh spend (#587). ``False`` for every other
        status and for an unobserved / non-cached response."""
        return self.cache_status == "hit"

    @property
    def available(self) -> bool:
        """False only when the current surface structurally cannot be observed
        (the framework owns the transport, or the adapter gets only
        ``default_headers``); a plain cold read is still ``available`` — it just
        has not observed anything yet."""
        return self.status is not LastCallStatus.UNAVAILABLE

    @classmethod
    def from_response(
        cls,
        response: httpx.Response,
        *,
        requested_model: str | None = None,
        now: datetime | None = None,
    ) -> LastCall:
        """Build an ``OBSERVED`` record from a governed response's docs/verified-apis.md §3 headers.

        Always ``OBSERVED`` — the SDK saw a response — even if the gateway
        carried no identity headers (each field then stays ``None``): "we saw the
        response, it said nothing" is a true and different statement from "we
        never saw a response". ``requested_model`` is the model the caller sent
        (the transport reads it from the request body); it is the reference point
        for :attr:`substituted`. ``now`` is injectable for tests."""
        api_instance_id, environment_id = _parse_decorator_operation(
            response.headers.get(DECORATOR_OPERATION_HEADER)
        )
        usage = usage_from_response(response)
        matched_topic, routing_score = _parse_semantic_routing(
            response.headers.get(SEMANTIC_ROUTING_SUCCESS_HEADER)
        )
        cache_status = _parse_cache_status(response.headers.get(SEMANTIC_CACHE_STATUS_HEADER))
        cache_score = _parse_cache_score(response.headers.get(SEMANTIC_CACHE_SCORE_HEADER))
        return cls(
            status=LastCallStatus.OBSERVED,
            request_id=request_id(response),
            api_instance_id=api_instance_id,
            environment_id=environment_id,
            observed_at=now if now is not None else _utcnow(),
            requested_model=requested_model,
            served_provider=response.headers.get(LLM_PROVIDER_HEADER),
            served_model=response.headers.get(LLM_MODEL_HEADER),
            routing_type=response.headers.get(ROUTING_TYPE_HEADER),
            fallback=_parse_fallback(response.headers.get(ROUTING_FALLBACK_HEADER)),
            matched_topic=matched_topic,
            routing_score=routing_score,
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
            total_tokens=usage["total_tokens"],
            cached_tokens=usage["cached_tokens"],
            cache_write_tokens=usage["cache_write_tokens"],
            reasoning_tokens=usage["reasoning_tokens"],
            cache_status=cache_status,
            cache_score=cache_score,
        )


# The cold-read value: no governed model call has returned in this context yet.
# A single frozen instance is safe to share — it is immutable and carries no
# per-call state.
UNOBSERVED = LastCall(status=LastCallStatus.UNOBSERVED)


def unavailable(surface: str) -> LastCall:
    """The record for a surface that structurally cannot be observed — names the
    adapter(s) so ``donkey.last_call`` reads "not available on this surface"
    instead of an indistinguishable bare ``None`` (hazard #3)."""
    return LastCall(status=LastCallStatus.UNAVAILABLE, surface=surface)


class LastCallBridge:
    """Carries one logical model call's record back to the context that started
    it, across a task the framework spawns for that call (#850).

    LangChain's ``BaseChatModel.agenerate`` runs the request inside
    ``asyncio.gather``, so the transport records into a *copy* of the caller's
    context and ``donkey.last_call`` stays a cold read. An adapter that sees the
    call start in the caller's context opens a bridge there with
    :func:`open_last_call_bridge`. The spawned task inherits it, and the
    transport records through it, so the caller and the task read the same
    record.

    It is closed when the call ends, so a task the caller spawns *later* (which
    also inherits the bridge) can never write through it. That keeps the
    hazard #2 rule: a fan-out never leaks a sibling's record back to the parent.
    One bridge serves one call; an adapter must not open one for a batch whose
    requests run side by side.
    """

    __slots__ = ("record", "_open")

    def __init__(self, record: LastCall | None) -> None:
        #: The newest record for this context. Starts as the record the context
        #: held before the call, so a read mid-call is not a false cold read.
        self.record = record
        self._open = True

    def close(self) -> None:
        """Stop accepting records. Idempotent."""
        self._open = False


# Contextvar-scoped, never instance-scoped (hazard #2): the record for the call
# made in *this* context. Set by the transport's ``_on_response`` on every
# governed model response; read by ``donkey.last_call``. ``None`` means no call
# has been observed in this context — a cold read, surfaced as :data:`UNOBSERVED`.
# It holds a :class:`LastCallBridge` instead while a bridged call is in flight
# (or until the next record is observed in this context).
_last_call: ContextVar[LastCall | LastCallBridge | None] = ContextVar(
    "donkey_last_call", default=None
)


def current_last_call() -> LastCall | None:
    """The record observed in this context, or ``None`` for a cold read. The
    ``donkey.last_call`` accessor turns a ``None`` into :data:`UNOBSERVED` or an
    :func:`unavailable` record depending on which adapters have been used."""
    current = _last_call.get()
    return current.record if isinstance(current, LastCallBridge) else current


def open_last_call_bridge() -> LastCallBridge:
    """Open a :class:`LastCallBridge` in this context and return it. Call this in
    the caller's own context, before the framework spawns the call's task, and
    :meth:`~LastCallBridge.close` it when the call ends."""
    bridge = LastCallBridge(current_last_call())
    _last_call.set(bridge)
    return bridge


def _record(record: LastCall) -> None:
    """Make ``record`` this context's last call. While the context holds an open
    bridge, write through it, so a later usage merge in the same task reaches the
    caller too. A closed bridge is replaced by the plain record."""
    current = _last_call.get()
    # Same-module collaborator: the bridge's open flag is this module's own state.
    if isinstance(current, LastCallBridge) and current._open:  # noqa: SLF001
        current.record = record
    else:
        _last_call.set(record)


def observe_last_call(
    response: httpx.Response,
    *,
    requested_model: str | None = None,
    now: datetime | None = None,
) -> LastCall:
    """Record the gateway identity, routing and fallback from a governed model
    response into this context (BG §1.1, #362/#309). Called from the transport's
    ``_on_response`` beside :meth:`Budget.observe`, which passes the requested
    model it already parsed from the request body. Returns the record it set, for
    tests. ``now`` is injectable; production uses the wall clock (UTC)."""
    record = LastCall.from_response(response, requested_model=requested_model, now=now)
    _record(record)
    return record


def observe_usage(
    counts: dict[str, int | None], *, call: LastCall | None = None
) -> LastCall | None:
    """Merge streamed usage token counts into this context's record once the
    terminal SSE event has been scanned (#307).

    A streamed response has no usage at :func:`observe_last_call` time — it lands
    in a terminal event the caller reads later — so the transport's stream wrapper
    calls this on finalize. It only fills the usage fields (identity stays as the
    ``OBSERVED`` record already set in this context) and only for a value actually
    seen, so a partial terminal event never overwrites a known count with ``None``.
    A no-op — returning ``None`` — when there is no ``OBSERVED`` record to merge
    into (the transport always sets one before the stream is consumed).

    ``call`` is the record the stream's own response produced. With two streams open
    in one context the context holds whichever was observed last, so the wrapper
    passes its own: the counts are merged into it, and the context is only moved
    to the merged record while it still holds ``call`` (#2254)."""
    held = current_last_call()
    current = call if call is not None else held
    if current is None or current.status is not LastCallStatus.OBSERVED:
        return None

    # Only fill a field the terminal event actually carried; fall back to the
    # value already on the record so a partial event never nulls a known count.
    # Explicit per-field (not ``**counts``) keeps mypy --strict happy: replace()
    # can't type-check a splatted str-keyed dict against the frozen fields.
    def _pick(field: str, existing: int | None) -> int | None:
        value = counts.get(field)
        return value if value is not None else existing

    merged = replace(
        current,
        input_tokens=_pick("input_tokens", current.input_tokens),
        output_tokens=_pick("output_tokens", current.output_tokens),
        total_tokens=_pick("total_tokens", current.total_tokens),
        cached_tokens=_pick("cached_tokens", current.cached_tokens),
        cache_write_tokens=_pick("cache_write_tokens", current.cache_write_tokens),
        reasoning_tokens=_pick("reasoning_tokens", current.reasoning_tokens),
    )
    if call is None or held is call:
        _record(merged)
    return merged
