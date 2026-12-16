# Serve & expose an A2A agent

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

Three steps take an agent from "runs on my laptop" to "callable by other agents,
through the gateway": **serve** it, **expose** it, and **develop** against a
gateway locally. `donkey.serve()`, `donkey expose` and `donkey dev` (with a
simulated gateway) ship today.

Video: [Serve and expose an agent](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-serve-expose.mp4) (1:50)

Starting from an A2D design instead? This one scaffolds a DDK A2A agent from it and serves it with `donkey dev`:

Video: [Serve an A2D agent](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-a2d-scaffold-agent.mp4) (2:54)

The steps and commands are in [Start from an A2D design](https://docs.donkey-kit.dev/cli/from-a2d-design.md#an-a2a-agent-from-a-design).

## The setup it replaces

Today, accepting a task from a partner agent means:

1. writing a server
2. writing an agent card
3. adding logging and tracing
4. getting a certificate, opening a port and registering the agent by hand

`donkey.serve()` takes care of the first three today:
[governed inbound](#governed-inbound) gives every task a correlation ID and a
tracing span. `donkey expose` hands the fourth to the gateway.

## Why not have users call the a2a-sdk directly?

They could, but they'd get a bare server. The wrapper adds four things:

| Raw a2a-sdk | `donkey.serve()` |
|---|---|
| You write the agent card by hand | The card is generated from the same `@donkey.agent` / `@donkey.tool` markers `donkey scan` reads, so they can't drift |
| Incoming tasks arrive anonymous and untracked | They get the same correlation ID, cost tags and tracing span as outgoing calls |
| A blocked downstream call becomes a generic error | It becomes a typed refusal the caller understands |
| It binds wherever you configure it | It binds to localhost by default, behind the gateway |

> The differentiator is governed inbound and one-command exposure, not the protocol.

In short, the a2a-sdk handles the protocol and DDK adds the governance.
`donkey.serve()` runs the official `a2a-sdk` (its request handler, task store
and routes) and never reimplements the protocol, so any A2A client can call
your agent.

## `donkey.serve()` — the listener, in one line

### Install the extra

```bash
pip install "donkey-kit[a2a]"
```

The `[a2a]` extra brings the official `a2a-sdk` and `uvicorn`. `import donkey_kit`
never loads them, and calling `donkey.serve()` without the extra raises an
`ImportError` that names this command.

### Mark the agent and serve it

```python
from donkey_kit import A2AResult, A2ATask, Donkey

donkey = Donkey()

@donkey.agent(name="support-triage", skills=["triage", "draft-reply"])
async def handle(task: A2ATask) -> A2AResult:
    """Triages a support ticket and drafts a reply."""
    return A2AResult(text=f"triaged: {task.input}", data={"priority": "high"})

donkey.serve(handle)  # A2A server on 127.0.0.1:8000, card generated
```

### Call it from any A2A client

The card is served at `/.well-known/agent-card.json`, and tasks arrive as
JSON-RPC at `/`. Plain `curl` is enough:

```bash
curl -s http://127.0.0.1:8000/ \
  -H 'A2A-Version: 1.0' -H 'content-type: application/json' \
  -d '{"jsonrpc": "2.0", "id": 1, "method": "SendMessage",
       "params": {"message": {"messageId": "m1", "role": "ROLE_USER",
                              "parts": [{"text": "printer on fire"}]}}}'
```

### What the card says

The card is built from your `@donkey.agent` marker and nothing else, so there is
no second description of your agent to keep in sync:

| Card field | Comes from |
|---|---|
| `name` | `@donkey.agent(name=...)`, the agent's service ID |
| `description` | the handler's docstring, which `@donkey.agent` requires |
| `skills` | `@donkey.agent(skills=...)` |
| `version` | `donkey.serve(version=...)` or `donkey dev --agent-version`, `"0.0.0"` by default |
| `supportedInterfaces[0].url` | `donkey.serve(url=...)`, or `http://{host}:{port}/` |

[`donkey scan`](https://docs.donkey-kit.dev/cli/ship.md#donkey-scan) reads the same marker, which is why the two
can't drift. A handler without `@donkey.agent` is rejected with a `TypeError`.

### What the handler gets and returns

The handler takes an `A2ATask`:

| Field | Holds |
|---|---|
| `input` | the text parts of the caller's message, joined by newlines |
| `data` | the structured (data) parts, in order |
| `task_id`, `context_id` | the A2A task and conversation IDs |
| `correlation_id` | the run ID every governed call in the task sends ([governed inbound](#governed-inbound)) |
| `message` | the native `a2a-sdk` message, for anything else (files, metadata) |

It returns a `str`, or an `A2AResult(text=..., data=...)` when it has structured
output. Each field that is set becomes one artifact on the completed task. A
sync handler works too: it runs in a worker thread.

If the handler raises, the task fails and the caller sees only the exception's
type, in the shape [governed inbound](#governed-inbound) describes. The
exception's message and traceback can contain blocked content or raw gateway
diagnostics, so the `donkey_kit.a2a._server` logger records only its type and
task/correlation IDs, never its message or traceback. The server keeps serving.

### Where it listens

`donkey.serve()` binds to `127.0.0.1:8000`, so your agent is never the public
face; the gateway is. Pass `host=` and `port=` to change that. When a gateway
fronts the agent, pass its public URL as `url=` so the card advertises the
gateway, not your laptop:

```python
donkey.serve(handle, port=9000, url="https://gw.example.com/agents/support-triage/")
```

The server doesn't authenticate callers. It expects the gateway in front of it
to do that. A `host=` that isn't loopback (`localhost`, `127.0.0.0/8`, `::1`),
such as `"0.0.0.0"`, still binds, but it emits a `ConfigWarning`
(`donkey_kit.core.errors.ConfigWarning`) saying so.
Bind beyond localhost only when the gateway reaches the agent over the network,
and make sure only the gateway can reach that port.

Tasks are kept in memory, in the `a2a-sdk`'s task store. The 1,000 most
recently finished tasks (completed, failed, canceled or rejected) stay readable
with `GetTask`. Older ones are dropped, so a long-running server doesn't grow
without bound. A task that is still running is never dropped.

Each task belongs to the caller that created it. The server reads the caller
from the ASGI scope's `user`, which only an authentication middleware sets,
for example Starlette's `AuthenticationMiddleware` wrapped around
`build_app(handle)`. It never reads a request header for this, so a caller
can't claim to be someone else. With a middleware, a caller lists, reads,
continues and cancels only its own tasks. Without one, every caller counts as
anonymous: `ListTasks` is refused with `-32004` (`UNSUPPORTED_OPERATION`), and a
task can be reached only by its server-generated id, which only its creator
gets back. The gateway authenticates consumers but doesn't separate their
tasks, so serve one consumer per agent, or add a middleware, when consumers
must not see each other's tasks.

Request bodies are capped at 4 MiB, the same cap as `donkey dev` and the
simulator. A larger `POST` gets a plain-text `413` before the `a2a-sdk` reads
it, so one large request can't make the server buffer it in memory.

`donkey.serve()` blocks until the server stops. To mount the agent in your own
ASGI server, or to test it in process, build the same app with
`donkey_kit.a2a.build_app(handle)` and run it inside its ASGI lifespan, as
uvicorn does, so shutdown drains in-flight tasks.

### Selecting a protocol version

`donkey.serve()` serves A2A `1.0`. For a legacy listener, use
`donkey_kit.a2a.build_app(handle, protocol_version="0.3.0", version="2.4.0")`
in your ASGI server. `build_app()` accepts only `"1.0"` (the default) and
`"0.3.0"`; another value raises `ValueError`. `version=` is your agent's
release version, not the A2A protocol version.

Both versions use the official SDK's card routes at
`/.well-known/agent-card.json` and JSON-RPC routes at `/`. For `0.3.0`, the
SDK converts the card to its legacy shape (`protocolVersion`, `url` and a
`supportedInterfaces` entry for `0.3.0`) and dispatches legacy methods such as
`message/send` and `tasks/get`. Legacy message parts use `kind: "text"` and
`role: "user"`, rather than the v1 example above. DDK does not implement a
second wire protocol. The legacy listener rejects an explicit v1 version
header rather than enabling a second advertised interface. The card advertises
`streaming: false` in both versions; protocol selection adds no streaming
capability to this handler.

For local simulated ingress, select the same version on both apps:

```python
from donkey_kit.a2a import build_app
from donkey_kit.simulator.ingress import build_ingress
from donkey_kit.simulator.scenarios import parse_scenarios

agent = build_app(handle, protocol_version="0.3.0", version="2.4.0")
app = build_ingress(
    agent,
    parse_scenarios(["pii_block:every=5"]),
    protocol_version="0.3.0",
)
```

Run the wrapped app inside the agent's ASGI lifespan. `build_ingress()` also
defaults to `"1.0"`; an unsupported version or scenario raises `ScenarioError`.
This selection is local behavior, not live gateway verification or a change
to `donkey publish` / `donkey expose` registration.

  **What "Offline-verified" means here.** `donkey.serve()` has been run end to
  end on a real port: a plain `curl` fetched the generated card and got a
  completed task back. It has not yet been run behind a governed gateway, which
  is what `donkey expose` adds.

  **The listener refuses browser requests.** A JSON-RPC `POST` must be
  `Content-Type: application/json` (`415` otherwise). Over loopback, a `Host`
  that is not loopback, `host.docker.internal` or the host of `url` gets a
  `400`, and a `POST` from another `Origin` gets a `403`. That stops a web page
  from driving the agent with your credentials, or reading its tasks through
  DNS rebinding. When you call the agent through a name of your own, such as a
  tunnel or a `/etc/hosts` entry, pass that name's URL as `url`. See
  [Local listeners refuse browser requests](https://docs.donkey-kit.dev/security.md#local-listeners-refuse-browser-requests).

## Why the agent still runs a listener

An A2A agent *is* a server: it serves an agent card at a well-known path and
answers JSON-RPC task calls. Something must accept the socket, so the SDK hides
that listener behind one line rather than removing it.

What it can remove is everything painful around the listener — TLS, auth, rate
limits, public exposure, and registration. Those are the gateway's job. Omni
Gateway is an Envoy-based data plane whose policies compile to WASM; it runs as
a separate process in front of your agent, not as a library inside it.

  **Enforcement stays outside the agent's process.** If the enforcement point
  lived inside the agent, the agent's own code could bypass it. The gateway's
  value depends on being outside the thing it governs.

## Governed inbound

A task that arrives over A2A gets the same governance as a call your agent makes.
`donkey.serve()` wraps each task's handler in a `donkey.run()` scope, so the
downstream calls it makes are grouped and attributed with no code in the handler.

**One correlation ID per task.** Each task gets a fresh ID, and every governed
call in the handler sends it. The handler reads it as `task.correlation_id`.
A caller's `X-Correlation-Id` isn't adopted by default, because any client that
can reach the agent can send one and would write into that run's records. New in
0.4.0, the task span records the caller's offer as `donkey.correlation_id.caller`
instead, so you can still join the two runs.

Turn on the [`trust_inbound_correlation`](https://docs.donkey-kit.dev/reference/configuration/attribution.md#trusting-a-served-agents-caller)
setting when the gateway is the one caller that can reach the agent. Then the
task adopts the caller's ID, so the gateway joins the caller's request and your
agent's model calls on one key. A missing or malformed header still gets a fresh
ID. Malformed means anything other than 1 to 128 letters, digits, `.`, `_`, `:`
or `-`. If you renamed the header with the `correlation_header` setting, the
renamed header is the one read.

The setting governs only the server `donkey.serve()` and `donkey dev` run for
you. [`donkey.run_from_headers()`](https://docs.donkey-kit.dev/correlation.md#across-agent-hops), which you
call yourself in a server of your own, always trusts the headers you pass it, so
use it only on a request from a caller you trust.

**Cost tags.** The client's configured cost tags ride every downstream call, as
the `donkey.cost.*` span attributes, and as headers when `send_cost_headers` is
on. A `donkey.run(team=...)` or `donkey.attribution(...)` block inside the
handler layers on top for its block. The caller's own cost headers are never
adopted: who pays is your agent's configuration, not the caller's claim.

**One span per task.** A `donkey.a2a.task` SERVER span wraps the handler, so the
`donkey.llm.chat` spans of its model calls are its children. If the caller sends
a W3C `traceparent`, the task span starts a new trace with a link to the
caller's span. With `trust_inbound_correlation` on, it joins the caller's trace
as a child instead. The span carries:

| Attribute | Value |
|---|---|
| `donkey.correlation_id` | the task's run ID |
| `donkey.correlation_id.source` | `adopted` (a trusted caller sent it) or `minted` |
| `donkey.correlation_id.caller` | the caller's well-formed `X-Correlation-Id`, when it was offered and not adopted |
| `donkey.a2a.agent` | the `@donkey.agent` name |
| `donkey.a2a.task_id`, `donkey.a2a.context_id` | the A2A IDs |
| `error.type` | the exception type, on a failed task only |

A failed task marks the span as an error with the exception's type only, never
its message. With `telemetry` off, no span is opened, but the run is still bound.

**Typed refusals, as a well-formed A2A failure.** When a downstream call is
refused, the framework's wrapped error is re-raised as its typed `DonkeyError`
first (the [typed-refusal bridge](https://docs.donkey-kit.dev/errors.md)). The task then fails with a status
message of two parts: a text part, and an `error` data part the caller can
branch on:

```json
{
  "state": "TASK_STATE_FAILED",
  "message": {
    "parts": [
      {"text": "the agent's downstream call was refused: PIIDetected"},
      {"data": {"error": {
        "type": "PIIDetected",
        "refusal": true,
        "correlation_id": "caller-run-42",
        "call_id": "9f1c0e…"
      }}}
    ]
  }
}
```

`refusal` is `true` for a governance refusal (a `PolicyViolation`), and `false`
for any other failure. Any other failure reads `the agent failed: `
and carries the same `error` part. `call_id` appears when the failure was a
governed call's. The refusal's `remediation`, gateway response body, exception
message and traceback are not emitted in the failed parts or the executor's
log: they can name your configuration or repeat the request's content.

`donkey_kit.a2a.build_app()` does the same for an app you mount yourself. Pass
`telemetry=`, `correlation_header=`, `trust_inbound_correlation=` and
`refusals=donkey_kit.typed_refusals()` to match `donkey.serve()`, which fills them from the client's configuration.

  **Not inbound enforcement.** Nothing here blocks an inbound task. Inbound
  policy (auth, rate limits, PII screening of the caller's message) is the
  gateway's job, in front of the agent.

## `donkey expose` — the ingress, registered from code Live

```
$ donkey expose --service support-triage
  ✓ environment                          present  Sandbox (…)
  ✓ gateway                              present  shared-omni-gateway, ingress port 8081
  ✓ registry                             created  support-triage: published 1.4.0
  ✓ instance                             created  support-triage (90205168), upstream https://agents.acme.example/triage/
  ✓ policy client-id-enforcement         created  inbound client-id-enforcement 1.3.3
  ✓ policy credential-injection-api-key  created  outbound credential-injection-api-key 1.0.1
  ✓ deployment                           created  applied on shared-omni-gateway
A2A agent support-triage is exposed at https://<gateway>/support-triage/
```

The gateway does the work: it fronts the agent with an A2A instance, enforces
the policies and lists the agent in Exchange. `donkey expose` turns that
console session into one command that runs in CI. It puts an MCP server behind
the gateway the same way, with an MCP instance.

Declare where the service goes, and which policies it gets, in
`.donkey-kit.toml`:

```toml
[donkey.publication]
version = "1.4.0"

[donkey.agents.support-triage]
protocol = "a2a_v1"
endpoint = "https://agents.acme.example/triage/"

[donkey.expose]
target = "shared-omni-gateway"          # the gateway's name; --target overrides it

[donkey.expose.services.support-triage]
label = "support-triage"                # the instance label and path; default: the service ID
upstream = "https://agents.acme.example/triage/"   # default: the service's endpoint

[[donkey.expose.services.support-triage.policies]]
asset = "68ef9520-24e9-4cf2-b2f5-620025690913/client-id-enforcement/1.3.3"

[[donkey.expose.services.support-triage.policies]]
asset = "68ef9520-24e9-4cf2-b2f5-620025690913/credential-injection-api-key/1.0.1"
configuration = { authType = "apiKey", customHeader = "X-Api-Key", overwrite = true, apiKey = "…" }
outbound = true                         # applied on the way to the agent (A2A only)
```

- `target` names the gateway; it must already exist and be running.
- Each policy is a `group/asset/version` from Exchange, with its
  `configuration`. There are no default policies: what is declared is what is
  applied. `outbound = true` attaches a policy to the agent's upstream rather
  than to its inbound side; an MCP server's policies are all inbound.
- Put a policy secret, such as `apiKey` above, in `.donkey-kit.local.toml`
  rather than the committed file. Its `[donkey.expose]` table overrides the
  project file's.
- Only an agent declared with `protocol = "a2a_v1"` can be exposed, and the
  agent or MCP server needs an `endpoint` unless the declaration gives an
  `upstream`.

It stays narrow, so it never turns into a provisioning tool:

- It creates only the instance in front of *your* agent or MCP server, on a
  gateway that already exists.
- Running it again changes nothing that is already there. It adds a missing
  policy, and it never deletes, edits a policy's configuration, or moves an
  instance.
- `--dry-run`, and `donkey preflight`, print what it would create and send no
  write. Each step reports its own result.
- `--json` prints the report as JSON, with `expose_format: 1`. It does so
  even when the declaration has an issue, and then lists the issues and no
  steps. See [JSON output](https://docs.donkey-kit.dev/cli.md#json-output).
- Gateways, environments, LLM proxies, organization-wide policy and
  connected-app scopes belong to your platform team and its
  infrastructure-as-code. If one is missing, `donkey expose` tells you which
  one, and where to create it, rather than creating it.

See [`donkey expose`](https://docs.donkey-kit.dev/cli/ship.md#donkey-expose) for the step statuses and exit
codes, and [Connected-app scopes](https://docs.donkey-kit.dev/reference/scopes.md#for-donkey-expose) for the
connected app it runs with.

## `donkey dev` — a gateway in front of your laptop

`donkey dev` puts a gateway in front of `donkey.serve()` on your machine, so you
can call your agent over A2A through governance before deploying. The gateway
is simulated.

### Simulated ingress

```bash
pip install "donkey-kit[cli,a2a,local]"
donkey dev my_agent:handle --port 8000 \
  --scenario injection:on-pattern="drop table" \
  --scenario request_limit:limit=3,window=60s
```

`TARGET` is the `@donkey.agent` handler as `module:attribute`, imported from the
current directory. `donkey dev` serves the same app `donkey.serve()` runs, with
the same [governed inbound](#governed-inbound), and puts a local fake gateway
in front of it on the same port. The card advertises the ingress URL, as it
would advertise the gateway's.

`--protocol-version` selects `1.0` by default, or `0.3.0` for a legacy card
and routes. It is independent of `--agent-version`, which sets the card's
application release version (default `0.0.0`):

```bash
donkey dev my_agent:handle --protocol-version 0.3.0 --agent-version 2.4.0 \
  --scenario pii_block:every=5 \
  --scenario request_limit:limit=3,window=60s
```

The [scenario/version/method matrix](https://docs.donkey-kit.dev/simulator/a2a.md#a2a-ingress-replay) lists which
captures can be replayed. v0.3 supports PII and rate refusals on `message/send`
only; `injection` with `0.3.0` fails at startup.

- **Calls can be rejected.** For `1.0`, a JSON-RPC `SendMessage` or
  `SendStreamingMessage` is a call; for `0.3.0`, `message/send` or
  `message/stream`. The supported `--scenario` rules run on text parts, and a rule that
  fires answers with a rejection before the agent sees the call. The rules are
  the [simulator's](https://docs.donkey-kit.dev/simulator.md#scenario-scripting) `injection`, `pii_block` and
  `request_limit`. Here `request_limit` counts calls only to trigger replay of
  the captured token-rate refusal; it does not count tokens or add headers to
  passing calls. `budget` is refused because it counts model tokens, and `ciba`
  is refused because no matching ingress replay is provided.
- **Unsupported calls fail locally.** A known call method from the other
  version, or an explicit mismatched `A2A-Version` header on a call, returns
  plain-text HTTP `400`. Configuration accepts exactly `1.0` or `0.3.0`, but
  headers follow the SDK's version normalization and major-only comparison:
  `1.0.0` matches selected `1.0`, and `0.3.1` matches selected `0.3.0`.
  Other parseable same-major versions also match; malformed or different-major
  headers do not. Missing headers retain replay behavior; passing calls are validated
  by the official SDK. With any scenarios configured, v0.3 `message/stream`
  returns local `400` before dispatch or advancing a rule, even when no rule
  would reject. Without scenarios it passes through unchanged. These errors
  are not fabricated gateway refusals or JSON-RPC policy envelopes.
- **Everything else passes through.** The agent card, task reads/cancels
  (`GetTask` / `CancelTask`, or legacy `tasks/get` / `tasks/cancel`), unknown
  methods and malformed JSON reach the agent for SDK handling. Supported calls
  no rule rejects also reach it. A plain A2A client gets the agent's own bytes.
- **Rejections are captured A2A responses, not LLM proxy responses.** Each
  supported version/method uses its own capture. v1 `injection` replays Azure's prompt-shield
  `403` with `x-flex-azure-guardrails-{action,phase,reason}` headers, classified
  as `ContentSafetyBlocked`. v1 `pii_block` replays the captured `403` `ErrorInfo`
  envelope, which remains an ambiguous `ToolInvocationError`, not `PIIDetected`.
  v0.3 PII retains its string `error.data`, not a converted v1 envelope.
  v1 streaming refusals are request-phase HTTP responses, not SSE error events.
- **Every response carries `x-donkey-simulator: true`.** That includes the
  responses the agent produced.
- **It refuses browser requests.** Over loopback, a `Host` that is not
  loopback, `host.docker.internal` or the `--host` you bound gets a `400`, and a
  cross-origin `POST` a `403`. A `POST` that is not `application/json` gets a
  `415`. A refused request never advances a `--scenario` counter.
- **Request bodies are capped at 4 MiB.** A larger `POST` gets a `413` from the
  ingress and never reaches the agent.
- **It binds `127.0.0.1` by default.** A `--host` that isn't loopback, such as
  `0.0.0.0`, prints a warning: the simulated ingress enforces no policy and the
  agent doesn't authenticate callers, so anyone who can reach the port can call
  the agent.

  **Replay is not policy evaluation or protocol emulation.** You choose when a
  capture is returned; the matching substring is not an Azure policy verdict.
  Response bodies retain the captured ID (v1 string `"1393"`, v0.3 PII numeric
  `1393`) rather than rewriting it to your request ID. PII bodies retain synthetic findings; avoid logging raw
  responses. `request_limit` returns a bare `429` classified as
  `TokenBudgetExceeded`, with the captured `x-token-limit: 1`,
  `x-token-remaining: 1` and `x-token-reset: 60000` milliseconds, no `retry-after`.
  These values do not describe your local request counter or reset clock.
  Accepted v0.3 and v1 send captures record individual rate windows, not a local
  accounting or passing-call replay contract; no rate headers are synthesized.
  Quality captures are also not replayed: a separate bounded v0.3 send under an
  invalid synthetic evaluator-key configuration returned HTTP 200 JSON with
  only `x-quality-status: pending`. That observation does not establish evaluator
  failure semantics, an internal cause, v1 evaluation or successful SSE.
  The ingress simulates neither outbound A2A calls nor authorization-code flows.

The stock v1 `a2a-sdk` 1.2.2 JSON-RPC transport generates UUID request IDs. In the
tested send and stream calls, it raises `A2AClientError` caused by
`httpx.HTTPStatusError` on these `403`/`429` responses before decoding the RPC
error or checking response IDs. This proves HTTP refusal handling only, not
successful ID correlation or compatibility with clients that require matching
IDs. The classifications above describe DDK's classifier, not the stock SDK's
exception types.

`donkey dev` doesn't run a real Omni Gateway locally. A self-managed gateway in
Local Mode doesn't support the A2A policies, and it has to register with an
Anypoint control plane. See
[Local Mode is not supported](https://docs.donkey-kit.dev/reference/unsupported-boundary.md#local-mode-is-not-supported).
To test against real policies, use a hosted gateway.

## Related

- [Call other A2A agents](https://docs.donkey-kit.dev/a2a/call.md) — call *other* governed A2A agents from your agent.
- [Scan & publish](https://docs.donkey-kit.dev/registry/publish.md) — register your agent card with Agent Registry.
- [Local simulator](https://docs.donkey-kit.dev/simulator.md) — the fixture-replay server behind simulated ingress.
- [API reference](https://docs.donkey-kit.dev/reference/api.md#donkeyserve) — every `donkey.serve()` argument.
