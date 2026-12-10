# Version compatibility

Status: Live. Shipped, and verified against a real governed gateway.

Which versions of each framework `donkey-kit` supports. Install a framework
with its extra, for example `pip install "donkey-kit[langgraph]"`; the extra
declares the minimum versions below.

Video: [Version compatibility and the extras](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-version-compat.mp4) (1:14)

**Supported** means any release at or above the minimum, except a version
listed as known incompatible. The extras set no upper bounds, so a fresh
install takes each framework's newest release.

- **Tested on every PR** is the exact version every pull request installs
  and tests the adapter against, on Python 3.12.
- **Minimum supported** is tested every night: CI installs each extra at
  its minimum versions on the oldest supported Python and runs the tests.
- **Newer releases** are tested every night: CI installs each framework's
  newest release and runs the same tests. A failing night opens a public
  [`nightly-failure` issue](https://github.com/Donkey-Development-Kit/donkey-development-kit/issues?q=is%3Aissue%20is%3Aopen%20label%3Anightly-failure).
- **Known incompatible** lists the open rows of the
  [known upstream incompatibilities](https://github.com/Donkey-Development-Kit/donkey-development-kit/blob/main/docs/verified-apis.md#81-known-upstream-incompatibilities-floors-not-ceilings). A break is fixed in the SDK or recorded there, never
  pinned away.

[![Nightly matrix](https://github.com/Donkey-Development-Kit/donkey-development-kit/actions/workflows/nightly-matrix.yml/badge.svg)](https://github.com/Donkey-Development-Kit/donkey-development-kit/actions/workflows/nightly-matrix.yml)

| Framework | Tier | Extra | Package | Minimum supported | Tested on every PR | Known incompatible |
|---|---|---|---|---|---|---|
| [LangGraph](https://docs.donkey-kit.dev/frameworks/langgraph.md) | Conformance-tested | `[langgraph]` | `langgraph` | 0.4 | 1.2.25 | `langgraph==0.5.0` with `langchain-core>=1.0` |
|  |  |  | `langchain-openai` | 0.3.9 | 1.8.5 |  |
|  |  |  | `langchain-core` | 0.3.45 | 1.8.5 |  |
| [Google ADK](https://docs.donkey-kit.dev/frameworks/adk.md) | Conformance-tested | `[adk]` | `google-adk` | 2.4 | 2.15.1 | None known |
|  |  |  | `litellm` | 1.84 | 1.112.1 |  |
| [Strands](https://docs.donkey-kit.dev/frameworks/strands.md) | Conformance-tested | `[strands]` | `strands-agents` | 1.57.1 | 1.68.0 | None known |
| [MS Agent Framework](https://docs.donkey-kit.dev/frameworks/agent-framework.md) | Conformance-tested | `[agent_framework]` | `agent-framework` | 1.13 | 1.26.0 | None known |
| [OpenAI Agents SDK](https://docs.donkey-kit.dev/frameworks/openai.md) | Conformance-tested | `[openai-agents]` | `openai-agents` | 0.20 | 0.26.2 | None known |
|  |  |  | `openai` | 2.45 | 3.62.2 |  |
| [Anthropic SDK](https://docs.donkey-kit.dev/frameworks/anthropic.md) | Conformance-tested | `[anthropic]` | `anthropic` | 0.116 | 2.16.0 | None known |
| [CrewAI](https://docs.donkey-kit.dev/frameworks/crewai.md) | `connection_kwargs()` | `[crewai]` | `crewai` | 1.15.3 | 1.15.48 | None known; not conformance-tested (`connection_kwargs()` only) |
| [LlamaIndex](https://docs.donkey-kit.dev/frameworks/llamaindex.md) | Conformance-tested | `[llamaindex]` | `llama-index-llms-openai-like` | 0.8 | 0.9.0 | None known |

## Installing several frameworks together

Each extra installs on its own and next to `[all]`. Whether two framework
extras resolve in one environment is re-checked every night; see the
[co-installability table](https://github.com/Donkey-Development-Kit/donkey-development-kit/blob/main/docs/co-installability.md).

## More detail

The [framework support reference](https://github.com/Donkey-Development-Kit/donkey-development-kit/blob/main/docs/framework-support.md) in the repository has the
same table, where each column comes from, which CI job tests each version,
and the full list of recorded upstream changes, including those the SDK
already handles.
