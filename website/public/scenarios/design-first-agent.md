# From an A2D design to a governed A2A agent

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

The design-first path for an agent. You design the agent in A2D, the A2D
extension writes a DDK project from the design, and from there it is an ordinary
DDK A2A agent: you serve it, publish it, expose it behind a gateway, and a second
agent calls it. This page builds the project the video builds, and the finished
project is `python/examples/tutorials/design-first-agent/` in the SDK repository.

Video (coming soon): From an A2D design to a governed A2A agent

  **Extension version.** The extension step is shown with version **0.5.6** of
  the A2D extension, the version that ships today. The tracking issue refers to
  0.6.0, which does not exist yet; when it ships, the picker names on this page
  are re-checked against it. The extension is a separate, proprietary install
  and is not part of `donkey-kit` or this repository.

  **What is verified.** Everything on this page that runs, runs offline: the
  scaffolded agent served by `donkey dev` behind the **simulated** ingress,
  `donkey.a2a.send()` from a second agent, the refusals the simulator replays,
  `donkey scan` and `donkey publish --dry-run`. The tests are in CI. The
  [**publish, verify and expose** step](#publish-verify-and-expose) needs an
  Anypoint organization and a running Omni Gateway. It is documented here and
  was **not run** for this page. The scaffold and the extension's own steps use
  fake data only.

## What it demonstrates

- **The scaffold as the starting point.** The extension writes the project, and
  the code on this page is that output with one file changed.
- **An agent that runs before it has logic.** The scaffold answers from the
  design's mock scenarios, so `donkey dev` works on minute one.
- **A second agent over A2A.** `donkey.a2a.send()` calls the first agent by its
  Exchange reference, the way it would through the gateway.
- **Handled refusals.** The simulated ingress replays the captured `pii_block`
  and `request_limit` refusals, and the second agent reports each instead of
  retrying the same message.
- **Tested.** One pytest runs all of it offline in CI.

## Scaffold the agent

This step uses the A2D extension, version 0.5.6, and an A2D account that holds
the design. The design here is an A2A agent called Order Support Agent with one
skill, `order-status`. It is the same flow as
[Start from an A2D design](https://docs.donkey-kit.dev/cli/from-a2d-design.md#an-a2a-agent-from-a-design).

### Run the scaffold

Run **A2D: Scaffold Project** from the command palette. Pick the design, then
**Other framework**, then **DDK (Donkey Development Kit)**, and keep the
defaults. The project folder is `order-support-agent-ddk`, and the agent
listens on port 8083.

### Read what it wrote

| File | What it holds |
|---|---|
| `agent.py` | The `@donkey.agent` handler and `build_app()`. You rarely touch it. |
| `implementation.py` | One function per incoming message: your logic goes here. |
| `mocks/a2d_mock.py` | The design's mock scenarios, until you replace the handler. |
| `resources/` | The design as A2D published it (`agent-card.json`, `a2d_asset.json`). |
| `.donkey-kit.toml` | The agent's endpoint and protocol, and the publication and expose tables. |

### Scan it

```bash
cd order-support-agent-ddk
pip install "donkey-kit[a2a,cli,local]"
donkey scan .
```

```text
  agent  order-support-agent  (agent.py:26)
found 1 agent, 0 tools, 0 MCP servers
```

[`donkey scan`](https://docs.donkey-kit.dev/cli/ship.md#donkey-scan) reads the source without running it. It
finds the agent from its `@donkey.agent(name="order-support-agent",
skills=["order-status"])` marker.

## Serve it with `donkey dev`

```bash
donkey dev agent:handle --port 8083
```

Wait for `Uvicorn running`. In a second terminal, read the card and send the
agent a request, as in [Serve & expose](https://docs.donkey-kit.dev/registry/serve.md):

```bash
curl -s localhost:8083/.well-known/agent-card.json | jq -c '.skills[].id'
```

```text
"order-status"
```

Write the request to `request.json`:

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "SendMessage",
  "params": {
    "message": {
      "messageId": "m1",
      "role": "ROLE_USER",
      "parts": [{"text": "Where is order A-1001?"}]
    }
  }
}
```

```bash
curl -s localhost:8083/ -H "A2A-Version: 1.0" -H "content-type: application/json" \
  -d @request.json | jq -r '.result.task.artifacts[0].parts[0].text'
```

```text
Order A-1001 shipped on Monday and arrives on Thursday.
```

That answer comes from the design's mock scenario. Any other order, such as A-1002, gets the
mock's fallback, `Hi, I am a mock agent.`, because no logic is written yet.

## Replace the mock

Open `implementation.py`. The scaffold's `handle_message` returns
`mock.agent(user_text)`. Replace it with real logic, here a small table of fake
orders:

```python
ORDERS = {
    "A-1001": "Order A-1001 shipped on Monday and arrives on Thursday.",
    "A-1002": "Order A-1002 is being packed and ships tomorrow.",
}

_ORDER_ID = re.compile(r"\b[A-Z]-\d{4}\b")

def handle_message(user_text: str) -> dict[str, Any]:
    match = _ORDER_ID.search(user_text)
    if match is None:
        return {"state": "input-required", "text": "Which order? Send its number, like A-1001."}
    status = ORDERS.get(match.group())
    if status is None:
        return {"state": "completed", "text": f"I can't find order {match.group()}."}
    return {"state": "completed", "text": status}
```

Only this file changes. `agent.py` still wraps whatever `handle_message`
returns, and the card still comes from the `@donkey.agent` marker.

## A second agent calls it

The second agent, `second-agent/concierge.py`, asks the first where an order is.
It calls it by its Exchange reference with
[`donkey.a2a.send()`](https://docs.donkey-kit.dev/a2a/call.md), and a refusal from the gateway is reported,
not retried:

```python
from a2a.types import Message, Part, Role, SendMessageRequest
from donkey_kit import Donkey, DonkeyError

ORDER_SUPPORT = "com.example/order-support-agent/1.0.0"

async def where_is(donkey: Donkey, question: str, *, message_id: str) -> str:
    request = SendMessageRequest(
        message=Message(message_id=message_id, role=Role.ROLE_USER, parts=[Part(text=question)])
    )
    try:
        response = await donkey.a2a.send(ORDER_SUPPORT, request)
    except DonkeyError as refused:
        return f"refused: {type(refused).__name__}"
    task = response.task
    return "".join(part.text for artifact in task.artifacts for part in artifact.parts)
```

`donkey.a2a` is provisional, and it needs the `[a2a]` extra. In a real
deployment, `ORDER_SUPPORT` is the asset `donkey publish` registered, and the
call resolves it through the registry and the gateway.

## Handle the refusals

`donkey dev` takes `--scenario` rules that make its simulated ingress refuse
calls with the captured gateway responses
([A2A faults & replay](https://docs.donkey-kit.dev/simulator/a2a.md#a2a-ingress-replay)):

```bash
donkey dev agent:handle --port 8083 --scenario pii_block:every=3
```

The third call gets a `403` with the captured PII refusal. `curl` shows the
status:

```text
HTTP 403
```

The second agent turns each call into a line. With `pii_block:every=3`, four
calls give:

```text
Order A-1001 shipped on Monday and arrives on Thursday.
Order A-1002 is being packed and ships tomorrow.
refused: ToolInvocationError
Order A-1002 is being packed and ships tomorrow.
```

A PII refusal arrives as `ToolInvocationError`, not `PIIDetected`: the A2A
capture does not say which policy fired. A `request_limit` rule gives
`refused: TokenBudgetExceeded` instead. See
[JSON-RPC refusal matching](https://docs.donkey-kit.dev/errors.md#json-rpc-refusal-matching).

  **Honest note on the block.** The simulator counts requests: it replays a
  captured fixture and does not look at the message. The real gateway decides
  what to refuse. The refusals are not a policy enforcement test.

## Test it

The project's pytest starts `donkey dev` as a subprocess in the scaffold's
folder, and points `donkey.a2a` at it. Pointing it there takes a test-only
helper, `donkey_kit._testing.a2a_discovery_scope`, because there is no registry
offline. From the tutorial's folder:

```bash
python -m pytest -q test_design_first_agent.py
```

```text
.......                                                                  [100%]
7 passed
```

It asserts the card's skill, a plain A2A request's answer, the replaced logic,
the second agent's four answers above, the rate-limit refusal, `donkey scan`'s
summary, and the publish plan below. `donkey test` is not applicable: it runs
the conformance suite against an agent factory that makes model calls, and this
handler makes none.

## Plan the publication

```bash
donkey publish . --dry-run
```

```text
  agent  <group_id>:order-support-agent:1.0.0  Order Support Agent  sha256:f3e8938b…
would publish 1 asset (dry run: nothing was sent)
1 issue
  .donkey-kit.toml:0  missing-group-id  donkey.publication: set group_id in [donkey.publication], or configure org_id (ANYPOINT_ORG_ID)
```

It exits `1`: the group is missing. Set the organization's id and plan again:

```bash
ANYPOINT_ORG_ID=<your-org-id> donkey publish . --dry-run
```

The asset is now `<your-org-id>:order-support-agent:1.0.0`, and the command
exits `0`. Nothing was sent either time.

## Publish, verify and expose

  **Not run offline.** These three steps need an Anypoint organization, a
  connected app and a running Omni Gateway. They are shown as the scaffold's
  README and [CLI: ship](https://docs.donkey-kit.dev/cli/ship.md) describe them. No run of them is claimed on
  this page.

Before them, set `endpoint` in `.donkey-kit.toml` to the agent's deployed
`https://` URL, set `group_id` or `ANYPOINT_ORG_ID`, and uncomment
`[donkey.expose]` with `target` set to the gateway's name. Then:

```bash
donkey publish .              # register the agent in Exchange
donkey verify .               # the published card against the live agent
donkey preflight              # read-only: what expose would do
donkey expose --service order-support-agent
```

A second run reports each step as `present` or `unchanged`. The second agent
then calls the agent through the gateway by the same reference. Which policies
refuse what is the gateway's decision, not the SDK's.

## Where to go next

- [Start from an A2D design](https://docs.donkey-kit.dev/cli/from-a2d-design.md): the extension's steps for an agent and an MCP server.
- [Serve & expose an A2A agent](https://docs.donkey-kit.dev/registry/serve.md): `donkey dev`, `donkey.serve()` and the gateway.
- [Call other A2A agents](https://docs.donkey-kit.dev/a2a/call.md): `donkey.a2a.send()` and `stream()`.
- [A2A faults & replay](https://docs.donkey-kit.dev/simulator/a2a.md): the refusals this page replays.
- [CLI: ship](https://docs.donkey-kit.dev/cli/ship.md): `donkey scan`, `publish`, `verify` and `expose`.
