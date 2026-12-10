# Dependencies

<!-- GENERATED FILE: do not edit by hand. Refresh with
     `python scripts/generate_docs.py` from python/. -->

Every direct dependency of `donkey-kit` and why the SDK needs it. This page
deliberately carries no versions, so it only changes when a dependency or an
extra is added or removed. The minimum version of each is in
`python/pyproject.toml` (floors, never ceilings:
[ADR 0007](adr/0007-dependency-policy.md)), and the exact versions CI tests are in
`python/constraints/`. How new releases are adopted is in
[`dependency-updates.md`](dependency-updates.md).

It is written from `python/pyproject.toml` (where each package is declared) and
`python/dependency_allowlist.toml` (the reason, reviewed when the dependency is
added) by `python/scripts/generate_docs.py`. `tests/unit/test_generated_docs.py`
fails when this page is stale, so adding or removing a dependency means adding or
removing its allowlist entry and regenerating this page.

## Base install

Installed with `pip install donkey-kit`. `core/` has no agent-framework dependency.

| Package | Why we use it |
|---|---|
| `httpx` | The one transport: DonkeyAsyncClient is an httpx.AsyncClient subclass (BG §1.1). |
| `typing-extensions` | Backfills typing features below Python 3.12 (3.10 floor). |
| `tomli` | Backfills stdlib tomllib below Python 3.11 for config.py and governance.py (3.10 floor). |

## Optional extras

Installed with `pip install "donkey-kit[<extra>]"`.

### `llm`

The raw, framework-free OpenAI-compatible client (`donkey.llm.client()`).

| Package | Why we use it |
|---|---|
| `openai` | the raw OpenAI-compatible proxy client, donkey.llm.client(). |

### `langgraph`

The LangGraph adapter, one of the deep, conformance-tested adapters.

| Package | Why we use it |
|---|---|
| `langgraph` | the graph runtime for the first deep, conformance-gated adapter (#198). |
| `langchain-openai` | ChatOpenAI, the native object the LangGraph adapter returns. |
| `langchain-core` | the callback base the adapter's last_call handler subclasses. |

### `adk`

The Google ADK adapter.

| Package | Why we use it |
|---|---|
| `google-adk` | the Google ADK model classes the adapter builds (LiteLlm, Gemini). |
| `litellm` | ADK's LiteLlm wrapper runs on LiteLLM for a Format=OpenAI proxy. |

### `agent_framework`

The Microsoft Agent Framework adapter.

| Package | Why we use it |
|---|---|
| `agent-framework` | Microsoft Agent Framework's OpenAIChatClient and policy middleware. |

### `openai-agents`

The OpenAI Agents SDK adapter, a deep, conformance-tested adapter.

| Package | Why we use it |
|---|---|
| `openai-agents` | the OpenAI Agents SDK, the second deep, conformance-gated adapter (#223). |
| `openai` | the raw OpenAI-compatible proxy client, donkey.llm.client(). |

### `anthropic`

The Anthropic client adapter.

| Package | Why we use it |
|---|---|
| `anthropic` | the Anthropic client, supported at connection_kwargs() (#701). |

### `crewai`

The CrewAI adapter.

| Package | Why we use it |
|---|---|
| `crewai` | CrewAI's native OpenAI provider, supported at connection_kwargs(). |

### `llamaindex`

The LlamaIndex adapter.

| Package | Why we use it |
|---|---|
| `llama-index-llms-openai-like` | LlamaIndex's OpenAILike LLM, supported at connection_kwargs(). |

### `strands`

The Strands Agents adapter.

| Package | Why we use it |
|---|---|
| `strands-agents` | Strands' OpenAIModel, supported at connection_kwargs(). |

### `mcp`

Governed MCP tool binding (`ToolSet`).

| Package | Why we use it |
|---|---|
| `mcp` | the official MCP client ToolSet uses for tools/list and the Anthropic binding's sessions. |

### `local`

The local gateway simulator behind `donkey mock`.

| Package | Why we use it |
|---|---|
| `starlette` | the pure-Python ASGI app donkey mock serves. |
| `uvicorn` | serves the simulator's and donkey.serve()'s ASGI apps (plain uvicorn, no C extensions). |

### `a2a`

The inbound A2A listener, `donkey.serve()`.

| Package | Why we use it |
|---|---|
| `a2a-sdk` | the official A2A protocol SDK donkey.serve() wraps; its request handler, task store and routes do the A2A work (ADR 0014). |
| `uvicorn` | serves the simulator's and donkey.serve()'s ASGI apps (plain uvicorn, no C extensions). |

### `otel`

GenAI spans and zero-config OpenTelemetry export.

| Package | Why we use it |
|---|---|
| `opentelemetry-api` | the tracer API the GenAI spans are emitted through. |
| `opentelemetry-sdk` | the TracerProvider zero-config export installs (#194). |
| `opentelemetry-exporter-otlp-proto-http` | the http/protobuf OTLP exporter, chosen over the bundle to avoid grpcio. |

### `cli`

The `donkey` command line.

| Package | Why we use it |
|---|---|
| `typer` | the donkey command's argument parsing. |
| `rich` | typer renders help and errors with rich when installed; src/ does not import it. |

### `test`

The public conformance pytest plugin.

| Package | Why we use it |
|---|---|
| `pytest` | the conformance plugin is a pytest plugin; also the repo's test runner. |
| `pytest-asyncio` | runs async agent tests under asyncio_mode = auto. |

### `all`

Everything a user runs, together.

Bundles the extras `llm`, `langgraph`, `otel`, `cli`, `local`, `a2a`, `mcp`. Not bundled: `adk`, `agent_framework`, `openai-agents`, `anthropic`, `crewai`, `llamaindex`, `strands`, `test`.

## Contributor-only groups

Dependency groups ([PEP 735](https://peps.python.org/pep-0735/)). They stay out of
the published metadata, so a user never installs them.

### `dev`

Everything a contributor needs to run the tests and the blocking CI checks.

| Package | Why we use it |
|---|---|
| `pytest` | the conformance plugin is a pytest plugin; also the repo's test runner. |
| `pytest-asyncio` | runs async agent tests under asyncio_mode = auto. |
| `pytest-randomly` | randomises test order every run (seed printed) so module-level-state leaks surface instead of hiding behind one fixed order (#750). |
| `respx` | mocks httpx in the unit tests. |
| `mypy` | mypy --strict, blocking in CI. |
| `ruff` | lint and import order (CONTRIBUTING §3 map). |
| `import-linter` | lint-imports enforces the layering (§1.1). |
| `vulture` | the dead-code check over src/ (#720). |
| `typer` | the donkey command's argument parsing. |
| `pyyaml` | tests/unit/test_integration_checklist.py parses .github/workflows/ci.yml. No SDK module imports it (#730). |
| `coverage` | measures branch coverage in one CI test leg and enforces the floor (#751). |
| `pytest-socket` | blocks any non-loopback socket in the default/local_gateway suites, so an offline test can't silently make a real network call (#747). |
| `pytest-timeout` | caps every test at 60s, so a stalled proxy/collector call fails fast instead of hanging CI (#747). |

### `release`

The locked toolchain that builds and checks the published distributions.

| Package | Why we use it |
|---|---|
| `build` | builds the sdist and wheel in publish-pypi.yml, publish-testpypi.yml and ci.yml's base-only job, with --no-isolation against the locked hatchling (#763). |
| `twine` | `twine check` on the built dists before upload in both publish workflows and before release-draft.yml drafts the Release (#763). |
| `hatchling` | the build backend ([build-system]); listed in the release group so the publish builds use the locked version (#763). |
| `cyclonedx-bom` | `cyclonedx-py environment` writes the CycloneDX SBOM of the built wheel in both publish workflows and in release-draft.yml, and its cyclonedx-python-lib validates the document against the schema in scripts/finalize_sbom.py (#2092), which also stamps the SBOM's `metadata.authors` and `metadata.lifecycles` (phase `build`) and fails without them (#2167). |

### `lock`

The tool that regenerates the PR-CI constraints files.

| Package | Why we use it |
|---|---|
| `uv` | `uv pip compile` behind scripts/compile_constraints.py, which lock-refresh.yml runs nightly to refresh constraints/ (#763). |

### `contract-langgraph`

The MCP binding packages the `adapter-contract` CI leg for the `langgraph` extra installs, kept out of the published extras.

| Package | Why we use it |
|---|---|
| `langchain-mcp-adapters` | MultiServerMCPClient, the class ToolSet.langgraph() returns tools from; the leg's tool-binding tests fail without it (#1318). |
| `mcp` | the official MCP client ToolSet uses for tools/list and the Anthropic binding's sessions. |

### `contract-llamaindex`

The MCP binding packages the `adapter-contract` CI leg for the `llamaindex` extra installs, kept out of the published extras.

| Package | Why we use it |
|---|---|
| `llama-index-tools-mcp` | BasicMCPClient and McpToolSpec behind ToolSet.llamaindex(); the leg's tool-binding tests fail without it (#1318). |
| `mcp` | the official MCP client ToolSet uses for tools/list and the Anthropic binding's sessions. |

### `contract-anthropic`

The MCP binding packages the `adapter-contract` CI leg for the `anthropic` extra installs, kept out of the published extras.

| Package | Why we use it |
|---|---|
| `mcp` | the official MCP client ToolSet uses for tools/list and the Anthropic binding's sessions. |

### `contract-crewai`

The MCP binding packages the `adapter-contract` CI leg for the `crewai` extra installs, kept out of the published extras.

| Package | Why we use it |
|---|---|
| `crewai-tools` | MCPServerAdapter behind ToolSet.crewai(), with its [mcp] extra (mcpadapt); the leg's tool-binding tests fail without it (#1318). |
| `mcp` | the official MCP client ToolSet uses for tools/list and the Anthropic binding's sessions. |
