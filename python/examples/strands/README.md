# Strands Agents example

Conformance-tested, the fourth deep adapter (#1960). The example's `build(donkey)`
drives one turn through `strands.Agent.invoke_async`, and the public conformance kit
runs against it (`tests/conformance/test_strands_conformance.py`).

**What this shows.** A one-line factory call gets you a *native*
`strands.models.openai.OpenAIModel` pointed at the governed Agent Fabric LLM
proxy — correct `base_url`, `client_id`/`client_secret` header auth (not
bearer), attribution headers, and the SDK's shared transport, all forwarded
through Strands' `client_args`. Strands forwards `client_args` straight to
the underlying OpenAI client, so both header AND transport injection are
available (full injection, like LangGraph). The returned object is Strands'
own class, not a wrapper. `build(donkey)` wraps it in a `strands.Agent` and
drives one turn with `invoke_async`, which is what the conformance kit runs.

## Scenario A: the support-triage demo (no gateway, no credentials)

`python -m examples.strands.main` (from `python/`) runs the same five-ticket
triage as the LangGraph, OpenAI Agents and Google ADK demos, against the **local
simulator only**, through Strands' own `Agent.invoke_async`:

- **No gateway.** It boots the local gateway simulator (BG §1.4) in-process on
  an ephemeral port and points the SDK at it. The simulator ignores auth, so the
  credentials are throwaway placeholders.
- **The PII masking branch.** The simulator runs the `pii_block:every=5`
  scenario (#188): every 5th `POST /chat/completions` (the route `OpenAIModel`
  calls) is served the `pii-detected` 403. The fifth ticket carries an SSN and is
  blocked. `StrandsAgent.run` re-raises the OpenAI client's error as the typed
  `PIIDetected`. *The simulator triggers on the **count**, not by scanning
  content, so it is a fixture replay and not a PII detector. The gateway does the
  real detection.*
- **Spans to a local OTLP collector.** `collector.py` is the same stdlib
  OTLP/HTTP receiver the other demos bundle. Pointing `OTEL_EXPORTER_OTLP_ENDPOINT`
  at it lights up the SDK's zero-config export (#194). Strands emits its own spans
  on the same provider, so the demo checks for at least one span per governed
  call and does not claim an exact count.
- **Correlation reaches the agent for free.** The agent logs
  `current_correlation_id()` without it being passed through the run.
- **Not streamed.** The governed model sends with `stream=False` (#830), so each
  ticket is one non-streamed call. Pass `stream=True` to `model()` on a route that
  sends chunk deltas.

It needs the `strands`, `local` and `otel` extras, finishes in a few seconds, and
is timed in CI (the `strands-demo` job), which then runs `build()` through the
customer-facing conformance plugin in both modes.

> 📖 **Prefer reading to running?** The canonical walkthrough — install,
> configure, and the manual equivalent — is in the docs:
> **[Strands Agents](https://docs.donkey-kit.dev/frameworks/strands)**.
> This README duplicates the runnable essentials on purpose so you can run it in
> place; if the two ever differ, the docs page is canonical.

## Run against a real proxy

`python examples/strands/main.py --live` constructs the native model from your
environment and stops there. It makes no model call.

```bash
pip install "donkey-kit[strands]"

export DONKEY_LLM_PROXY_URL="https://<ingress-gw>/<instance>/"   # note: no /v1
export DONKEY_LLM_PROXY_CLIENT_ID="<consumer client id>"
export DONKEY_LLM_PROXY_CLIENT_SECRET="<consumer client secret>"

python examples/strands/main.py --live
```

The script reads its settings the way the SDK does (environment variables, then
`.donkey-kit.toml`) and stops with the SDK's own `ConfigError`, listing every
missing setting, when one is absent. For a model-wallet proxy, set
`DONKEY_LLM_PROXY_AUTH=jwt` and `DONKEY_LLM_PROXY_WALLET_CLIENT_ID` instead of
the client id and secret; the wallet JWT comes from an `AuthProvider` you pass
to `Donkey(llm_auth=...)` in your own code
([Configuration](https://docs.donkey-kit.dev/reference/configuration#jwt--model-wallet-auth-mode)).

## The manual equivalent

The factory call is equivalent to building `OpenAIModel` yourself with the
governed connection values (BG §1.8):

```python
import httpx
from strands.models.openai import OpenAIModel

m = OpenAIModel(
    model_id="gpt-4o",
    client_args={
        "base_url": DONKEY_LLM_PROXY_URL,
        "api_key": "unused",  # the proxy enforces client_id/client_secret headers instead
        "default_headers": {
            "client_id": DONKEY_LLM_PROXY_CLIENT_ID,
            "client_secret": DONKEY_LLM_PROXY_CLIENT_SECRET,
        },
        "http_client": httpx.AsyncClient(...),
    },
    stream=False,  # a Gemini-routed proxy sends no chunk deltas when streaming
)
```

The factory (`donkey_kit.integrations.strands.model`) fills in all of
`client_args` from one governed config source, including the SDK's shared
transport.

## Links

- Strands Agents docs: see the framework's official documentation
