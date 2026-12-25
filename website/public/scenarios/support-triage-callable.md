# Make your agent callable by other agents

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

The support-triage job again, now as a service. A **triage agent** accepts a
support ticket over A2A and answers with a category, a priority and a one-line
reply. A second **router** agent sends it tickets with `donkey.a2a.send()`. The
gateway in front of the triage agent is **simulated** by `donkey dev`, so the
whole walkthrough runs on a laptop with no Anypoint credentials, then the last
step shows the `donkey expose` command that registers the real ingress.

The finished project is `python/examples/tutorials/a2a-callable/` in the SDK
repository. It uses the same five tickets as the other
[support-triage tutorials](https://docs.donkey-kit.dev/scenarios/support-triage.md), so the paths compare.

Video: [Make your agent callable by other agents](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-tutorial-a2a-callable.mp4) (2:01)

## What it demonstrates

- **One marker, one card.** `@donkey.agent` names the handler; `donkey.serve()`
  and `donkey dev` generate the agent card from it, and `donkey scan` reads the
  same marker. See [Serve & expose](https://docs.donkey-kit.dev/registry/serve.md).
- **A gateway in front of your laptop.** `donkey dev` wraps the served agent in a
  [simulated ingress](https://docs.donkey-kit.dev/registry/serve.md#simulated-ingress). `--scenario` rules
  replay captured A2A refusals before the agent sees the call.
- **Calling it from another agent.** The router uses `donkey.a2a.send()` with an
  official `a2a-sdk` request. See [Call other agents](https://docs.donkey-kit.dev/a2a/call.md).
- **Handled refusals.** Two replayed refusals reach the router as typed
  exceptions, and each ticket ends in a handled outcome rather than a crash.
- **Tested.** The project's pytest starts `donkey dev` itself, runs the router
  against it and asserts every outcome. It runs in CI.

## Run it

### Install the extras

```bash
pip install "donkey-kit[cli,a2a,local]"
```

### Write the triage agent

`triage_agent.py`, from `python/examples/tutorials/a2a-callable/`:

```python
from donkey_kit import A2AResult, A2ATask, Donkey

donkey = Donkey()

@donkey.agent(name="support-triage", skills=["triage", "draft-reply"])
async def handle(task: A2ATask) -> A2AResult:
    """Triages a support ticket and drafts a one-line reply."""
    category, priority = triage(task.input)
    return A2AResult(
        text=f"{category}/{priority}: thanks, an agent will reply shortly",
        data={"category": category, "priority": priority},
    )
```

`triage()` is a few keyword rules (billing, bug, account). The model is left out
on purpose: this tutorial is about the call between agents, and the rules keep
the run deterministic and offline.

```bash
donkey scan .
```

```text
  agent  support-triage  (triage_agent.py:35)
found 1 agent, 0 tools, 0 MCP servers
```

### Serve it behind the simulated gateway

```bash
donkey dev triage_agent:handle --port 8000 --scenario pii_block:every=5
```

The ingress replays the captured PII refusal on every fifth call. It is a
replay trigger, not a PII detector. Plain `curl` shows the card and a call:

```bash
curl -s http://127.0.0.1:8000/.well-known/agent-card.json
curl -s http://127.0.0.1:8000/ \
  -H 'A2A-Version: 1.0' -H 'content-type: application/json' \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "SendMessage",
       "params": {"message": {"messageId": "m1", "role": "ROLE_USER",
                              "parts": [{"text": "I was charged twice, refund one"}]}}}'
```

The reply is a completed task whose artifacts are
`billing/high: thanks, an agent will reply shortly` and the data part
`{"category": "billing", "priority": "high"}`. Every response, the agent's own
included, carries `x-donkey-simulator: true`.

### Call it from a second agent

`router.py` sends each ticket and maps what comes back to an outcome:

```python
async def route(donkey: Donkey, tickets: tuple[str, ...], ref: str = TRIAGE_REF) -> list[str]:
    outcomes: list[str] = []
    for i, ticket in enumerate(tickets, start=1):
        request = SendMessageRequest(
            message=Message(message_id=f"ticket-{i}", role=Role.ROLE_USER, parts=[Part(text=ticket)])
        )
        try:
            response = await donkey.a2a.send(ref, request)
            outcomes.append(f"routed {reply_text(response).split(':')[0]}")
        except TokenBudgetExceeded:
            outcomes.append("deferred")
        except ToolInvocationError:
            outcomes.append("held")
    return outcomes
```

Against the ingress above, the router prints:

```text
  ticket-1: routed bug/high
  ticket-2: routed billing/high
  ticket-3: routed account/normal
  ticket-4: routed account/normal
  ticket-5: held
```

Ticket five is the one with an SSN. The ingress replayed the captured PII `403`,
which DDK classifies as an ambiguous `ToolInvocationError` (not `PIIDetected`;
see [A2A faults & replay](https://docs.donkey-kit.dev/simulator/a2a.md#a2a-ingress-replay)), and the router
holds the ticket for review instead of dropping the run. Start the ingress with
`--scenario request_limit:limit=3,window=60s` instead and tickets four and five
get the captured token-rate `429`, a `TokenBudgetExceeded`, and the router
defers them.

### Test it

```bash
python -m pytest -q
```

The pytest starts `donkey dev` for each case, runs the router against it and
asserts the outcome lists above, the generated card, the `403` that never
reaches the agent, and what `donkey scan` finds. It also asserts the outbound
`donkey.simulate_a2a()` refusals (`pii-send` and `rate-send`) are handled the
same way.

  **How the router finds the agent offline.** `donkey.a2a.send()` takes an
  Exchange reference (`acme/support-triage/1.0.0` here) and resolves it through
  Agent Registry to the gateway URL, so a bare `python router.py` needs an
  Anypoint organization and cannot run on a laptop. The project's pytest points
  the same reference at the local ingress with the SDK's test seam
  (`donkey_kit._testing`), so `router.route()` is exactly the code a real
  organization runs. Set `OTEL_INSTRUMENTATION_A2A_SDK_ENABLED=false` before
  running the router for real (see [Call other agents](https://docs.donkey-kit.dev/a2a/call.md#authentication-and-lifecycle)).

## Expose it on a real gateway

Everything above is the local, simulated path. To make the agent callable by
others through a real Omni Gateway, declare it and run `donkey expose`. This
step needs an Anypoint organization, a running gateway and a connected app with
the [`donkey expose` scopes](https://docs.donkey-kit.dev/reference/scopes.md#for-donkey-expose), so it is
**not run in this tutorial's tests or recording**:

```toml
# .donkey-kit.toml
[donkey.publication]
version = "1.0.0"

[donkey.agents.support-triage]
protocol = "a2a_v1"
endpoint = "https://agents.acme.example/triage/"

[donkey.expose]
target = "shared-omni-gateway"
```

```bash
donkey preflight --service support-triage
donkey expose --service support-triage
```

`donkey expose` creates the A2A instance in front of your agent and applies the
policies the file declares; running it again changes nothing that is already
there. The caller then uses the exposed agent's Exchange reference with the same
`donkey.a2a.send()` call. See [`donkey expose`](https://docs.donkey-kit.dev/cli/ship.md#donkey-expose)
for the step-by-step report and `[[donkey.expose.services.*.policies]]`.

## Verification status

| Surface | Status |
| --- | --- |
| `@donkey.agent`, `donkey scan`, the generated card | Offline-verified: run and asserted in CI |
| `donkey dev` simulated ingress and its replayed refusals | Offline-verified: replay of captured responses, not gateway enforcement |
| `donkey.a2a.send()` from the router, and its refusal handling | Offline-verified against the simulated ingress and `simulate_a2a()`. A successful send through a real gateway is **not live verified** |
| `donkey expose` against a real organization | Not run here. See [`donkey expose`](https://docs.donkey-kit.dev/cli/ship.md#donkey-expose) |

## Where to go next

- [Serve & expose](https://docs.donkey-kit.dev/registry/serve.md): `donkey.serve()`, governed inbound and `donkey expose`.
- [Call other agents](https://docs.donkey-kit.dev/a2a/call.md): `send()`, `stream()`, authentication and refusals.
- [A2A faults & replay](https://docs.donkey-kit.dev/simulator/a2a.md): `simulate_a2a()` and the ingress replay matrix.
- [Support triage](https://docs.donkey-kit.dev/scenarios/support-triage.md): the same tickets as a model-calling agent.
