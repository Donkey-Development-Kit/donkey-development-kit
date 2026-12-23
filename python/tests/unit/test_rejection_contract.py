"""The ten documented rejection shapes (#181, +#289, +#694, +#974), asserted from the shared
``src/donkey_kit/simulator/_fixtures/rejections/`` index so the local gateway simulator (#187) can
replay the identical files and any contract drift fails both at once (AC #4).

Rows 1/2/5 alias the live captures under ``anypoint/llm_proxy/`` (referenced, not
moved); rows 3/4/6 (injection, content-moderation, upstream-5xx) and rows 7/8
(regex-prompt-guard, content-safety — #289) live in ``rejections/``. Rows 3/7/8
are now LIVE-VERIFIED: row 3 (injection-protection, ``x-injection-protection:
blocked``) was captured 2026-09-27 (#669) against ``ddk-injection-protection``
(instance 90240972) — a real 79-byte body, replacing the honest empty
placeholder; rows 7/8 were captured 2026-09-22 (#253) — the regex-prompt-guard
body matched the committed fixture byte-for-byte against ``ddk-injection-guard``
(instance 90499304), and the content-safety discriminator headers + body shape
were confirmed against ``ddk-azure-content-safety`` (instance 90284142) — see
``rejections/README.md`` and docs/verified-apis.md §4. Row 4 (fall-through)
stays documented-only: it is a synthetic minimal 4xx proving the fall-through
stays generic, not a captured policy shape (#253). Row 9 (Agent Kill Switch,
nested ``error.code == "agent_killed"``) was live-captured 2026-09-29 against
``ddk-agent-kill-switch`` (instance 90692555, #694). Row 10 (request rate
limit, the unsuffixed ``x-ratelimit-*`` trio on a 429) was live-captured
2026-10-07 against ``ddk-request-rate-limit`` (instance 90217907, #974). The two
OAuth2 OBO CIBA step-up answers (#1320, a flat-string ``error`` of
``authorization_pending`` on a 401 and ``access_denied`` on a 403) were live-captured
2026-10-28 (provisioning #96); they are not policy-rejection rows, like the auth 401.
The discriminator is the error ``type`` + specific headers, NEVER the status code
alone — which is exactly why rows 7/8 (both 403) must not be swallowed by the
401/403 → auth rule.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from donkey_kit.core.errors import (
    AgentKilled,
    AuthError,
    ContentSafetyBlocked,
    PIIDetected,
    PolicyViolation,
    PromptInjectionBlocked,
    RequestRateLimitExceeded,
    TokenBudgetExceeded,
    UpstreamModelError,
    UpstreamRequestError,
    classify,
)
from donkey_kit.core.step_up import GatewayApprovalDenied, GatewayApprovalPending
from donkey_kit.simulator.fixtures import parse_headers

_FIXTURES = Path(__file__).resolve().parents[2] / "src" / "donkey_kit" / "simulator" / "_fixtures"
REJECTIONS = _FIXTURES / "rejections"
LIVE = _FIXTURES / "anypoint" / "llm_proxy"
REQUEST_LIMIT = _FIXTURES / "anypoint" / "request_rate_limit"


def _headers(path: Path) -> dict[str, str]:
    """Delegate to the simulator's shared loader so the classify() contract and
    the #187 replay parse the identical files with the identical rule — BG §1.4's
    "same files, both fail together" holds by construction, not convention."""
    return parse_headers(path.read_text())


def _response(base: Path, slug: str, status: int) -> httpx.Response:
    """Build an httpx.Response from a ``reject.<slug>`` fixture pair. An empty
    body is a real captured shape (``.body.empty``), never a guessed body."""
    headers = _headers(base / f"reject.{slug}.headers.txt")
    body_json = base / f"reject.{slug}.body.json"
    if body_json.exists():
        return httpx.Response(status, headers=headers, json=json.loads(body_json.read_text()))
    return httpx.Response(status, headers=headers)  # .body.empty → no body


def test_row1_token_rate_limit_is_token_budget() -> None:
    err = classify(_response(LIVE, "token-rate-limit", 429))
    assert isinstance(err, TokenBudgetExceeded)
    assert err.policy == "token-rate-limit"


def test_row2_pii_detection_is_pii_not_auth() -> None:
    err = classify(_response(LIVE, "pii-detected", 403))
    assert isinstance(err, PIIDetected)
    assert err.policy == "pii-detection"


def test_row3_injection_protection_is_prompt_injection_blocked() -> None:
    err = classify(_response(REJECTIONS, "injection-protection", 400))
    assert isinstance(err, PromptInjectionBlocked)
    assert err.policy == "prompt-injection-protection"
    assert err.remediation  # required, non-empty
    # #669: the live-captured body is carried on .response even though
    # classify() types this shape from the header alone, not the body.
    assert err.response is not None
    assert err.response.json() == {
        "message": "Injection attack detected - Rule: 'SQL Injection', Location: Body"
    }


def test_row4_content_moderation_falls_through_to_generic_policy_violation() -> None:
    # Under-documented shape: a plain 4xx with no nested error and no injection
    # header must stay a generic PolicyViolation — not be misrouted to
    # PromptInjectionBlocked or UpstreamRequestError (ordering guard).
    err = classify(_response(REJECTIONS, "content-moderation", 400))
    assert type(err) is PolicyViolation
    assert err.policy == "unknown"


def test_row5_upstream_4xx_is_upstream_request_error() -> None:
    body = json.loads((LIVE / "reject.model-not-found.body.json").read_text())
    err = classify(httpx.Response(400, json=body))
    assert isinstance(err, UpstreamRequestError)
    assert not isinstance(err, PolicyViolation)


def test_row6_upstream_5xx_is_retryable_upstream_model_error() -> None:
    err = classify(_response(REJECTIONS, "upstream-5xx", 503))
    assert isinstance(err, UpstreamModelError)


def test_row7_regex_prompt_guard_is_prompt_injection_not_auth() -> None:
    # A 403 with a top-level matched_patterns list is a Regex Prompt Guard block,
    # not an auth failure — it must be typed BEFORE the 401/403 → auth rule (#289).
    err = classify(_response(REJECTIONS, "regex-prompt-guard", 403))
    assert isinstance(err, PromptInjectionBlocked)
    assert err.policy == "regex-prompt-guard"
    assert err.remediation  # required, non-empty


def test_row7_llm_v2_prompt_guard_sibling_is_prompt_injection_from_policy_source() -> None:
    # The LLM Gateway v2 Prompt Guard's 403 (#2382, ADR 0016) is derived from the policy
    # source, not captured: its fixed message is the only discriminator, with no header.
    err = classify(_response(REJECTIONS, "llm-v2-prompt-guard", 403))
    assert isinstance(err, PromptInjectionBlocked)
    assert err.policy == "llm-v2-prompt-guard"
    assert err.remediation


def test_row8_content_safety_is_content_safety_blocked_not_auth() -> None:
    # A 403 with a vendor `...-action: reject` header is a content-safety /
    # guardrails block, not an auth failure — typed BEFORE the 401/403 → auth rule
    # and keyed on the header so a body-less Bedrock reject is still caught (#289).
    err = classify(_response(REJECTIONS, "content-safety", 403))
    assert isinstance(err, ContentSafetyBlocked)
    assert err.policy == "content-safety"
    # Flagged reasons are parsed from the sibling `...-reason` header. The values
    # are the live-captured set (Azure returned severity_hate,severity_violence
    # on a hate-speech probe against ddk-azure-content-safety, #253).
    assert err.categories == ["severity_hate", "severity_violence"]
    assert err.remediation  # required, non-empty


def test_row8_bedrock_guardrails_variant_is_content_safety_blocked() -> None:
    # The Bedrock Guardrails sibling of row 8: a different vendor header family
    # (x-llm-proxy-bedrock-guardrail-*) and a single `content_filter` category,
    # live-captured against ddk-bedrock-guardrails on 2026-09-24 (#568). It must
    # type identically to the Azure capture — same ContentSafetyBlocked, keyed on
    # the `...-action: reject` header — which exercises the bedrock branch of
    # _CONTENT_SAFETY_VENDORS the Azure fixture never reaches. This capture is a
    # classify()-contract sibling of row 8, not a simulator-served shape, so it is
    # deliberately absent from fixtures.lock (see rejections/README.md).
    err = classify(_response(REJECTIONS, "content-safety-bedrock", 403))
    assert isinstance(err, ContentSafetyBlocked)
    assert err.policy == "content-safety"
    assert err.categories == ["content_filter"]
    assert err.remediation  # required, non-empty


def test_row8_google_model_armor_variant_is_content_safety_blocked() -> None:
    # The Google Model Armor sibling of row 8: the x-llm-proxy-model-armor-*
    # header family, live-captured against ddk-google-model-armor on 2026-10-19
    # (#1178) — a request-phase block whose three matched filters are the
    # categories. Like the Bedrock sibling it is a classify()-contract fixture,
    # not a simulator-served shape, so it is absent from fixtures.lock.
    err = classify(_response(REJECTIONS, "content-safety-model-armor", 403))
    assert isinstance(err, ContentSafetyBlocked)
    assert err.policy == "content-safety"
    assert err.categories == ["rai_harassment", "rai_dangerous", "pi_and_jailbreak"]
    assert "Google Model Armor" in str(err)
    assert err.remediation  # required, non-empty


def test_row8_crowdstrike_aidr_variant_is_content_safety_blocked() -> None:
    # The CrowdStrike AIDR sibling of row 8: the x-llm-proxy-crowdstrike-aidr-*
    # header family, VERIFIED (POLICY SOURCE): derived from
    # crowdstrike-aidr-guardrails-policy 1.0.0, not captured live (ADR 0016,
    # #1176/#1429; the capture is #1184). The categories are the triggered
    # detectors. A classify()-contract fixture, unserved and absent from
    # fixtures.lock like the other siblings.
    err = classify(_response(REJECTIONS, "content-safety-crowdstrike-aidr", 403))
    assert isinstance(err, ContentSafetyBlocked)
    assert err.policy == "content-safety"
    assert err.provider == "crowdstrike-aidr"
    assert err.categories == ["malicious_prompt", "pii"]
    assert "CrowdStrike AIDR" in str(err)
    assert "policy source" in err.remediation  # states its evidence class (ADR 0016)


@pytest.mark.parametrize(
    ("slug", "provider", "categories"),
    [
        ("content-safety", "azure-content-safety", ["severity_hate", "severity_violence"]),
        ("content-safety-bedrock", "bedrock-guardrails", ["content_filter"]),
        (
            "content-safety-model-armor",
            "google-model-armor",
            ["rai_harassment", "rai_dangerous", "pi_and_jailbreak"],
        ),
        ("content-safety-crowdstrike-aidr", "crowdstrike-aidr", ["malicious_prompt", "pii"]),
    ],
)
def test_row8_content_safety_reports_the_provider_slug(
    slug: str, provider: str, categories: list[str]
) -> None:
    # #1183: each vendor's block carries its stable provider slug (public API, the
    # value of donkey.policy.provider), so a caller can tell the vendors apart
    # without parsing .response headers.
    err = classify(_response(REJECTIONS, slug, 403))
    assert isinstance(err, ContentSafetyBlocked)
    assert (err.provider, err.categories) == (provider, categories)


def test_non_provider_refusal_has_no_provider() -> None:
    err = classify(_response(LIVE, "pii-detected", 403))
    assert isinstance(err, PIIDetected)
    assert getattr(err, "provider", None) is None


def test_row9_agent_kill_switch_is_agent_killed_not_upstream_or_auth() -> None:
    # docs/verified-apis.md §4, live capture 2026-09-29 (#694): the kill switch
    # rejects with a 403 whose nested error carries `code: agent_killed` and no
    # `type`. Before #694 it fell into the generic 4xx branch as an
    # UpstreamRequestError — wrong twice over: the upstream was never called, and
    # the agent was shut off by an administrator, not a fixable request mistake.
    body = json.loads((REJECTIONS / "reject.agent-killed.body.json").read_text())
    assert body["error"]["code"] == "agent_killed"
    assert "type" not in body["error"]
    headers = _headers(REJECTIONS / "reject.agent-killed.headers.txt")
    assert "www-authenticate" not in headers  # discriminator vs. auth

    request = httpx.Request(
        "POST",
        "https://gw.example/ddk-agent-kill-switch/chat/completions",
        headers={"x-correlation-id": "00000000-0000-4000-8000-ede8f2783ba7"},
    )
    err = classify(httpx.Response(403, headers=headers, json=body, request=request))
    assert isinstance(err, AgentKilled)
    assert isinstance(err, PolicyViolation)
    assert not isinstance(err, (AuthError, UpstreamRequestError, UpstreamModelError))
    assert err.policy == "agent-kill-switch"
    assert err.remediation.strip()  # required, non-empty
    assert "Governance > Security" in err.remediation
    assert str(err) == "This agent has been blocked by an active kill switch."
    assert err.correlation_id == "00000000-0000-4000-8000-ede8f2783ba7"


def test_row10_request_rate_limit_is_its_own_type_not_token_budget() -> None:
    err = classify(_response(REQUEST_LIMIT, "request-rate-limit", 429))
    assert isinstance(err, RequestRateLimitExceeded)
    assert not isinstance(err, TokenBudgetExceeded)
    assert err.policy == "request-rate-limit"


def test_ciba_pending_401_is_approval_pending_not_auth() -> None:
    # docs/verified-apis.md §4 (#1320): the OBO policy's CIBA 401 carries no
    # www-authenticate; the body ``error`` is the discriminator. The credential was
    # accepted, so an AuthError ("check your client_id") would send the caller the
    # wrong way.
    headers = _headers(REJECTIONS / "reject.ciba-pending.headers.txt")
    assert "www-authenticate" not in headers
    err = classify(_response(REJECTIONS, "ciba-pending", 401))
    assert isinstance(err, GatewayApprovalPending)
    assert not isinstance(err, (AuthError, PolicyViolation))
    assert err.retry_after == 5.0
    assert err.remediation.strip()


def test_ciba_denied_403_is_a_terminal_policy_violation() -> None:
    err = classify(_response(REJECTIONS, "ciba-denied", 403))
    assert isinstance(err, GatewayApprovalDenied)
    assert isinstance(err, PolicyViolation)
    assert not isinstance(err, AuthError)
    assert err.policy == "oauth2-obo-ciba"
