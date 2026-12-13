# OpenTelemetry spans

Status: Live. Shipped, and verified against a real governed gateway.

Video: [OpenTelemetry spans](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-otel-spans.mp4) (2:06)

DDK answers two questions about every governed call: *what happened?* and *who
pays for it?* It does so with OpenTelemetry GenAI spans. Per-run correlation
IDs, cost-attribution tags and routing signals each have their own page:
[Correlation IDs](https://docs.donkey-kit.dev/correlation.md), [Cost attribution](https://docs.donkey-kit.dev/cost-attribution.md) and
[Routing & fallback](https://docs.donkey-kit.dev/frameworks/routing.md). For what the SDK itself does along
the way, such as retries and token refreshes, see [Debug logging](#debug-logging).
To send DDK's decisions to a log pipeline, see
[OpenTelemetry log records](#opentelemetry-log-records).

## OpenTelemetry GenAI spans

Every governed model call produces a span following the OpenTelemetry **GenAI
semantic conventions** — `gen_ai.operation.name` (`chat`), `gen_ai.system`,
`gen_ai.request.model`, `gen_ai.usage.input_tokens`,
`gen_ai.usage.output_tokens` — plus attributes
for the governance layer that generic instrumentation cannot know about.
`gen_ai.system` is the bare vendor the gateway served (`openai`), even when the
proxy reports a qualified `mulesoft:openai`; `donkey.last_call.served_provider`
keeps the qualified value. The span is named `donkey.llm.chat` and has kind
`CLIENT`, so GenAI-aware backends classify it as a model call.

```
donkey.policy.decision      = allow | refuse
donkey.policy.type          = pii_detected | token_budget | wallet_exhausted | request_rate_limit | injection | agent_killed | approval_denied | content_safety | …
donkey.policy.provider      = google-model-armor  # who blocked it (provider-backed refusals only)
donkey.policy.categories    = [rai_dangerous]     # why: the provider's flagged categories
donkey.policy.owasp         = LLM01               # OWASP LLM Top 10 (2025) category, when one fits
donkey.budget.remaining     = 18450
donkey.residency            = eu                  # the residency requirement, when one is set
donkey.correlation_id       = …
donkey.correlation_id.source = adopted       # adopted | minted, inside donkey.run_from_headers() only
donkey.correlation_id.caller = …             # a served A2A task's untrusted caller id (new in 0.4.0)
donkey.cost.team            = support
donkey.cost.project         = triage-v2
donkey.cost.env             = prod
donkey.cost.enduser.id      = user-42
donkey.routing.type         = ModelBased          # how the gateway routed
donkey.routing.fallback     = false               # did it fail over?
gen_ai.response.model       = gpt-5.1             # the model that actually served
donkey.cache.status         = hit                 # semantic-cache outcome (on a cached proxy)
donkey.cache.score          = 0.9518              # similarity score, hit only
donkey.usage.cached_tokens        = 512   # omitted when the provider reports none
donkey.usage.cache_write_tokens   = 128
donkey.usage.reasoning_tokens     = 96
```

A refusal typed by a [custom policy registration](https://docs.donkey-kit.dev/custom-policies.md) records its
slug verbatim as `donkey.policy.type`, for example `acme_salary_block`, so the
span and your policy's own logs share one string.

A refusal made by an external moderation provider also says **who** blocked the
call and **why**. `donkey.policy.provider` is the provider's stable slug
(`azure-content-safety`, `bedrock-guardrails`, `google-model-armor` or
`crowdstrike-aidr`, whose shape is read from the policy's source and not
captured live), and `donkey.policy.categories` is a string array of the
categories it flagged. They are the same values as `ContentSafetyBlocked.provider`
and `.categories` on the [exception](https://docs.donkey-kit.dev/errors.md). Both are omitted on every other
refusal, such as a PII block or a budget refusal. The categories are the
provider's fixed filter names, not request content, so they are safe to export.
Group refusals by `donkey.policy.provider` to compare how often each provider
blocks you, and by `donkey.policy.categories` to see which categories trip most.

`donkey.policy.owasp` is the [OWASP Top 10 for LLM Applications](https://docs.donkey-kit.dev/security.md#owasp-top-10-for-llm-applications)
category of the policy that refused the call, such as `LLM01` for a prompt
injection block or `LLM10` for a budget refusal. It is the same value as the
exception's `.owasp`, and it is omitted on a refusal no category fits. Group
refusals by it to report blocks by risk category instead of by policy.

`donkey.residency` is the region your [residency requirement](https://docs.donkey-kit.dev/reference/configuration/control-plane.md#residency-requirement)
names, set on every model-call span while `residency` is configured and omitted
otherwise. The SDK refuses to send while the configured endpoints don't match
it, so the attribute records that the configuration was checked. It is not
evidence of where the gateway or the model provider processed the call.

The three `donkey.usage.*` counts carry the cost-relevant detail tokens the
semantic conventions have no pinned key for — cached / cache-write prompt tokens
and reasoning-model thinking tokens. They are read from the response `usage`
block's detail sub-objects and are **omitted, never `0`,** when the provider
reports no detail counts. When the response passes through the SDK's shared HTTP
client, the same counts are exposed per-call on `donkey.last_call`.

A **refused** request still produces a span, with `donkey.policy.decision=refuse`
and `otel.status_code=ERROR`. A streaming response produces **exactly one** span,
with token counts filled in at stream end.

DDK's GenAI spans mark escaping exceptions as `ERROR` without copying exception
messages, tracebacks or chained diagnostics into events or status descriptions.
This holds even with content capture enabled; the original exception still
propagates to the caller. Raw refusal `.response` bodies and the LLM PII
`.gateway_message` remain available for explicit inspection and may contain
blocked values. Host or framework instrumentation has its own recording policy.

A [tool that needs approval](https://docs.donkey-kit.dev/hitl.md) records each step of its approval as a
`donkey.tool.approval` span with one event (`donkey.approval.pending`,
`.approved`, `.rejected` or `.timed_out`). The event names the approver and
carries `donkey.correlation_id`, but never the tool's arguments.

Each [tool discovery](https://docs.donkey-kit.dev/registry/discovery/mcp.md) is a `donkey.tools.discover` span,
and each `donkey.tools.warm()` a `donkey.tools.warm` span. `donkey.discover.cache`
is `hit` when the set came from the cache and `miss` when the registry was read.
`donkey.discover.servers` counts the servers in the set, and
`donkey.discover.left_out` the MCP assets left out as ungoverned. A failed read
sets `error.type` to the exception's class name, never its message.

Export goes over OTLP to wherever you already send spans. **Nothing in the
emit path is Anypoint-specific**, so if your team already runs Grafana, Elastic,
Honeycomb, New Relic, Datadog, Dynatrace, Langfuse or Phoenix, "policy refusals
per hour by type" and "tokens per ticket" show up in the dashboard you already
have. See [Send spans to your observability backend](#send-spans-to-your-observability-backend).

### Outbound A2A spans

  The official A2A SDK has its own instrumentation, independent of DDK's
  `telemetry` setting. It can record response diagnostics with an `ALWAYS_ON`
  host sampler. By default DDK refuses outbound A2A calls when SDK tracing is
  enabled or its state cannot be determined, before registry reads or HTTP.
  Disable SDK instrumentation before importing it with
  `OTEL_INSTRUMENTATION_A2A_SDK_ENABLED=false`; this does not disable DDK spans.
  Alternatively, explicitly set `allow_a2a_sdk_telemetry=True` to accept the
  SDK's diagnostic-recording risk. DDK's ordinary `telemetry=True` is not that
  permission, and `telemetry=False` does not disable the SDK's recorder.

To keep both tracing systems enabled:

```python
donkey = Donkey.from_env(allow_a2a_sdk_telemetry=True)
```

The equivalent configuration is `DONKEY_ALLOW_A2A_SDK_TELEMETRY=true` or
`allow_a2a_sdk_telemetry = true` in the `[donkey]` TOML table. It defaults to
`false`. The check uses the SDK's imported instrumentation state: changing
`OTEL_INSTRUMENTATION_A2A_SDK_ENABLED` after import is too late; restart the
process with the opt-out set. DDK never changes the environment or the global
tracer provider for you. With explicit permission, SDK spans retain their
normal parentage and may export exception messages and stack traces.

[`donkey.a2a.send()` and `stream()`](https://docs.donkey-kit.dev/a2a/call.md) open one
`donkey.a2a.call` CLIENT span covering card discovery and delegation. This is
not a GenAI span: A2A SSE is decoded by the official SDK and never scanned for
model token usage. The shared transport still observes budget headers,
`last_call` and typed HTTP refusals.

The span preserves the enclosing run's correlation ID/source or temporarily
mints one for the operation. It injects W3C `traceparent` and, when present,
`tracestate`, without baggage. A remote DDK inbound `donkey.a2a.task` span links to
that span, and adopts it as its parent only when the remote agent sets
`trust_inbound_correlation`. Team/project/environment cost tags may be recorded, with
run overrides winning; end-user IDs and raw diagnostics are not recorded on
this span. No LLM cost headers are
sent on the scoped A2A plane.

The stream span remains open until the `async with` context exits. Break,
error and cancellation close local resources; cancellation does not send a
remote cancel request. Failures record only `error.type`, with no exception
message or exception event. `telemetry=False` disables the span and W3C
propagation, but correlation still works.

This behavior is **OFFLINE-VERIFIED**. Successful gateway send and SSE are
NOT live verified by this implementation yet; refused streaming requests
before SSE are not successful streaming evidence.

The [A2A policy inventory](https://docs.donkey-kit.dev/governance/gateway-policies/a2a.md#non-blocking-policies) records
the captured quality headers separately. Successful delegation HTTP responses
record `donkey.a2a.quality.evaluation="yes"`, a finite numeric
`donkey.a2a.quality.score`, and `donkey.a2a.quality.status="completed"` when
present. Missing, malformed or unknown evaluation/status values are omitted;
no score range is inferred. Agent Card GETs and failed HTTP responses do not
contribute quality annotations. An annotation never changes the call outcome.

`donkey.a2a.quality.explanation` can repeat request content. It is omitted by
default and recorded only with `telemetry_capture_content=True`, truncated to
4096 characters. Opt-in permits sensitive content export; it does not sanitize
the explanation. This recording is **OFFLINE-VERIFIED** against captured v0.3
headers and mock send/stream IO, not a live facade or streaming evaluation.
It is new in 0.2.1.

DDK does not send `X-AGENT-ID` on MCP or A2A calls: its effect on
`mulesoft_agent_connection_count` attribution has not been verified live.
No connection-graph or metric guarantee is made. Auth challenge fields, returned task/context IDs and raw refusal
diagnostics are not recorded on the outbound span, even with content capture on.

### What a run cost

Every `donkey.run()` block opens a `donkey.run` span, and every model call in
the block is a child of it. When the block exits, the span carries the run's
rollup, read from the run ledger, so "what did this task cost" is one span
rather than a sum over calls:

| Attribute | Meaning |
| --- | --- |
| `donkey.run.model_calls` | Governed model calls, refused ones included |
| `donkey.run.tool_calls` | Tool invocations the SDK saw (see below) |
| `donkey.run.refusals` | Refusals the gateway returned |
| `donkey.run.refusals.` | The same by typed error, e.g. `donkey.run.refusals.PIIDetected` |
| `donkey.run.input_tokens`, `output_tokens`, `total_tokens` | Token totals across the run |
| `donkey.run.cached_tokens`, `cache_write_tokens`, `reasoning_tokens` | Cache and reasoning token totals |
| `donkey.run.duration_s` | Wall-clock seconds from entry to exit |
| `donkey.run.spend` | What the gateway reported the run spent. Absent until it reports one |
| `donkey.run.ledger_available` | `false` when the adapters in use can't feed the ledger |

The same numbers are on the ledger: `donkey.current_run` inside the block, or
`scope.ledger` after it (`call_count`, `usage`, `tool_calls`, `refusal_counts`,
`duration_s`, `spend`).

- **Zeros mean zero.** A run with no calls reports `0` for every count. When
  the Donkey uses an adapter that bypasses the SDK's HTTP client, the ledger
  can't see its calls, so the span sets `donkey.run.ledger_available = false`
  and omits the counts instead of reporting zeros.
- **Spend is never computed here.** DDK holds no price table. The gateway does
  not yet report per-request spend, so `spend` is `None` and the attribute is
  absent. Token totals are what you have today.
- **Concurrent fan-out is exact.** Tasks started inside the block share the
  run's ledger, so `asyncio.gather` over N calls counts N.
- **Nested runs roll up to the innermost.** A `donkey.run(id=...)` inside
  another run, with a different id, has its own ledger and span, a child of the
  outer span. The outer run's totals exclude it. Re-entering the *same* id
  (an approval resume) is the same run.
- **Tool calls are counted where the SDK sees them:** per-tool MCP bindings and
  approval-gated tools. A framework-owned whole-server MCP call, and a plain
  `@donkey.tool` function, are not counted.
- **No OpenTelemetry, no span.** The ledger still accumulates; only the span
  attributes need OpenTelemetry installed.

### Score a run with your eval tool

DDK doesn't score anything itself. `donkey.evaluate(on="run_end", with_=...)`
registers a scorer that you own. When a `donkey.run()` block exits, DDK calls
the scorer with the run's ledger (`donkey.current_run`'s type: the run id, its
calls, refusals and token totals). The number it returns is recorded as
`donkey.evaluation.score` on the run's `donkey.run` span, beside the rollup
above.

```python
def resolved_without_refusal(run) -> float | None:
    if run.call_count == 0:
        return None          # nothing to score: no attribute is recorded
    return 0.0 if run.refusal_count else 1.0

donkey.evaluate(on="run_end", with_=resolved_without_refusal)

async with donkey.run(id=ticket.id):
    await agent.ainvoke({"messages": [ticket.text]})
# The donkey.run span now carries donkey.evaluation.score.
```

- **Only the score is opt-in.** Every run has the span; registering a scorer
  adds the score to it. `donkey.run_from_headers(...)` blocks are scored too.
- **Scorer errors don't affect the run.** If the scorer raises, or returns
  something other than a number (`None`, a bool or a string), DDK logs a warning
  on `donkey_kit.core.runspan` and records no score. Your block's result is
  unchanged.
- **Runs inline at block exit.** The scorer is a plain function, called on the
  exiting task before the block returns. Keep it fast. If it calls a slow judge
  model or service, hand that work off and score from the result later.
- **One scorer per client.** Calling `evaluate` again replaces the scorer.
  Without OpenTelemetry installed there is no span to score, so the scorer isn't
  called.

The score travels with the rest of your OTLP export, so any backend that reads
span attributes can filter or chart on it. To keep scores in an eval tool's own
store, such as Langfuse, Phoenix or Braintrust, call that tool's SDK from inside
the scorer and return the number for the trace. `donkey.evaluate` is
**provisional**: its signature may change in a minor release, with a migration
note.

### Zero-config export

Set the standard OpenTelemetry endpoint env var and spans flow — there is **no
SDK-specific variable**.

```bash
pip install "donkey-kit[otel]"
export OTEL_EXPORTER_OTLP_ENDPOINT=https://langfuse.acme.internal
export OTEL_SERVICE_NAME=support-triage       # standard OTel var, honoured for free
python -m my_app                              # spans flow, refused calls included
```

`Donkey.from_env()` reads `OTEL_EXPORTER_OTLP_ENDPOINT` (or the traces-specific
`OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`) and, when one is set, sets up an OTLP
exporter behind a batch processor for DDK's own spans. The network flush runs on that background
thread, off your request path, keeping instrumentation overhead under
1&nbsp;ms per call. The `[otel]` extra ships the **http/protobuf** exporter;
`OTEL_EXPORTER_OTLP_PROTOCOL=grpc` is honoured only if you also install
`opentelemetry-exporter-otlp-proto-grpc`.

**With no endpoint set, the export path is inert and silent** — no exporter is
built, nothing connects, nothing is printed.

### What the SDK adds to a call

The SDK sits on every governed call, so its cost is bounded and checked. CI
measures each path below on every change, against the local simulator and not a
live gateway, and fails the build if a figure passes its ceiling.

| Path | Ceiling per call |
| --- | ---: |
| Transport: headers, correlation, response hooks | 1&nbsp;ms |
| GenAI span emission | 1&nbsp;ms |
| Refusal classification, `classify()` | 100&nbsp;µs |
| Budget parsing | 100&nbsp;µs |

The ceilings sit about ten times above what a CI runner measures, so a build
fails on a real regression and not on a noisy run. A second check on `main`
fails the build when a figure doubles against the previous run. Each release's
[notes](https://docs.donkey-kit.dev/release-notes.md) carry a **Performance** section with the numbers measured at that release.
The figures are for the SDK's own work and leave out the network, the gateway and
your model.

### DDK leaves the global provider to you

OpenTelemetry lets a process set its global `TracerProvider` only once. So
constructing a `Donkey` **never changes `trace.get_tracer_provider()`** by
default. The exporter above sits on a provider that only DDK's spans use, and
your other instrumentation is unaffected.

- **Your process sets its own provider**, before *or after* `Donkey()` (say via
  `opentelemetry-instrument`, or a `trace.set_tracer_provider(...)` call during
  startup). DDK's spans go to that provider from then on, through the pipeline
  you already set up, and DDK's own exporter goes unused.
- **You want DDK's provider to be the global one**, so other libraries' spans
  use the same exporter. Opt in:

```bash
export DONKEY_TELEMETRY_INSTALL_GLOBAL=true   # or telemetry_install_global = true in .donkey-kit.toml
```

```python
from donkey_kit import Donkey
from donkey_kit.core.config import DonkeyConfig

donkey = Donkey(DonkeyConfig.from_env().with_overrides(telemetry_install_global=True))
```

With the flag on and an endpoint set, the first `Donkey()` installs its provider
as the global one, unless your process already set one. The flag does nothing
without an endpoint.

DDK's own provider flushes its pending spans when the interpreter exits. To
flush earlier, call `donkey.flush_telemetry()`. Use it in a serverless handler
before the runtime freezes the process, or in a script that checks its collector
before it exits:

```python nocheck
def handler(event, context):
    try:
        return run_agent(event)
    finally:
        donkey.flush_telemetry(timeout_s=2.0)
```

It flushes the provider DDK built, scoped or installed as the global by the
flag, and waits up to `timeout_s` (default 2 seconds). It returns `True` once
the spans are exported, or when DDK built no provider, and `False` if the flush
timed out or failed. An export failure never raises. The call blocks, so from
async code use `await asyncio.to_thread(donkey.flush_telemetry)`.

When your process sets its own provider, DDK's spans ride it, and flushing them
is yours: `trace.get_tracer_provider().force_flush()`. `flush_telemetry()`
leaves that provider alone. `trace.get_tracer_provider().force_flush()` does not
reach DDK's scoped provider.

One exit is flushed for you. When the gateway's Agent Kill Switch refuses a call,
DDK force-flushes both DDK's own provider and the global one before
[`AgentKilled`](https://docs.donkey-kit.dev/errors.md) reaches your code, waiting up to 2 seconds for each. So
the kill's own span, and the spans before it, are exported even if the agent exits
straight away. A failed export never replaces the `AgentKilled`.

Opt out of telemetry entirely with a single flag:

```bash
export DONKEY_TELEMETRY=false      # or telemetry = false in .donkey-kit.toml
```

### Send spans to your observability backend

Any backend that accepts OTLP works with the same three standard variables:
`OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS` for the vendor's
credentials, and `OTEL_SERVICE_NAME`. There is no DDK-specific setting and no
code change between backends. Pick yours:

Grafana Cloud stores traces in **Tempo**. In the Grafana Cloud portal, open your
stack and choose **Configure** on the **OpenTelemetry** tile. It generates the
endpoint for your region and a token, already base64-encoded as
`instanceID:token`.

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT="https://otlp-gateway-prod-<region>.grafana.net/otlp"
export OTEL_EXPORTER_OTLP_HEADERS="Authorization=Basic%20<base64 instanceID:token>"
export OTEL_SERVICE_NAME="support-triage"
```

Grafana's own note for Python: write the space after `Basic` as `%20`. Find the
spans in **Explore → Tempo** or in **Application Observability**. For
production, Grafana recommends sending through **Grafana Alloy** (its
OpenTelemetry Collector) rather than straight from the app.

Docs: [Send data to the Grafana Cloud OTLP endpoint](https://grafana.com/docs/grafana-cloud/send-data/otlp/send-data-otlp/)

On Elastic Cloud Hosted or Serverless, copy the **Managed OTLP endpoint** from
Kibana (**Add data → Applications → OpenTelemetry**), which also generates an
API key. Prefix the key with `ApiKey` yourself; Kibana gives you the bare key.

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT="https://<motlp-endpoint>"
export OTEL_EXPORTER_OTLP_HEADERS="Authorization=ApiKey%20<api-key>"
export OTEL_SERVICE_NAME="support-triage"
```

Spans appear in Kibana under **Observability → Applications**, grouped by
service. Self-managed Elasticsearch exposes the same protocol at
`<es-endpoint>/_otlp`; its API key needs `create_doc` and `auto_configure`
privileges.

Docs: [Send OTLP data to Elastic](https://www.elastic.co/docs/solutions/observability/get-started/quickstart-elastic-cloud-otel-endpoint) ·
[Elasticsearch OTLP/HTTP endpoint](https://www.elastic.co/docs/manage-data/ingest/otlp-endpoint)

Create an ingest API key in your Honeycomb environment settings.

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT="https://api.honeycomb.io"   # EU: https://api.eu1.honeycomb.io
export OTEL_EXPORTER_OTLP_HEADERS="x-honeycomb-team=<api-key>"
export OTEL_SERVICE_NAME="support-triage"
```

Honeycomb creates a dataset named after `OTEL_SERVICE_NAME`. Query
`donkey.policy.decision`, `donkey.cost.team` or `gen_ai.usage.output_tokens` like
any other field; for example, a `COUNT` where `donkey.policy.decision = refuse`,
grouped by `donkey.policy.type`, gives you refusals by type.

Docs: [Using the Honeycomb OpenTelemetry endpoint](https://docs.honeycomb.io/send-data/opentelemetry/)

Authenticate with your account's **license key** in an `api-key` header.

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT="https://otlp.nr-data.net"   # EU: https://otlp.eu01.nr-data.net
export OTEL_EXPORTER_OTLP_HEADERS="api-key=<license-key>"
export OTEL_SERVICE_NAME="support-triage"
```

New Relic recommends `http/protobuf`, which is DDK's default. The service shows
up under **APM & Services**, and span attributes are queryable with NRQL, for
example `SELECT count(*) FROM Span WHERE donkey.policy.decision = 'refuse' FACET donkey.policy.type`.

Docs: [New Relic OTLP endpoint](https://docs.newrelic.com/docs/opentelemetry/best-practices/opentelemetry-otlp/)

The simplest route is the **Datadog Agent**, which accepts OTLP once its receiver
is enabled. Start the Agent with
`DD_OTLP_CONFIG_RECEIVER_PROTOCOLS_HTTP_ENDPOINT=0.0.0.0:4318` and expose port
`4318`, then point DDK at it. No credentials are needed in the app; the Agent
holds the API key.

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT="http://localhost:4318"   # the Agent's host
export OTEL_SERVICE_NAME="support-triage"
```

Spans appear in **APM → Traces**. Datadog also offers an agentless OTLP traces
intake that takes a `dd-api-key` header; its URL depends on your Datadog site.

Docs: [OTLP ingestion by the Datadog Agent](https://docs.datadoghq.com/opentelemetry/setup/otlp_ingest_in_the_agent/) ·
[OTLP traces intake endpoint](https://docs.datadoghq.com/opentelemetry/setup/otlp_ingest/traces/)

Create an access token with the `openTelemetryTrace.ingest` scope.

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT="https://<environment-id>.live.dynatrace.com/api/v2/otlp"
export OTEL_EXPORTER_OTLP_HEADERS="Authorization=Api-Token%20<token>"
export OTEL_SERVICE_NAME="support-triage"
```

Use `live.dynatrace.com`, not `live.apps.dynatrace.com`. Through an ActiveGate the
base URL is `https://<activegate>:9999/e/<environment-id>/api/v2/otlp`. Spans
appear in **Distributed Tracing**.

Docs: [Dynatrace OTLP API endpoints](https://docs.dynatrace.com/docs/ingest-from/opentelemetry/otlp-api)

Langfuse is built for LLM traces, so the `gen_ai.*` model and token attributes
on DDK spans are what it reads. Authenticate with your project's public and
secret key, base64-encoded:

```bash
AUTH_STRING=$(echo -n "pk-lf-...:sk-lf-..." | base64)
export OTEL_EXPORTER_OTLP_ENDPOINT="https://cloud.langfuse.com/api/public/otel"   # US: https://us.cloud.langfuse.com/api/public/otel
export OTEL_EXPORTER_OTLP_HEADERS="Authorization=Basic%20${AUTH_STRING},x-langfuse-ingestion-version=4"
export OTEL_SERVICE_NAME="support-triage"
```

The `x-langfuse-ingestion-version=4` header makes spans appear in real time
instead of after a delay of up to ten minutes. Self-hosted Langfuse (v3.22 or
later) takes the same path on your own host.

Docs: [Langfuse OpenTelemetry](https://langfuse.com/docs/opentelemetry/get-started)

Phoenix is open source and runs locally with no account, which makes it a
quick way to look at LLM spans during development:

```bash
docker run -p 6006:6006 -p 4317:4317 arizephoenix/phoenix:latest
```

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT="http://localhost:6006"
export OTEL_SERVICE_NAME="support-triage"
```

Open `http://localhost:6006` to browse the spans. A Phoenix deployment with
authentication enabled also needs its API key as a bearer token:
`OTEL_EXPORTER_OTLP_HEADERS="Authorization=Bearer%20<api-key>"`.

Docs: [Phoenix configuration](https://arize.com/docs/phoenix/self-hosting/configuration) ·
[Get started with tracing](https://arize.com/docs/phoenix/get-started/get-started-tracing)

Jaeger's all-in-one container is the fastest way to see spans on your laptop,
with no account and no credentials:

```bash
docker run --rm --name jaeger -p 16686:16686 -p 4318:4318 \
  cr.jaegertracing.io/jaegertracing/jaeger:latest
```

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT="http://localhost:4318"
export OTEL_SERVICE_NAME="support-triage"
```

Open `http://localhost:16686`, pick the `support-triage` service and search.
Storage is in memory, so traces are gone when the container stops.

Docs: [Jaeger getting started](https://www.jaegertracing.io/docs/latest/getting-started/)

A few rules hold for every backend:

- **Base endpoint vs traces endpoint.** `OTEL_EXPORTER_OTLP_ENDPOINT` is a base
  URL: the exporter appends `/v1/traces`. If you set
  `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` instead, give the full URL including
  `/v1/traces`, or the backend answers `404`.
- **Encode spaces in headers.** Header values such as `Basic <token>` or
  `ApiKey <key>` should be written with `%20` in place of the space; separate
  several headers with commas.
- **Protocol.** DDK exports `http/protobuf`, which every backend above accepts.
  For gRPC, set `OTEL_EXPORTER_OTLP_PROTOCOL=grpc` and install
  `opentelemetry-exporter-otlp-proto-grpc`.
- **In production, consider a Collector.** Sending to an
  [OpenTelemetry Collector](https://opentelemetry.io/docs/collector/) (or a
  vendor distribution such as Grafana Alloy) lets you batch, retry, redact and
  fan out to several backends without touching the app.
- **Prompts stay private by default.** None of these backends receives prompt or
  completion text unless you opt in; see
  [Message content stays off spans by default](#message-content-stays-off-spans-by-default).

### Semantic-convention stability and sinks

  **The GenAI conventions are still `Development` status upstream**, so
  attribute names can change. DDK **pins** the semconv version and
  **dual-emits**: `gen_ai.*` at the pinned version, plus a stable `donkey.*`
  namespace under this project's control. Your dashboards do not break when
  upstream renames something.

DDK exports standard OTLP and leaves the sink to you. Whether Anypoint
Monitoring or Agent Visualizer ingests OTLP GenAI spans is not publicly
documented, so don't rely on spans appearing there.

### Message content stays off spans by default

Spans carry **metadata only** — model, token counts, policy decision, cost tags,
correlation id. They do **not** carry prompt or completion text.

  **Spans are emitted upstream of the gateway's PII masking.** The Omni Gateway
  masks sensitive content in *its* logs; a DDK span is created inside your
  process, before the request reaches the gateway. Putting message text on the
  span would re-export the very content the platform masks — straight to
  whatever OTLP collector you have wired up. So capturing content is **opt-in,
  and opting in is you assuming that obligation.**

Turn it on only when your collector is a trusted sink and you have accepted
responsibility for the content that lands there:

```bash
export DONKEY_TELEMETRY_CAPTURE_CONTENT=true
# or: telemetry_capture_content = true under [donkey] in .donkey-kit.toml
```

In code, pass it to `Donkey.from_env()`, which takes any `DonkeyConfig` field as
a keyword argument:

```python
from donkey_kit import Donkey

donkey = Donkey.from_env(telemetry_capture_content=True)
```

`telemetry_capture_content` resolves along the standard
[precedence](https://docs.donkey-kit.dev/reference/configuration.md#precedence) (set in code → env → config
files → default) and **defaults to `False`**. When
enabled, LLM content is emitted under the pinned semconv attribute names
`gen_ai.prompt` and `gen_ai.completion`. New in 0.2.1, it also permits outbound
A2A quality explanations under `donkey.a2a.quality.explanation`, limited to
4096 characters. Gateway explanations may repeat request text and are exported
without sanitization; truncation is not redaction. This A2A behavior is new in 0.2.1.

When off, prompt/completion attributes are excluded by the LLM span allowlist
and A2A quality explanation text is omitted by the outbound recorder. Numeric
quality scores and the captured evaluation/status values do not require content
opt-in. See [Outbound A2A spans](#outbound-a2a-spans).

## OpenTelemetry log records

New in 0.4.0. If your pipeline is built on logs, such as a SIEM or a log index
with its own retention rules, DDK can also send what it decided as OTLP log
records. Each record carries the trace and span id of its call, so it joins the
span in any backend that links the two. It is **off by default**, and turning
it on changes nothing about spans.

```bash
pip install "donkey-kit[otel]"
export DONKEY_TELEMETRY_LOGS=true       # or telemetry_logs = true in .donkey-kit.toml
export OTEL_EXPORTER_OTLP_ENDPOINT=https://otel-collector.acme.internal:4318
```

Records are exported only when `telemetry` and `telemetry_logs` are both on, and
`OTEL_EXPORTER_OTLP_LOGS_ENDPOINT` or `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
Otherwise no logs provider is built and nothing connects. The logs endpoint can
differ from the spans one. The general variable gets `/v1/logs` appended;
`OTEL_EXPORTER_OTLP_LOGS_ENDPOINT` is used as given.

DDK sends three kinds of event and nothing else. It never captures your
application's own logs, and it attaches no handler to any `logging` logger.

| `event.name` | When | Severity |
| --- | --- | --- |
| `donkey.call` | A governed model call's response, allowed or refused | `INFO`, or `WARN` when refused |
| `donkey.call.retry` | Each retry of a model call | `WARN` |
| `donkey.approval.<outcome>` | Each [approval](https://docs.donkey-kit.dev/hitl.md) event: `pending`, `approved`, `rejected`, `timed_out`, `resume_refused` | `WARN` for `rejected`, `timed_out` and `resume_refused`, else `INFO` |

The kind rides the `event.name` attribute, and the body is one line, such as
`model call refused (403)`. The other attributes reuse the span's names, so a
query written for spans works on records:

- **`donkey.call`** carries the call span's attributes, including
  `donkey.correlation_id`, `gen_ai.request.model`, `donkey.policy.decision`,
  the refusal type, routing facts and cost tags, plus
  `http.response.status_code`. Token counts appear on a buffered call's record.
  A streamed call's record is written when the response starts, so its token
  counts are only on the span.
- **`donkey.call.retry`** carries the model, `donkey.correlation_id`,
  `http.response.status_code`, `donkey.retry.attempt` (1 for the first retry)
  and `donkey.retry.delay_ms`.
- **`donkey.approval.<outcome>`** carries the attributes of the approval span
  event: `gen_ai.tool.name`, `donkey.approval.id`, `donkey.correlation_id`, the
  risk, and `donkey.approval.approved_by` or `donkey.approval.rejected_by`. The
  tool's arguments are never on it.

`donkey.correlation_id` is the run id, so it also joins the records of every
call in a run.

  **Records carry no prompt or completion text, even with
  `telemetry_capture_content` on.** That setting applies to spans only. Log
  stores tend to have wider access and longer retention than traces, so content
  stays a span-only, opt-in choice. Every string on a record is passed through
  the same redaction as the SDK's error excerpts: credential shapes and email
  addresses are masked, and values are cut to 256 characters. The approver
  identity is the exception. It is sent as given, because who decided is the
  point of the record. A unit test seeds a credential and message text and
  asserts neither reaches the wire.

**The global logs provider is yours, as with spans.** DDK's records go to a
logs provider only DDK uses. If your process sets the global one, before or
after `Donkey()`, the records go there instead. `telemetry_install_global`
covers both signals: with it on, DDK's logs provider becomes the global one
too. `donkey.flush_telemetry()` flushes the logs provider DDK built along with
its spans.

**A dead collector costs your calls nothing.** Records leave on a background
thread through a bounded batch queue, so an unreachable endpoint adds no
latency and raises nothing. A failure to send a record never touches the call
it describes.

Only OTLP over HTTP is supported for records. A `grpc` protocol in
`OTEL_EXPORTER_OTLP_LOGS_PROTOCOL` or `OTEL_EXPORTER_OTLP_PROTOCOL` gives one
`TelemetryExportWarning`, and no records are sent. If your spans use gRPC, set
`OTEL_EXPORTER_OTLP_LOGS_PROTOCOL=http/protobuf` and point
`OTEL_EXPORTER_OTLP_LOGS_ENDPOINT` at the collector's HTTP port.

Records are built on OpenTelemetry's logs SDK, which upstream still marks as
experimental. DDK works with `opentelemetry-sdk` 1.24 and later. At 1.33.0 and
1.33.1, `flush_telemetry()` returns `False` even though the records were
exported, because of an upstream bug in those two releases.

As with spans, the sink is up to you. Whether a given backend ingests OTLP log
records is not something DDK checks. That includes Anypoint Monitoring.

CrewAI's native provider sends through its own transport, so CrewAI calls
produce no records. See
[CrewAI](https://docs.donkey-kit.dev/frameworks/crewai.md).

## Debug logging

Spans tell you what a call did. When you need to see what the SDK did *for*
you along the way, such as a retry, a token refresh or a fallback, turn on its
DEBUG logging. It uses the standard library `logging` module, with one logger
per module under the `donkey_kit` package logger:

```python
import logging

logging.basicConfig()                                   # or your own handlers
logging.getLogger("donkey_kit").setLevel(logging.DEBUG)
```

A retried 503 then reads:

```text
DEBUG:donkey_kit.core.transport.observe:GET https://proxy.example/v1/chat/completions returned 503; retry 1 of 3 in 0.48s
```

The SDK attaches only a `NullHandler` to `donkey_kit` and never configures a
handler, level or format of its own, so nothing prints until your application
does. That also means you can narrow it. Set the level on one module logger,
such as `donkey_kit.core.auth`, instead of the package.

| What is logged at DEBUG | Logger |
| --- | --- |
| Each retry: the status, which retry it is, and the delay | `donkey_kit.core.transport.observe` |
| A retryable status that is not retried: after a gateway routing fallback, a 502/504 on a model call (see [Retry behaviour](https://docs.donkey-kit.dev/errors.md#retry-behaviour)), or once retries run out | `donkey_kit.core.transport.observe` |
| A 401 on the async client, followed by one token refresh and re-send | `donkey_kit.core.transport.async_client` |
| A connected-app token fetch (the token URL only) and token invalidation | `donkey_kit.core.auth` |
| An auth provider in a `ChainedAuth` failing over to the next one (type names only) | `donkey_kit.core.auth` |
| The OTLP export bootstrap: inert, kept your `TracerProvider`, or installed (global or DDK-scoped) | `donkey_kit.core.telemetry` |
| How many tool descriptors a `ToolSet` exposes after its filter, out of the total | `donkey_kit.tools.session` |
| A rate-limit reset header that was ignored as negative or out of range, naming the budget window (never the value) | `donkey_kit.core._window` |
| A refusal translator that failed and was skipped, or a refusal capture that could not tag a framework error (type names only, no hook representation or traceback) | `donkey_kit.core.refusals` |
| Other best-effort steps that failed and were skipped (with the traceback), e.g. recording usage on a span | the module that skipped it |

  **A log record never carries a credential.** Records name a request by
  method, scheme, host and path only. They never include a header value,
  token, client secret, query string or request body, and an auth failure is
  logged by exception type, not message. A unit test pins this against every
  credential the SDK handles, including a user's token, and the same holds for
  span attributes and the [OTLP log records](#opentelemetry-log-records). See
  [Security](https://docs.donkey-kit.dev/security.md).

If every `ChainedAuth` provider fails, the final `AuthError` names only the
last exception type, not its message, and suppresses exception chaining.
Refusal-handler failures likewise omit callback messages and tracebacks; the
`donkey_kit.core.reactions` logger records only the handler label and exception
type at `WARNING`, and the original refusal still propagates.

The SDK does not use WARNING log records for configuration problems. A one-time
problem you have to fix is a Python warning instead, raised through
`warnings.warn` with its own category, so you can filter it or make it an
error with the `warnings` module. For example, an OTLP endpoint set without its
exporter installed raises `donkey_kit.core.telemetry.TelemetryExportWarning`
(see [Zero-config export](#zero-config-export)).
