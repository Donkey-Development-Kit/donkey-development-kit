# Support triage with LlamaIndex

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

The [support-triage](https://docs.donkey-kit.dev/scenarios/support-triage.md) job, run on the seventh deep,
conformance-gated adapter (`BG §1.8`, promoted in #2137): a native
`llama_index.llms.openai_like.OpenAILike`, from `donkey.llamaindex.llm()`, drafts a
one-line reply to each of five support tickets through `acomplete`, and the
fifth, which carries a customer's SSN, comes back as a **typed refusal**. It is
the same five tickets, the same simulator scenario and the same assertions as
the [LangGraph](https://docs.donkey-kit.dev/scenarios/support-triage.md),
[OpenAI Agents SDK](https://docs.donkey-kit.dev/scenarios/support-triage-agents-sdk.md),
[Google ADK](https://docs.donkey-kit.dev/scenarios/support-triage-adk.md),
[Strands Agents](https://docs.donkey-kit.dev/scenarios/support-triage-strands.md),
[Microsoft Agent Framework](https://docs.donkey-kit.dev/scenarios/support-triage-agent-framework.md) and
[Anthropic SDK](https://docs.donkey-kit.dev/scenarios/support-triage-anthropic.md) demos, so you can compare
the seven frameworks line for line.

`pip install` to a drafted reply against the [local simulator](https://docs.donkey-kit.dev/simulator.md) only
— no OpenAI credentials, no real gateway.

## What it demonstrates

- **Runs with no gateway.** The demo boots the [local simulator](https://docs.donkey-kit.dev/simulator.md)
  in-process on an ephemeral port and points the SDK at it. The simulator
  ignores auth, so the credentials are throwaway placeholders. `OpenAILike` is
  built with `is_chat_model=True`, so it calls the chat-completions route the
  simulator serves.
- **The PII-masking branch actually executes.** The simulator runs the
  `pii_block:every=5` [scenario](https://docs.donkey-kit.dev/simulator.md#scenario-scripting). It counts every
  model route it serves, so the fifth `acomplete` is served the captured
  `pii-detected` **403**. The fifth ticket is blocked, and inside
  `typed_refusals()` the refusal reaches your code as a typed
  [`PIIDetected`](https://docs.donkey-kit.dev/errors.md), not the openai SDK's `APIStatusError`.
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
pip install "donkey-kit[llm,llamaindex,local,otel]"
```

`llamaindex` brings the framework and the adapter, `local` the simulator, `otel`
the OpenTelemetry export path.

### Run the demo

From a checkout of the SDK's `python/` directory:

```bash
python -m examples.llamaindex.main
```

No environment setup: the demo boots its own simulator, sets its own throwaway
credentials, and stands up its own local OTLP collector. You'll see one drafted
reply per routine ticket, a `BLOCKED by policy — PIIDetected` line for the
PII-laden one, the remaining budget, and the count of spans exported. The model
defaults to `gpt-4o`; set `DEMO_MODEL` to use another. To construct the
`OpenAILike` against your own proxy instead, run it with `--live`.

## The governed core

The LLM is ordinary LlamaIndex code; the SDK touches it in one place. It is built
off a shared `Donkey`, so it rides that instance's governed transport, with the
proxy headers and retries off:

```python
from donkey_kit import Donkey

async with Donkey.from_env() as donkey:
    llm = donkey.llamaindex.llm("gpt-4o")   # native OpenAILike
```

The agent makes one native call per turn inside `typed_refusals()`. `OpenAILike`
raises the openai SDK's `APIStatusError` for the 403, and the bridge types it
from the response:

```python
from donkey_kit import typed_refusals

async def run(self, text):
    with typed_refusals():
        return await self._model.acomplete(text)
```

The caller binds a run id per ticket and catches the typed refusal:

```python
async with donkey.run(id=f"ticket-{i}"):
    try:
        reply = await agent.run(f"Draft a one-line support reply to: {ticket}")
    except PIIDetected as refusal:
        print(f"  ticket {i}: BLOCKED by policy — PIIDetected ({refusal.policy})")
```

Without `typed_refusals()` the same refusal surfaces as LlamaIndex's generic
`APIStatusError`. See [Typed refusals](https://docs.donkey-kit.dev/frameworks/llamaindex.md#typed-refusals).

## Run it through conformance

The demo's `build(donkey)` factory is exactly the shape the customer-facing
[conformance plugin](https://docs.donkey-kit.dev/testing.md) drives, so the same agent can be held to the
four public scenarios:

```bash
pytest --donkey-conformance --donkey-agent=examples.llamaindex.main:build
```

CI runs both the demo and this conformance pass on every pull request (the
`llamaindex-demo` job). That job installs against the committed lock
`python/constraints/llamaindex-demo-py3.11.txt`, and the nightly matrix re-runs
the conformance pass against the newest `llama-index-llms-openai-like` release.

  **No asserted exemptions.** LlamaIndex passes all four public scenarios in
  full-transport injection, so none is listed in the
  [exemptions table](https://github.com/Donkey-Development-Kit/donkey-development-kit#conformance-exemptions).

  **Honest note on the block.** The simulator triggers on the request *count*
  (`every=5`), not by scanning content — it replays a captured fixture, it is
  not a PII detector. The real gateway does the detection; here the SSN in
  ticket five just makes the blocked ticket read true. See
  [It replays; it does not evaluate](https://docs.donkey-kit.dev/simulator.md#how-the-simulator-works).

## Verification status

The proxy *contract* the demo depends on — the base URL shape (no `/v1`), the
`client_id`/`client_secret` header pair, the chat-completions route and the
live-verified rejection shapes including PII — is **live-verified**. The
constructor the factory calls is recorded in the
[verification ledger](https://github.com/Donkey-Development-Kit/donkey-development-kit/blob/main/docs/verified-apis.md)
with its evidence class. `acomplete` is LlamaIndex's own API; the SDK builds the
`OpenAILike` and the transport, and everything after is LlamaIndex's own runtime.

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
- [Support triage with the Anthropic SDK](https://docs.donkey-kit.dev/scenarios/support-triage-anthropic.md)
  — the same job on the sixth.
- [LlamaIndex](https://docs.donkey-kit.dev/frameworks/llamaindex.md) — `llm()`, `connection_kwargs()`,
  `typed_refusals()` and the manual equivalent.
- [Typed refusals](https://docs.donkey-kit.dev/errors.md) — the full exception taxonomy the block above lands
  in.
