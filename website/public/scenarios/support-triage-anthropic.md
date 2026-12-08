# Support triage with the Anthropic SDK

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

The [support-triage](https://docs.donkey-kit.dev/scenarios/support-triage.md) job, run on the sixth deep,
conformance-gated adapter (`BG §1.8`, promoted in #2136): a native
`anthropic.AsyncAnthropic` client, from `donkey.anthropic.client()`, drafts a
one-line reply to each of five support tickets through `messages.create`, and
the fifth, which carries a customer's SSN, comes back as a **typed refusal**. It
is the same five tickets, the same simulator scenario and the same assertions as
the [LangGraph](https://docs.donkey-kit.dev/scenarios/support-triage.md),
[OpenAI Agents SDK](https://docs.donkey-kit.dev/scenarios/support-triage-agents-sdk.md),
[Google ADK](https://docs.donkey-kit.dev/scenarios/support-triage-adk.md),
[Strands Agents](https://docs.donkey-kit.dev/scenarios/support-triage-strands.md) and
[Microsoft Agent Framework](https://docs.donkey-kit.dev/scenarios/support-triage-agent-framework.md) demos, so
you can compare the six frameworks line for line.

`pip install` to a drafted reply against the [local simulator](https://docs.donkey-kit.dev/simulator.md) only
— no Anthropic credentials, no real gateway.

## What it demonstrates

- **Runs with no gateway.** The demo boots the [local simulator](https://docs.donkey-kit.dev/simulator.md)
  in-process on an ephemeral port and points the SDK at it. The simulator
  ignores auth, so the credentials are throwaway placeholders. It serves the
  native Anthropic ingress, `POST …/v1/messages`, which is the route this client
  calls.
- **The PII-masking branch actually executes.** The simulator runs the
  `pii_block:every=5` [scenario](https://docs.donkey-kit.dev/simulator.md#scenario-scripting). It counts every
  model route it serves, so the fifth `messages.create` is served the captured
  `pii-detected` **403**. The fifth ticket is blocked, and the refusal reaches
  your code as a typed [`PIIDetected`](https://docs.donkey-kit.dev/errors.md), not the SDK's
  `APIStatusError`.
- **Correlation reaches the agent for free.** Each ticket runs inside a
  [`donkey.run(id=...)`](https://docs.donkey-kit.dev/correlation.md) block. The agent logs the run id without
  it being passed through the run, and every request carries it on the wire too.
- **Every governed call emits an OTel span**, refusals included, exported to a
  bundled local OTLP collector with [zero config](https://docs.donkey-kit.dev/telemetry.md). The demo checks
  for at least one span per governed call and does not claim an exact count.
- **One non-streamed call per ticket**, so each refusal is a single typed error
  at the end of the run.

## Run it

### Install the extras

```bash
pip install "donkey-kit[llm,anthropic,local,otel]"
```

`anthropic` brings the SDK and the adapter, `local` the simulator, `otel` the
OpenTelemetry export path.

### Run the demo

From a checkout of the SDK's `python/` directory:

```bash
python -m examples.anthropic.main
```

No environment setup: the demo boots its own simulator, sets its own throwaway
credentials, and stands up its own local OTLP collector. You'll see one drafted
reply per routine ticket, a `BLOCKED by policy — PIIDetected` line for the
PII-laden one, the remaining budget, and the count of spans exported. The model
defaults to `claude-haiku-4-5-20251001`; set `DEMO_MODEL` to use another. To
construct the client against your own `Format=Anthropic` proxy instead, run it
with `--live`.

## The governed core

The client is ordinary Anthropic SDK code; the SDK touches it in one place. It is
built off a shared `Donkey`, so it rides that instance's governed transport, with
the proxy headers and retries off:

```python
from donkey_kit import Donkey

async with Donkey.from_env() as donkey:
    client = donkey.anthropic.client()   # native AsyncAnthropic
```

The agent makes one native call per turn, and maps a proxy refusal to the typed
error. The SDK raises `APIStatusError` for the 403; `classify()` types it from
the response:

```python
from anthropic import APIStatusError
from donkey_kit.core.errors import classify

async def run(self, text):
    try:
        return await self._client.messages.create(
            model=self._model_id,
            max_tokens=256,
            system="Reply briefly.",
            messages=[{"role": "user", "content": text}],
        )
    except APIStatusError as exc:
        raise classify(exc.response) from exc
```

The caller binds a run id per ticket and catches the typed refusal:

```python
async with donkey.run(id=f"ticket-{i}"):
    try:
        reply = await agent.run(f"Draft a one-line support reply to: {ticket}")
    except PIIDetected as refusal:
        print(f"  ticket {i}: BLOCKED by policy — PIIDetected ({refusal.policy})")
```

There is no sync client: `client()` builds the async `AsyncAnthropic` only (#736),
so the demo runs its tickets on an event loop.

## Run it through conformance

The demo's `build(donkey)` factory is exactly the shape the customer-facing
[conformance plugin](https://docs.donkey-kit.dev/testing.md) drives, so the same agent can be held to the
four public scenarios:

```bash
pytest --donkey-conformance --donkey-agent=examples.anthropic.main:build
```

CI runs both the demo and this conformance pass on every pull request (the
`anthropic-demo` job). That job installs against the committed lock
`python/constraints/anthropic-demo-py3.11.txt`, which pins the 2.x major of
`anthropic`; the `anthropic-stacks` legs cover `anthropic>=1` and `anthropic<1`,
and the nightly matrix re-runs the conformance pass against the newest
`anthropic` release.

  **No asserted exemptions.** The Anthropic SDK passes all four public
  scenarios in full-transport injection, so none is listed in the
  [exemptions table](https://github.com/Donkey-Development-Kit/donkey-development-kit#conformance-exemptions).

  **Honest note on the block.** The simulator triggers on the request *count*
  (`every=5`), not by scanning content — it replays a captured fixture, it is
  not a PII detector. The real gateway does the detection; here the SSN in
  ticket five just makes the blocked ticket read true. See
  [It replays; it does not evaluate](https://docs.donkey-kit.dev/simulator.md#how-the-simulator-works).

## Verification status

The proxy *contract* the demo depends on — the base URL shape (no `/v1`), the
`client_id`/`client_secret` header pair, the native `/v1/messages` route on a
`Format=Anthropic` proxy and the live-verified rejection shapes including PII —
is **live-verified**. The client constructor the factory calls is recorded in the
[verification ledger](https://github.com/Donkey-Development-Kit/donkey-development-kit/blob/main/docs/verified-apis.md)
with its evidence class. `messages.create` is the SDK's own API; the SDK builds
the client and the transport, and everything after is Anthropic's own runtime.

## Where to go next

- [Support triage on LangGraph](https://docs.donkey-kit.dev/scenarios/support-triage.md) — the same job on
  the first deep adapter.
- [Support triage with the OpenAI Agents SDK](https://docs.donkey-kit.dev/scenarios/support-triage-agents-sdk.md)
  — the same job on the second.
- [Support triage with Google ADK](https://docs.donkey-kit.dev/scenarios/support-triage-adk.md) — the same job
  on the third.
- [Support triage with Strands Agents](https://docs.donkey-kit.dev/scenarios/support-triage-strands.md) — the
  same job on the fourth.
- [Support triage with Microsoft Agent Framework](https://docs.donkey-kit.dev/scenarios/support-triage-agent-framework.md)
  — the same job on the fifth.
- [Support triage with LlamaIndex](https://docs.donkey-kit.dev/scenarios/support-triage-llamaindex.md)
  — the same job on the seventh.
- [Anthropic SDK](https://docs.donkey-kit.dev/frameworks/anthropic.md) — `client()`, `connection_kwargs()`,
  the native Anthropic route and the manual equivalent.
- [Typed refusals](https://docs.donkey-kit.dev/errors.md) — the full exception taxonomy the block above lands
  in.
