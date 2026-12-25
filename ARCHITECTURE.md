# Architecture

This document is the contributor-facing map of how the SDK is built — the layer
boundaries, the design invariants, and the discipline that keeps the package
trustworthy. It is a distillation, not the spec. The authoritative specs are
[`spec/donkey-development-kit-build-plan.md`](spec/donkey-development-kit-build-plan.md)
(phases, milestones, standing invariants) and
[`spec/donkey-development-kit-build-guide.md`](spec/donkey-development-kit-build-guide.md)
(feature scope, cited as `BG §N.N`). The five **standing invariants** in the
build plan keep a bare `§` label — `§0.3`, `§1.1`, `§2.1`, `§8.1`, `§8.4` — as
their stable historical name; every other citation is a `BG §N.N`, a named
invariant, or a `Phase N`. When a rule here feels arbitrary, read the cited
section — the constraints are deliberate.

Why each design decision was taken, and what was rejected, is recorded in the
architecture decision records in [`docs/adr/`](docs/adr/README.md). Changing
an invariant this document states, an import-linter contract, the API
stability tiers or the dependency policy needs an ADR in the same PR
([`CONTRIBUTING.md`](CONTRIBUTING.md#architecture-decision-records)).

For *using* the SDK, see the consumer docs site (`website/`). For *working in*
the repo — branch/PR flow, testing surfaces, coding conventions — see
[`CONTRIBUTING.md`](CONTRIBUTING.md).

![Donkey Development Kit — from your framework, through the SDK's config/native-object/transport/classify stages, to the governed Omni Gateway and upstream model providers.](website/public/img/sdk-architecture.png)

The SDK is a thin, framework-native client for a **governed gateway** — but it is
*not* sold as a way to reach the Omni Gateway, because a stock OpenAI client with a
`base_url` and two headers already does that. Its value is structural: **the
wrapper is the skeleton** (`BG §1.1`). It is the single point in the process where
every request enters and every response leaves, so it is the only place where
budget headers, error classification, correlation IDs, cost tags, OTel spans,
simulation, and refusal handlers can all attach without the developer wiring each
one.

The skeleton is worth exactly the sum of what hangs on it — which is why the
**six-piece minimum** ships as one milestone rather than spread across the
roadmap: typed refusals, a budget object + pacing, a local gateway simulator,
`simulate()` + the conformance plugin, OTel GenAI instrumentation, and
correlation IDs + cost tags (`BG §1.2`–`BG §1.7`). Your agent code stays in
whatever framework you already use; the SDK builds that framework's *own* native
client object and attaches governance and attribution to the one transport it
owns. The gateway — not the SDK — enforces policy.

---

<!-- toc -->
**Contents**

- [Layered architecture](#layered-architecture)
  - [How the pieces connect](#how-the-pieces-connect)
- [Verification discipline](#verification-discipline)
- [Error-taxonomy design (BG §1.2)](#error-taxonomy-design-bg-12)
- [Adapter support depth (BG §1.8)](#adapter-support-depth-bg-18)
- [Related documents](#related-documents)
<!-- tocstop -->

## Layered architecture

The package is a strict stack. Higher layers depend on lower layers; **no lower
layer may import a higher one.**

```
integrations/   per-framework adapters — return NATIVE framework objects, never wrappers
      |         (langgraph · adk · strands · agent_framework · openai_agents · anthropic · crewai · llamaindex)
a2a/            beside integrations, independent of it: inbound serve() and outbound SDK transports (ADRs 0014, 0022)
      ↓
tools/          MCP session management, tool discovery/filtering — resolves registry handles
      ↓
registry/       Exchange discovery, typed governed-state assets
      ↓
llm/            framework-free OpenAI-compatible client factory + model catalog
      ↓
core/           config · auth · transport · errors · budget · telemetry · cache · _verify  — ZERO framework deps (httpx only; the build plan also allows pydantic, but nothing imports it — value objects are frozen dataclasses, ADR 0001)
```

**Not in the stack — `cli/` and `experimental`.** Two siblings sit outside the
linear stack:

- **The `donkey` CLI** lives in `donkey_kit/cli/` (console script
  `donkey = "donkey_kit.cli:main"`), one module per command: `init`, `doctor`,
  `mock`, `dev`, `test`, `scan`, `scaffold`, `publish`, `verify` and `expose`
  (whose module also registers `preflight`), plus the `new` group (`new agent` and
  `new mcp`, with their packaged starter templates under `cli/_templates/`; local files
  only, see [CLI architecture](docs/cli-architecture.md)). It is a front end over the library: it may import
  any layer, and an import-linter contract forbids every library module from
  importing it back, so typer (the `[cli]` extra) never reaches the base
  `import donkey_kit` path. It has no hidden command.
- **`donkey_kit.experimental`** re-exports the types outside the stable
  namespace (`AssetRef`, `Publication`, `STRICT`, `RegistryError`, …). Most
  serve a surface still blocked on verification, such as `Publication` or the
  governed-state search join; the registry and tool-call types those surfaces
  share have no settled tier yet. They are importable, but they are not in
  `donkey_kit.__all__` and may change in any release (ADR 0006) until their
  tier is settled. A name that moves up to `donkey_kit` keeps a deprecated
  `experimental` alias (`GovernanceCriteria`, `ToolNotInProfile` and
  `UngovernedMcpServer`, #1425).

The refused declarative control plane (the old `provisioning/` package:
specs, plan/diff/apply, drift, governance lint, and `governance.py`) is on the
build plan's *Do not build* list, because it must not compete with API
Manager/Terraform. It was deleted, not parked, along with its hidden CLI
commands (`validate`, `plan`, `apply`, `drift`, `lint`, `generate`) and its
errors (`ProvisioningError`, `GovernanceDrift`, `PlatformTeamOnly`). The
reasoning is ADR 0008 in [`docs/adr/`](docs/adr/) (legacy quarantine and the
CLI's home, #730).

**The provisioning boundary** ([ADR 0015](docs/adr/0015-provisioning-boundary.md),
#319). The SDK never holds desired state. Its one write path to the control
plane is `donkey expose` (BG §2.9.2, #226; `donkey_kit.registry.expose`): one
API Manager instance in front of the developer's own A2A agent or MCP server,
the policies declared for it, its registry entry and its deployment to an
existing gateway. Creation is additive and idempotent by `instanceLabel`, with
a dry run and no deletes; `donkey preflight` (#1279) makes only the reads. Gateways, targets, LLM proxies,
org-wide policy, connected apps and scopes belong to the platform and its IaC:
the SDK reads and reports them, never creates them. A second write path needs
a new ADR.

**The hard rule (the layered architecture):** `core/` has no dependency on any agent framework.
Each `integrations/*` adapter may depend on exactly one framework, and nothing
in `integrations/` may be imported by `core`, `llm`, `registry`, or `tools`.
This is enforced in CI by `import-linter` (`lint-imports`); a violating import
fails the build. A companion `independence` contract additionally forbids one
adapter from importing another (directly or indirectly), so a convenient
cross-import can never drag a second framework's optional dependency onto an
install that asked only for the first — the shared `_base` sibling is exempt,
since every adapter importing it downward is expected. The `base-only` CI job
additionally installs *only* the base package and imports `donkey_kit` to catch
an accidental top-level framework import leaking into a lower layer.

**The whole package is layered, not just the stack above** (#729). The
`layered architecture (§1.1)` contract orders every top-level module, top to
bottom:

```
cli                                 the `donkey` console script (#730)
conformance → simulator → _testing  dev-only siblings
donkey | experimental               experimental: non-first-class names (ADR 0008)
integrations | a2a → tools → registry → llm → core
```

`a2a` (`donkey.serve()`, BG §2.9.1, #224) sits beside `integrations`, not in
it: it holds the inbound A2A listener and outbound facade, not a framework adapter. It wraps the
official `a2a-sdk` (the `[a2a]` extra). The layers contract lists the two as
independent siblings (`integrations | a2a`), so neither may import the other
(ADR 0014).

It is `exhaustive`, so a new top-level module fails `lint-imports` until it is
placed. Its three ignored imports are `Donkey.simulate()`'s lazy import of
`simulator.inject`, `Donkey.simulate_mcp()`'s lazy import of
`simulator.mcp` (ADR 0023) and `Donkey.simulate_a2a()`'s lazy import of
`simulator.a2a` (ADR 0025): public API whose implementation lives in the
simulator.
Beside it:

- **Nothing imports the CLI.** `cli` sits on top, so no library module imports
  it back and typer (the `[cli]` extra) stays off the base install.
- **`import donkey_kit` loads only the production layers.** The root `__init__`
  never reaches the dev-only siblings or the CLI. The contract has
  to ignore `Donkey.simulate()`'s import, so it can't tell a lazy import from an
  eager one; `test_import_donkey_kit_loads_only_the_production_layers` imports
  the package in a fresh interpreter and checks `sys.modules`.
- **core depends on httpx only.** A forbidden contract, with third-party
  packages in the graph, bars the LLM SDKs, `httpx2`, `pydantic`, every
  adapter's framework, the MCP SDK and the dev-only and CLI dependencies from `core`,
  including imports inside functions, which the `base-only` job can't see. Its
  allowlist twin is `test_core_depends_only_on_httpx_and_the_stdlib`
  (`tests/unit/test_architecture.py`): httpx and the stdlib backfills at module
  level, plus the optional `opentelemetry` lazily.
- **core is layered too:** `runtime` → `transport | approvals | inbound` → `logship` →
  `budget | cache | cachecontrol | identity | telemetry | toolspec` → `auth | correlation | spanflush` → `config | runspan | listener` →
  `capability_overrides | classifier | cost | endpoints | header_names | reactions | refusals | residency` →
   `tool_access` → `_policy_spec` → `jsonrpc_refusals` →
   `runledger | step_up | wallet | _tool_access` → `approval_types` → `errors` →
  `_refusal_body | lastcall | masking` → `_verify` →
   `_wire | _errorpickle | _response | _budget_headers | _window | _policy_sample | _scope_entry | toml_text | _config_values | excerpt | bodies`.
  `logship` holds the opt-in OTLP log records (#1945): it sits under `transport`
  and `approvals`, which emit through it, and over `telemetry` and `spanflush`,
  which it reads.
  `lastcall` sits below `errors` because a `DonkeyError` reads its request id
  through it. `listener` holds the Host, Origin and JSON content-type checks every
  local listener (`donkey.serve()`, `donkey dev`, `donkey mock`, the `gateway`
  fixture) wraps its ASGI app in; it reads only `endpoints`. `runledger` holds the run ledger (#613): `correlation` binds one per
  `donkey.run()` block and the transport appends each call's `lastcall` record and
  each typed refusal to it. `reactions` holds the `donkey.on(...)` refusal handlers (#208):
  sans-IO, it decides each next step and the clients sleep and send.
  `approvals` holds the `@donkey.tool(approval="required")` gate and the
  `Approvals` registry each `Donkey` owns (#211, ADR 0018): it reads correlation, errors, identity and
  telemetry, sits beside `transport`, and neither imports the other. A gated
  call records on the registry `correlation` binds for the client's
  `donkey.run()` / `donkey.as_user()` block, else on the client it was declared
  on. `approval_types` holds the `Approval` value object and the approval
  errors, below `step_up`, whose `GatewayApprovalDenied` is also an
  `ApprovalError` (#1423). A resumed
  tool's model calls go through the transport like any other, so an approval
  never overrides a refusal. A resumed tool runs as its requester: `identity`
  captures the user and attribution bound when the call was asked for, and
  re-binds them on resume (#1416). Approval arguments and pending execution
  arguments are separate detached snapshots of acyclic exact built-in data;
  custom objects in reviewed data and cycles raise `ConfigError`. ADK's plugin
  provides an execution-only `ToolContext` exemption checked by object identity;
  it is not snapshotted or reviewed. The gate's explicit `execution_defaults`
  flag keeps Python defaults in execution while MCP invokers send only supplied
  fields; `__signature__` does not select that behavior. Native comparison
  checks exact types recursively, without cross-type equality coercions.
  Native requester and argument
  evidence is retained for the latest 1,024 pauses in process memory. A missing
  requester refuses execution with `AuthError`; changed arguments raise
  `ConfigError` (ADR 0026). A durable framework pause does not restore that
  evidence after a restart. Only initial native pauses register origin evidence;
  OpenAI Agents does this in `needs_approval`, not `pending_approvals()`.
  Inspection never reconstructs origin evidence, and repeated registration
  by the same requester preserves the retained origin without another pending
  event; a different requester registering a retained id raises `AuthError`,
  and a rejection releases the id (ADR 0038).
  Inside a LangGraph graph the gate pauses with `interrupt()` instead
  (#212): `donkey.py` passes the LangGraph adapter's hook into `gate(natives=...)`,
  so core still imports no framework.
  `runspan` owns the `donkey.run` span every `donkey.run()` block opens (#317,
  #232, `BG §3.4`). On exit `correlation` has it record the run ledger's rollup
  (calls, tool calls, refusals by type, tokens, wall time, gateway spend when
  reported) as `donkey.run.*` attributes. A scorer registered through
  `donkey.evaluate(...)` is then handed the ledger and its number is recorded as
  `donkey.evaluation.score`. `telemetry` sits above `correlation`, so `donkey.py`
  passes `telemetry.tracer` into `run_scope` rather than `runspan` importing it.
  `inbound` binds the run for one inbound A2A task (#225): it mints a run ID
  and records the caller's `X-Correlation-Id` beside it, or adopts that ID only
  when the server trusts its caller (`trust_inbound_correlation`, #1988), enters `run_scope`, and opens the
  `donkey.a2a.task` span. It takes headers as a plain mapping, so it imports no
   `a2a-sdk` or `starlette`; `a2a` calls it, and so could another inbound surface.
   It also owns `outbound_call()` and frozen `OutboundRun` (#1395): one
   `donkey.a2a.call` CLIENT span and immutable W3C headers for card discovery
   and delegation. It preserves an enclosing run or temporarily mints one,
   propagates no baggage, and records failures by exception type only.
  `spanflush` flushes the span providers on a kill (#220); it imports nothing
  from core, so the transport reaches it without telemetry exposing its provider.
  `_refusal_body` holds the refusal-body parsers (`errors`' JSON
  envelope and PII-span helpers), split out to keep `errors` under its size
  ceiling. `_budget_headers` holds `budget`'s header parsers and the
  receive-time stamp the governed transports put on each response (#311), so
  concurrent responses are ordered by arrival at the wire; it imports nothing
  from core, and is split out to keep `budget` under the size budget. `classifier` holds the `classify.register()` registry (#210, ADR
  0012) over `_policy_spec`, its match-spec checks; it fills a hook slot in
  `errors`, so `errors` never imports it. `step_up` (#1320) holds the OAuth2
  OBO policy's CIBA step-up types, which subclass `errors`' own, and fills a
  second hook slot there the same way, ahead of the auth rule. `wallet` (#315)
  holds the spent-model-wallet refusal, a `TokenBudgetExceeded` subtype, and
  shares that slot, ahead of the generic token-budget rule. `tool_access`
   (#312) re-exports the MCP tool-access type from `_tool_access` and delegates
   to `jsonrpc_refusals`, the framework-free error walk (ADR 0021, #1385).
   `classifier` fills its registry hook; explicit `jsonrpc_code` entries use the
    same specificity/tie resolver, without letting HTTP-only entries claim RPC errors.
    The capture-backed MCP PII built-in (#1386) requires exact policy/reason and
    phase/code pairs, ahead of custom matches. It projects canonical finding types
    and fully star-masked values; raw diagnostics remain only on `.response`.
    This does not add SSE decoding, HTTP-200 interception or framework binding wiring.
   `_policy_sample` holds the existing regex sample generator, keeping `_policy_spec`
   within budget. This contract is exhaustive too.

Two rules the import graph can't express are tests in
`tests/unit/test_architecture.py`:

- **No cross-package private import**
  (`test_no_private_import_across_top_level_packages`). No top-level package
  imports another's `_name`, or any private module other than the four named
  seams (`core._verify`, `core._wire`, `_testing`, `integrations._base`).
- **A module size budget for `core/`**
  (`test_core_modules_stay_within_the_size_budget`) of 500 lines. The four
  modules already past it (`config`, `errors`, `lastcall`, `telemetry`) are
  held at their current size by a ratchet
  (`test_oversized_core_modules_only_shrink`). A ceiling only comes down, and
  an entry goes once its module is back within budget, as `transport.py`'s did
  when the transport split into a package (#728).

Because of that rule, adapters import their framework **lazily, inside methods** —
never at module top level — so importing the base package never drags in a
framework that may not be installed.

**Value objects are frozen dataclasses** ([ADR 0001](docs/adr/0001-value-objects.md)).
Config, catalog entries, registry assets and results are `@dataclass(frozen=True)`
and change by building a new instance (`dataclasses.replace(...)`,
`DonkeyConfig.with_overrides(...)`). pydantic is used only at an external-schema
boundary, and no module has one today: its only user was the deleted
`provisioning/spec.py`, so `pydantic` is not a base dependency (#730). The
`base-only` CI job checks that a plain install neither installs nor imports it.

### How the pieces connect

```mermaid
flowchart LR
  donkey["Donkey"] --> runtime
  factories["module-level factories<br/>integrations.&lt;framework&gt;.&lt;factory&gt;()"] -->|"runtime.default()"| runtime
  runtime["Runtime · core/runtime.py<br/>config · OTLP bootstrap · auth providers · Budget<br/>the only place shared clients are built"]

  runtime --> dp["data-plane DonkeyAsyncClient<br/>(+ blocking DonkeyClient twin)<br/>credential: client_id/client_secret pair,<br/>or the model-wallet JWT in jwt mode"]
  runtime --> cp["control-plane DonkeyAsyncClient<br/>credential: connected-app token"]

  dp --> view["view() = Donkey.http_client()<br/>non-owning: close() is a no-op"]
  dp --> bridge["httpx2 bridge · core/transport/httpx2.py<br/>forwards every request through the data-plane client"]
  dp --> icpt["interceptor"]

  view --> fwView["frameworks that take an httpx client<br/>(http_client-kwarg frameworks on openai 2.x)"]
  bridge --> fwBridge["anthropic 1.x · every OpenAI client the SDK builds on openai 3+<br/>· LangGraph, Strands, LlamaIndex on openai 3+ (reusable variant)"]
  icpt --> crewai["CrewAI (its provider builds its own client)"]

  cp --> registry["registry/ and other Anypoint platform calls"]

  dp -.-> gate{"_CheckedEndpoints<br/>request origin checked?<br/>(scheme, host, port)"}
  cp -.-> gate
  gate -->|"yes: plane URL or an allow_endpoint override"| withCreds["sent with that plane's credentials"]
  gate -->|"no: any other origin, every redirect hop"| stripped["sent with credential, attribution, cost and cache headers removed"]
```

Solid arrows are what builds or consumes what; the dotted arrows show that every
request either plane sends passes the same origin check.

- **`Donkey`** is the public surface and orchestrator. It owns one shared
  **`DonkeyAsyncClient`** (an `httpx.AsyncClient` subclass that injects the
  governance/attribution headers) **per credential plane**, so each credential
  only ever rides its own plane's requests (`BG §1.1`):
  - the **data-plane** client goes to the LLM client and every adapter, so there
    is exactly one transport and one header-injection point for model calls
    (`test_one_shared_client_per_credential_plane`). It
    carries only the LLM-proxy credential: the `client_id`/`client_secret` header
    pair in the default client-id mode (no token provider), or the model-wallet
    JWT from `Donkey(llm_auth=…)` in `jwt` mode. Frameworks never get this
    client itself: they get its non-owning view (`DonkeyAsyncClient.view()`,
    public as `Donkey.http_client()`), which sends through it and whose close
    is a no-op, so a framework that closes its client (Strands, `async with`)
    can't end the pool. Only `Donkey.aclose()`/`close()` do (#733);
  - the **control-plane** client backs the registry and any other Anypoint
    platform call, authenticated by the connected-app token (`Donkey(auth=…)`,
    or the default `AnypointConnectedApp`). It never carries the wallet JWT or
    the wallet selector, and data-plane calls never fetch or carry its token.
    Both clients inject the same correlation, attribution, cache-control and
    (opt-in) cost-tag headers; only the credentials differ.

  A framework built on `httpx2` that rejects `httpx` clients (`anthropic>=1.0`,
  #701), and every `OpenAI`/`AsyncOpenAI` the SDK builds itself on `openai>=3`
  (`donkey.llm.client()` and `_proxy_openai_client`, #728), gets an `httpx2`
  client from the core bridge `core/transport/httpx2.py` instead, whose
  transport forwards every request through the same data-plane client, so it
  is still one transport. A framework that builds its OpenAI client from an
  `http_client` kwarg (LangGraph, Strands, LlamaIndex) gets the same bridge on
  `openai>=3` (#728), in a *reusable* variant whose close is a no-op like the
  view's, because Strands closes its client after every request; on `openai<3`
  it still gets the view. One helper, `llm.client.openai_http_client` /
  `openai_sync_http_client`, makes that choice for every OpenAI client the SDK
  wires. The bridge has an async and a blocking twin. The blocking twin sends
  through the blocking shared client, so it refuses in a token mode just as
  that client does. Both are imported lazily, because `httpx2` is not a base
  dependency.

  `Donkey` builds these through a **`Runtime`** (`core/runtime.py`), which owns
  the config, the OTLP bootstrap, the auth providers, the `Budget`, both clients
  and their close; it is the only place shared clients are built. The
  module-level factories (`donkey_kit.integrations.<framework>.<factory>()`) run
  on the process-default runtime from `runtime.default()`: built lazily under a
  lock from the environment, exactly as `Donkey.from_env()` would be, shared by
  every factory, and closed at interpreter exit. It lives in `core` because
  `integrations` may not import the top package (#725,
  [ADR 0003](docs/adr/0003-core-runtime.md)).

  The OTLP bootstrap has no hidden global side effect: it builds a
  **DDK-scoped** `TracerProvider` for DDK's own spans and never sets the
  process-global OpenTelemetry provider unless `telemetry_install_global`
  opts in. `_tracer()` in `core/telemetry.py` prefers any global provider the
  host sets, even after `Donkey()`, so OTel's set-once rule never locks the
  host out (#732, `docs/adr/0010-no-hidden-global-side-effects.md`).

  Each client attaches credentials only to its **checked endpoints**
  (`_CheckedEndpoints` in `core/transport/headers.py`), compared by scheme, host and
  port: the plane's configured URL, plus any URL override a factory accepted
  after the same https check (`allow_endpoint`). A request to any other origin,
  every redirect hop included (httpx runs request hooks per hop), goes out with
  the credential headers removed, and with the attribution, cost and cache
  headers removed too (#1994): only the correlation and call IDs go. The
  clients don't follow redirects. The blocking `DonkeyClient` shares the async
  client's origin set. CrewAI, whose provider builds its own client, gets an
  `interceptor` that removes the credential headers the same way.
- **Outbound A2A is a scoped plane** (#1395,
  [ADR 0022](docs/adr/0022-scoped-a2a-outbound-plane.md), still Proposed: the
  implementation is in, user acceptance of the decision is pending). `donkey.a2a` owns an
  `A2AFacade` over the official SDK's JSON-RPC v1/v0.3 transports. `send()`
  takes SDK `SendMessageRequest` and returns SDK `SendMessageResponse`;
  `async with stream(...) as events` yields SDK `StreamResponse`. Each
  operation checks default or explicit `GovernanceCriteria`, then resolves
  its Exchange reference. The immutable `AgentHandle` remains resolution-only.
  No card URL can retarget the registry-pinned endpoint. A distinct non-owning
  `a2a_view()` uses the shared pool and observation hooks without extending
  its LLM origin allowlist or inheriting LLM default headers. Only the exact
  endpoint and GET of its pinned card are permitted. Auth/provenance and
  current-user headers are read per request; redirects, 401 refresh/re-send,
  5xx retries and refusal-action replay are disabled. Successful streams stay
  unread by core and bypass GenAI scanning. Context exit closes local
  resources and the span, never the remote task or the shared pool. REST,
  gRPC, OAuth completion, resubscription and framework `as_tool()` are not
  implemented. The facade is the provisional root-export exception
  (ADR 0022, Proposed): its docstring and the public-API snapshot agree. Evidence remains
  **OFFLINE-VERIFIED** (ledger §8.5): successful gateway send and SSE are NOT
  live verified by this implementation yet; refusal fixtures do not prove
  streaming success.
- **Adapters are lazy attributes.** `Donkey.__getattr__` resolves
  `donkey.<framework>` on first access through the `ADAPTERS` registry declared
  in `integrations/__init__.py`. Accessing an adapter whose optional extra is not
  installed raises an `ImportError` carrying the exact `pip install` command —
  never a bare `ModuleNotFoundError`. The registry probes every module an
  adapter needs, not just the framework's own, and each factory wraps its lazy
  import in `Adapter._native_import()`, so the adapter method and the
  module-level factory raise the same error
  (`test_donkey_form_raises_curated_error` and its siblings in
  `tests/unit/test_missing_framework_error.py`). Each adapter returns the
  framework's own object (e.g. a real `langchain_openai.ChatOpenAI`), so there is nothing to
  unlearn and a three-line escape hatch (`connection_kwargs()`) out of the SDK.
- **One adapter contract, one roster (#726, ADR 0004).** Every adapter meets
  `AdapterProtocol` (`integrations/__init__.py`): `connection_kwargs()` plus
  `capabilities(factory)`, which returns a frozen `AdapterCapabilities`
  (`transport`, `sync`, `streaming`, `typed_refusals`, `observes_last_call`).
  Capabilities are declared per factory in the adapter's `factories` mapping
  and never change at runtime, so ADK's `model()` and `gemini()` report
  separately. Every `connection_kwargs()` builds on `Adapter._connection()`,
  which runs the guards once: a `transport="framework"` factory (CrewAI) is
  refused in a token auth mode, and core's `checked_llm_config()` validates the
  proxy config and refuses a token mode with no `AuthProvider`.
  `donkey.llm.client()` uses the same core guard. `ADAPTERS` is the only
  roster. The pip extra and the curated ImportError are derived from it, and
  `tests/unit/test_adapter_roster.py` checks every list that cannot be
  generated from it: the pyproject extras, the import-linter independence
  contract, the mypy overrides, the static `Donkey` annotations, the
  `KNOWN_LIMITATIONS` exemptions, the nightly matrix, `examples/` and
  `scripts/verify_frameworks.py`.
- **Configuration** resolves per key (§2.1, `DonkeyConfig.resolve`): values
  set in code (`resolve()` / `Donkey.from_env()` keyword arguments,
  `with_overrides`) → env vars → `./.donkey-kit.local.toml` →
  `./.donkey-kit.toml` → `$XDG_CONFIG_HOME/.donkey-kit.toml` (or
  `~/.config/.donkey-kit.toml` when that variable is unset, empty or relative) → default.
  The three files merge key by key, nested tables recursively, so a lower file
  fills what a higher one leaves unset; `resolve(path=...)` reads a named file
  in place of `./.donkey-kit.toml`. One declarative field table (`_FIELDS` in
  `core/config.py`) names each field's env var, TOML key, parser and value
  check; the loader, the error messages and the configuration docs (pinned by a
  unit test) all follow it. `DonkeyConfig(...)` built directly reads neither env
  nor files. It reports every missing field, and every invalid value, at once
  rather than one failure per run. `Donkey.from_env()` is the entry point.
  `test_config_precedence_code_env_files_default` pins it. Each field records its source
  (`DonkeyConfig.source_of`); a value that differs from the loaded one counts as
  set in code, however it was changed. So `llm_proxy_url` or `base_url` read
  from the working directory's files only receives credentials from those files
  (`DonkeyConfig.check_endpoints`), loopback included. Those two URLs and the
  token endpoint must be `https://` except loopback, unless `DONKEY_ALLOW_HTTP`
  is set in the environment. The check runs before a credential leaves on
  either plane: in `validated()` for model calls and the registry, before each
  control-plane token fetch, and before a `Donkey(auth=…)` provider's token is
  requested. The `donkey.as_user()` token counts as set in code too, and is
  checked against `llm_proxy_url` when the scope is built (#1439), and against
  the receiving transport's config on every send. Both JWT and bearer provider
  tokens are endpoint-checked before each token request. Reused requests undo
  the SDK's previous user-header write before applying the current scope. A URL
  derived from a configured endpoint is held to the rule of the endpoint it
  came from (ADR 0019, #1479). Discovery reads the MCP and A2A gateway URLs
  from the control plane at `base_url`. So before a discovered `ToolSet` lists
  or binds, and before `Discovery.agent_card()` reads a card,
  `tools.auth.check_gateway_endpoint` checks against `base_url` whatever is
  about to go: the service's gateway credential (the
  `llm_proxy_client_id`/`llm_proxy_client_secret` pair, weighed by its source;
  the `llm_auth` token; or a `discover(auth=…)` credential, set in code) and,
  inside a block, the `as_user()` token. A hand-built `ToolSet` has its URLs
  in code and is not checked.
  Provenance stores a keyed digest of each loaded value (the key is random per
  process), so `asdict()` copies no secret and a config rebuilt in another
  process keeps its URL sources but treats its credentials as set in code. A
  working-directory config file that resolves outside the directory is
  refused. `DonkeyConfig.__post_init__` checks the configurable header names
  against `core/header_names.py`: a name must start with `X-` and must not be a
  routing, framing, method/path-override, credential, SDK-set or framework-set
  header, or collide with another configured name.
- **Printed output.** `core/masking.py` holds the one list of credential key
  names (`SENSITIVE_NAMES`). Every `connection_kwargs()` and
  `proxy_auth_headers()` returns a `MaskedDict` that prints `'***'` for them;
  `DonkeyConfig` leaves its secret fields out of `repr`; `PIIDetected` rebuilds
  its message without the flagged values; a typed error mapped from a framework
  error is raised `from None`, with the original on `framework_error`. Framework
  objects built from the kwargs keep their own `repr`, and some of them print
  credentials.
- **The transport is the attachment point.** `DonkeyAsyncClient` exposes
  internal lifecycle hooks — no-op by default, **not** public API, mirrored on the
  sync twin `DonkeyClient` — so the six-piece minimum *attaches* rather than
  re-wiring `send()` (`BG §1.1`, #179/#287). This is what makes the skeleton one
  milestone instead of six ad-hoc integrations:

  | Hook | When it fires | What attaches |
  | --- | --- | --- |
  | `_inject_headers` | every attempt (an httpx request event hook, so every retry and redirect hop) | correlation, call-id, attribution, cache-control and opt-in cost-tag headers (`BG §1.7`); the plane's credentials, on checked endpoints only |
  | `_on_response` | once, on the final response (in `_finish()`) | `Budget` parse from `x-token-*` (`BG §1.3`); the `donkey.last_call` record (#362) |
  | `_on_refusal` | once, when the final response is a policy refusal, with the `PolicyViolation` `classify()` made of it, after the span is recorded | the `donkey.on(...)` refusal handlers (`BG §2.1`, #208, `core/reactions.py`): a reaction either lets the refusal propagate or sends a **new** governed request through `_governed_send` (new span and call id, same correlation id), never a success for the refused one (#209). With no handler registered it returns the refusal unchanged. The typed-refusal bridge (`core/refusals.py`, #724) maps refusals at the framework boundary without it |
  | `governed_transport.replace_inner()` | fixture seam | `simulate()` (#190) and the conformance harness (#191) swap a fixture in, only through the private `donkey_kit._testing` seam module (#719) (`BG §1.4`/`BG §1.5`). Each client's transport is a `GovernedTransport` (`GovernedSyncTransport` on the sync twin) that owns the inner transport; the constructors fold httpx's proxy mounts into it, so a swap covers every route and fails closed if a mount appears later (#801, #728) |

  There is no per-`send()` request hook: the old no-op `_on_request` was
  removed (#728), since the header hook covers every attempt. The OTel span
  (`BG §1.6`) opens in `send()` and closes there, or in the stream wrapper for
  a streamed response. Its response attributes, including the
  `classify()`-derived policy decision, are recorded by `_record_response`,
  which `_finish()` calls right after `_on_response`.

  The two clients share one pipeline and differ only in IO. The package
  `core/transport/` splits it by concern (#728):

  | Module | Holds |
  | --- | --- |
  | `headers.py` | header policy: correlation/call ids, attribution, cost tags, credentials, checked endpoints |
  | `unchecked_origin.py` | the header strip for a request to an origin the SDK did not check (a redirect hop, a framework-supplied URL): no credential, attribution, cost or cache header leaves for it (#1994, #2005) |
  | `policy.py` | the sans-IO decisions: `decide_retry()` (`Refresh` / `Retry` / `Finish`), the refusal (`classify()` of a final 4xx) and the substitution check |
  | `pipeline.py` | `_GovernedPipeline`, the IO-free halves of a send both clients run |
  | `observe.py` | budget and `last_call` observation, span recording, retry/finish logs |
  | `streaming.py` | the bounded error-body read, the SSE usage scanner, the span-closing streams |
  | `governed.py` | `GovernedTransport` / `GovernedSyncTransport`, the mount routers, the per-event-loop pool |
  | `async_client.py`, `sync_client.py` | `DonkeyAsyncClient` / `DonkeyClient`: only the send loop's IO |
  | `failures.py` | the typed errors a send raises instead of an httpx failure (`GatewayUnavailable`, the lifecycle `ConfigError`s, `sync_token_auth_error`) |
   | `views.py` | the non-owning views (#733), the exact-endpoint A2A view (#1395), and `built_on_httpx2()` |
  | `httpx2.py` | the `httpx2` bridge (lazy, never imported at package import) |

  A `502` or `504` on a model `POST` (a `POST` whose body, or native Gemini path, names a model) is
  not re-sent by default: the upstream call may have completed and billed, and
  no gateway idempotency key is verified (docs/verified-apis.md). Set
  `retry_model_calls_on_gateway_errors` to retry it; a `503`, and every other
   request outside the scoped A2A plane, still retries (docs/adr/0009-*.md, #728).
   A retryable status whose response carries `x-should-retry: false` is not retried
   either: the gateway said not to repeat it (#2408).
   A2A never automatically replays any response, including 401 and every 5xx.

  Three contracts matter: **override the hook, not `send()`**; a subclass that
  overrides `_on_response` **must call `super()._on_response(...)`** or budget
  tracking silently breaks; and because a transport-level error escapes before
  `_finish` runs, `_on_response` **does not fire** on that path — anything
  opened for a send must close in a `finally`, never relying on the response
  hook (the OTel span does this by living in `send()`).
  A hookless client behaves exactly as it did before the hooks were added. The
  full contracts live in the `core/transport/` docstrings.
  `test_transport_hook_table_matches_both_clients` keeps this table and both
  clients in step. The firing contracts are pinned in
  `tests/unit/test_transport.py` (`test_default_hooks_are_noop_seams`,
  `test_on_refusal_called_once_with_the_classified_violation`,
  `test_hooks_fire_once_across_the_401_refresh_path`).
- **Governed-state criteria** (`GovernanceCriteria`, `STRICT`, `evaluate`) live
  in `registry/criteria.py` (renamed from `registry/governance.py` in #719; the
  old path is a deprecated alias). The top-level `Governance` object
  (`simulate()`/`export()`/`resolve()`/`apply()`) was deleted with the
  provisioning control plane in #730.

Every governed surface ships in three ergonomic forms that must stay in lockstep:
the `donkey.<framework>` factory, a `connection_kwargs()` accessor, and a
module-level factory. The adapter contract and its roster are checked
structurally (#726, ADR 0004): `tests/unit/test_adapter_capabilities.py` holds
every `ADAPTERS` entry to `AdapterProtocol`, and `tests/unit/test_adapter_roster.py`
checks the lists derived from the roster (see *One adapter contract, one
roster* above). The three forms themselves are compared by
`tests/unit/test_adapter_ergonomics.py`
(`test_factory_and_connection_kwargs_do_not_drift` and its per-adapter
siblings), whose `_FACTORIES` table a new adapter is still added to by hand.

---

## Verification discipline

This is the SDK's most distinctive principle and its strongest trust guarantee.

> **Never invent an endpoint, header name, or class name.**

A fabricated endpoint that 404s in a customer sandbox destroys confidence in the
whole package, so the codebase makes fabrication structurally hard. `core/_verify.py`
is the single home for every value that the verification discipline says must be confirmed against a real
Anypoint sandbox before it can be trusted, and it offers exactly two mechanisms:

- **`blocked("…")`** returns a `NotImplementedError("blocked on verification: …")`.
  It is used where there is no defensible placeholder at all — e.g. a
  `Publication`'s descriptor derivation and the governed-state search filters. The
  SDK raises rather than guesses. **Do not replace a `blocked(...)` guard with a guess.**
- **`Unverified(...)`** placeholder constants hold a documented best-guess that is
  fully overridable via config/env, and emit a one-time `UnverifiedValueWarning`
  the first time they are read — so a value can be *used* without ever being
  *mistaken for confirmed*. A customer can point it at the real value immediately;
  we don't block them waiting on our own verification.

**How a value flips to verified.** When a value is confirmed against a sandbox,
two edits move together, never apart: flip its row in
[`docs/verified-apis.md`](docs/verified-apis.md) to `VERIFIED`, **and** replace
its `Unverified(...)` entry in `core/_verify.py` with a plain constant so the
warning stops firing. `docs/verified-apis.md` is the single source of truth for
what is verified and the worklist of what is still blocked. Code outside
`core/_verify.py` cites it (`docs/verified-apis.md §N`) and never restates a
status or a date; `scripts/check_verification_claims.py` enforces that in CI.

**A response shape no proxy can produce.** `classify()` may also type a gateway
rejection shape read from the policy's own source, at `VERIFIED (POLICY SOURCE)`,
when its ledger row names the source and version, its fixture says it is derived
and not captured, and its remediation and docs say so too
([ADR 0016](docs/adr/0016-policy-source-evidence-class.md)). That class types a
shape only; it never lifts a `blocked(...)` guard or flips an `Unverified(...)`
value.

What is verified today: the LLM-proxy data plane (its base-URL shape — note there
is **no `/v1`** — the `client_id`/`client_secret` request-header pair, streaming,
and the live rejection shapes), the OAuth2 control-plane token path, the
CLI-plugin REST contract (from static analysis), Exchange search and the
publication of scanned MCP servers and agents with `donkey publish` and
`donkey verify` (`docs/verified-apis.md` §7), MCP tool discovery and the
`ToolSet` bindings through the governed gateway (`docs/verified-apis.md` §9),
and the `as_user()` user-token header (`docs/verified-apis.md` §13). Still
blocked: a `Publication`'s descriptor derivation (`preview()`, `export()`,
BG §2.5), the governed-state search filters (`search(governed=, environment=,
domain=)`). The framework adapters are not
blocked. They build their native object directly, and an adapter refuses with
`blocked(...)` only when the installed framework version lacks the class or
field it depends on. Their status, generated from the ledger's §8 rows (the
ledger's §8.4 maps each factory to its row):

<!-- BEGIN GENERATED: framework-status-summary (edit docs/verified-apis.md §8, then run python/scripts/generate_docs.py) -->
LangGraph, Google ADK, Strands, MS Agent Framework, OpenAI Agents SDK, Anthropic SDK and LlamaIndex are conformance-tested against the simulator in CI.
Each adapter factory's constructor row in §8 of the ledger reads **live-verified**.
<!-- END GENERATED: framework-status-summary -->

---

## Error-taxonomy design (BG §1.2)

Turning the gateway's policy rejections into catchable, actionable exceptions is
the SDK's clearest value over raw HTTP. Two invariants govern the taxonomy in
`core/errors.py`:

1. **A policy refusal is never retried.** `PolicyViolation` (and its subclasses —
   `TokenBudgetExceeded`, `RequestRateLimitExceeded`, `PIIDetected`,
   `PromptInjectionBlocked`, `ContentSafetyBlocked`, `AgentKilled`, `GatewayApprovalDenied`) must be distinguishable from a transient error at the
   framework boundary, so a host framework never silently retries a governance
   refusal. The transport treats these as terminal
   (`test_429_is_terminal_but_5xx_still_retries` and
   `test_terminal_4xx_is_stamped_should_retry_false` in
   `tests/unit/test_transport.py`; per framework,
   `test_framework_sends_a_refusal_once`).
2. **Every error carries a `remediation`.** On `PolicyViolation` the human-readable
   next step is a *required* field — the concrete action to take (e.g. "the budget
   window resets in 42m; request an increase in API Manager") is worth more than a
   stack trace. `AuthError` uses its class-level LLM-proxy guidance by default and
   canonical class-level overrides for connected-app and provider-chain failures,
   so its message and remediation always name the same credential plane and auth
   provider. `tests/unit/test_error_taxonomy.py` holds every error to it
   (`test_every_error_ships_its_own_nonempty_default`).

**`classify()` is fixture-driven, not guessed.** The HTTP-response → exception
mapping in `classify()` is populated from real rejection captures taken against a
live governed proxy (BG §1.5), not hand-written assumptions. The authoritative
discriminator is the error **`type`** plus specific headers — **not the status
code alone.** `classify()` tries its matchers in a fixed order (`_MATCHERS` in
`core/errors.py`) and returns the first hit. The policy signals in the body and
headers come before any status rule:

```mermaid
flowchart TD
  start(["final error response"]) --> sig{"policy signal in the<br/>body or headers?<br/>(checked before any status rule)"}
  sig -->|"nested error type<br/>pii_detected"| PIIDetected
  sig -->|"nested error code<br/>agent_killed"| AgentKilled
  sig -->|"x-llm-proxy-*-action:<br/>reject"| ContentSafetyBlocked
  sig -->|"top-level matched_patterns,<br/>or x-injection-protection: blocked"| PromptInjectionBlocked
  sig -->|"401 + flat error<br/>authorization_pending"| GatewayApprovalPending
  sig -->|"403 + flat error<br/>access_denied"| GatewayApprovalDenied
  sig -->|none| status{"status?"}

  status -->|"401, or 403 with<br/>www-authenticate"| AuthError
  status -->|429| r429{"x-ratelimit-limit and -remaining,<br/>no x-token-limit?"}
  r429 -->|yes| RequestRateLimitExceeded
  r429 -->|"no (empty body, x-token-* headers)"| TokenBudgetExceeded
  status -->|"any other 4xx"| c4xx{"body?"}
  c4xx -->|"a classify.register() shape<br/>(checked first, #210)"| Registered["your registered type"]
  c4xx -->|"nested provider error object"| UpstreamRequestError
  c4xx -->|"flat error: not in the known<br/>unique model map"| ModelNotRoutable
  c4xx -->|"anything else, incl. a 403<br/>without www-authenticate"| PV["PolicyViolation<br/>(policy=unknown, shape unconfirmed)"]
  status -->|5xx| UpstreamModelError["UpstreamModelError<br/>(retryable)"]
  status -->|"anything else"| DonkeyError["DonkeyError<br/>(unexpected response)"]

  classDef refusal fill:#fde2e2,stroke:#c0392b,color:#000
  classDef other fill:#e8f0fe,stroke:#3367d6,color:#000
  class PIIDetected,AgentKilled,GatewayApprovalDenied,ContentSafetyBlocked,PromptInjectionBlocked,RequestRateLimitExceeded,TokenBudgetExceeded,PV,Registered refusal
  class AuthError,GatewayApprovalPending,UpstreamRequestError,ModelNotRoutable,UpstreamModelError,DonkeyError other
```

Red marks a policy refusal (a `PolicyViolation`, never retried); blue is
everything else. The captures established, for example, that:

- A **PII** block is a **403** with a *nested* error object whose `type` is
  `"pii_detected"` and **no** `www-authenticate` header — so it is decided *before*
  the generic 401/403→auth rule (`AuthError`). A 403 is not automatically an auth
  error.
- An **Agent Kill Switch** block is a **403** whose nested error carries
  `code: "agent_killed"` (no `type`, no `www-authenticate`) → `AgentKilled`
  (#694). It is keyed on the body `code`, ahead of the auth and generic-4xx rules.
  It also stops the agent (#220): the transport hands it to the `Budget`,
  which latches it, so `pace()` and `wait_for_reset()` raise it and any
  sibling task asleep in `wait_for_reset()` wakes and raises it. With
  telemetry on, the transport then force-flushes the span providers
  (`core/spanflush.py`, bounded at 2s per provider) before the response
  returns, so the kill's span is exported before the agent exits.
- An **OAuth2 OBO CIBA step-up** answer is a **401** (`error: "authorization_pending"`,
  with `retry-after`) while the user hasn't approved the call on their device,
  and a **403** (`error: "access_denied"`) once they deny it. Neither carries
  `www-authenticate`, and the credential was accepted, so both are decided ahead
  of the auth rule: `GatewayApprovalPending` (not a refusal; the same request
  succeeds after approval) and `GatewayApprovalDenied` (a `PolicyViolation`).
  The types live in `core/step_up.py` (#1320).
- A **content-safety / guardrail** block (Azure Content Safety, Amazon Bedrock
  Guardrails) is a **403** with a vendor `x-llm-proxy-<vendor>-…-action: reject`
  header → `ContentSafetyBlocked`, its flagged categories parsed from the sibling
  `…-reason` header (#253, #568).
- A **Regex Prompt Guard** block is a **403** with a flat-string `error` and a
  top-level `matched_patterns` list → `PromptInjectionBlocked`
  (`policy="regex-prompt-guard"`), also ahead of the auth rule (#253).
- An **LLM Gateway v2 Prompt Guard** block is a **403** carrying the policy's fixed
  message (`code == "prompt_blocked"` in the OpenAI body; a nested `permission_error`
  or `PERMISSION_DENIED` with that message for Anthropic and Gemini) →
  `PromptInjectionBlocked` (`policy="llm-v2-prompt-guard"`), read from the policy
  source and not captured live (ADR 0016, #2382).
- A **token-budget** rejection is a **429** with an *empty body*; the budget state
  lives entirely in headers (`x-token-reset` in ms), with no standard `retry-after`
  → `TokenBudgetExceeded`.
- A **request-rate-limit** rejection is also a **429**, from the stock
  `rate-limiting` policy, but it carries the unsuffixed `x-ratelimit-limit` /
  `-remaining` / `-reset` trio and no `x-token-*` → `RequestRateLimitExceeded`
  (#974). Without those headers it cannot be told apart, so it stays
  `TokenBudgetExceeded`.
- An **upstream provider** rejection (e.g. OpenAI `model_not_found`) is a non-429
  4xx carrying the provider's nested `code`/`type`/`param`, passed through
  verbatim → `UpstreamRequestError` (terminal, but distinct from a policy refusal).
- A **bare model name on a multi-provider proxy** is a **400** with a flat-string
  `error` saying the model "is not in the known unique model map" →
  `ModelNotRoutable`: a client mistake, not a policy refusal (#825).
- A **5xx** is a retryable provider outage → `UpstreamModelError`.

A **prompt-injection** block is typed on its own signal: the
`x-injection-protection: blocked` response header decides `PromptInjectionBlocked`
*before* the generic 4xx / nested-error branch; its rejection *body* is now
LIVE-VERIFIED, a real 79-byte capture (#669). Any other non-429 4xx, including a
403 with no `www-authenticate` header, matches no documented contract
(federated-guardrail verdicts among them, #305). It deliberately falls through to
a generic `PolicyViolation` (`policy="unknown"`) whose message *says so* rather
than pretending to a precision the captures don't yet support — the same
verification-discipline honesty as the verification ledger. All errors subclass `DonkeyError`, which carries the
correlation/request IDs and the raw response for inspection.

**A customer's own policy shape is registered, not captured (#210, ADR 0012).**
A custom (PDK) policy sends a shape no capture of ours can contain.
`classify.register(match=..., raises=...)` in `core/classifier.py` maps it to a
`PolicyViolation` subclass the customer defines. `classify()` tries the
registry after every built-in policy rule and before the upstream-envelope and
unconfirmed fall-through rules, and `register()` rejects any spec a built-in
rule would claim, so the fixture-driven rules above always win. The registry is
process-wide, because `classify()` also runs where no `Donkey` exists, and a
registered type's slug is recorded verbatim as `donkey.policy.type`.

**Typed refusals cross the framework boundary in one place (#724, ADR 0002).**
A framework's client re-wraps what the transport raised: the OpenAI and
Anthropic SDKs report a refusal as their own status error carrying the
response, and an error the transport raised itself (`GatewayUnavailable`,
`ModelSubstituted`) as a connection error with the typed error on `__cause__`
(openai 3 lets that one through as it is);
LangChain, Strands and Agent Framework wrap once more. `core/refusals.py`
recovers the typed error by duck type, without importing any framework.
`translate()` walks the exception chain, and at each link it does three things:

- returns a `DonkeyError` it finds as is;
- classifies a status error's response with `classify()`, but only if our
  transport sent the request (it reads the provenance marker the transport
  stamps on `request.extensions`, so a stock client's 403 is never typed);
- stops at a link that carries no HTTP request or response, such as the
  user's own re-wrap or a bug in a handler, and leaves the error alone.

Right after the `DonkeyError` check, a link tagged by a refusal capture returns its tag (#969). LiteLLM
re-raises a refusal around a response it rebuilt, with no cause and no gateway
headers, so nothing on the error leads back to our transport. For such a
framework the adapter opens `capture_refusals()` around one framework call (ADK's
`model()` does it in the `LiteLLMClient` it passes as `llm_client`). The governed
pipeline records each send's typed outcome there: the classified error of a
non-2xx final response, the `ModelSubstituted` it raises, the
`GatewayUnavailable` or lifecycle `ConfigError` of a failed send, and `None` for
a success. The adapter tags the error the call raised with the last outcome and
re-raises it unchanged, so the tag only ever holds what our transport saw.

A framework wrapper that carries no HTTP shape is seen through by an optional
per-adapter translator, named by `AdapterSpec.refusal_translator` in
`integrations/__init__.py`. It is loaded only once that framework has been
imported, and it only unwraps: no adapter module calls `classify()`.
`donkey_kit.typed_refusals()` is the bridge as a sync or async context manager
or a decorator; `donkey.run()` and `@donkey.governed` apply it on exit unless
`typed_refusals=False`, while the bare `core.telemetry.run_scope` stays opt-in.
A classified refusal is raised `from None` with the framework error on
`.framework_error`, because that error's message can repeat the blocked
values. A transport-raised typed error keeps its own `__cause__`.
An exception group from a task group is looked inside (#950, ADR 0002
amendment): it collapses to the typed error when every leaf is the same
`DonkeyError` class, and is otherwise rebuilt with its refusal leaves typed so
`except*` matches them.

---

## Adapter support depth (`BG §1.8`)

Not every framework gets the same CI guarantee, and the roster is deliberately
scoped rather than exhaustive. The former Tier 1 / Tier 2 split is **retired**
along with the eight-adapter roster (#197):

- **Deep — conformance-tested against the simulator:** LangGraph, the
  OpenAI Agents SDK, Google ADK, Strands Agents, Microsoft Agent Framework,
  the Anthropic SDK and LlamaIndex (alongside the raw client).
  Held to the conformance suite; the `ADAPTERS` registry marks them
  `conformance_tested=True`.
- **Supported at `connection_kwargs()`:** CrewAI. It is not
  conformance-tested, and is not carried in the nightly framework matrix — a
  demoted framework returns with its own conformance run when demand justifies it.
- **Out of scope:** AutoGen and Semantic Kernel — Microsoft positions Agent
  Framework as their direct successor, so carrying all three would mean
  shipping two sunset-path adapters.

Depth is separate from verification. What the ledger records for each factory's
constructor is in [Verification discipline](#verification-discipline) above,
generated from §8.

This makes `connection_kwargs()` *more* load-bearing, not less: it is the
entire supported surface for one of the eight. A framework is promoted to deep
support from demand evidence, one at a time — never guessed up front. The
demotion landed in #197 and deepening LangGraph in #198; the OpenAI Agents SDK
was promoted second, on Phase 1 demand (#223), Google ADK third (#1959), Strands Agents fourth (#1960), Microsoft Agent Framework fifth (#2135), the Anthropic SDK sixth (#2136), LlamaIndex seventh (#2137), and the
next promotion is #244.
It records no asserted exemption: an approval-gated `@donkey.tool` wrapped by
`openai_agents.function_tool` sets the SDK's own `needs_approval`, so
`Runner.run` pauses into `RunState` interruptions, and `approve` / `reject`
record the decision before the run resumes (#213).

**Conformance is how "supported" is proven, not asserted.** One suite
(`python/tests/conformance/suite.py`) runs identically against every adapter. A
framework is "supported" only when it passes every scenario **or** records an
*asserted exemption* in `KNOWN_LIMITATIONS` — never a silent skip. Those
exemptions are published in the README as credibility. CrewAI cannot
propagate a per-run correlation ID or populate `donkey.last_call`, because its
native OpenAI provider builds its own HTTP client; the adapter only hands it an
`interceptor` that keeps credentials to checked endpoints. ADK's `gemini()` (a
`Format=Gemini` proxy, #691) injects the shared client, so it records no
exemption. LlamaIndex, Microsoft Agent Framework and ADK's `model()` also send
through the shared client (`http_client` / `async_http_client`, an
`async_client`, and a pre-built OpenAI `client` for LiteLLM), so their
exemptions are gone (#740). Only CrewAI remains: its native OpenAI provider
builds the sync `OpenAI` and the `AsyncOpenAI` from one `client_params` dict,
and with an interceptor set it replaces `http_client` with its own `httpx`
client, so the SDK's async client cannot be injected. ADK's `model()` had one
more exemption, `typed_refusal_bridged` (#724), until its refusal capture
bridged it (#969). `tests/unit/test_adapter_roster.py`
keeps the table and each adapter's `AdapterCapabilities` equal:
`gateway_identity_observed` is exempt exactly when `observes_last_call` is false,
`typed_refusal_bridged` when `typed_refusals` is false, and `jwt_token_refreshed`
when `transport` is `"framework"`.

The five tool-binding scenarios (`single_tool_call`, `multi_tool_multi_server`,
`tool_filtering`, #991, `tool_access_denied_typed`, #312, and
`policy_refusal_typed`, #1388) run every
`ToolSet` binding against two local MCP servers
(`tests/conformance/test_tool_binding.py`). Whole-server bindings (ADK, Strands,
OpenAI Agents, Agent Framework, CrewAI) cannot rename one tool, so
`multi_tool_multi_server` asserts a `ConfigError` refusal. ADK and Strands
return refusal text: both denial and PII typing record asserted exemptions.
CrewAI's MCP 1.x HTTP 403 path leaves the tool future unresolved, asserted in
a bounded subprocess; its HTTP 200 access denial remains bridgeable. The other
bindings type captured PII refusals. Whole-server raised MCP errors are recovered
by `typed_refusals()`; native successful and `isError` results are unchanged.

The centre of gravity moves with the roster cut (`BG §1.5`): the internal
matrix shrinks to the deep adapters, and the deliverable becomes the **customer-facing
pytest plugin** users run against their own agent (#191).

---

## Related documents

- [`spec/donkey-development-kit-build-plan.md`](spec/donkey-development-kit-build-plan.md) — the
  authoritative plan: phases, milestones, label taxonomy, standing invariants.
- [`spec/donkey-development-kit-build-guide.md`](spec/donkey-development-kit-build-guide.md) —
  feature-by-feature scope and acceptance bars; cited as `BG §N.N`.
- [`docs/verified-apis.md`](docs/verified-apis.md) — the verification ledger
  (source of truth for what is verified vs. blocked).
- [CLI architecture](docs/cli-architecture.md) and
  [CLI design guidance](docs/cli-design.md): command boundaries, current
  contracts and the sourced design/testing checklist.
- [`docs/adr/`](docs/adr/README.md) — the architecture decision records: why
  each decision here was taken, the alternatives rejected, and the process for
  changing one.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — branch/PR/release flow, testing surfaces,
  coding conventions, and the docs-sync map. It is the canonical contributor
  guide; maintainers' optional AI-agent tooling is not part of this repository
  and never outranks it.
- `website/` — the consumer "how to use the SDK" documentation.

---

*"Agent Fabric", "Anypoint", and "Omni Gateway" are Salesforce trademarks; this
project is a descriptive, non-first-party SDK for consuming those capabilities
(the trademark/support boundary).*
