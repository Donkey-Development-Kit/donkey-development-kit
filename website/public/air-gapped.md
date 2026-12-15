# Air-gapped and private-cloud operation

Status: Live. Shipped, and verified against a real governed gateway.

Video: [Air-gapped operation](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-air-gapped.mp4) (3:55)

Some deployments allow traffic to one gateway and nothing else. This page says
what DDK itself contacts, how to see that before you run anything, how to keep
your tests from reaching out, and which defaults in the frameworks around DDK
call out on their own.

  **DDK does not make a network air-gapped. Your network does.** This page
  covers what the SDK sends and where it sends it. A framework you install
  next to it, or a library it pulls in, can send traffic the SDK knows nothing
  about, and the last section lists the ones we have read in source.

## What DDK contacts

A governed model call goes to one host: the LLM proxy URL you configure
(`DONKEY_LLM_PROXY_URL`). The SDK has no other default destination for model
traffic, and it ships no usage reporting of its own.

| Destination | When | How to point it at your own |
| --- | --- | --- |
| The LLM proxy | Every governed model call | `DONKEY_LLM_PROXY_URL` |
| The Anypoint control plane | Only the calls that need it: Exchange search, publish, verify, and the token exchange for control-plane credentials | `ANYPOINT_BASE_URL` for an explicit host, or `ANYPOINT_REGION` for one of the four Anypoint cloud regions |
| Your OTLP collector | Only when you set an OTLP endpoint | `OTEL_EXPORTER_OTLP_ENDPOINT` or `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` |
| Your OTLP collector, for log records | Only with `DONKEY_TELEMETRY_LOGS=true` and an OTLP endpoint (new in 0.4.0, off by default) | `OTEL_EXPORTER_OTLP_LOGS_ENDPOINT`, else `OTEL_EXPORTER_OTLP_ENDPOINT` |

**The control-plane default is a cloud host.** With no override, the control
plane resolves to the `us` region's Anypoint host. That is a deliberate
default, and a test pins it: the only public hosts in the SDK's defaults are
the four region hosts and links to documentation. If your calls are only model
calls, you never reach it. If you publish or search, set `ANYPOINT_BASE_URL`.
Whether a private-cloud control plane serves the same endpoint shapes as the
public one is **not verified**, so DDK makes no claim that publish or search
works against one.

An unreachable collector does not stall your agent. The span exporter runs on
a background thread, so ending a span only queues it, and a test holds that
for a collector that never answers. The opt-in
[log records](https://docs.donkey-kit.dev/telemetry.md#opentelemetry-log-records) leave the same way, and a
test holds the same for them.

## See the endpoints before you run

`donkey doctor --offline` reads the configuration and prints every endpoint and
where its value came from. It sends nothing.

```bash
donkey doctor --offline
```

```text
[ok] config              env (3 fields)
[i]  llm endpoint        gw.example.internal (env)
[i]  control plane       anypoint.mulesoft.com (default)
[i]  telemetry endpoint  collector.corp (env OTEL_EXPORTER_OTLP_ENDPOINT)
[--] credentials         not checked — offline mode makes no network call
[--] gateway             not checked — offline mode makes no network call
[--] model               not checked — offline mode makes no network call
[i]  budget              not yet observed — no call has returned a budget window
```

A `control plane` line that ends in `(default)` is a cloud host you have not
overridden. With log records on, a `telemetry logs endpoint` line names the
host they go to. See [the CLI setup page](https://docs.donkey-kit.dev/cli/setup.md#offline-check) for the other
lines.

## Prove your own suite makes no outside calls

Run your tests against the [local simulator](https://docs.donkey-kit.dev/simulator.md), and make the test
process refuse everything but loopback. With `pytest-socket`, in
`pyproject.toml`:

```toml
[tool.pytest.ini_options]
addopts = "--allow-hosts=127.0.0.1,::1,localhost --allow-unix-socket"
```

A connection to any other host raises, so a test that reaches out fails
instead of passing quietly on a laptop and failing in the closed network.

**That setting does not stop name lookups.** `pytest-socket` blocks the
connect, not the DNS query, so a resolver call for a public name still leaves
the machine. DDK's own suite closes this gap with a fixture that makes
`socket.getaddrinfo` fail for any non-loopback name. Copy the same idea if
your network logs DNS.

DDK's CI runs its whole unit suite this way, so the SDK's own tests make no
outside connection.

## Frameworks that call out on their own

These are properties of the frameworks, not of DDK. We read them in the
installed source of the versions our adapter jobs resolve (`openai-agents`
0.24.0, `crewai` 1.15.28, `litellm` 1.106 and 1.111). We did not run them and
watch the wire, so treat each as "the source says so" and re-check after an
upgrade.

| Framework | What the source shows | Switch |
| --- | --- | --- |
| OpenAI Agents SDK | Tracing is on by default. It posts traces to an OpenAI endpoint using the `OPENAI_API_KEY` in your environment, and skips the export, with a warning, when none is set. These calls do not pass through the governed client. | `agents.set_tracing_disabled(True)`, or `OPENAI_AGENTS_DISABLE_TRACING=true` |
| CrewAI | Anonymous telemetry to a CrewAI host is on by default and does not use the governed transport. | `CREWAI_DISABLE_TELEMETRY`, `CREWAI_DISABLE_TRACKING` or `OTEL_SDK_DISABLED`, set to a true value |
| LiteLLM (under ADK `model()` and CrewAI) | On import it fetches a model price map from a public GitHub URL, with a short timeout, and falls back to a bundled copy if the fetch fails. | `LITELLM_LOCAL_MODEL_COST_MAP=True` |
| LangGraph | LangSmith tracing is off unless you set the tracing environment variable. | Leave it unset |

DDK's own test suite sets the LiteLLM and CrewAI switches so its offline run
stays offline. The SDK does not set them for you in your process.

**Not verified, so not claimed either way:** the default behaviour of
Anthropic's OpenTelemetry options, ADK's web and CLI servers, LlamaIndex's
first-use download of NLTK data and tokenizer files, and why the Agent
Framework test environment includes a `posthog` package. If one of these
matters in your network, check it in your own environment with a socket guard
like the one above.

## Next steps

- [Local simulator](https://docs.donkey-kit.dev/simulator.md) runs the agent against a gateway on loopback.
- [OpenTelemetry spans](https://docs.donkey-kit.dev/telemetry.md) covers the OTLP endpoint and the span attributes.
- [Configuration](https://docs.donkey-kit.dev/reference/configuration.md) lists every setting named here.
- [Security](https://docs.donkey-kit.dev/security.md) covers credentials and what DDK does not record.
