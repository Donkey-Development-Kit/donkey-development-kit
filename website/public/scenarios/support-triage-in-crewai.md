# Support triage in CrewAI

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

Five support tickets, one with a customer's SSN. This tutorial builds the agent
as a CrewAI `Agent`, `Task` and `Crew`, binds one governed tool, and handles the
PII-laden ticket by **catching the refusal at the boundary**, masking the SSN and
resending it, instead of dropping it. It runs against the
[local simulator](https://docs.donkey-kit.dev/simulator.md) only, with no Anypoint credentials and no real
gateway.

This is the Local path of the framework tutorial (`BG §1.8`). The finished
project is `python/examples/tutorials/support-triage/crewai/` in the SDK
repository. For the LangGraph version of the same job, whose refusal handler
masks and resends inside the SDK, see [Support triage](https://docs.donkey-kit.dev/scenarios/support-triage.md).

Video: [Support triage in CrewAI](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-tutorial-support-triage-crewai.mp4) (4:35)

  **CrewAI is supported at `connection_kwargs()` only, and that changes one
  step.** CrewAI's native OpenAI provider builds its own HTTP client, so no
  request goes through the SDK's transport. A handler registered with
  `donkey.on(PIIDetected).call(...)` is never called, there is no run
  correlation ID, and `donkey.last_call` is unavailable. The gateway's refusal
  reaches your code as the provider's own `openai.PermissionDeniedError`.
  This tutorial turns it into a typed `PIIDetected` itself with `classify()`,
  masks the ticket and re-runs it in the caller. See the
  [CrewAI adapter notes](https://docs.donkey-kit.dev/frameworks/crewai.md#notes).

## What it demonstrates

- **A native object, governed.** `donkey.crewai.llm()` returns CrewAI's own
  `OpenAICompletion` (a `crewai.BaseLLM`) pointed at the proxy with the SDK's
  headers. `Agent`, `Task` and `Crew` are plain CrewAI.
- **A governed tool.** `@Donkey.tool` registers `lookup_customer` with the SDK
  (its docstring becomes the tool description) and the same function, wrapped
  with CrewAI's `tool`, is given to the agent.
- **A handled refusal, in the caller.** The simulator's `pii_block:every=5`
  [scenario](https://docs.donkey-kit.dev/simulator.md#scenario-scripting) serves the fifth call a captured
  `pii-detected` **403**. The caller catches `openai.APIStatusError`, turns it
  into `PIIDetected` with `classify(err.response)`, masks the SSN and resends
  once, so the ticket gets a draft rather than an exception.
- **No retry of a refusal.** CrewAI re-runs a failed task twice by default, which
  would re-send a refusal the gateway has already decided. The agent sets
  `max_retry_limit=0`.
- **Tested.** The project's pytest starts `donkey mock` itself and asserts four
  drafted replies and one masked one, plus that a `donkey.on` handler is not
  called; `donkey test` runs the [conformance suite](https://docs.donkey-kit.dev/testing.md) over the same
  `build` factory, where every scenario is an asserted exemption for the reason
  above. Both run in CI.

## Run it

### Install the extras

```bash
pip install "donkey-kit[llm,cli,crewai,local,otel]"
```

### Start the local gateway

```bash
donkey mock --port 8080 --scenario pii_block:every=5
```

### Run the agent

In a second terminal, from `python/examples/tutorials/support-triage/crewai/`:

```bash
export DONKEY_LLM_PROXY_URL=http://127.0.0.1:8080
export DONKEY_LLM_PROXY_CLIENT_ID=local
export DONKEY_LLM_PROXY_CLIENT_SECRET=local
python triage.py
```

```text
  ticket-1: drafted
  ticket-2: drafted
  ticket-3: drafted
  ticket-4: drafted
  PIIDetected, masked and resent
  ticket-5: masked
```

CrewAI also prints its own console panels and event-bus warnings around these
lines; they are CrewAI's, not the SDK's.

### Test it

```bash
python -m pytest -q
donkey test --agent triage:build
```

The pytest asserts `["drafted"] * 4 + ["masked"]`. `donkey test` reports
`0 passed, 0 failed, 4 exempt`: each of the four conformance checks is an
asserted exemption, because CrewAI's calls never pass through the client the
suite observes.

## The governed core

The model comes off the shared `Donkey` and is handed to the agent along with the
tool:

```python
agent = Agent(
    role="Support triage",
    goal="Draft a one-line reply to a support ticket.",
    backstory="You answer support tickets briefly.",
    llm=donkey.crewai.llm("gpt-4o"),
    tools=[lookup_customer_tool],
    max_retry_limit=0,
)
```

If you would rather build the model yourself, the governed kwargs are
`LLM(model="openai/gpt-4o", **donkey.crewai.connection_kwargs())`.

Each ticket is one `Task` in a one-agent `Crew`. A refusal comes out of
`kickoff_async` as the provider's own error, so the caller classifies it:

```python
try:
    await agent.run(prompt)
    return "drafted"
except openai.APIStatusError as err:
    refusal = classify(err.response)
    if not isinstance(refusal, PIIDetected):
        raise
await agent.run(redact(prompt))
return "masked"
```

Anything that is not a `PIIDetected` is re-raised. The resend happens once and is
not guarded further: a ticket that is still refused after masking raises to the
caller.

  **Honest note on the block.** The simulator triggers on the request *count*
  (`every=5`), not by scanning content: it replays a captured fixture and is not
  a PII detector. The real gateway does the detection; the SSN in ticket five
  only makes the masked ticket read true. See
  [It replays; it does not evaluate](https://docs.donkey-kit.dev/simulator.md#how-the-simulator-works).

## Verification status

CrewAI is supported at `connection_kwargs()` only and is not conformance-tested.
The proxy contract this depends on (base URL shape, header pair,
`/chat/completions` route, and the PII rejection shape) is **live-verified**. The
simulator run above is **offline-verified**. A governed path against a real
gateway is not part of this page, and the SDK's typed refusal handlers and
correlation do not apply to CrewAI calls.

## Where to go next

- [CrewAI adapter](https://docs.donkey-kit.dev/frameworks/crewai.md): `llm()`, `connection_kwargs()` and the
  limitations of CrewAI's own transport.
- [Support triage](https://docs.donkey-kit.dev/scenarios/support-triage.md): the same job in LangGraph, with a
  refusal handler that masks and resends inside the SDK.
- [Typed refusals](https://docs.donkey-kit.dev/errors.md): the taxonomy `classify()` returns from.
- [Testing](https://docs.donkey-kit.dev/testing.md): the conformance suite `donkey test` runs.
