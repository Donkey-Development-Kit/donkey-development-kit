"""errors.classify behaviour (BG §1.2). Policy rejections must be terminal."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from donkey_kit.core.errors import (
    AgentKilled,
    AuthError,
    ContentSafetyBlocked,
    DonkeyError,
    GatewayUnavailable,
    ModelNotRoutable,
    PIIDetected,
    PolicyViolation,
    PromptInjectionBlocked,
    RequestRateLimitExceeded,
    TokenBudgetExceeded,
    UpstreamModelError,
    UpstreamRequestError,
    classify,
    gateway_unavailable,
    parse_retry_after,
)
from donkey_kit.core.step_up import GatewayApprovalDenied, GatewayApprovalPending
from donkey_kit.core.telemetry import policy_type_slug
from donkey_kit.core.transport import CALL_ID_HEADER, CORRELATION_HEADER
from donkey_kit.simulator import fixtures as fx


def _resp(status: int, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, headers=headers or {}, request=httpx.Request("POST", "https://x"))


def test_401_is_auth_error() -> None:
    assert isinstance(classify(_resp(401)), AuthError)


def test_auth_error_uses_data_plane_default_unless_overridden() -> None:
    default = AuthError("boom")
    control_plane = AuthError("boom", remediation="check the connected app")

    assert default.remediation is AuthError.remediation
    assert "DONKEY_LLM_PROXY_CLIENT_ID" in default.remediation
    assert control_plane.remediation == "check the connected app"
    assert AuthError.connected_app_remediation.strip()
    assert AuthError.provider_chain_remediation.strip()


def test_generic_4xx_is_terminal_policy_violation() -> None:
    err = classify(_resp(400))
    assert isinstance(err, PolicyViolation)
    assert err.remediation  # required, non-empty (BG §1.2)


def test_429_is_token_budget_with_retry_after() -> None:
    err = classify(_resp(429, {"retry-after": "42"}))
    assert isinstance(err, TokenBudgetExceeded)
    assert err.retry_after == 42.0


@pytest.mark.parametrize(
    "headers",
    [{"retry-after": "-1"}, {"x-token-reset": "-5000"}],
    ids=["retry-after", "x-token-reset"],
)
def test_negative_retry_after_is_floored_at_zero(headers: dict[str, str]) -> None:
    """#815: classify() shares the transport's Retry-After parser (the #286
    floor), so a raised error never advertises a negative wait."""
    err = classify(_resp(429, headers))
    assert isinstance(err, TokenBudgetExceeded)
    assert err.retry_after == 0.0


@pytest.mark.parametrize("value", ["inf", "-inf", "nan", "1e400"])
@pytest.mark.parametrize("header", ["retry-after", "x-token-reset"])
def test_a_non_finite_retry_after_is_none(header: str, value: str) -> None:
    err = classify(_resp(429, {header: value}))
    assert isinstance(err, TokenBudgetExceeded)
    assert err.retry_after is None


@pytest.mark.parametrize("value", ["inf", "-inf", "nan", "1e400"])
def test_parse_retry_after_refuses_a_non_finite_value(value: str) -> None:
    assert parse_retry_after(value) is None


def _fixture_response(shape: str) -> httpx.Response:
    f = fx.load(shape)
    return httpx.Response(
        f.status, headers=f.headers, content=f.body, request=httpx.Request("POST", "https://x")
    )


def test_live_request_rate_limit_429_is_its_own_type() -> None:
    """#974: the stock rate-limiting policy's 429 (captured live) is a
    RequestRateLimitExceeded, with retry_after from the ms x-ratelimit-reset."""
    err = classify(_fixture_response("request-rate-limit"))
    assert isinstance(err, RequestRateLimitExceeded)
    assert not isinstance(err, TokenBudgetExceeded)
    assert err.policy == "request-rate-limit"
    reset_ms = int(fx.load("request-rate-limit").headers["x-ratelimit-reset"])
    assert err.retry_after == pytest.approx(reset_ms / 1000)


def test_live_token_rate_limit_429_is_still_token_budget() -> None:
    assert isinstance(classify(_fixture_response("token-rate-limit")), TokenBudgetExceeded)


def test_a_429_with_both_trios_is_token_budget() -> None:
    """The token trio is the token policy's signature: when both policies'
    headers are present, the token rule wins (it is the existing contract)."""
    err = classify(
        _resp(
            429,
            {
                "x-token-limit": "1000",
                "x-token-remaining": "0",
                "x-ratelimit-limit": "3",
                "x-ratelimit-remaining": "2",
            },
        )
    )
    assert isinstance(err, TokenBudgetExceeded)


@pytest.mark.parametrize(
    "headers",
    [
        {"x-ratelimit-limit": "3"},
        {"x-ratelimit-limit-requests": "250", "x-ratelimit-remaining-requests": "0"},
    ],
    ids=["limit-only", "upstream-suffixed"],
)
def test_a_429_without_the_gateway_request_pair_stays_token_budget(
    headers: dict[str, str],
) -> None:
    assert isinstance(classify(_resp(429, headers)), TokenBudgetExceeded)


def test_request_rate_limit_retry_after_prefers_retry_after_header() -> None:
    err = classify(
        _resp(
            429,
            {
                "retry-after": "7",
                "x-ratelimit-limit": "3",
                "x-ratelimit-remaining": "0",
                "x-ratelimit-reset": "40000",
            },
        )
    )
    assert isinstance(err, RequestRateLimitExceeded)
    assert err.retry_after == 7.0


def test_request_rate_limit_without_reset_has_no_retry_after() -> None:
    err = classify(_resp(429, {"x-ratelimit-limit": "3", "x-ratelimit-remaining": "0"}))
    assert isinstance(err, RequestRateLimitExceeded)
    assert err.retry_after is None


def test_request_rate_limit_is_terminal() -> None:
    err = classify(_fixture_response("request-rate-limit"))
    assert isinstance(err, PolicyViolation)
    assert err.remediation.strip()


def test_injection_protection_header_is_prompt_injection_blocked() -> None:
    """#181 row 3: a 400 carrying ``x-injection-protection: blocked`` is the
    injection-protection policy refusal, wired to the (previously dead)
    PromptInjectionBlocked exception with a required, non-empty remediation."""
    err = classify(_resp(400, {"x-injection-protection": "blocked"}))
    assert isinstance(err, PromptInjectionBlocked)
    assert err.policy == "prompt-injection-protection"
    assert err.remediation  # required, non-empty (BG §1.2)


def test_400_without_injection_header_is_not_prompt_injection() -> None:
    """#181 AC (a): the header — not the status — is the discriminator. An
    ordinary malformed 400 with no ``x-injection-protection`` header must stay
    an ordinary refusal, never PromptInjectionBlocked."""
    err = classify(_resp(400))
    assert not isinstance(err, PromptInjectionBlocked)
    assert isinstance(err, PolicyViolation)


def _json_resp(status: int, body: dict, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(
        status, headers=headers or {}, json=body, request=httpx.Request("POST", "https://x")
    )


def test_regex_prompt_guard_403_is_prompt_injection_not_auth() -> None:
    """#289: a 403 with a top-level ``matched_patterns`` list is a Regex Prompt
    Guard block, typed BEFORE the 401/403 → auth rule so it is not mis-typed as
    an auth failure."""
    err = classify(_json_resp(403, {"error": "blocked", "matched_patterns": ["pii-ssn"]}))
    assert isinstance(err, PromptInjectionBlocked)
    assert not isinstance(err, AuthError)
    assert err.policy == "regex-prompt-guard"
    assert err.remediation  # required, non-empty


_V2_GUARD_MESSAGE = "The request was blocked by a content policy."


def test_llm_v2_prompt_guard_openai_403_is_prompt_injection_not_auth() -> None:
    """#2382, live-captured #2383: the LLM Gateway v2 Prompt Guard's OpenAI-format block,
    ``403`` + a flat-string ``error`` + ``code == "prompt_blocked"``, typed BEFORE the auth
    rule. The body never names the matched rule."""
    err = classify(_json_resp(403, {"code": "prompt_blocked", "error": _V2_GUARD_MESSAGE}))
    assert isinstance(err, PromptInjectionBlocked)
    assert not isinstance(err, AuthError)
    assert err.policy == "llm-v2-prompt-guard"
    assert err.owasp == "LLM01"
    assert "matched" in err.remediation
    assert "policy source" not in err.remediation


def test_llm_v2_prompt_guard_anthropic_403_is_prompt_injection() -> None:
    """#2383 (live): the Anthropic rendering is a nested ``permission_error`` carrying the fixed
    message, told from any other permission error by that message alone (no header)."""
    err = classify(
        _json_resp(
            403,
            {"type": "error", "error": {"type": "permission_error", "message": _V2_GUARD_MESSAGE}},
        )
    )
    assert isinstance(err, PromptInjectionBlocked)
    assert err.policy == "llm-v2-prompt-guard"


def test_llm_v2_prompt_guard_gemini_403_is_prompt_injection() -> None:
    """#2383 (live): the Gemini rendering is a nested ``PERMISSION_DENIED`` carrying the fixed
    message."""
    err = classify(
        _json_resp(
            403,
            {"error": {"code": 403, "message": _V2_GUARD_MESSAGE, "status": "PERMISSION_DENIED"}},
        )
    )
    assert isinstance(err, PromptInjectionBlocked)
    assert err.policy == "llm-v2-prompt-guard"


@pytest.mark.parametrize(
    "body",
    [
        # Another permission error: same type, a different message. Not this policy's.
        {"type": "error", "error": {"type": "permission_error", "message": "Forbidden."}},
        {"error": {"code": 403, "message": "Forbidden.", "status": "PERMISSION_DENIED"}},
        # The code alone on a nested envelope, or the message alone on a flat one, is not the shape.
        {"error": {"code": "prompt_blocked", "message": _V2_GUARD_MESSAGE}},
        {"error": _V2_GUARD_MESSAGE},
    ],
)
def test_llm_v2_prompt_guard_does_not_claim_other_403s(body: dict[str, Any]) -> None:
    assert not (
        isinstance(err := classify(_json_resp(403, body)), PromptInjectionBlocked)
        and err.policy == "llm-v2-prompt-guard"
    )


_V2_UNEVALUABLE = "The request could not be evaluated by the content policy."


@pytest.mark.parametrize(
    "body",
    [
        # The three live-captured renderings (#2383), byte-for-byte apart from key order.
        {"code": "guard_unavailable", "error": _V2_UNEVALUABLE},
        {"error": {"message": _V2_UNEVALUABLE, "type": "api_error"}, "type": "error"},
        {"error": {"code": 503, "message": _V2_UNEVALUABLE, "status": "UNAVAILABLE"}},
    ],
)
@pytest.mark.parametrize("headers", [{}, {"x-should-retry": "false"}])
def test_llm_v2_prompt_guard_fail_closed_503_stays_upstream_model_error(
    body: dict[str, Any], headers: dict[str, str]
) -> None:
    """#2382, live-captured #2383: ``guard_unavailable`` is the retryable 5xx, as every other
    guardrail's fail-closed 503 is. A failed evaluation is not a block. The gateway adds
    ``x-should-retry: false`` when the classifier is unreachable, not when a rule names a
    missing classifier; the typed error is the same either way."""
    err = classify(_json_resp(503, body, headers))
    assert type(err) is UpstreamModelError


def test_a_403_with_the_fixed_message_but_a_5xx_status_is_not_a_block() -> None:
    err = classify(_json_resp(503, {"error": _V2_GUARD_MESSAGE, "code": "prompt_blocked"}))
    assert type(err) is UpstreamModelError


def test_content_safety_403_header_is_content_safety_not_auth() -> None:
    """#289: a 403 carrying a vendor ``...-action: reject`` header is a
    content-safety block, keyed on the header (so a body-less Bedrock reject is
    caught) and typed BEFORE the 401/403 → auth rule."""
    err = classify(
        _resp(
            403,
            {
                "x-llm-proxy-bedrock-guardrail-action": "reject",
                "x-llm-proxy-bedrock-guardrail-reason": "denied_topic, pii",
            },
        )
    )
    assert isinstance(err, ContentSafetyBlocked)
    assert not isinstance(err, AuthError)
    assert err.policy == "content-safety"
    assert err.categories == ["denied_topic", "pii"]  # parsed from the reason header
    assert err.remediation  # required, non-empty


def test_content_safety_action_allow_is_not_content_safety_blocked() -> None:
    """The vendor header only discriminates on ``reject``; an ``allow`` verdict on
    a 403 is not a moderation block (#289). Nor is it auth: the header-less 403
    carries no ``www-authenticate`` challenge, so it is an unrecognised gateway
    policy refusal surfaced honestly as a generic PolicyViolation, not mis-typed
    as AuthError (#184)."""
    err = classify(_resp(403, {"x-llm-proxy-azure-content-safety-action": "allow"}))
    assert not isinstance(err, ContentSafetyBlocked)
    assert not isinstance(err, AuthError)
    assert isinstance(err, PolicyViolation)
    assert "shape unconfirmed" in str(err)


def test_model_armor_response_phase_403_is_content_safety_blocked() -> None:
    """#1178: a response-phase Model Armor block keeps the upstream's headers
    (``x-gemini-*``, ``vary``) beside the vendor pair; the vendor header still
    types it."""
    err = classify(
        _json_resp(
            403,
            {"error": "Content blocked by Google Model Armor", "categories": ["malicious_uri"]},
            {
                "x-gemini-service-tier": "standard",
                "vary": "X-Origin,Referer,Origin,Accept-Encoding",
                "x-llm-proxy-model-armor-action": "reject",
                "x-llm-proxy-model-armor-phase": "response",
                "x-llm-proxy-model-armor-reason": "malicious_uri",
            },
        )
    )
    assert isinstance(err, ContentSafetyBlocked)
    assert err.categories == ["malicious_uri"]
    assert "Google Model Armor" in str(err)


@pytest.mark.parametrize(
    ("prefix", "reason"),
    [
        ("model-armor", "timeout"),
        ("azure-content-safety", "service_unavailable"),
        ("bedrock-guardrail", "service_unavailable"),
        ("crowdstrike-aidr", "auth_failed"),
        ("crowdstrike-aidr", "indeterminate"),
    ],
)
def test_content_safety_fail_closed_503_is_an_outage_not_a_block(prefix: str, reason: str) -> None:
    """#1178: with ``failOpen`` off, a policy that cannot reach its moderation
    service answers 503 with ``action: reject`` and the cause as the reason (per
    the policy source). Nothing was judged, so it is the retryable 5xx, never a
    terminal ContentSafetyBlocked."""
    err = classify(
        _json_resp(
            503,
            {"error": "service unavailable", "categories": [reason]},
            {
                f"x-llm-proxy-{prefix}-action": "reject",
                f"x-llm-proxy-{prefix}-reason": reason,
            },
        )
    )
    assert isinstance(err, UpstreamModelError)
    assert not isinstance(err, PolicyViolation)


def test_model_armor_allow_with_skip_detection_is_not_a_block() -> None:
    """#1178: ``skip_detection`` (content too large for a filter) rides on an
    ``allow`` verdict; it is never a block, whatever the status."""
    err = classify(
        _resp(
            403,
            {
                "x-llm-proxy-model-armor-action": "allow",
                "x-llm-proxy-model-armor-reason": "skip_detection",
            },
        )
    )
    assert not isinstance(err, ContentSafetyBlocked)


def test_crowdstrike_aidr_response_phase_403_is_content_safety_blocked() -> None:
    """#1176/#1429: a response-phase CrowdStrike AIDR block (the policy rewrites the
    completion, streamed or not, to a JSON 403) is typed by its vendor header,
    with every triggered detector as a category. The shape is read from the
    policy source, not captured live (ADR 0016)."""
    err = classify(
        _json_resp(
            403,
            {
                "detectors": ["secrets", "topic"],
                "error": "Content blocked by CrowdStrike Falcon AIDR",
                "message": "",
            },
            {
                "x-llm-proxy-crowdstrike-aidr-action": "reject",
                "x-llm-proxy-crowdstrike-aidr-phase": "response",
                "x-llm-proxy-crowdstrike-aidr-reason": "secrets,topic",
            },
        )
    )
    assert isinstance(err, ContentSafetyBlocked)
    assert err.categories == ["secrets", "topic"]
    assert "CrowdStrike AIDR" in str(err)


def test_crowdstrike_aidr_reject_without_reason_has_no_categories() -> None:
    """#1176: the policy omits the ``-reason`` header when no detector is named
    (e.g. a reject from the verdict alone); still a block, with no categories."""
    err = classify(
        _resp(
            403,
            {
                "x-llm-proxy-crowdstrike-aidr-action": "reject",
                "x-llm-proxy-crowdstrike-aidr-phase": "request",
            },
        )
    )
    assert isinstance(err, ContentSafetyBlocked)
    assert err.categories == []


@pytest.mark.parametrize("action", ["allow", "transform"])
def test_crowdstrike_aidr_allow_and_transform_are_not_blocks(action: str) -> None:
    """#1176: ``allow`` (including report-only detections) and ``transform``
    (redacted content forwarded) never block, whatever the status."""
    err = classify(
        _resp(
            403,
            {
                "x-llm-proxy-crowdstrike-aidr-action": action,
                "x-llm-proxy-crowdstrike-aidr-reason": "pii",
            },
        )
    )
    assert not isinstance(err, ContentSafetyBlocked)


def test_a_policy_source_shape_states_its_evidence() -> None:
    """ADR 0016 rule 3: a shape typed from the gateway policy's source says so
    in the remediation and docstring a caller reads, and no remediation claims
    the content-safety vendors are all identified from live captures."""
    assert "CrowdStrike AIDR" in ContentSafetyBlocked.remediation
    assert "policy source, not a live capture" in ContentSafetyBlocked.remediation
    assert "not captured live" in (ContentSafetyBlocked.__doc__ or "")
    # The evidence sentence lives on the class that types the shape. PolicyViolation is
    # the generic fall-through and names no vendor (#235), so it must not claim one.
    assert "CrowdStrike AIDR" not in PolicyViolation.remediation
    assert "identified specifically" not in PolicyViolation.remediation


# --- bare model name on a multi-provider proxy (#825) -----------------------
# The live capture is pinned in test_llm_proxy_contract.py; these pin the edges
# of the discriminator.

_UNROUTABLE = (
    "Failed to parse model from request: Model 'gpt-5-mini' is not in the known "
    "unique model map and multiple providers are configured. Use 'provider/model' format."
)


def test_bare_model_name_400_is_model_not_routable_not_a_refusal() -> None:
    err = classify(httpx.Response(400, json={"error": _UNROUTABLE}))
    assert isinstance(err, ModelNotRoutable)
    assert not isinstance(err, PolicyViolation)
    assert err.model == "gpt-5-mini"
    assert "provider/model" in str(err)
    assert "file an issue" not in err.remediation.lower()


def test_bare_model_name_400_keeps_its_own_remediation() -> None:
    err = classify(httpx.Response(400, json={"error": _UNROUTABLE}))
    assert err.remediation == ModelNotRoutable.remediation


_MISSING = "Failed to parse model from request: Missing 'model' field in request"


def test_missing_model_400_is_model_not_routable_not_a_refusal() -> None:
    err = classify(httpx.Response(400, json={"error": _MISSING}))
    assert isinstance(err, ModelNotRoutable)
    assert not isinstance(err, PolicyViolation)
    assert err.model is None
    assert err.remediation == ModelNotRoutable.missing_model_remediation
    assert "file an issue" not in err.remediation.lower()


_UNSUPPORTED = (
    "Provider validation failed: Unsupported provider 'mistral'. No fallback configuration."
)


def test_unsupported_provider_400_is_model_not_routable_not_a_refusal() -> None:
    err = classify(httpx.Response(400, json={"error": _UNSUPPORTED}))
    assert isinstance(err, ModelNotRoutable)
    assert not isinstance(err, PolicyViolation)
    assert err.model is None
    assert err.provider == "mistral"
    assert err.remediation == ModelNotRoutable.unsupported_provider_remediation
    assert "file an issue" not in err.remediation.lower()


def test_other_model_not_routable_variants_carry_no_provider() -> None:
    for text in (_UNROUTABLE, _MISSING):
        err = classify(httpx.Response(400, json={"error": text}))
        assert isinstance(err, ModelNotRoutable)
        assert err.provider is None


def test_nested_envelope_with_the_unsupported_provider_text_stays_upstream() -> None:
    err = classify(httpx.Response(400, json={"error": {"message": _UNSUPPORTED}}))
    assert isinstance(err, UpstreamRequestError)


def test_unsupported_provider_without_the_fallback_clause_is_not_guessed() -> None:
    """Only the captured sentence is typed; a variant wording falls through."""
    err = classify(httpx.Response(400, json={"error": "Unsupported provider 'mistral'"}))
    assert not isinstance(err, ModelNotRoutable)


def test_nested_envelope_with_the_missing_model_text_stays_upstream() -> None:
    err = classify(httpx.Response(400, json={"error": {"message": _MISSING}}))
    assert isinstance(err, UpstreamRequestError)


def test_nested_envelope_with_the_unroutable_text_stays_upstream() -> None:
    """The nested upstream envelope is checked first and keeps its own type."""
    err = classify(httpx.Response(400, json={"error": {"message": _UNROUTABLE}}))
    assert isinstance(err, UpstreamRequestError)


@pytest.mark.parametrize(
    "body",
    [
        {"error": "Request rejected by policy"},  # flat, but a different sentence
        {"message": _UNROUTABLE},  # not the captured envelope; not guessed at
    ],
)
def test_other_flat_400s_still_fall_through(body: dict[str, str]) -> None:
    err = classify(httpx.Response(400, json=body))
    assert isinstance(err, PolicyViolation)
    assert err.policy == "unknown"


# --- honest fall-through for unrecognised refusals (#184) -------------------
# A non-429 4xx that matches none of the documented discriminators above and
# carries no nested provider envelope must NOT be coerced into a subclass whose
# contract we haven't verified. It is surfaced as a generic PolicyViolation that
# names what was observed and says the shape is unconfirmed. A 403 is auth ONLY
# when it carries the verified www-authenticate challenge (docs/verified-apis.md §4).


def test_unrecognised_403_falls_through_to_honest_policy_violation() -> None:
    """A header-less 403 matching no documented discriminator is an unrecognised
    gateway refusal, surfaced honestly — not mis-typed as AuthError (#184)."""
    err = classify(_resp(403))
    assert isinstance(err, PolicyViolation)
    assert not isinstance(err, AuthError)
    assert err.policy == "unknown"
    assert "shape unconfirmed" in str(err)
    # The remediation says the shape is untyped, where to report it, and to
    # strip prompt text and credentials from what is pasted.
    assert "matched no documented rejection shape" in err.remediation
    assert "docs.donkey-kit.dev/community/support" in err.remediation
    assert "credentials removed" in err.remediation


def test_unrecognised_403_names_the_observed_policy_headers() -> None:
    """The message names the observable discriminators — status plus any
    ``x-llm-proxy-*`` policy headers present — so the unconfirmed shape can be
    typed from the report alone (#184)."""
    err = classify(
        _resp(403, {"x-llm-proxy-mystery-verdict": "deny", "content-type": "application/json"})
    )
    assert isinstance(err, PolicyViolation)
    message = str(err)
    assert "status 403" in message
    assert "x-llm-proxy-mystery-verdict" in message
    # Non-policy headers are not part of the discriminator surface.
    assert "content-type" not in message


def test_403_with_www_authenticate_is_still_auth_error() -> None:
    """Regression guard for the #184 split: a 403 carrying a ``www-authenticate``
    challenge is the verified client-id-enforcement shape (docs/verified-apis.md §4) and must
    remain an AuthError, so ``donkey doctor``'s credentials diagnosis (#202)
    stays intact."""
    err = classify(_resp(403, {"www-authenticate": 'Bearer realm="anypoint"'}))
    assert isinstance(err, AuthError)


def test_401_is_auth_error_regardless_of_headers() -> None:
    """A 401 is always auth, with or without a www-authenticate header — the
    #184 www-authenticate gate applies only to disambiguating 403s."""
    assert isinstance(classify(_resp(401)), AuthError)
    assert isinstance(classify(_resp(401, {"x-llm-proxy-mystery-verdict": "deny"})), AuthError)


def test_5xx_is_retryable_upstream() -> None:
    assert isinstance(classify(_resp(503)), UpstreamModelError)


def test_policy_violation_is_not_a_retryable_type() -> None:
    # A PolicyViolation must never be an UpstreamModelError (which the transport
    # would retry). Distinct branches of the taxonomy (BG §1.2).
    assert not issubclass(PolicyViolation, UpstreamModelError)


# --- correlation/call id read-back (BG §1.1, #195) -----------------------------
# classify() derives the run id and the per-call id from the response's own
# request headers, so a caller bridging an openai error gets them for free.


def _resp_with_ids(status: int, correlation: str, call: str) -> httpx.Response:
    request = httpx.Request(
        "POST",
        "https://x",
        headers={CORRELATION_HEADER: correlation, CALL_ID_HEADER: call},
    )
    return httpx.Response(status, request=request)


def test_classify_reads_correlation_and_call_id_from_the_request() -> None:
    """AC: DonkeyError.correlation_id equals the header that was sent; call_id
    equals the per-call header. Both come from the response's request, so
    ``classify(err.response)`` needs no extra wiring."""
    err = classify(_resp_with_ids(400, "run-abc", "call-xyz"))
    assert err.correlation_id == "run-abc"
    assert err.call_id == "call-xyz"


def test_classify_explicit_ids_override_the_request_headers() -> None:
    """When a header name was overridden via config, auto-derivation can't see it,
    so an explicitly passed id wins over whatever is on the request."""
    err = classify(
        _resp_with_ids(400, "run-abc", "call-xyz"),
        correlation_id="explicit-run",
        call_id="explicit-call",
    )
    assert err.correlation_id == "explicit-run"
    assert err.call_id == "explicit-call"


def test_classify_without_a_request_yields_no_ids() -> None:
    """A response with no request set (httpx raises on access) must not blow up:
    the ids are simply None, and request_id still comes from the response."""
    resp = httpx.Response(500, headers={"x-request-id": "gw-1"})
    err = classify(resp)
    assert err.correlation_id is None
    assert err.call_id is None
    assert err.request_id == "gw-1"  # upstream provider's id, from the response header


def test_classify_request_id_from_bedrock_header_on_a_refusal() -> None:
    """A Bedrock-backed route sends x-amzn-requestid and NO x-request-id, so a
    refusal there must still carry request_id, not silently None (#542)."""
    err = classify(_resp(403, {"x-amzn-requestid": "amzn-req-1"}))
    assert err.request_id == "amzn-req-1"


def test_classify_request_id_from_azure_apim_header_on_a_refusal() -> None:
    err = classify(_resp(400, {"apim-request-id": "apim-req-2"}))
    assert err.request_id == "apim-req-2"


def test_classify_request_id_from_anthropic_header_on_a_refusal() -> None:
    # The native Format=Anthropic ingress forwards only Anthropic's `request-id` (#827).
    err = classify(_resp(429, {"request-id": "req_anthropic-3"}))
    assert err.request_id == "req_anthropic-3"


def test_classify_request_id_prefers_x_request_id() -> None:
    err = classify(_resp(500, {"x-request-id": "gw-1", "x-amzn-requestid": "amzn-2"}))
    assert err.request_id == "gw-1"


def test_gateway_unavailable_is_a_donkey_error_not_a_policy_violation() -> None:
    # An ungoverned failure — nothing was refused — so it must NOT be a
    # PolicyViolation (that base marks a terminal gateway refusal), but it is a
    # catchable DonkeyError like the rest of the taxonomy (#379, BG §1.2).
    err = gateway_unavailable(base_url="https://gw.example")
    assert isinstance(err, DonkeyError)
    assert not isinstance(err, PolicyViolation)


def test_gateway_unavailable_carries_base_url_cause_and_ids() -> None:
    cause = httpx.ConnectError("connection refused")
    err = gateway_unavailable(
        base_url="https://gw.example",
        cause=cause,
        correlation_id="run-9",
        call_id="call-9",
    )
    assert err.base_url == "https://gw.example"
    assert err.cause is cause
    assert err.correlation_id == "run-9"
    assert err.call_id == "call-9"
    assert err.request_id is None  # no response behind a transport failure
    assert "gw.example" in str(err)  # the origin is in the message, not only .base_url


def test_gateway_unavailable_remediation_names_the_three_causes_and_doctor() -> None:
    err = gateway_unavailable(base_url="https://gw.example")
    # Single canonical wording, reusable by `donkey doctor` (#202).
    assert err.remediation is GatewayUnavailable.remediation
    for needle in ("unreachable", "base URL", "egress", "donkey doctor"):
        assert needle in err.remediation


# --- mandatory remediation on every PolicyViolation (#182) ------------------
# A typed refusal without a next step is just a renamed exception: remediation
# is structurally guaranteed non-empty, and every concrete subclass ships its
# own canonical default — the single source `donkey doctor` (#202) reuses.


def _all_policy_violation_types() -> set[type[PolicyViolation]]:
    """Every SDK PolicyViolation type, the base included, discovered transitively
    so a subclass added later is covered without editing this test. Customer
    subclasses that other tests define for ``classify.register()`` (#210) inherit
    the base default by design, so only ``donkey_kit``'s own types are checked."""
    seen: set[type[PolicyViolation]] = {PolicyViolation}
    stack: list[type[PolicyViolation]] = [PolicyViolation]
    while stack:
        for sub in stack.pop().__subclasses__():
            if sub not in seen:
                seen.add(sub)
                stack.append(sub)
    return {cls for cls in seen if cls.__module__.startswith("donkey_kit")}


def test_every_policy_violation_type_ships_its_own_nonempty_default() -> None:
    """AC: every concrete subclass supplies a default (its OWN, not merely the
    inherited base one, so each diagnosis carries tailored wording)."""
    types = _all_policy_violation_types()
    # Guard the known taxonomy is covered; a new member must make a deliberate
    # appearance here (and, by the assertion below, ship its own remediation).
    assert {
        PolicyViolation,
        PIIDetected,
        TokenBudgetExceeded,
        RequestRateLimitExceeded,
        PromptInjectionBlocked,
        ContentSafetyBlocked,
        AgentKilled,
    } <= types
    for cls in types:
        assert "remediation" in vars(cls), f"{cls.__name__} ships no own remediation default"
        assert vars(cls)["remediation"].strip(), f"{cls.__name__} default is empty/whitespace"


def test_every_policy_violation_instance_has_a_nonempty_remediation() -> None:
    """Constructed with only a message (every subclass's extra kwargs are
    optional), each still carries a non-empty next step."""
    for cls in _all_policy_violation_types():
        err = cls("boom")
        assert err.remediation.strip(), f"{cls.__name__}('boom').remediation is empty"


def test_policy_violation_raises_on_empty_or_whitespace_remediation() -> None:
    """AC: the constructor fails on an empty remediation — an explicit blank is a
    bug, not a silent acceptance."""
    for bad in ("", "   ", "\n\t "):
        with pytest.raises(ValueError):
            PolicyViolation("boom", remediation=bad)


def test_omitting_remediation_uses_the_class_default_not_a_copy() -> None:
    # The default is the same object as the class attribute — one source of
    # wording, so `donkey doctor` (#202) and the exception can't drift apart.
    assert PolicyViolation("boom").remediation is PolicyViolation.remediation
    assert PIIDetected("boom").remediation is PIIDetected.remediation


def test_explicit_remediation_overrides_the_default() -> None:
    err = PIIDetected("boom", remediation="mask the CREDIT_CARD value before resubmitting")
    assert err.remediation == "mask the CREDIT_CARD value before resubmitting"


def test_classify_pii_falls_back_to_the_class_default_remediation() -> None:
    # classify() no longer passes PII remediation inline; it must resolve to the
    # canonical class default (#182) — the same string, one source.
    err = classify(_json_resp(403, {"error": {"type": "pii_detected", "message": "blocked"}}))
    assert isinstance(err, PIIDetected)
    assert err.remediation is PIIDetected.remediation


def test_classify_token_budget_falls_back_to_the_class_default_remediation() -> None:
    err = classify(_resp(429))
    assert isinstance(err, TokenBudgetExceeded)
    assert err.remediation is TokenBudgetExceeded.remediation


# --- Agent Kill Switch (#694, docs/verified-apis.md §4) ---------------------
# The kill switch rejects with a 403 whose nested error carries
# `code: agent_killed` and no `type`. The body code is the discriminator — the
# same nested envelope from an upstream provider, or with any other code, must
# keep classifying exactly as before.

_KILLED_BODY = {
    "error": {
        "code": "agent_killed",
        "message": "This agent has been blocked by an active kill switch.",
    }
}


def test_agent_killed_code_is_agent_killed_with_class_default_remediation() -> None:
    err = classify(_json_resp(403, _KILLED_BODY))
    assert isinstance(err, AgentKilled)
    assert not isinstance(err, UpstreamRequestError)
    assert err.policy == "agent-kill-switch"
    assert err.remediation is AgentKilled.remediation
    assert str(err) == "This agent has been blocked by an active kill switch."


def test_message_less_kill_body_still_types_as_agent_killed() -> None:
    """The body code alone types it: a message-less kill body still classifies,
    with a fallback message naming the kill switch."""
    err = classify(_json_resp(403, {"error": {"code": "agent_killed"}}))
    assert isinstance(err, AgentKilled)
    assert "kill switch" in str(err)  # fallback message when the body has none


def test_agent_killed_in_a_gemini_list_envelope_is_agent_killed() -> None:
    err = classify(_json_list_resp(403, [_KILLED_BODY]))
    assert isinstance(err, AgentKilled)


def test_403_nested_error_with_another_code_is_still_upstream_request_error() -> None:
    """No regression for the upstream passthrough: a nested error object with a
    different ``code`` stays an UpstreamRequestError, never AgentKilled."""
    err = classify(
        _json_resp(403, {"error": {"code": "insufficient_quota", "message": "over quota"}})
    )
    assert isinstance(err, UpstreamRequestError)
    assert not isinstance(err, AgentKilled)
    assert err.code == "insufficient_quota"


def test_pii_block_is_not_agent_killed() -> None:
    err = classify(_json_resp(403, {"error": {"type": "pii_detected", "message": "blocked"}}))
    assert type(err) is PIIDetected


def test_403_with_www_authenticate_and_no_kill_code_is_still_auth_error() -> None:
    err = classify(
        _json_resp(
            403,
            {"error": {"code": "forbidden", "message": "nope"}},
            {"www-authenticate": 'Bearer realm="anypoint"'},
        )
    )
    assert isinstance(err, AuthError)
    assert not isinstance(err, AgentKilled)


# --- upstream request error, both envelope shapes (#548) --------------------
# A non-429 4xx carrying the provider's own nested error object is a request
# mistake passed through the gateway — an UpstreamRequestError, NOT a gateway
# PolicyViolation. OpenAI-format proxies emit an OBJECT envelope
# ({"error": {...}}); Gemini's native error shape is a LIST envelope
# ([{"error": {...}}]) whose first element is that object. Both must type the
# same, so a Gemini upstream rejection is not mis-typed as a gateway refusal.


def _json_list_resp(
    status: int, body: list, headers: dict[str, str] | None = None
) -> httpx.Response:
    return httpx.Response(
        status, headers=headers or {}, json=body, request=httpx.Request("POST", "https://x")
    )


def test_openai_object_envelope_4xx_is_upstream_request_error() -> None:
    """The OpenAI-format object envelope ({"error": {...}}) with code/type/param
    is a passed-through request mistake, not a gateway refusal."""
    err = classify(
        _json_resp(
            400,
            {
                "error": {
                    "message": "no such model",
                    "type": "invalid_request_error",
                    "code": "model_not_found",
                    "param": "model",
                }
            },
        )
    )
    assert isinstance(err, UpstreamRequestError)
    assert not isinstance(err, PolicyViolation)
    assert err.code == "model_not_found"
    assert err.error_type == "invalid_request_error"
    assert err.param == "model"
    assert "no such model" in str(err)


def test_gemini_list_envelope_400_is_upstream_request_error_not_policy_violation() -> None:
    """#548: Gemini returns its error envelope as a JSON *list*, not an object.
    The upstream rejected the request; the gateway passed it through (the
    passthrough header confirms it acted on nothing). It must classify as an
    UpstreamRequestError carrying Gemini's own message — never the catch-all
    'shape unconfirmed' PolicyViolation that tells the user to file an issue."""
    err = classify(
        _json_list_resp(
            400,
            [
                {
                    "error": {
                        "code": 400,
                        "message": "Missing or invalid Authorization header.",
                        "status": "INVALID_ARGUMENT",
                    }
                }
            ],
            {
                "x-llm-proxy-model-based-routing-success": (
                    "Request passed through without model-based routing."
                )
            },
        )
    )
    assert isinstance(err, UpstreamRequestError)
    assert not isinstance(err, PolicyViolation)
    assert "Missing or invalid Authorization header." in str(err)
    # Gemini's fields mapped: code -> code, status -> error_type.
    assert err.code == "400"
    assert err.error_type == "INVALID_ARGUMENT"
    assert err.param is None


def test_bare_list_body_still_falls_through_to_policy_violation() -> None:
    """Fail-open (#548): a list body that is NOT the {"error": {...}} envelope
    shape — a bare list, or a list whose first element carries no nested error
    object — matches no documented contract, so it stays an honest generic
    PolicyViolation rather than being coerced into an UpstreamRequestError."""
    for body in ([{"not_an_error": 1}], ["just a string"], [], [[1, 2]]):
        err = classify(_json_list_resp(400, body))
        assert isinstance(err, PolicyViolation), body
        assert not isinstance(err, UpstreamRequestError), body
        assert "shape unconfirmed" in str(err)


# --- the httpx2 stack (openai>=3, anthropic>=1), #933 ---------------------------


def test_classify_types_an_httpx2_response_and_reads_its_ids() -> None:
    """``APIStatusError.response`` is an ``httpx2.Response`` on openai>=3 and
    anthropic>=1; classify() reads it like an httpx one (#738, #933)."""
    httpx2 = pytest.importorskip("httpx2")
    request = httpx2.Request(
        "POST",
        "https://proxy.example.com/v1/chat/completions",
        headers={CORRELATION_HEADER: "run-abc", CALL_ID_HEADER: "call-xyz"},
    )
    response = httpx2.Response(401, headers={"x-request-id": "gw-1"}, request=request)
    err = classify(response)
    assert isinstance(err, AuthError)
    assert (err.correlation_id, err.call_id, err.request_id) == ("run-abc", "call-xyz", "gw-1")
    assert err.response is response


def test_classify_treats_an_unread_httpx2_body_as_absent() -> None:
    """An unread streamed body raises httpx2's own ``ResponseNotRead``, which
    ``httpx.ResponseNotRead`` does not catch; classify() must not raise (#933)."""
    httpx2 = pytest.importorskip("httpx2")

    class _Unread(httpx2.SyncByteStream):  # type: ignore[misc]
        def __iter__(self):  # type: ignore[no-untyped-def]
            yield b'{"error": {"type": "pii_detected"}}'

    response = httpx2.Response(403, stream=_Unread())
    err = classify(response)
    assert isinstance(err, PolicyViolation)
    assert "shape unconfirmed" in str(err)


# --- OAuth2 OBO CIBA step-up (#1320, docs/verified-apis.md §4) ---------------------------------
_PENDING = {"error": "authorization_pending", "error_description": "in progress"}
_DENIED = {"error": "access_denied", "error_description": "denied"}


def test_ciba_pending_carries_the_gateway_retry_after() -> None:
    err = classify(_json_resp(401, _PENDING, {"retry-after": "8"}))
    assert isinstance(err, GatewayApprovalPending)
    assert err.retry_after == 8.0
    assert err.remediation is GatewayApprovalPending.remediation
    assert policy_type_slug(err) is None  # nothing refused yet


def test_ciba_pending_without_retry_after_is_still_pending() -> None:
    err = classify(_json_resp(401, _PENDING))
    assert isinstance(err, GatewayApprovalPending)
    assert err.retry_after is None


def test_ciba_denied_is_a_policy_violation_with_its_own_slug() -> None:
    err = classify(_json_resp(403, _DENIED))
    assert isinstance(err, GatewayApprovalDenied)
    assert err.policy == "oauth2-obo-ciba"
    assert policy_type_slug(err) == "approval_denied"


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        # The body value needs its own status: a swapped pair is not a CIBA answer.
        (403, _PENDING, PolicyViolation),
        (401, _DENIED, AuthError),
        # A plain 401 and a challenged 401 stay auth failures.
        (401, {"error": "unauthorized"}, AuthError),
        # A nested provider envelope with that code is not the OBO policy's flat string.
        (403, {"error": {"code": "access_denied", "message": "x"}}, UpstreamRequestError),
        (400, _DENIED, PolicyViolation),
    ],
)
def test_ciba_rules_need_their_status_and_flat_error(
    status: int, body: dict, expected: type[DonkeyError]
) -> None:
    err = classify(_json_resp(status, body))
    assert type(err) is expected
