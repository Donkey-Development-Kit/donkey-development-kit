# Microsoft Agent Framework example

Conformance-tested, the fifth deep adapter (#2135). The example's `build(donkey)`
drives one turn through `agent_framework.Agent.run`, and the public conformance kit
runs against it (`tests/conformance/test_agent_framework_conformance.py`).

**What this shows.** A one-line factory call builds a native Agent Framework
chat client, `agent_framework.openai.OpenAIChatCompletionClient`, pointed at the
governed Agent Fabric LLM proxy. It calls the proxy's `/chat/completions` route
(`api="responses"` opts in to `OpenAIChatClient` and `/responses`, for proxies that
route to OpenAI). docs/verified-apis.md §2 records the proxy contract (base URL,
`client_id`/`client_secret` header auth, the route) and §8 records the class
paths and their kwargs (`model`, not `model_id`). The client sends through the
SDK's shared transport, so run id, spans and `last_call` all work. If the import
or the construction fails, the factory raises a `NotImplementedError` ("blocked on
verification") rather than guessing further. `build(donkey)` hands the client to
an `Agent` with `policy_middleware()` and drives one turn with `Agent.run`, which
is what the conformance kit runs.

## Scenario A: the support-triage demo (no gateway, no credentials)

`python -m examples.agent_framework.main` (from `python/`) runs the same
five-ticket triage as the LangGraph, OpenAI Agents, Google ADK and Strands demos,
against the **local simulator only**, through Agent Framework's own `Agent.run`:

- **No gateway.** It boots the local gateway simulator (BG §1.4) in-process on
  an ephemeral port and points the SDK at it. The simulator ignores auth, so the
  credentials are throwaway placeholders.
- **The PII masking branch.** The simulator runs the `pii_block:every=5`
  scenario (#188): every 5th `POST /chat/completions` is served the
  `pii-detected` 403. The fifth ticket carries an SSN and is blocked.
  `policy_middleware()` ends the run with the typed `PIIDetected` instead of the
  framework's generic `ChatClientException`. *The simulator triggers on the
  **count**, not by scanning content, so it is a fixture replay and not a PII
  detector. The gateway does the real detection.*
- **Spans to a local OTLP collector.** `collector.py` is the same stdlib
  OTLP/HTTP receiver the other demos bundle. Pointing `OTEL_EXPORTER_OTLP_ENDPOINT`
  at it lights up the SDK's zero-config export (#194). Agent Framework emits its
  own spans on the same provider, so the demo checks for at least one span per
  governed call and does not claim an exact count.
- **Correlation reaches the agent for free.** The agent logs
  `current_correlation_id()` without it being passed through the run.
- **Not streamed.** The demo makes one non-streamed call per ticket, so each
  refusal is a single typed error at the end of the run.

It needs the `agent_framework`, `local` and `otel` extras, finishes in a few
seconds, and is timed in CI (the `agent-framework-demo` job), which then runs
`build()` through the customer-facing conformance plugin in both modes.

> 📖 **Prefer reading to running?** The canonical walkthrough — install,
> configure, and the manual equivalent — is in the docs:
> **[Microsoft Agent Framework](https://docs.donkey-kit.dev/frameworks/agent-framework)**.
> This README duplicates the runnable essentials on purpose so you can run it in
> place; if the two ever differ, the docs page is canonical.

## Run against a real proxy

`python examples/agent_framework/main.py --live` constructs the native chat client
from your environment and stops there. It makes no model call.

```bash
pip install "donkey-kit[agent_framework]"

export DONKEY_LLM_PROXY_URL="https://<ingress-gw>/<instance>/"   # note: no /v1
export DONKEY_LLM_PROXY_CLIENT_ID="<consumer client id>"
export DONKEY_LLM_PROXY_CLIENT_SECRET="<consumer client secret>"

python examples/agent_framework/main.py --live
```

The script reads its settings the way the SDK does (environment variables, then
`.donkey-kit.toml`) and stops with the SDK's own `ConfigError`, listing every
missing setting, when one is absent. For a model-wallet proxy, set
`DONKEY_LLM_PROXY_AUTH=jwt` and `DONKEY_LLM_PROXY_WALLET_CLIENT_ID` instead of
the client id and secret; the wallet JWT comes from an `AuthProvider` you pass
to `Donkey(llm_auth=...)` in your own code
([Configuration](https://docs.donkey-kit.dev/reference/configuration#jwt--model-wallet-auth-mode)).

## The manual equivalent

The factory call is equivalent to building the chat client yourself with the
governed connection values (BG §1.8). docs/verified-apis.md §8 records the
agent-framework version these names were checked against:

```python
from agent_framework.openai import OpenAIChatCompletionClient

client = OpenAIChatCompletionClient(
    model="gpt-4o",  # `model`, not `model_id`
    base_url=DONKEY_LLM_PROXY_URL,
    api_key="unused",  # the proxy enforces client_id/client_secret headers instead
    default_headers={
        "client_id": DONKEY_LLM_PROXY_CLIENT_ID,
        "client_secret": DONKEY_LLM_PROXY_CLIENT_SECRET,
    },
    async_client=...,  # an AsyncOpenAI on the SDK's shared client
)
```

The factory (`donkey_kit.integrations.agent_framework.chat_client`) fills in
`base_url`, `api_key`, `default_headers` and `async_client` from one governed
config source, and raises a clear "blocked on verification" error instead of
silently guessing if the class import or construction fails.

`chat_client("…", api="responses")` builds an `agent_framework.openai.OpenAIChatClient`
with the same kwargs; it calls `POST /responses`, which only an OpenAI upstream
serves fully.

## Links

- Microsoft Agent Framework docs: see the framework's official documentation
