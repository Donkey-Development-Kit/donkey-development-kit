# LlamaIndex

Status: Live. Shipped, and verified against a real governed gateway.

LlamaIndex gets a governed `OpenAILike` LLM pointed at the Agent Fabric LLM
proxy, with the chat-model flag a chat-only gateway requires already set.

**What you get**

- A native `llama_index.llms.openai_like.OpenAILike`.
- `is_chat_model=True` and `is_function_calling_model=True` set for you, and
  `max_retries=0` so `OpenAILike` doesn't retry on top of the SDK's transport.
- Conformance-tested, the seventh deep adapter after LangGraph, the OpenAI Agents
  SDK, Google ADK, Strands, Agent Framework and the Anthropic SDK (#2137). The four
  public conformance scenarios pass against the support-triage demo's `build()`,
  run in CI on every pull request. See the
  [support-triage walkthrough](https://docs.donkey-kit.dev/scenarios/support-triage-llamaindex.md). Typed
  refusals need [`typed_refusals()`](#typed-refusals), as `build()` does.
- Sync and async calls send through the
  SDK's HTTP clients (`http_client`, `async_http_client`), so per-run
  correlation, retries, spans and `donkey.last_call` apply (see
  [Notes](#notes)).

## Install

```bash
pip install "donkey-kit[llamaindex]"
```

To start from a working project instead, run
`donkey new agent my-agent --framework llamaindex`
([Start a new project](https://docs.donkey-kit.dev/cli/new.md)).

## Quickstart

```python
from donkey_kit.integrations.llamaindex import llm

model = llm("gpt-4o")
```

`model` is a real `llama_index.llms.openai_like.OpenAILike` instance, ready to
hand to any LlamaIndex query engine, chat engine, or agent.

Call the proxy's OpenAI-compatible API with the official `openai` npm client.
The same base URL and `client_id`/`client_secret` headers also work with
**LlamaIndex.TS**.

```typescript
import OpenAI from "openai";

const client = new OpenAI({
  baseURL: process.env.DONKEY_LLM_PROXY_URL,   // no /v1
  apiKey: "unused",                              // required slot; proxy uses the headers below
  defaultHeaders: {
    client_id: process.env.DONKEY_LLM_PROXY_CLIENT_ID!,
    client_secret: process.env.DONKEY_LLM_PROXY_CLIENT_SECRET!,
  },
});

const reply = await client.chat.completions.create({
  model: "gpt-4o",
  messages: [{ role: "user", content: "Say hi in three words." }],
});
console.log(reply.choices[0].message.content);
```

## Three ways to construct

**1. Off a shared `Donkey` instance:**

```python
from donkey_kit import Donkey

async with Donkey.from_env() as donkey:
    model = donkey.llamaindex.llm("gpt-4o")
```

**2. Module-level factory** (shortest):

```python
from donkey_kit.integrations.llamaindex import llm

model = llm("gpt-4o")
```

**3. Governed kwargs, native constructor:**

```python
from donkey_kit import Donkey
from llama_index.llms.openai_like import OpenAILike

async with Donkey.from_env() as donkey:
    model = OpenAILike(model="gpt-4o", **donkey.llamaindex.connection_kwargs())
```

## Manual equivalent

```python
from llama_index.llms.openai_like import OpenAILike

model = OpenAILike(
    model="gpt-4o",
    api_base=...,                     # from DONKEY_LLM_PROXY_URL, no /v1 suffix
    api_key=...,
    default_headers=...,              # client_id / client_secret header pair
    is_chat_model=True,               # required — see below
    is_function_calling_model=True,
    http_client=...,                  # the SDK's blocking client
    async_http_client=...,            # the SDK's async client
    max_retries=0,                    # the SDK's transport retries
)
```

LlamaIndex uses `api_base` rather than `base_url`; `connection_kwargs()`
already translates for you. An `api_base` passed to `llm()` must pass the
[`https://` rule](https://docs.donkey-kit.dev/reference/configuration.md#endpoints-must-use-https).

## Typed refusals

When the proxy refuses a request, LlamaIndex raises the `openai`
`APIStatusError`. `donkey.llamaindex.typed_refusals()` is a context manager that
turns it into the SDK's typed error:

```python
from donkey_kit import Donkey, PIIDetected

async with Donkey.from_env() as donkey:
    llm = donkey.llamaindex.llm("gpt-4o")
    try:
        with donkey.llamaindex.typed_refusals():
            reply = await llm.acomplete("hi")
    except PIIDetected as err:
        print(err.correlation_id, err.entities)
```

The refusal goes through `donkey_kit.core.errors.classify()`, so you get, for
example, `PIIDetected` or `TokenBudgetExceeded`, and the original exception is
kept on `.framework_error`. Without it, you get LlamaIndex's generic
`APIStatusError`. The module-level
`donkey_kit.integrations.llamaindex.typed_refusals()` does the same without a
`Donkey` instance.

## `donkey.last_call` after an agent run

Every model call goes through the SDK's shared HTTP client, so the SDK records
it. `last_call` is contextvar-scoped, though, and a LlamaIndex agent runs its
model calls in a task its workflow spawns. After `await agent.run(...)` the
caller reads `UNOBSERVED`. To read every call, add an event handler to
LlamaIndex's instrumentation dispatcher. It runs in the same task as the call,
right after the response returns:

```python
from llama_index.core.agent.workflow import FunctionAgent
from llama_index.core.instrumentation import get_dispatcher
from llama_index.core.instrumentation.event_handlers import BaseEventHandler
from llama_index.core.instrumentation.events.llm import LLMChatEndEvent

class LastCallHandler(BaseEventHandler):
    def handle(self, event, **kwargs):
        if isinstance(event, LLMChatEndEvent):
            r = donkey.last_call
            print(r.request_id, r.input_tokens, r.output_tokens)

get_dispatcher().add_event_handler(LastCallHandler())

agent = FunctionAgent(tools=[], llm=donkey.llamaindex.llm("gpt-4o"))
await agent.run(user_msg="hello")
```

The SDK does not bridge a whole agent run back to the caller. A run can send
model calls side by side, and one record for the caller would be whichever
landed last. `last_call` stays per call, as it does for the
[OpenAI Agents SDK](https://docs.donkey-kit.dev/frameworks/openai.md#donkeylast_call) and
[ADK](https://docs.donkey-kit.dev/frameworks/adk.md#native-gemini).

## Notes

- **Always set `is_chat_model=True`.** `OpenAILike` defaults to
  `is_chat_model=False`, which routes requests to the completions endpoint
  instead of chat — and that fails against a chat-only proxy like the Omni
  Gateway LLM proxy. `connection_kwargs()` always sets it (and
  `is_function_calling_model=True`); set it yourself if you construct
  `OpenAILike` outside the adapter.
- **`llm()` sets model defaults from the bare name.** LlamaIndex looks models
  up by their exact OpenAI name, so a provider-prefixed name like
  `openai/gpt-5.4-mini` would miss its reasoning-model handling and its
  context-window table. `llm()` strips one `<provider>/` prefix before both
  lookups, and still sends the prefixed name to the proxy:
  - `context_window` comes from LlamaIndex's table (400,000 for `gpt-5.4-mini`).
    For a name the table doesn't list, such as a Gemini or Bedrock model, it
    stays at `OpenAILike`'s default of 3,900 tokens. That default also caps
    agent memory and RAG prompt packing, so pass `context_window=` for those
    models.
  - A prefixed reasoning model (gpt-5, o-series) gets `temperature=1.0`, sends
    `max_tokens` as `max_completion_tokens`, and sends `reasoning_effort`.
    LlamaIndex already does the same for the bare name.

  Any `temperature=`, `context_window=` or `additional_kwargs=` you pass takes
  precedence. `connection_kwargs()` carries no model, so if you build
  `OpenAILike` yourself, set these yourself.
- **`donkey.last_call` is set in the context that made the call.** A cold read
  (no call yet in this context) on a `Donkey` that resolved only adapters like
  this one reports `status == LastCallStatus.UNOBSERVED`, and `OBSERVED` once
  a call has returned. A direct call (`await llm.acomplete(...)`) records in
  your context. An agent run does not: `FunctionAgent.run` sends each model call
  from a task its workflow spawns, so after the run the caller still reads
  `UNOBSERVED`, although the SDK observed every call. To read the record, use a
  LlamaIndex instrumentation event handler, which runs in the call's own task
  ([`donkey.last_call` after an agent run](#donkeylast_call-after-an-agent-run)).
- **`jwt` mode is async-only.** `acomplete()` / `achat()` carry the JWT; sync
  `complete()` / `chat()` go through the blocking client, which can't fetch
  one, so they raise `ConfigError` before sending anything.
- **Printing the model shows credentials.** `OpenAILike`'s own `repr()` /
  `str()` include `client_secret` and `api_key`. Don't print or log it; see
  [What printed output hides](https://docs.donkey-kit.dev/reference/configuration.md#what-printed-output-hides).

See the [error taxonomy](https://docs.donkey-kit.dev/errors.md) for how proxy rejections surface as typed
exceptions, and the [verification ledger](https://github.com/Donkey-Development-Kit/donkey-development-kit/blob/main/docs/verified-apis.md) for
the current status of every constructor signature this adapter depends on.
