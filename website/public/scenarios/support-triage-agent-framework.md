# Support triage with Microsoft Agent Framework

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

The [support-triage](https://docs.donkey-kit.dev/scenarios/support-triage.md) job, run on the fifth deep,
conformance-gated adapter (`BG §1.8`, promoted in #2135): an
`agent_framework.Agent` drafts a one-line reply to each of five support tickets,
and the fifth, which carries a customer's SSN, comes back as a **typed
refusal**. It is the same five tickets, the same simulator scenario and the same
assertions as the [LangGraph](https://docs.donkey-kit.dev/scenarios/support-triage.md),
[OpenAI Agents SDK](https://docs.donkey-kit.dev/scenarios/support-triage-agents-sdk.md),
[Google ADK](https://docs.donkey-kit.dev/scenarios/support-triage-adk.md) and
[Strands Agents](https://docs.donkey-kit.dev/scenarios/support-triage-strands.md) demos, so you can compare
the five frameworks line for line.

`pip install` to a drafted reply against the [local simulator](https://docs.donkey-kit.dev/simulator.md) only
— no Anypoint credentials, no real gateway.

## What it demonstrates

- **Runs with no gateway.** The demo boots the [local simulator](https://docs.donkey-kit.dev/simulator.md)
  in-process on an ephemeral port and points the SDK at it; the simulator
  ignores auth, so the credentials are throwaway placeholders.
- **The PII-masking branch actually executes.** The simulator runs the
  `pii_block:every=5` [scenario](https://docs.donkey-kit.dev/simulator.md#scenario-scripting): every fifth
  `POST /chat/completions` (the route the default `OpenAIChatCompletionClient`
  calls) is served the captured `pii-detected` **403**. The fifth ticket is
  blocked, and the refusal reaches your code as a typed
  [`PIIDetected`](https://docs.donkey-kit.dev/errors.md), not Agent Framework's generic `ChatClientException`.
- **Correlation reaches the agent for free.** Each ticket runs inside a
  [`donkey.run(id=...)`](https://docs.donkey-kit.dev/correlation.md) block. The agent logs the run id without
  it being passed through the run, and every model request carries it on the
  wire too.
- **Every governed call emits an OTel span**, refusals included, exported to a
  bundled local OTLP collector with [zero config](https://docs.donkey-kit.dev/telemetry.md). Agent Framework
  emits spans of its own on the same provider, so the demo checks for at least
  one span per governed call and does not claim an exact count.
- **One non-streamed call per ticket**, so each refusal is a single typed error
  at the end of the run.

## Run it

### Install the extras

```bash
pip install "donkey-kit[llm,agent_framework,local,otel]"
```

`agent_framework` brings the framework and the adapter, `local` the simulator,
`otel` the OpenTelemetry export path.

### Run the demo

From a checkout of the SDK's `python/` directory:

```bash
python -m examples.agent_framework.main
```

No environment setup: the demo boots its own simulator, sets its own throwaway
credentials, and stands up its own local OTLP collector. You'll see one drafted
reply per routine ticket, a `BLOCKED by policy — PIIDetected` line for the
PII-laden one, the remaining budget, and the count of spans exported. To build
the chat client against your own proxy instead, run it with `--live`.

## The governed core

The agent is ordinary Agent Framework code; the SDK touches it in two places.
First, the chat client is built off a shared `Donkey`, so it rides that
instance's governed transport. Second, the SDK's policy middleware is passed to
the `Agent`:

```python
from agent_framework import Agent

agent = Agent(
    client=donkey.agent_framework.chat_client("gpt-4o"),
    name="triage",
    instructions="Reply briefly.",
    middleware=[donkey.agent_framework.policy_middleware()],
)
```

`policy_middleware()` runs each call inside the SDK's
[typed-refusal bridge](https://docs.donkey-kit.dev/errors.md#typed-refusals-at-the-framework-boundary), so a
proxy refusal ends the run with its typed error (`PIIDetected`,
`TokenBudgetExceeded`, …) instead of the framework's generic
`ChatClientException`. The chat client sends with retries off, so a refused
request is sent once. The agent's `run()` needs no mapping code of its own:

```python
async def run(self, text):
    response = await self._agent.run(text)
    return str(response.text)
```

The caller binds a run id per ticket and catches the typed refusal:

```python
async with donkey.run(id=f"ticket-{i}"):
    try:
        reply = await agent.run(f"Draft a one-line support reply to: {ticket}")
    except PIIDetected as refusal:
        print(f"  ticket {i}: BLOCKED by policy — PIIDetected ({refusal.policy})")
```

## Run it through conformance

The demo's `build(donkey)` factory is exactly the shape the customer-facing
[conformance plugin](https://docs.donkey-kit.dev/testing.md) drives, so the same agent can be held to the
four public scenarios:

```bash
pytest --donkey-conformance --donkey-agent=examples.agent_framework.main:build
```

CI runs both the demo and this conformance pass on every pull request (the
`agent-framework-demo` job), and the nightly matrix re-runs them against the
newest `agent-framework` release.

  **One asserted exemption.** Agent Framework passes the conformance scenarios
  it is held to, and records a single asserted exemption with its reason in the
  [exemptions table](https://github.com/Donkey-Development-Kit/donkey-development-kit#conformance-exemptions),
  on the MCP `ToolSet.agent_framework()` binding: it binds each server as one
  `MCPStreamableHTTPTool`, so two servers exposing a tool of the same name
  collide.

  **Honest note on the block.** The simulator triggers on the request *count*
  (`every=5`), not by scanning content — it replays a captured fixture, it is
  not a PII detector. The real gateway does the detection; here the SSN in
  ticket five just makes the blocked ticket read true. See
  [It replays; it does not evaluate](https://docs.donkey-kit.dev/simulator.md#how-the-simulator-works).

## Verification status

The proxy *contract* the demo depends on — the base URL shape (no `/v1`), the
`client_id`/`client_secret` header pair, the `/chat/completions` route and the
live-verified rejection shapes including PII — is **live-verified**. The chat
client constructors the factory calls are recorded in the
[verification ledger](https://github.com/Donkey-Development-Kit/donkey-development-kit/blob/main/docs/verified-apis.md)
with their evidence class. `Agent` and `Agent.run` are the framework's own API:
construction via the SDK factory is the verified surface, and everything after
is the framework's own runtime.

## Where to go next

- [Support triage on LangGraph](https://docs.donkey-kit.dev/scenarios/support-triage.md) — the same job on
  the first deep adapter.
- [Support triage with the OpenAI Agents SDK](https://docs.donkey-kit.dev/scenarios/support-triage-agents-sdk.md)
  — the same job on the second.
- [Support triage with Google ADK](https://docs.donkey-kit.dev/scenarios/support-triage-adk.md) — the same job
  on the third.
- [Support triage with Strands Agents](https://docs.donkey-kit.dev/scenarios/support-triage-strands.md) — the
  same job on the fourth.
- [Support triage with the Anthropic SDK](https://docs.donkey-kit.dev/scenarios/support-triage-anthropic.md) —
  the same job on the sixth deep adapter, through `messages.create`.
- [Support triage with LlamaIndex](https://docs.donkey-kit.dev/scenarios/support-triage-llamaindex.md)
  — the same job on the seventh deep adapter, through `OpenAILike.acomplete`.
- [Microsoft Agent Framework](https://docs.donkey-kit.dev/frameworks/agent-framework.md) —
  `chat_client()`, `policy_middleware()`, which API to call and the manual
  equivalent.
- [Typed refusals](https://docs.donkey-kit.dev/errors.md) — the full exception taxonomy the block above lands
  in.
