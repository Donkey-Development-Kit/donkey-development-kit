# Support triage in LlamaIndex

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

Five support tickets, one with a customer's SSN. This tutorial builds the agent
as a LlamaIndex `FunctionAgent`, binds one governed tool, and registers a
**refusal handler** so the PII-laden ticket is masked and resent instead of
dropped. It runs against the [local simulator](https://docs.donkey-kit.dev/simulator.md) only, with no
Anypoint credentials and no real gateway.

This is the Local path of the framework tutorial (`BG §1.8`). The finished
project is `python/examples/tutorials/support-triage/llamaindex/` in the SDK
repository. For the shorter, completion-only version of the same job, see
[Support triage with LlamaIndex](https://docs.donkey-kit.dev/scenarios/support-triage-llamaindex.md).

Video: [Support triage in LlamaIndex](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-tutorial-support-triage-llamaindex.mp4) (3:42)

## What it demonstrates

- **A native object, governed.** `donkey.llamaindex.llm()` returns a normal
  `OpenAILike` that rides the shared `Donkey`'s transport. `FunctionAgent` and
  `FunctionTool` are plain LlamaIndex.
- **A governed tool.** `@Donkey.tool` registers `lookup_customer` with the SDK
  (its docstring becomes the tool description) and the same function is wrapped
  in a `FunctionTool` and handed to the agent.
- **A handled refusal.** The simulator's `pii_block:every=5`
  [scenario](https://docs.donkey-kit.dev/simulator.md#scenario-scripting) serves the fifth call a captured
  `pii-detected` **403**. A handler registered with
  `donkey.on(PIIDetected).call(...)` masks the SSN in the request body and
  resends it once, so the ticket gets a draft rather than an exception.
- **Correlation for free.** Each ticket runs in `donkey.run(id=...)`; the run id
  appears in the agent's own log line, with no state
  threading. See [Correlation](https://docs.donkey-kit.dev/correlation.md).
- **Tested.** The project's pytest starts `donkey mock` itself and asserts four
  drafted replies and one masked one; `donkey test` runs the
  [conformance suite](https://docs.donkey-kit.dev/testing.md) over the same `build` factory. Both run in CI.

## Run it

### Install the extras

```bash
pip install "donkey-kit[llm,cli,llamaindex,local,otel]"
```

### Start the local gateway

```bash
donkey mock --port 8080 --scenario pii_block:every=5
```

### Run the agent

In a second terminal, from `python/examples/tutorials/support-triage/llamaindex/`:

```bash
export DONKEY_LLM_PROXY_URL=http://127.0.0.1:8080
export DONKEY_LLM_PROXY_CLIENT_ID=local
export DONKEY_LLM_PROXY_CLIENT_SECRET=local
python triage.py
```

```text
  run: ticket-1
  ticket-1: drafted
  run: ticket-2
  ticket-2: drafted
  run: ticket-3
  ticket-3: drafted
  run: ticket-4
  ticket-4: drafted
  run: ticket-5
  ticket-5: PIIDetected, masked and resent
  ticket-5: masked
budget remaining: 97500 tokens
```

### Test it

```bash
python -m pytest -q
donkey test --agent triage:build
```

The pytest asserts `["drafted"] * 4 + ["masked"]`. `donkey test` runs the four
conformance checks against `triage:build`.

## The governed core

The model comes off the shared `Donkey`, and the tool is wrapped and handed to
the agent:

```python
model = donkey.llamaindex.llm("gpt-4o")
agent = FunctionAgent(tools=[FunctionTool.from_defaults(fn=lookup_customer)], llm=model)
```

The run wraps the agent call in `typed_refusals()`, so a gateway refusal
surfaces as its typed exception rather than the openai client's
`APIStatusError`:

```python
async def run(self, text: str) -> str:
    with typed_refusals():
        response = await self._agent.run(user_msg=text)
    return str(response)
```

The handler receives a `RefusalContext`. `ctx.body` is a deep copy of the
request, so masking it never touches the original, and `ctx.resend(json=...)`
sends the masked body through the same governed transport:

```python
def mask_and_resend(ctx: RefusalContext) -> None:
    ctx.resend(json=redact(ctx.body or {}))

donkey.on(PIIDetected).call(mask_and_resend)
```

The handler is `max_times`-bounded by default, so a body that is still refused
after masking raises `PIIDetected` to the caller instead of looping.

  **Honest note on the block.** The simulator triggers on the request *count*
  (`every=5`), not by scanning content: it replays a captured fixture and is not
  a PII detector. The real gateway does the detection; the SSN in ticket five
  only makes the masked ticket read true. See
  [It replays; it does not evaluate](https://docs.donkey-kit.dev/simulator.md#how-the-simulator-works).

## Verification status

The proxy contract this depends on (base URL shape, header pair,
`/chat/completions` route, and the PII rejection shape) is **live-verified**.
The simulator run above is **offline-verified**. A governed path against a real
gateway is not part of this page until the adapter is recorded there.

## Where to go next

- [Support triage with LlamaIndex](https://docs.donkey-kit.dev/scenarios/support-triage-llamaindex.md): the
  completion-only version of this job.
- [LlamaIndex adapter](https://docs.donkey-kit.dev/frameworks/llamaindex.md): `llm()`, `typed_refusals()`
  and `connection_kwargs()`.
- [Typed refusals](https://docs.donkey-kit.dev/errors.md): the taxonomy the handler above sits on.
- [Testing](https://docs.donkey-kit.dev/testing.md): the conformance suite `donkey test` runs.
