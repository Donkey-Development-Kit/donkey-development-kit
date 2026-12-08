# Anthropic SDK example

Conformance-tested, the sixth deep adapter (#2136). The example's `build(donkey)`
makes one governed call through `client.messages.create` on the native
`AsyncAnthropic`, and the public conformance kit runs against it
(`tests/conformance/test_anthropic_conformance.py`).

**What this shows.** A one-line factory call gets you a *native*
`anthropic.AsyncAnthropic` client already pointed at the governed Agent Fabric LLM
proxy — `client_id`/`client_secret` header auth (not bearer), attribution
headers, and the SDK's shared transport (retry/telemetry hooks), on `anthropic`
0.x and 1.x alike. The returned object is Anthropic's own client, not a wrapper.

**Divergence, by design — the framework wins (BG §1.8).** Anthropic's native surface is a *client*,
and the model id is a per-call argument (`c.messages.create(model=..., ...)`),
not a constructor one. So this adapter exposes `client()` rather than the
`model(...)` factory the OpenAI-compatible adapters use.

**Async only (#736).** There is no governed sync `anthropic.Anthropic`. The demo
runs its tickets on an event loop, and `client()` builds `AsyncAnthropic` only.

**Proxy route (docs/verified-apis.md §2, #304).** MuleSoft Model Proxy offers a
native **Anthropic** ingress Format — one of three selectable Formats (OpenAI /
Gemini / Anthropic) fixed at proxy creation. A `Format=Anthropic` proxy serves the Anthropic Messages API natively at
`POST /<base-path>/v1/messages` (an OpenAI-shaped `/chat/completions` request 404s
there). Usage caveat: the SDK's own default DDK proxies are `Format=OpenAI`, so
this client pointed at them reaches Claude only as an *upstream provider*, not
natively. Override `base_url` via `**kw` to point at a `Format=Anthropic` proxy to
use the native surface.

## Scenario A: the support-triage demo (no gateway, no credentials)

`python -m examples.anthropic.main` (from `python/`) runs the same five-ticket
triage as the other deep adapters' demos, against the **local simulator only**,
through the native `AsyncAnthropic.messages.create`:

- **No gateway.** It boots the local gateway simulator (BG §1.4) in-process on
  an ephemeral port and points the SDK at it. The simulator ignores auth, so the
  credentials are throwaway placeholders. It serves the native Anthropic ingress
  (`POST …/v1/messages`), which is the route this client calls.
- **The PII masking branch.** The simulator runs the `pii_block:every=5`
  scenario (#188), which counts every model route it serves. The fifth ticket
  carries an SSN and is blocked: the agent maps the proxy's refusal with
  `classify()`, so it ends the run as the typed `PIIDetected` instead of the
  SDK's `APIStatusError`. *The simulator triggers on the **count**, not by
  scanning content, so it is a fixture replay and not a PII detector. The gateway
  does the real detection.*
- **Spans to a local OTLP collector.** `collector.py` is the same stdlib
  OTLP/HTTP receiver the other demos bundle. Pointing `OTEL_EXPORTER_OTLP_ENDPOINT`
  at it lights up the SDK's zero-config export (#194). The demo checks for at
  least one span per governed call, refusals included, and does not claim an
  exact count.
- **Correlation reaches the agent for free.** The agent logs
  `current_correlation_id()` without it being passed through the run.
- **Not streamed.** The demo makes one non-streamed `messages.create` per ticket,
  so each refusal is a single typed error at the end of the run.

The model defaults to `claude-haiku-4-5-20251001`; set `DEMO_MODEL` to use
another. It needs the `anthropic`, `local` and `otel` extras, finishes in a few
seconds, and is timed in CI (the `anthropic-demo` job), which then runs `build()`
through the customer-facing conformance plugin in both modes. That job installs
against the committed lock `python/constraints/anthropic-demo-py3.11.txt`, which
pins `anthropic` to the 2.x major.

> 📖 **Prefer reading to running?** The canonical walkthrough — install,
> configure, and the manual equivalent — is in the docs:
> **[Anthropic SDK](https://docs.donkey-kit.dev/frameworks/anthropic)**.
> This README duplicates the runnable essentials on purpose so you can run it in
> place; if the two ever differ, the docs page is canonical.

## Run against a real proxy

`python examples/anthropic/main.py --live` constructs the native client from your
environment and stops there. It makes no model call.

```bash
pip install "donkey-kit[anthropic]"

export DONKEY_LLM_PROXY_URL="https://<ingress-gw>/<instance>/"   # note: no /v1
export DONKEY_LLM_PROXY_CLIENT_ID="<consumer client id>"
export DONKEY_LLM_PROXY_CLIENT_SECRET="<consumer client secret>"

python examples/anthropic/main.py --live
```

The script reads its settings the way the SDK does (environment variables, then
`.donkey-kit.toml`) and stops with the SDK's own `ConfigError`, listing every
missing setting, when one is absent. For a model-wallet proxy, set
`DONKEY_LLM_PROXY_AUTH=jwt` and `DONKEY_LLM_PROXY_WALLET_CLIENT_ID` instead of
the client id and secret; the wallet JWT comes from an `AuthProvider` you pass
to `Donkey(llm_auth=...)` in your own code
([Configuration](https://docs.donkey-kit.dev/reference/configuration#jwt--model-wallet-auth-mode)).

## The manual equivalent

The factory call is equivalent to building `AsyncAnthropic` yourself with the
governed connection values (BG §1.8):

```python
import httpx2  # anthropic 0.x is built on httpx: use httpx.AsyncClient there
from anthropic import AsyncAnthropic

c = AsyncAnthropic(
    base_url=DONKEY_LLM_PROXY_URL,  # a Format=Anthropic proxy: the native /v1/messages route (docs/verified-apis.md §2)
    api_key="unused",  # proxy enforces client_id/client_secret headers
    default_headers={
        "client_id": DONKEY_LLM_PROXY_CLIENT_ID,
        "client_secret": DONKEY_LLM_PROXY_CLIENT_SECRET,
    },
    http_client=httpx2.AsyncClient(...),  # your own transport, retries, hooks
    max_retries=0,
)
```

The factory (`donkey_kit.integrations.anthropic.client`) fills in `base_url`,
`api_key`, `default_headers`, and the SDK's shared transport from one governed
config source.

**`anthropic` 0.x and 1.x (#701).** `anthropic` 1.0 moved from `httpx` to
`httpx2` and rejects an `httpx` client, so the factory passes the shared
`httpx.AsyncClient` on 0.x and, on 1.0 and later, an `httpx2.AsyncClient` whose
transport sends every request through that same shared client. Governed
headers, retries, telemetry and `donkey.last_call` behave the same on both.

## Links

- Anthropic Python SDK: https://github.com/anthropics/anthropic-sdk-python
