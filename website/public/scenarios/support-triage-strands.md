# Support triage with Strands Agents

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

The [support-triage](https://docs.donkey-kit.dev/scenarios/support-triage.md) job, run on the fourth deep,
conformance-gated adapter (`BG §1.8`, promoted in #1960): a `strands.Agent`
drafts a one-line reply to each of five support tickets, and the fifth, which
carries a customer's SSN, comes back as a **typed refusal**. It is the same five
tickets, the same simulator scenario and the same assertions as the
[LangGraph](https://docs.donkey-kit.dev/scenarios/support-triage.md),
[OpenAI Agents SDK](https://docs.donkey-kit.dev/scenarios/support-triage-agents-sdk.md) and
[Google ADK](https://docs.donkey-kit.dev/scenarios/support-triage-adk.md) demos, so you can compare the four
frameworks line for line.

`pip install` to a drafted reply against the [local simulator](https://docs.donkey-kit.dev/simulator.md) only
— no Anypoint credentials, no real gateway.

## What it demonstrates

- **Runs with no gateway.** The demo boots the [local simulator](https://docs.donkey-kit.dev/simulator.md)
  in-process on an ephemeral port and points the SDK at it; the simulator
  ignores auth, so the credentials are throwaway placeholders.
- **The PII-masking branch actually executes.** The simulator runs the
  `pii_block:every=5` [scenario](https://docs.donkey-kit.dev/simulator.md#scenario-scripting): every fifth
  `POST /chat/completions` (the route Strands' `OpenAIModel` calls) is served the
  captured `pii-detected` **403**. The fifth ticket is blocked, and the refusal
  reaches your code as a typed [`PIIDetected`](https://docs.donkey-kit.dev/errors.md), not the OpenAI client's
  generic error.
- **Correlation reaches the agent for free.** Each ticket runs inside a
  [`donkey.run(id=...)`](https://docs.donkey-kit.dev/correlation.md) block. The agent logs the run id without
  it being passed through the run, and every model request carries it on the
  wire too.
- **Every governed call emits an OTel span**, refusals included, exported to a
  bundled local OTLP collector with [zero config](https://docs.donkey-kit.dev/telemetry.md). Strands emits
  spans of its own on the same provider, so the demo checks for at least one span
  per governed call and does not claim an exact count.
- **One non-streamed call per ticket.** The governed model sends with
  `stream=False`; see [Streaming](https://docs.donkey-kit.dev/frameworks/strands.md#streaming) for why and for
  how to opt back in.

## Run it

### Install the extras

```bash
pip install "donkey-kit[llm,strands,local,otel]"
```

`strands` brings the framework and the adapter, `local` the simulator, `otel`
the OpenTelemetry export path.

### Run the demo

From a checkout of the SDK's `python/` directory:

```bash
python -m examples.strands.main
```

No environment setup: the demo boots its own simulator, sets its own throwaway
credentials, and stands up its own local OTLP collector. You'll see one drafted
reply per routine ticket, a `BLOCKED by policy — PIIDetected` line for the
PII-laden one, the remaining budget, and the count of spans exported. To build
the model against your own proxy instead, run it with `--live`.

## The governed core

The agent is ordinary Strands code; the SDK touches it in two places. First,
the model is built off a shared `Donkey`, so it rides that instance's governed
transport:

```python
from strands import Agent

agent = Agent(
    model=donkey.strands.model("gpt-4o"),
    system_prompt="Reply briefly.",
    callback_handler=None,
)
```

The default `Agent` is safe here. `model()` raises a budget `429` as the typed
`TokenBudgetExceeded`, which Strands' throttle retry leaves alone, so a refusal
is sent once.

Second, the agent's `run()` re-raises a proxy refusal as its typed error. The
OpenAI client reports the gateway's rejection as its own exception, which
Strands may wrap; the gateway's response sits on that exception or its cause
chain, and `run()` hands it to `donkey_kit.core.errors.classify()`:

```python
from donkey_kit.core.errors import classify

async def run(self, text):
    try:
        return await self._agent.invoke_async(text)
    except Exception as exc:
        response = ...  # the first response with status >= 400 on exc's cause chain
        if response is None:
            raise
        raise classify(response) from exc
```

The caller binds a run id per ticket and catches the typed refusal:

```python
async with donkey.run(id=f"ticket-{i}"):
    try:
        reply = await agent.run(f"Draft a one-line support reply to: {ticket}")
    except PIIDetected as refusal:
        print(f"  ticket {i}: BLOCKED by policy — PIIDetected ({refusal.policy})")
```

Without that mapping, a refusal still arrives typed inside `donkey.run()` or
`@donkey.governed`, through the SDK's own [typed-refusal bridge](https://docs.donkey-kit.dev/errors.md). The
mapping is what lets an agent that calls `invoke_async` directly, as here, raise
the typed error itself.

## Run it through conformance

The demo's `build(donkey)` factory is exactly the shape the customer-facing
[conformance plugin](https://docs.donkey-kit.dev/testing.md) drives, so the same agent can be held to the
four public scenarios:

```bash
pytest --donkey-conformance --donkey-agent=examples.strands.main:build
```

CI runs both the demo and this conformance pass on every pull request (the
`strands-demo` job), and the nightly matrix re-runs them against the newest
Strands release.

  **Asserted exemptions.** Strands passes the conformance scenarios it is held
  to, and records three asserted exemptions, each with its reason, in the
  [exemptions table](https://github.com/Donkey-Development-Kit/donkey-development-kit#conformance-exemptions),
  all on the MCP `ToolSet.strands()` binding: it binds each server as one
  `MCPClient`, so two servers exposing a tool of the same name collide, and
  `MCPClient` returns an MCP tool denial or an MCP policy refusal as an error
  tool result rather than raising it.

  **Honest note on the block.** The simulator triggers on the request *count*
  (`every=5`), not by scanning content — it replays a captured fixture, it is
  not a PII detector. The real gateway does the detection; here the SSN in
  ticket five just makes the blocked ticket read true. See
  [It replays; it does not evaluate](https://docs.donkey-kit.dev/simulator.md#how-the-simulator-works).

## Verification status

The proxy *contract* the demo depends on — the base URL shape (no `/v1`), the
`client_id`/`client_secret` header pair, the `/chat/completions` route and the
live-verified rejection shapes including PII — is **live-verified**. The
`OpenAIModel` constructor the factory calls is recorded in the
[verification ledger](https://github.com/Donkey-Development-Kit/donkey-development-kit/blob/main/docs/verified-apis.md)
with its evidence class. `Agent` and `invoke_async` are the framework's own
API: construction via the SDK factory is the verified surface, and everything
after is the framework's own runtime.

## Where to go next

- [Support triage on LangGraph](https://docs.donkey-kit.dev/scenarios/support-triage.md) — the same job on
  the first deep adapter.
- [Support triage with the OpenAI Agents SDK](https://docs.donkey-kit.dev/scenarios/support-triage-agents-sdk.md)
  — the same job on the second.
- [Support triage with Google ADK](https://docs.donkey-kit.dev/scenarios/support-triage-adk.md) — the same job
  on the third.
- [Support triage with Microsoft Agent Framework](https://docs.donkey-kit.dev/scenarios/support-triage-agent-framework.md)
  — the same job on the fifth.
- [Support triage with the Anthropic SDK](https://docs.donkey-kit.dev/scenarios/support-triage-anthropic.md)
  — the same job on the sixth.
- [Support triage with LlamaIndex](https://docs.donkey-kit.dev/scenarios/support-triage-llamaindex.md)
  — the same job on the seventh one.
- [Strands Agents](https://docs.donkey-kit.dev/frameworks/strands.md) — `model()`, the hooks, streaming and
  the manual equivalent.
- [Typed refusals](https://docs.donkey-kit.dev/errors.md) — the full exception taxonomy the block above lands
  in.
