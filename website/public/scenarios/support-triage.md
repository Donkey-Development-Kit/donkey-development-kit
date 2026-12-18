# Support triage

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

A support agent drafts a one-line reply to each ticket in a queue. Most are
routine; one contains a customer's SSN. On a bare `base_url` that PII-laden call
sails straight through to the model. Through a governed proxy it comes back as a
**typed refusal** — and the branch that handles it is a branch you can watch
execute *before* it runs on real data.

This is the Local path of the support-triage tutorial (`BG §1.8`): a LangGraph
agent you can build from scratch and run against the [local simulator](https://docs.donkey-kit.dev/simulator.md)
only — no Anypoint credentials, no real gateway — exercising the governance
pieces below. The finished project is
`python/examples/tutorials/support-triage/local/` in the SDK repository.

Video: [Support triage with LangGraph](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-tutorial-support-triage.mp4) (3:30)

## What it demonstrates

- **Runs with no gateway.** The project reads its gateway from the environment.
  Locally that is the [local simulator](https://docs.donkey-kit.dev/simulator.md), started with `donkey mock`;
  the simulator ignores auth, so the credentials are throwaway placeholders.
- **The PII branch actually executes.** The simulator runs the
  `pii_block:every=5` [scenario](https://docs.donkey-kit.dev/simulator.md#scenario-scripting) — every fifth
  model call is served a captured `pii-detected` **403**. The fifth ticket (the
  one with the SSN) is blocked, and the refusal surfaces out of the LangGraph run
  as a typed [`PIIDetected`](https://docs.donkey-kit.dev/errors.md), not a framework-wrapped generic error.
- **Correlation reaches every node for free.** Each ticket runs inside a
  [`donkey.run(id=...)`](https://docs.donkey-kit.dev/correlation.md) block; the run id shows up in a graph
  node's own log line without being threaded through graph state, because
  LangGraph runs nodes on context-copying `asyncio` tasks.
- **The same project is tested.** Its pytest starts `donkey mock` itself and
  asserts four drafted replies and one block, and `donkey test` runs the
  [conformance suite](https://docs.donkey-kit.dev/testing.md) over the same `build` factory. Both run in CI on
  every change to the SDK.

## Run it

### Install the extras

```bash
pip install "donkey-kit[llm,cli,langgraph,local,otel]"
```

`langgraph` brings the framework and the adapter, `local` and `cli` the simulator
and the `donkey` command, `otel` the OpenTelemetry export path.

### Start the local gateway

In one terminal, serve the simulator with the one scenario the tutorial relies on:
every fifth call is a PII refusal.

```bash
donkey mock --port 8080 --scenario pii_block:every=5
```

Leave it running until the `Uvicorn running` line appears.

### Run the agent

In a second terminal, from `python/examples/tutorials/support-triage/local/`
(in a clone of the SDK repository):

```bash
export DONKEY_LLM_PROXY_URL=http://127.0.0.1:8080
export DONKEY_LLM_PROXY_CLIENT_ID=local
export DONKEY_LLM_PROXY_CLIENT_SECRET=local
python triage.py
```

You'll see one `run:` line per ticket, a drafted reply for each routine ticket,
a `BLOCKED by policy, PIIDetected` line for the PII-laden one, and the remaining
budget:

```text
  run: ticket-1
  run: ticket-2
  run: ticket-3
  run: ticket-4
  run: ticket-5
  ticket 1: drafted
  ticket 2: drafted
  ticket 3: drafted
  ticket 4: drafted
  ticket 5: BLOCKED by policy, PIIDetected (pii-detection)
budget remaining: 1 tokens
```

### Test it

The tests start their own simulator, so the terminal from the previous step can
be stopped. From the same directory:

```bash
python -m pytest -q
donkey test --agent triage:build
```

The pytest asserts the four drafts and the one block. `donkey test` runs the four
conformance checks against `triage:build`, the factory you'd hand to a team's own
CI.

## The governed core

The project is ordinary LangGraph code. The SDK touches it in three places.
First, the model is built off a shared `Donkey`, so it rides that instance's
governed transport:

```python
def build(donkey: Donkey) -> Triage:
    model = donkey.langgraph.chat_model(os.environ.get("TRIAGE_MODEL", "gpt-4o"))
```

Second, the node that calls the model wraps the call in `typed_refusals()`, so a
proxy rejection comes back as a `DonkeyError` subclass instead of a
framework-wrapped generic error:

```python
from donkey_kit.integrations.langgraph import typed_refusals

async def call_model(state: State) -> dict[str, Any]:
    with typed_refusals():
        reply = await model.ainvoke(state["messages"])
    return {"messages": [reply]}
```

Third, the caller binds a run id per ticket and catches the typed refusal:

```python
async def triage_all(donkey: Donkey) -> list[str]:
    agent = build(donkey)
    outcomes: list[str] = []
    for i, ticket in enumerate(TICKETS, start=1):
        async with donkey.run(id=f"ticket-{i}"):
            try:
                await agent.run(f"Draft a one-line reply to: {ticket}")
                outcomes.append("drafted")
                print(f"  ticket {i}: drafted")
            except PIIDetected as refusal:
                outcomes.append("blocked")
                print(f"  ticket {i}: BLOCKED by policy, PIIDetected ({refusal.policy})")
    return outcomes
```

`triage_all` is the seam the test calls, so the same code path is what the
assertions cover.

  **Honest note on the block.** The simulator triggers on the request *count*
  (`every=5`), not by scanning content — it replays a captured fixture, it is
  not a PII detector. The real gateway does the detection; here the SSN in
  ticket five just makes the blocked ticket read true. See
  [It replays; it does not evaluate](https://docs.donkey-kit.dev/simulator.md#how-the-simulator-works).

## Ship the tools: the shipped path

The Local path runs the agent against the simulator. The shipped path puts the
tools on a real MCP server, publishes it to Exchange, exposes it through a
gateway, and binds it back into the agent through that gateway. The project is
`python/examples/tutorials/support-triage/shipped/` in the SDK repository.

Video: [Support triage, shipped](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-tutorial-support-triage-shipped.mp4) (1:41)

### Deploy the tools server

`tools.py` is a small [FastMCP](https://github.com/modelcontextprotocol/python-sdk)
server with two tools, `lookup_customer` and `find_article`, each registered with
`@Donkey.tool`. `Procfile` starts it as a web process and `requirements.txt`
pins the dependencies. It serves streamable HTTP at `/mcp/` on `$PORT`. Any
host that runs a Python web process will do; the live run used a Heroku app.

### Publish it

Set the endpoint in `.donkey-kit.toml` to the public URL the host gave you,
then, from `shipped/`:

```bash
donkey publish .
```

A first publish reports `published`. Running it again with nothing changed
reports `unchanged`. A version that has been published cannot be published again
with different content, so change the version (or the asset id) when the server
changes.

### Expose it through the gateway

```bash
donkey expose .
donkey verify .
```

`expose` deploys the asset behind the gateway with the MCP Support policy, and
`verify` checks that the deployed route matches what was published.

### Call it through the gateway

```bash
export TRIAGE_GATEWAY=<the gateway's name in your org>
python call_tools.py
```

`call_tools.py` discovers only the server it needs, binds `lookup_customer`
into LangGraph, and calls it. The reply comes back through the governed route,
not from the server directly.

Three things the live run turned up, each now handled in the project:

- **The gateway asks for `<upstream>/` with a trailing slash.** A server that
  answers `/mcp` with a `307` redirect to `/mcp` fails through the gateway, so
  `tools.py` serves `/mcp/` itself.
- **Unscoped discovery lists everything in the org.** `discover()` with no
  criteria includes every governed MCP server, including servers that need their
  own credentials; one of those returned `401` and broke the whole lookup.
  `call_tools.py` names the gateway with `GovernanceCriteria(require_gateways=[...])`
  and filters to its own server.
- **Published versions are immutable.** The gateway and Exchange both keep the
  first content published under a version, even after the asset is deleted.

## Verification status

The proxy *contract* the project depends on — the base URL shape (no `/v1`), the
`client_id`/`client_secret` header pair, the attribution headers, and the four
live-verified rejection shapes including PII — is **live-verified**
(see the [verification ledger](https://github.com/Donkey-Development-Kit/donkey-development-kit/blob/main/docs/verified-apis.md)). `ChatOpenAI` / `StateGraph` are
the frameworks' own classes and `.ainvoke` is their documented API:
construction via the SDK factory is the verified surface, and everything after
is the framework's own runtime.

The shipped path was run end to end against a live gateway: publish, expose and
verify succeeded, and a governed call returned `lookup_customer`'s reply.

## Where to go next

- [Support triage with the OpenAI Agents SDK](https://docs.donkey-kit.dev/scenarios/support-triage-agents-sdk.md)
  — the same job on the second deep adapter, through `Runner.run`.
- [Support triage with Google ADK](https://docs.donkey-kit.dev/scenarios/support-triage-adk.md) — the same job
  on the third deep adapter, through `InMemoryRunner`.
- [Support triage with Strands Agents](https://docs.donkey-kit.dev/scenarios/support-triage-strands.md) — the
  same job on the fourth deep adapter, through `Agent.invoke_async`.
- [Support triage with Microsoft Agent Framework](https://docs.donkey-kit.dev/scenarios/support-triage-agent-framework.md)
- [Support triage with the Anthropic SDK](https://docs.donkey-kit.dev/scenarios/support-triage-anthropic.md)
  — the same job on the sixth deep adapter, through `messages.create`.
- [Support triage with LlamaIndex](https://docs.donkey-kit.dev/scenarios/support-triage-llamaindex.md)
  — the same job on the seventh deep adapter, through `OpenAILike.acomplete`.
- [Nightly batch](https://docs.donkey-kit.dev/scenarios/nightly-batch.md) — the same governance, applied to an
  unattended overnight job that paces itself against a budget window.
- [Typed refusals](https://docs.donkey-kit.dev/errors.md) — the full exception taxonomy the block above lands
  in, with a per-exception "retryable?" cookbook.
- [Testing & conformance](https://docs.donkey-kit.dev/testing.md) — run this same agent factory through the
  conformance suite (`pytest --donkey-conformance`).
