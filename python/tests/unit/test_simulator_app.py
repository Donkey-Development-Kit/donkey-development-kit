"""In-process tests of the simulator ASGI app (BG §1.4), driven through
``httpx.ASGITransport`` — no TCP port, no uvicorn.

Guarded by ``importorskip("starlette")``: under the base-only / typecheck jobs
(the ``dev`` group only, no ``[local]`` extra) this whole module skips cleanly, which is
the flip side of [[test_simulator_base_only]] — importing the package there must
still succeed, but exercising the app requires the extra.

The point being pinned: a stock client (here plain ``httpx``, standing in for
``openai`` / ``donkey.llm.client()``) gets byte-identical rejection bodies and
the exact discriminator headers, so ``core.errors.classify()`` lights up the
typed refusals against the simulator with no real gateway.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("starlette")

import httpx

from donkey_kit import Budget
from donkey_kit.core.errors import (
    AgentKilled,
    AuthError,
    ContentSafetyBlocked,
    ModelNotRoutable,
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
from donkey_kit.simulator import build_app
from donkey_kit.simulator import fixtures as fx
from donkey_kit.simulator.app import (
    RATELIMIT_HEADER,
    SIM_MODEL_PREFIX,
    SIMULATOR_HEADER,
)


def _client() -> httpx.AsyncClient:
    """A fresh app (fresh x-token counter) behind an in-process transport."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=build_app()), base_url="http://sim")


@pytest.mark.parametrize(
    "path", ["/responses", "/chat/completions", "/v1/messages", "/models/test:generateContent"]
)
@pytest.mark.parametrize("framing", ["declared", "chunked", "underdeclared"])
async def test_model_body_limit(path: str, framing: str) -> None:
    body = b" " * (4 * 1024 * 1024 + 1)
    reads = 0

    async def chunks():
        nonlocal reads
        for part in (body[:32], body[32:], b"not-read"):
            reads += 1
            yield part

    headers = {"content-length": str(len(body))} if framing == "declared" else {}
    if framing == "underdeclared":
        headers["content-length"] = "1"
    async with _client() as client:
        response = await client.post(path, content=chunks(), headers=headers)
    assert response.status_code == 413
    assert response.headers[SIMULATOR_HEADER] == "true"
    assert reads == (0 if framing == "declared" else 2)


@pytest.mark.parametrize("chunked", [False, True])
async def test_model_body_at_limit_remains_valid(chunked: bool) -> None:
    body = b'{"model":"gpt-5.1"}'
    body += b" " * (4 * 1024 * 1024 - len(body))

    async def chunks():
        yield body[:32]
        yield body[32:]

    async with _client() as client:
        response = await client.post("/responses", content=chunks() if chunked else body)
    assert response.status_code == 200
    assert response.content == fx.load("success").body


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/responses", 200),
        ("/chat/completions", 200),
        ("/v1/messages", 400),
        ("/models/test:generateContent", 400),
    ],
)
async def test_deeply_nested_json_uses_invalid_body_behavior(path: str, status: int) -> None:
    # Only 400 KB: exercise decoder recursion, not the 4 MiB body limit.
    body = b"[" * 200_000 + b"]" * 200_000
    async with _client() as client:
        response = await client.post(path, content=body)
        later = await client.post(path, json={"model": "gpt-5.1"})
    assert response.status_code == status
    assert response.headers[SIMULATOR_HEADER] == "true"
    assert later.status_code == 200


async def test_happy_path_replays_success_verbatim_and_stamps_honesty() -> None:
    async with _client() as client:
        resp = await client.post("/v1/responses", json={"model": "gpt-5.1"})
    assert resp.status_code == 200
    assert resp.content == fx.load("success").body  # byte-identical passthrough
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.headers[SIMULATOR_HEADER] == "true"  # honesty header, always
    assert resp.headers["x-llm-proxy-llm-provider"] == "openai"  # replayed attribution
    # x-request-id is replayed so classify() can surface it as DonkeyError.request_id.
    assert resp.headers["x-request-id"] == fx.load("success").headers["x-request-id"]
    # Gateway-identity headers from the capture are stripped, not replayed.
    assert "server" not in resp.headers
    assert "x-content-type-options" not in resp.headers


async def test_happy_path_serves_the_live_ratelimit_prose_header() -> None:
    # The live `200` (with the llm-token-rate-limit policy applied) emits the budget
    # window as a single prose header, NOT the numeric x-token-* trio (#352/#353).
    # The simulator must match that sentence byte-for-byte so it stops validating
    # the SDK against its own former assumption.
    async with _client() as client:
        resp = await client.post("/v1/responses", json={"model": "gpt-5.1"})
    assert (
        resp.headers[RATELIMIT_HEADER]
        == "Token rate limit: 99500 tokens remaining of 100000 limit. Reset in 60000ms."
    )
    # The false overlay is gone: no numeric x-token-* on a `200`, matching live.
    assert "x-token-limit" not in resp.headers
    assert "x-token-remaining" not in resp.headers
    assert "x-token-reset" not in resp.headers


async def test_happy_path_ratelimit_is_a_budget_the_object_observes_from_prose() -> None:
    # With the prose parser (#352) merged, Budget.observe() populates from the
    # simulated `200`'s x-llm-proxy-ratelimit header exactly as it would from a live
    # `200` — the whole point of #353: the simulator now exercises the real code path.
    async with _client() as client:
        resp = await client.post("/v1/responses", json={"model": "gpt-5.1"})
    budget = Budget()
    budget.observe(resp)
    assert budget.limit == 100_000
    assert budget.remaining == 99_500  # limit - one token_step
    assert budget.reset_at is not None
    assert budget.observed_at is not None
    assert budget.fraction_used == pytest.approx(0.005)


async def test_ratelimit_window_decrements_monotonically_per_request() -> None:
    async with _client() as client:
        first = await client.post("/v1/responses", json={"model": "gpt-5.1"})
        second = await client.post("/v1/responses", json={"model": "gpt-5.1"})
    assert first.headers[RATELIMIT_HEADER] == (
        "Token rate limit: 99500 tokens remaining of 100000 limit. Reset in 60000ms."
    )
    assert second.headers[RATELIMIT_HEADER] == (
        "Token rate limit: 99000 tokens remaining of 100000 limit. Reset in 60000ms."
    )


async def test_stream_replays_the_sse_capture_with_event_stream_media_type() -> None:
    async with _client() as client:
        resp = await client.post("/v1/responses", json={"model": "gpt-5.1", "stream": True})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    # The captured SSE sample is a single, truncated `response.created` event —
    # replayed verbatim, NOT a complete stream ending in `data: [DONE]` (verification discipline:
    # the rest is not fabricated). Assert byte-identity, not consumability.
    assert resp.content == fx.load("stream").body
    assert resp.headers[SIMULATOR_HEADER] == "true"
    # A streaming call is still a happy path: it carries the same prose budget
    # window header as the non-stream success path.
    assert resp.headers[RATELIMIT_HEADER] == (
        "Token rate limit: 99500 tokens remaining of 100000 limit. Reset in 60000ms."
    )


async def test_get_models_is_an_honest_404() -> None:
    async with _client() as client:
        resp = await client.get("/v1/models")
    assert resp.status_code == 404
    assert resp.headers[SIMULATOR_HEADER] == "true"


async def test_unknown_route_is_an_honest_404() -> None:
    async with _client() as client:
        resp = await client.get("/nothing/here")
    assert resp.status_code == 404
    assert resp.headers[SIMULATOR_HEADER] == "true"


async def test_framework_generated_405_is_still_honesty_stamped() -> None:
    # BG §1.4: EVERY response carries x-donkey-simulator, including the 405 that
    # starlette generates for an unsupported method — which never passes through
    # _Simulator._response, so only the _HonestyStamp ASGI wrapper covers it.
    async with _client() as client:
        resp = await client.request("PUT", "/v1/responses")
    assert resp.status_code == 405
    assert resp.headers[SIMULATOR_HEADER] == "true"


# The ten documented rejection shapes plus the consumer-auth 401, each fed to
# classify() exactly as a stock client would receive it from the simulator.
# regex-prompt-guard classifies to PromptInjectionBlocked (its captured 403 carries
# matched_patterns), content-safety to ContentSafetyBlocked (its provider action
# header reads reject) — the two shapes #289 adds — and agent-killed to AgentKilled
# (its nested error code is agent_killed, #694).
_CLASSIFY = [
    ("token-rate-limit", TokenBudgetExceeded),
    ("request-rate-limit", RequestRateLimitExceeded),
    ("pii-detected", PIIDetected),
    ("injection-protection", PromptInjectionBlocked),
    ("regex-prompt-guard", PromptInjectionBlocked),
    ("llm-v2-prompt-guard", PromptInjectionBlocked),
    ("content-safety", ContentSafetyBlocked),
    ("agent-killed", AgentKilled),
    ("ciba-pending", GatewayApprovalPending),
    ("ciba-denied", GatewayApprovalDenied),
    ("model-not-found", UpstreamRequestError),
    ("model-not-routable", ModelNotRoutable),
    ("model-missing", ModelNotRoutable),
    ("upstream-5xx", UpstreamModelError),
    ("client-id-missing", AuthError),
]


@pytest.mark.parametrize("shape,exc", _CLASSIFY)
async def test_sentinel_rejection_replays_shape_and_classifies(
    shape: str, exc: type[Exception]
) -> None:
    async with _client() as client:
        resp = await client.post("/v1/responses", json={"model": SIM_MODEL_PREFIX + shape})
    assert resp.headers[SIMULATOR_HEADER] == "true"  # honest even when rejecting
    assert resp.content == fx.load(shape).body  # byte-identical to the classify() fixture
    assert isinstance(classify(resp), exc)


async def test_content_moderation_sentinel_falls_through_to_generic_policy_violation() -> None:
    # Under-documented shape (empty 400, no discriminator): must stay a generic
    # PolicyViolation, not be misrouted to a subclass (the classify() ordering guard).
    async with _client() as client:
        resp = await client.post(
            "/v1/responses", json={"model": SIM_MODEL_PREFIX + "content-moderation"}
        )
    assert resp.headers[SIMULATOR_HEADER] == "true"
    assert type(classify(resp)) is PolicyViolation


async def test_injection_sentinel_replays_the_discriminator_header() -> None:
    # The x-injection-protection header is the discriminator classify() keys on;
    # it must survive the allow-list replay verbatim.
    async with _client() as client:
        resp = await client.post(
            "/v1/responses", json={"model": SIM_MODEL_PREFIX + "injection-protection"}
        )
    assert resp.headers["x-injection-protection"] == "blocked"


async def test_unknown_sentinel_suffix_falls_through_to_happy_path() -> None:
    async with _client() as client:
        resp = await client.post(
            "/v1/responses", json={"model": SIM_MODEL_PREFIX + "totally-made-up"}
        )
    assert resp.status_code == 200
    assert resp.content == fx.load("success").body


@pytest.mark.parametrize(
    "shape",
    [
        f"a2a-v1-{policy}-{method}"
        for policy in ("azure-block", "pii", "rate")
        for method in ("send", "stream")
    ],
)
async def test_a2a_ingress_shapes_are_not_model_route_sentinels(shape: str) -> None:
    """BG section 2.9.3: packaged A2A evidence must not leak into model-call protocols."""
    async with _client() as client:
        for route, success in (
            ("/responses", "success"),
            ("/chat/completions", "chat-success"),
            ("/v1/messages", "anthropic-success"),
            (f"/models/{SIM_MODEL_PREFIX}{shape}:generateContent", "gemini-success"),
        ):
            response = await client.post(route, json={"model": SIM_MODEL_PREFIX + shape})
            assert response.status_code == 200
            assert response.content == fx.load(success).body
            assert response.headers[SIMULATOR_HEADER] == "true"


async def test_semantic_success_sentinel_replays_the_semantic_routing_200() -> None:
    # The happy-path sentinel forces the Semantic-routing 200 (#601): a byte-faithful
    # replay of the live 'Finance' capture, honesty-stamped, carrying routing_type
    # Semantic and the semantic-only success prose that populates matched_topic/score.
    async with _client() as client:
        resp = await client.post(
            "/v1/responses", json={"model": SIM_MODEL_PREFIX + "success-semantic"}
        )
    assert resp.status_code == 200
    assert resp.content == fx.load("success-semantic").body  # byte-identical passthrough
    assert resp.headers[SIMULATOR_HEADER] == "true"
    assert resp.headers["x-llm-proxy-routing-type"] == "Semantic"
    assert resp.headers["x-llm-proxy-semantic-routing-success"].startswith(
        "Request successfully matched 'Finance' topic"
    )
    # No synthesised budget window is layered onto a sentinel-forced shape, so the
    # replay stays exactly the captured bytes (unlike the default happy path).
    assert RATELIMIT_HEADER not in resp.headers


async def test_semantic_success_sentinel_populates_matched_topic_and_score() -> None:
    # The whole point of the shape: last_call.matched_topic / routing_score light up
    # from the simulated Semantic 200 exactly as they would from a live semantic proxy.
    from donkey_kit.core.lastcall import LastCall, LastCallStatus

    async with _client() as client:
        resp = await client.post(
            "/v1/responses", json={"model": SIM_MODEL_PREFIX + "success-semantic"}
        )
    record = LastCall.from_response(resp, requested_model="donkey-sim/success-semantic")
    assert record.status is LastCallStatus.OBSERVED
    assert record.routing_type == "Semantic"
    assert record.matched_topic == "Finance"
    assert record.routing_score == 0.62
    assert record.fallback is False


@pytest.mark.parametrize(
    ("shape", "fallback", "substituted"),
    [
        ("success-qualified-vendor", False, False),
        ("fallback-qualified-vendor", True, True),
    ],
)
async def test_qualified_vendor_sentinel_replays_the_live_capture(
    shape: str, fallback: bool, substituted: bool
) -> None:
    # #1412: the model-based-routing 1.0.5 qualified-vendor 200s, byte-identical,
    # so the `groupId:vendor` provider and the fallback path work offline.
    from donkey_kit.core.lastcall import LastCall

    async with _client() as client:
        resp = await client.post(
            "/v1/chat/completions",
            json={
                "model": SIM_MODEL_PREFIX + shape,
                "messages": [{"role": "user", "content": "hi"}],
            },
        )
    assert resp.status_code == 200
    assert resp.content == fx.load(shape).body
    assert resp.headers[SIMULATOR_HEADER] == "true"
    assert resp.headers["x-llm-proxy-llm-provider"] == "mulesoft:openai"
    assert "set-cookie" not in resp.headers
    requested = "openai/gpt-5-mini" if not fallback else "mistral/mistral-small-latest"
    record = LastCall.from_response(resp, requested_model=requested)
    assert record.served_provider == "mulesoft:openai"
    assert record.served_model == "gpt-5-mini"
    assert (record.fallback, record.substituted) == (fallback, substituted)


# --- POST /chat/completions (#895) -------------------------------------------


async def test_chat_completions_replays_the_captured_200() -> None:
    # The live Azure OpenAI model-based-routing capture (#896), byte-identical,
    # with its routing headers and the default budget window.
    async with _client() as client:
        resp = await client.post(
            "/v1/chat/completions",
            json={"model": "gpt-5-mini", "messages": [{"role": "user", "content": "ping"}]},
        )
    assert resp.status_code == 200
    assert resp.content == fx.load("chat-success").body
    assert resp.json()["object"] == "chat.completion"
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.headers[SIMULATOR_HEADER] == "true"
    assert resp.headers["x-llm-proxy-llm-provider"] == "azureopenai"
    assert resp.headers[RATELIMIT_HEADER] == (
        "Token rate limit: 99500 tokens remaining of 100000 limit. Reset in 60000ms."
    )
    assert "server" not in resp.headers


async def test_chat_completions_stream_is_a_complete_chunk_stream() -> None:
    # OpenAI's public chunk shape (not a capture): chunks, then data: [DONE].
    async with _client() as client:
        resp = await client.post(
            "/v1/chat/completions", json={"model": "gpt-5-mini", "stream": True}
        )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers[SIMULATOR_HEADER] == "true"
    assert RATELIMIT_HEADER in resp.headers
    assert resp.content == fx.load("chat-stream").body
    events = [line[len("data: ") :] for line in resp.text.splitlines() if line]
    assert events[-1] == "[DONE]"
    assert {json.loads(e)["object"] for e in events[:-1]} == {"chat.completion.chunk"}


async def test_chat_completions_and_responses_share_one_budget_window() -> None:
    async with _client() as client:
        await client.post("/v1/responses", json={"model": "gpt-5.1"})
        resp = await client.post("/v1/chat/completions", json={"model": "gpt-5-mini"})
    assert resp.headers[RATELIMIT_HEADER].startswith("Token rate limit: 99000 tokens")


@pytest.mark.parametrize("shape,exc", _CLASSIFY)
async def test_chat_completions_sentinel_rejection_classifies(
    shape: str, exc: type[Exception]
) -> None:
    async with _client() as client:
        resp = await client.post("/v1/chat/completions", json={"model": SIM_MODEL_PREFIX + shape})
    assert resp.headers[SIMULATOR_HEADER] == "true"
    assert resp.content == fx.load(shape).body
    assert isinstance(classify(resp), exc)


async def test_get_chat_completions_is_an_honest_404() -> None:
    async with _client() as client:
        resp = await client.get("/v1/chat/completions")
    assert resp.status_code == 404
    assert resp.headers[SIMULATOR_HEADER] == "true"


@pytest.mark.parametrize("stream", [False, True])
async def test_stock_openai_client_reads_chat_completions(stream: bool) -> None:
    openai = pytest.importorskip("openai")
    async with _client() as http_client:
        client = openai.AsyncOpenAI(
            base_url="http://sim/v1", api_key="unused", http_client=http_client, max_retries=0
        )
        messages = [{"role": "user", "content": "ping"}]
        if stream:
            chunks = await client.chat.completions.create(
                model="gpt-5-mini", messages=messages, stream=True
            )
            text = "".join([c.choices[0].delta.content or "" async for c in chunks if c.choices])
        else:
            completion = await client.chat.completions.create(model="gpt-5-mini", messages=messages)
            text = completion.choices[0].message.content or ""
    assert text == "pong — how can I help?"


# --- the llm-gw-v2 usage shapes (#1412) ----------------------------------------

# (shape, served provider, cached_tokens, reasoning_tokens). Provider None: the
# cached bodies were captured without headers. Expected counts are the captures'.
_V2_SHAPES = [
    ("v2-anthropic", "anthropic", 0, 0),
    ("v2-anthropic-stream", "anthropic", 0, 0),
    ("v2-gemini", "gemini", 0, 95),
    ("v2-gemini-stream", "gemini", 0, 76),
    ("v2-gemini-cached", None, 4709, 32),
    ("v2-anthropic-chat-cached", None, 7309, 0),
]


@pytest.mark.parametrize(("shape", "provider", "cached", "reasoning"), _V2_SHAPES)
async def test_v2_sentinel_replays_normalised_usage_into_last_call(
    shape: str, provider: str | None, cached: int, reasoning: int
) -> None:
    # #1412: the v2 transcoders' OpenAI-shaped usage, replayed byte-identical and
    # read by the real transport: input includes the cache read, no cache-write.
    from donkey_kit.core.config import DonkeyConfig
    from donkey_kit.core.lastcall import current_last_call
    from donkey_kit.core.transport import DonkeyAsyncClient

    stream = shape.endswith("-stream")
    transport = httpx.ASGITransport(app=build_app())
    cfg = DonkeyConfig(llm_proxy_url="http://sim/")
    async with DonkeyAsyncClient(cfg, None, transport=transport) as client:
        payload = {"model": SIM_MODEL_PREFIX + shape, "input": "hi", "stream": stream}
        if stream:
            request = client.build_request("POST", "http://sim/responses", json=payload)
            resp = await client.send(request, stream=True)
            body = b"".join([chunk async for chunk in resp.aiter_bytes()])
            await resp.aclose()
        else:
            resp = await client.post("http://sim/responses", json=payload)
            body = resp.content

    assert resp.status_code == 200
    assert resp.headers[SIMULATOR_HEADER] == "true"
    assert body == fx.load(shape).body
    record = current_last_call()
    assert record is not None
    assert record.served_provider == provider
    assert record.input_tokens is not None and record.input_tokens >= cached
    assert record.cached_tokens == cached
    assert record.cache_write_tokens is None
    assert record.reasoning_tokens == reasoning
