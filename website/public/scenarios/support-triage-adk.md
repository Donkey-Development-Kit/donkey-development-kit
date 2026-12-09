# Support triage with Google ADK

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

The [support-triage](https://docs.donkey-kit.dev/scenarios/support-triage.md) job, run on the third deep,
conformance-gated adapter (`BG §1.8`, promoted in #1959): a `google.adk` `LlmAgent`
drafts a one-line reply to each of five support tickets, and the fifth, which
carries a customer's SSN, comes back as a **typed refusal**. It is the same five
tickets, the same simulator scenario and the same assertions as the
[LangGraph](https://docs.donkey-kit.dev/scenarios/support-triage.md) and
[OpenAI Agents SDK](https://docs.donkey-kit.dev/scenarios/support-triage-agents-sdk.md) demos, so you can
compare the three frameworks line for line.

`pip install` to a drafted reply against the [local simulator](https://docs.donkey-kit.dev/simulator.md) only
— no Anypoint credentials, no real gateway.

## What it demonstrates

- **Runs with no gateway.** The demo boots the [local simulator](https://docs.donkey-kit.dev/simulator.md)
  in-process on an ephemeral port and points the SDK at it; the simulator
  ignores auth, so the credentials are throwaway placeholders.
- **The PII-masking branch actually executes.** The simulator runs the
  `pii_block:every=5` [scenario](https://docs.donkey-kit.dev/simulator.md#scenario-scripting): every fifth
  `POST /chat/completions` (the route LiteLLM calls) is served the captured
  `pii-detected` **403**. The fifth ticket is blocked, and the refusal reaches
  your code as a typed [`PIIDetected`](https://docs.donkey-kit.dev/errors.md), not LiteLLM's generic error.
- **Correlation reaches the agent for free.** Each ticket runs inside a
  [`donkey.run(id=...)`](https://docs.donkey-kit.dev/correlation.md) block. The runner logs the run id without
  it being passed through the run, and every model request carries it on the
  wire too.
- **Every governed call emits an OTel span**, refusals included, exported to a
  bundled local OTLP collector with [zero config](https://docs.donkey-kit.dev/telemetry.md). ADK emits spans of
  its own on the same provider, so the demo checks for at least one span per
  governed call and does not claim an exact count.

## Run it

### Install the extras

```bash
pip install "donkey-kit[llm,adk,local,otel]"
```

`adk` brings the framework and the adapter, `local` the simulator, `otel` the
OpenTelemetry export path.

### Run the demo

From a checkout of the SDK's `python/` directory:

```bash
python -m examples.adk.main
```

No environment setup: the demo boots its own simulator, sets its own throwaway
credentials, and stands up its own local OTLP collector. You'll see one drafted
reply per routine ticket, a `BLOCKED by policy — PIIDetected` line for the
PII-laden one, the remaining budget, and the count of spans exported. To build
the model against your own proxy instead, run it with `--live`.

## The governed core

The agent is ordinary ADK code; the SDK touches it in two places. First, the
model is built off a shared `Donkey`, so it rides that instance's governed
transport:

```python
from google.adk.agents import LlmAgent

agent = LlmAgent(
    name="triage",
    model=donkey.adk.model("gpt-4o"),
    instruction="Reply briefly.",
    on_model_error_callback=_typed_refusal,
)
```

Second, ADK's `on_model_error_callback` re-raises a proxy refusal as its typed
error. LiteLLM reports the gateway's rejection as its own exception, and ADK's
`Runner` drops that exception's cause chain on the way out, so the callback is
the place that can still see the gateway's response. It hands that response to
`donkey_kit.core.errors.classify()`:

```python
from donkey_kit.core.errors import classify

def _typed_refusal(callback_context, llm_request, error):
    response = ...  # the first response with status >= 400 on error's cause chain
    if response is not None:
        raise classify(response) from error
```

The caller binds a run id per ticket and catches the typed refusal:

```python
async with donkey.run(id=f"ticket-{i}"):
    try:
        reply = await agent.run(f"Draft a one-line support reply to: {ticket}")
    except PIIDetected as refusal:
        print(f"  ticket {i}: BLOCKED by policy — PIIDetected ({refusal.policy})")
```

Without that callback, a refusal still arrives typed inside `donkey.run()` or
`@donkey.governed`, through the SDK's own [typed-refusal bridge](https://docs.donkey-kit.dev/errors.md). The
callback is what lets an agent driven directly by an ADK `Runner`, as here,
raise the typed error at the point the model call failed.

## Run it through conformance

The demo's `build(donkey)` factory is exactly the shape the customer-facing
[conformance plugin](https://docs.donkey-kit.dev/testing.md) drives, so the same agent can be held to the
four public scenarios:

```bash
pytest --donkey-conformance --donkey-agent=examples.adk.main:build
```

CI runs both the demo and this conformance pass on every pull request (the
`adk-demo` job), and the nightly matrix re-runs them against the newest ADK
release.

  **Asserted exemptions.** ADK passes the conformance scenarios it is held to,
  and records three asserted exemptions, each with its reason, in the
  [exemptions table](https://github.com/Donkey-Development-Kit/donkey-development-kit#conformance-exemptions):
  `ToolSet.adk()` raises `ConfigError` when two servers expose a tool of the same
  name, and it cannot type an MCP tool denial or an MCP policy refusal, because
  ADK's `McpToolset` turns both into error text first.

  **Honest note on the block.** The simulator triggers on the request *count*
  (`every=5`), not by scanning content — it replays a captured fixture, it is
  not a PII detector. The real gateway does the detection; here the SSN in
  ticket five just makes the blocked ticket read true. See
  [It replays; it does not evaluate](https://docs.donkey-kit.dev/simulator.md#how-the-simulator-works).

## Verification status

The proxy *contract* the demo depends on — the base URL shape (no `/v1`), the
`client_id`/`client_secret` header pair, the `/chat/completions` route and the
live-verified rejection shapes including PII — is **live-verified**. The
`LiteLlm` constructor the factory calls is recorded in the
[verification ledger](https://github.com/Donkey-Development-Kit/donkey-development-kit/blob/main/docs/verified-apis.md)
with its evidence class. `LlmAgent` and `InMemoryRunner` are the framework's own
classes and `run_async` is its documented API: construction via the SDK factory
is the verified surface, and everything after is the framework's own runtime.

## Where to go next

- [Support triage on LangGraph](https://docs.donkey-kit.dev/scenarios/support-triage.md) — the same job on
  the first deep adapter.
- [Support triage with the OpenAI Agents SDK](https://docs.donkey-kit.dev/scenarios/support-triage-agents-sdk.md)
  — the same job on the second.
- [Support triage with Strands Agents](https://docs.donkey-kit.dev/scenarios/support-triage-strands.md) — the
  same job on the fourth.
- [Support triage with Microsoft Agent Framework](https://docs.donkey-kit.dev/scenarios/support-triage-agent-framework.md)
  — the same job on the fifth.
- [Support triage with the Anthropic SDK](https://docs.donkey-kit.dev/scenarios/support-triage-anthropic.md)
  — the same job on the sixth.
- [Support triage with LlamaIndex](https://docs.donkey-kit.dev/scenarios/support-triage-llamaindex.md)
  — the same job on the seventh one.
- [Google ADK](https://docs.donkey-kit.dev/frameworks/adk.md) — `model()`, `gemini()` and the manual
  equivalent.
- [Typed refusals](https://docs.donkey-kit.dev/errors.md) — the full exception taxonomy the block above lands
  in.
