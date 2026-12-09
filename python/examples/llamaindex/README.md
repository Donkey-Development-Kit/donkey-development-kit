# LlamaIndex example

Conformance-tested, the seventh deep adapter (#2137). The example's `build(donkey)`
makes one governed call through `OpenAILike.acomplete`, inside `typed_refusals()`,
and the public conformance kit runs against it
(`tests/conformance/test_llamaindex_conformance.py`).

**What this shows.** A one-line factory call gets you a *native*
`llama_index.llms.openai_like.OpenAILike` pointed at the governed Agent Fabric
LLM proxy — correct `api_base`, `client_id`/`client_secret` header auth (not
bearer), attribution headers, and `is_chat_model=True` set for you.
`OpenAILike` defaults `is_chat_model` to `False`, which silently routes
requests to the completions endpoint and fails against a chat-only proxy —
the single most common LlamaIndex-with-a-gateway bug, and one this factory
eliminates by construction. The returned object is LlamaIndex's own class,
not a wrapper.

**Typed refusals need `typed_refusals()`.** `OpenAILike` raises the openai SDK's
`APIStatusError` for a gateway refusal. Wrap the call in
`with typed_refusals():` (`donkey.llamaindex.typed_refusals()`) and a PII block
surfaces as the typed `PIIDetected` instead. The demo and `build()` both do.

## Scenario A: the support-triage demo (no gateway, no credentials)

`python -m examples.llamaindex.main` (from `python/`) runs the same five-ticket
triage as the other deep adapters' demos, against the **local simulator only**,
through the native `OpenAILike.acomplete`:

- **No gateway.** It boots the local gateway simulator (BG §1.4) in-process on
  an ephemeral port and points the SDK at it. The simulator ignores auth, so the
  credentials are throwaway placeholders. `OpenAILike` is built with
  `is_chat_model=True`, so it calls the chat-completions route the simulator serves.
- **The PII masking branch.** The simulator runs the `pii_block:every=5`
  scenario (#188), which counts every model route it serves. The fifth ticket
  carries an SSN and is blocked: inside `typed_refusals()` the run ends as the
  typed `PIIDetected`. *The simulator triggers on the **count**, not by
  scanning content, so it is a fixture replay and not a PII detector. The gateway
  does the real detection.*
- **Spans to a local OTLP collector.** `collector.py` is the same stdlib
  OTLP/HTTP receiver the other demos bundle. Pointing `OTEL_EXPORTER_OTLP_ENDPOINT`
  at it lights up the SDK's zero-config export (#194). The demo checks for at
  least one span per governed call, refusals included, and does not claim an
  exact count.
- **Correlation reaches the agent for free.** The agent logs
  `current_correlation_id()` without it being passed through the run.
- **Not streamed.** The demo makes one non-streamed `acomplete` per ticket, so
  each refusal is a single typed error at the end of the run.

The model defaults to `gpt-4o`; set `DEMO_MODEL` to use another. It needs the
`llamaindex`, `local` and `otel` extras, finishes in a few seconds, and is timed
in CI (the `llamaindex-demo` job), which then runs `build()` through the
customer-facing conformance plugin in both modes. That job installs against the
committed lock `python/constraints/llamaindex-demo-py3.11.txt`.

> 📖 **Prefer reading to running?** The canonical walkthrough — install,
> configure, and the manual equivalent — is in the docs:
> **[LlamaIndex](https://docs.donkey-kit.dev/frameworks/llamaindex)**.
> This README duplicates the runnable essentials on purpose so you can run it in
> place; if the two ever differ, the docs page is canonical.

## Run against a real proxy

`python examples/llamaindex/main.py --live` constructs the native `OpenAILike`
from your environment and stops there. It makes no model call.

```bash
pip install "donkey-kit[llamaindex]"

export DONKEY_LLM_PROXY_URL="https://<ingress-gw>/<instance>/"   # note: no /v1
export DONKEY_LLM_PROXY_CLIENT_ID="<consumer client id>"
export DONKEY_LLM_PROXY_CLIENT_SECRET="<consumer client secret>"

python examples/llamaindex/main.py --live
```

The script reads its settings the way the SDK does (environment variables, then
`.donkey-kit.toml`) and stops with the SDK's own `ConfigError`, listing every
missing setting, when one is absent. For a model-wallet proxy, set
`DONKEY_LLM_PROXY_AUTH=jwt` and `DONKEY_LLM_PROXY_WALLET_CLIENT_ID` instead of
the client id and secret; the wallet JWT comes from an `AuthProvider` you pass
to `Donkey(llm_auth=...)` in your own code
([Configuration](https://docs.donkey-kit.dev/reference/configuration#jwt--model-wallet-auth-mode)).

## The manual equivalent

The factory call is equivalent to building `OpenAILike` yourself with the
governed connection values (BG §1.8):

```python
from llama_index.llms.openai_like import OpenAILike

m = OpenAILike(
    model="gpt-4o",
    api_base=DONKEY_LLM_PROXY_URL,
    api_key="unused",  # the proxy enforces client_id/client_secret headers instead
    default_headers={
        "client_id": DONKEY_LLM_PROXY_CLIENT_ID,
        "client_secret": DONKEY_LLM_PROXY_CLIENT_SECRET,
    },
    is_chat_model=True,  # never omit — defaults to False and silently breaks
    is_function_calling_model=True,
)
```

The factory (`donkey_kit.integrations.llamaindex.llm`) fills in
`api_base`, `api_key`, `default_headers`, and the two `is_*` flags from one
governed config source.

## Links

- LlamaIndex docs: see the framework's official documentation
