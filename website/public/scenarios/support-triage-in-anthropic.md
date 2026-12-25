# Support triage in the Anthropic SDK

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

Five support tickets, one with a customer's SSN. This tutorial builds the agent
on the native Anthropic client with a small tool-use loop you write, binds one
governed tool, and registers a **refusal handler** so the PII-laden ticket is
masked and resent instead of dropped. It runs against the
[local simulator](https://docs.donkey-kit.dev/simulator.md) only, with no Anthropic credentials and no real
gateway.

This is the Local path of the framework tutorial (`BG §1.8`). The finished
project is `python/examples/tutorials/support-triage/anthropic/` in the SDK
repository. For the shorter version of the same job with no tool or handler, see
[Support triage with the Anthropic SDK](https://docs.donkey-kit.dev/scenarios/support-triage-anthropic.md).

Video: [Support triage in the Anthropic SDK](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-tutorial-support-triage-anthropic.mp4) (4:50)

## What it demonstrates

- **A native object, governed.** `donkey.anthropic.client()` returns a real
  `anthropic.AsyncAnthropic` that rides the shared `Donkey`'s transport.
  `messages.create` is plain Anthropic. The Anthropic SDK has no graph or agent
  object, so the loop around it is a dozen lines of your own.
- **A governed tool.** `@Donkey.tool` registers `lookup_customer` with the SDK
  (its docstring becomes the tool description). The Anthropic SDK takes a tool as
  a JSON schema, so the schema is written once and the loop runs the function when
  the model answers with a `tool_use` block.
- **A handled refusal.** The simulator's `pii_block:every=5`
  [scenario](https://docs.donkey-kit.dev/simulator.md#scenario-scripting) serves the fifth call a captured
  `pii-detected` **403**. A handler registered with
  `donkey.on(PIIDetected).call(...)` masks the SSN in the request body and
  resends it once, so the ticket gets a draft rather than an exception.
- **Correlation for free.** Each ticket runs in `donkey.run(id=...)`; the run id
  appears in the agent's own log line, with no state threading.
  See [Correlation](https://docs.donkey-kit.dev/correlation.md).
- **Tested.** The project's pytest starts `donkey mock` itself and asserts four
  drafted replies and one masked one; `donkey test` runs the
  [conformance suite](https://docs.donkey-kit.dev/testing.md) over the same `build` factory. Both run in CI.

## Run it

### Install the extras

```bash
pip install "donkey-kit[llm,cli,anthropic,local,otel]"
```

### Start the local gateway

```bash
donkey mock --port 8080 --scenario pii_block:every=5
```

### Run the agent

In a second terminal, from `python/examples/tutorials/support-triage/anthropic/`:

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

The pytest asserts `["drafted"] * 4 + ["masked"]`, and that the loop runs the
tool and sends its result back. `donkey test` runs the four conformance checks
against `triage:build`.

## The governed core

The client comes off the shared `Donkey`. The model ID is a per-call argument,
not a constructor one, so `build` keeps it beside the client:

```python
def build(donkey: Donkey) -> Triage:
    model = os.environ.get("TRIAGE_MODEL", "claude-haiku-4-5-20251001")
    return Triage(donkey.anthropic.client(), model)
```

The tool is bound by passing its schema on every call. When the model replies
with `stop_reason == "tool_use"`, the loop runs the function and sends the
result back. The call is wrapped so a gateway refusal surfaces as its typed
exception rather than the SDK's `APIStatusError`:

```python
try:
    reply = await self._client.messages.create(
        model=self._model,
        max_tokens=256,
        tools=[LOOKUP_CUSTOMER_TOOL],
        messages=messages,
    )
except APIStatusError as exc:
    raise classify(exc.response) from exc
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

  **A real gateway needs a `Format=Anthropic` proxy.** The native Messages route
  is only served by a proxy provisioned with the Anthropic ingress Format. See
  the [Anthropic adapter](https://docs.donkey-kit.dev/frameworks/anthropic.md).

## Verification status

The proxy contract this depends on (base URL shape, header pair, the native
`/v1/messages` route, and the PII rejection shape) is **live-verified**. The
simulator run above is **offline-verified**. The simulator never answers with a
`tool_use` block, so the tool loop is covered by a unit test with a stand-in
client, not by the mock. A governed path against a real gateway is not part of
this page until the adapter is recorded there.

## Where to go next

- [Support triage with the Anthropic SDK](https://docs.donkey-kit.dev/scenarios/support-triage-anthropic.md):
  the shorter demo of the same adapter.
- [Anthropic SDK adapter](https://docs.donkey-kit.dev/frameworks/anthropic.md): `client()` and the
  `Format=Anthropic` requirement.
- [Typed refusals](https://docs.donkey-kit.dev/errors.md): the taxonomy the handler above sits on.
- [Testing](https://docs.donkey-kit.dev/testing.md): the conformance suite `donkey test` runs.
