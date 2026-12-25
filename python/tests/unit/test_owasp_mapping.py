"""Each typed refusal names its OWASP LLM Top 10 category, or none (#318).

The mapping is against the OWASP Top 10 for LLM Applications, 2025 edition. A
refusal's category is an attribute on the exception and the ``donkey.policy.owasp``
span attribute on the call that was refused. ``None`` is a deliberate answer for
a refusal no category fits, and the published table in ``security.mdx`` must
name every category the SDK does not address.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from donkey_kit._testing import isolated_classify
from donkey_kit.core import _tool_access, errors, spanflush, step_up, telemetry, wallet
from donkey_kit.core.budget import Budget
from donkey_kit.core.config import DonkeyConfig
from donkey_kit.core.errors import PolicyViolation
from donkey_kit.core.transport import DonkeyAsyncClient, DonkeyClient
from donkey_kit.simulator import fixtures

# OWASP Top 10 for LLM Applications, 2025: the list this mapping is made against.
OWASP_2025 = {
    "LLM01",  # Prompt Injection
    "LLM02",  # Sensitive Information Disclosure
    "LLM03",  # Supply Chain
    "LLM04",  # Data and Model Poisoning
    "LLM05",  # Improper Output Handling
    "LLM06",  # Excessive Agency
    "LLM07",  # System Prompt Leakage
    "LLM08",  # Vector and Embedding Weaknesses
    "LLM09",  # Misinformation
    "LLM10",  # Unbounded Consumption
}

EXPECTED = {
    errors.PromptInjectionBlocked: "LLM01",
    errors.PIIDetected: "LLM02",
    errors.ContentSafetyBlocked: "LLM05",
    errors.AgentKilled: "LLM06",
    _tool_access.ToolNotInProfile: "LLM06",
    step_up.GatewayApprovalDenied: "LLM06",
    errors.TokenBudgetExceeded: "LLM10",
    errors.RequestRateLimitExceeded: "LLM10",
    # Inherited from TokenBudgetExceeded; OWASP 2025 names "denial of wallet" under LLM10.
    wallet.WalletExhausted: "LLM10",
}


def _shipped_refusals() -> set[type[PolicyViolation]]:
    found: set[type[PolicyViolation]] = set()
    pending: list[type[PolicyViolation]] = [PolicyViolation]
    while pending:
        cls = pending.pop()
        for sub in cls.__subclasses__():
            if sub.__module__.startswith("donkey_kit."):
                found.add(sub)
            pending.append(sub)
    return found


def test_the_base_refusal_names_no_category() -> None:
    assert PolicyViolation.owasp is None


def test_every_shipped_refusal_is_mapped_or_deliberately_none() -> None:
    shipped = _shipped_refusals()
    assert set(EXPECTED) <= shipped
    unmapped = {cls.__name__ for cls in shipped if cls not in EXPECTED and cls.owasp is not None}
    assert unmapped == set(), "a refusal names a category without a test pinning it"


@pytest.mark.parametrize(
    ("cls", "category"), sorted(EXPECTED.items(), key=lambda kv: kv[0].__name__)
)
def test_each_refusal_carries_its_category(cls: type[PolicyViolation], category: str) -> None:
    assert cls.owasp == category
    assert category in OWASP_2025 and re.fullmatch(r"LLM\d{2}", category)


def test_a_refusal_with_no_category_is_none_not_a_guess() -> None:
    assert errors.PolicyViolation("refused").owasp is None


# --- The span ----------------------------------------------------------------------
#
# Each committed live capture replayed through both governed clients: the refused
# call's span carries the category, and a call with none carries no attribute.

_URL = "https://proxy.example/chat/completions"
_CFG = DonkeyConfig(
    llm_proxy_url="https://proxy.example/",
    llm_proxy_client_id="cid-owasp",
    llm_proxy_client_secret="csecret-owasp",
    max_retries=0,
)

SPAN_CATEGORIES = [
    ("injection-protection", "LLM01"),
    ("regex-prompt-guard", "LLM01"),
    ("llm-v2-prompt-guard", "LLM01"),
    ("pii-detected", "LLM02"),
    ("content-safety", "LLM05"),
    ("agent-killed", "LLM06"),
    ("ciba-denied", "LLM06"),
    ("token-rate-limit", "LLM10"),
    ("request-rate-limit", "LLM10"),
    ("wallet-exhausted", "LLM10"),
    # The gateway's moderation refusal classifies as a generic PolicyViolation.
    ("content-moderation", None),
    ("upstream-5xx", None),
    ("success", None),
]


@pytest.fixture
def spans(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    pytest.importorskip("opentelemetry.sdk")
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(telemetry, "_scoped_tracer", provider.get_tracer("t"))
    monkeypatch.setattr(telemetry, "_host_provider_set", lambda: False)
    monkeypatch.setattr(spanflush, "flush", lambda: None)
    yield exporter
    provider.shutdown()


def _send(kind: str, shape: str) -> None:
    fx = fixtures.load(shape)
    headers = fixtures.replay_headers(fx)
    if fx.content_type is not None:
        headers["content-type"] = fx.content_type
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(fx.status, headers=headers, content=fx.body)
    )
    body = {"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]}
    if kind == "sync":
        with DonkeyClient(_CFG, budget=Budget(), transport=transport) as client:
            client.post(_URL, json=body)
        return

    async def run() -> None:
        async with DonkeyAsyncClient(_CFG, None, budget=Budget(), transport=transport) as client:
            await client.post(_URL, json=body)

    asyncio.run(run())


@pytest.mark.parametrize("kind", ["async", "sync"])
@pytest.mark.parametrize(("shape", "category"), SPAN_CATEGORIES)
def test_the_refused_call_span_names_its_category(
    kind: str, shape: str, category: str | None, spans: Any
) -> None:
    _send(kind, shape)
    finished = spans.get_finished_spans()
    assert len(finished) == 1
    attributes = finished[0].attributes
    if category is None:
        assert telemetry.DONKEY_POLICY_OWASP not in attributes
    else:
        assert attributes[telemetry.DONKEY_POLICY_OWASP] == category


# --- Custom registrations ---------------------------------------------------------


class _AcmeUnmapped(PolicyViolation):
    remediation = "An Acme policy refused this request."
    policy = "acme_unmapped"


class _AcmeSalaryLeak(PolicyViolation):
    remediation = "Salary figures may not leave HR."
    policy = "acme_salary_block"
    owasp = "LLM02"


def _custom(kind: str, raises: type[PolicyViolation], error_type: str) -> None:
    with isolated_classify() as registry:
        registry.register(match={"status": 403, "error_type": error_type}, raises=raises)
        transport = httpx.MockTransport(
            lambda _request: httpx.Response(403, json={"error": {"type": error_type}})
        )
        body = {"model": "gpt-4o", "messages": [{"role": "user", "content": "hi"}]}
        if kind == "sync":
            with DonkeyClient(_CFG, budget=Budget(), transport=transport) as client:
                client.post(_URL, json=body)
            return

        async def run() -> None:
            async with DonkeyAsyncClient(
                _CFG, None, budget=Budget(), transport=transport
            ) as client:
                await client.post(_URL, json=body)

        asyncio.run(run())


@pytest.mark.parametrize("kind", ["async", "sync"])
def test_a_custom_registration_names_no_category_unless_its_class_does(
    kind: str, spans: Any
) -> None:
    _custom(kind, _AcmeUnmapped, "acme_unmapped")
    _custom(kind, _AcmeSalaryLeak, "acme_salary")
    unmapped, mapped = spans.get_finished_spans()
    assert unmapped.attributes[telemetry.DONKEY_POLICY_TYPE] == "acme_unmapped"
    assert telemetry.DONKEY_POLICY_OWASP not in unmapped.attributes
    assert mapped.attributes[telemetry.DONKEY_POLICY_TYPE] == "acme_salary_block"
    assert mapped.attributes[telemetry.DONKEY_POLICY_OWASP] == "LLM02"
