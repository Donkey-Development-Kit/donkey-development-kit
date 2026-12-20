# Order Support Agent

Scaffolded from A2D (http://127.0.0.1:8470): A2A asset `00000000-0000-4000-8000-000000000002`, snapshot taken 2026-12-15T16:48:10.587Z.
Framework: **DDK (Donkey Development Kit) on the official A2A SDK**.

| Path | Contents |
|---|---|
| `agent.py` | Server wiring (DDK (Donkey Development Kit) on the official A2A SDK setup, routing). Usually no need to touch it. |
| `implementation.py` | One function per incoming message. **Put your logic here.** |
| `mocks/a2d_mock.py` | The A2D mock engine: answers with the asset's mock scenarios, exactly like the A2D hosted mock. |
| `resources/` | `a2d_asset.json` (asset + mock scenarios) and the full spec (`agent-card.json`). |

Until you replace a function in `implementation.py`, it answers with the A2D mock scenarios.

## Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python agent.py
```

In VS Code / Anypoint Code Builder: press **F5**. The first run creates `.venv` and installs `requirements.txt` (task **A2D: prepare project**), then starts the server with the debugger.

- Agent card: `http://127.0.0.1:8083/.well-known/agent-card.json`, JSON-RPC: `http://127.0.0.1:8083/` (A2A v1.0, `SendMessage`)
- DDK generates the card from `@donkey.agent(name=..., skills=[...])` and the handler's docstring; `resources/agent-card.json` is the card as A2D publishes it.

- Governed LLM calls in `implementation.py`: `from agent import donkey`, then `donkey.llm.client()` (OpenAI-compatible, through the Agent Fabric LLM proxy).

## Agent Fabric (DDK)

[DDK](https://docs.donkey-kit.dev) (Donkey Development Kit) registers this agent in Anypoint Exchange and puts it behind your Omni Gateway, from the code. `agent.py` declares it with `@donkey.agent(name=..., skills=[...])` and serves it with `build_app()`. `.donkey-kit.toml` says where it is reached (`[donkey.agents.order-support-agent]`) and how it is published and exposed.

### 1. What DDK finds (offline)

```sh
source .venv/bin/activate          # requirements.txt installs donkey-kit[cli]
donkey scan .
```
```
  agent  order-support-agent  (agent.py:<line>)
found 1 agent, 0 tools, 0 MCP servers
```

`donkey scan` reads Python sources without running them. The agent card it publishes comes from `@donkey.agent(...)` and the handler's docstring: keep the skills there in step with `resources/agent-card.json`. It warns about short descriptions (under 12 characters).

### 2. Configure

`.donkey-kit.toml` has every key DDK reads; the optional ones are commented out with their defaults.

| Table | What to set |
|---|---|
| `[donkey]` | `environment` (default `Sandbox`) and `region` (`us`, `eu`, `ca`, `jp`). Optional: `org_id`, `client_id`, `base_url`, `timeout_s`, `max_retries`; for governed LLM calls `llm_proxy_url`, `llm_proxy_auth`, `llm_proxy_client_id`, `application_name`. |
| `[donkey.agents.order-support-agent]` | `endpoint`: the agent's URL. It points at the local server; **set it to the deployed URL before publishing** (`https://`; plain `http` only for loopback hosts, or with `DONKEY_ALLOW_HTTP=1`). `protocol = "a2a_v1"` is needed for `donkey expose`. |
| `[donkey.publication]` | `version` (semver; bump it for every publish that changes the asset). Optional: `group_id` (default: your org id). |
| `[donkey.publication.assets.order-support-agent]` | `name`, `description`. Optional: `asset_id`, `version`, `documentation` (a Markdown file for the Exchange page, e.g. `README.md`). |
| `[donkey.expose]`, `[donkey.expose.services.order-support-agent]` | Only for `donkey expose`: `target` (the gateway's name), `label`, `upstream` and `policies`. |

Credentials come from a Connected App with access to Exchange and API Manager in your org and environment. Set them as environment variables, or in `.donkey-kit.local.toml` (gitignored, same keys as `[donkey]`). Never put them in `.donkey-kit.toml`:

```sh
export ANYPOINT_CLIENT_ID=<connected app id>
export ANYPOINT_CLIENT_SECRET=<connected app secret>
export ANYPOINT_ORG_ID=<org id>
# optional: ANYPOINT_ENV, ANYPOINT_REGION, ANYPOINT_BASE_URL
export DONKEY_LLM_PROXY_URL=<llm proxy url>            # governed LLM calls
export DONKEY_LLM_PROXY_CLIENT_ID=<client id>
export DONKEY_LLM_PROXY_CLIENT_SECRET=<client secret>
```

`donkey doctor` checks the configuration and makes one real governed LLM call through the proxy.

### 3. Publish to Exchange

```sh
donkey publish . --dry-run          # offline: the asset and its digest; nothing is sent
donkey publish . --dry-run --json   # the full plan: group, asset id, version, endpoint
donkey publish .                    # creates the Exchange asset
```

How it works:
- From the scan and `[donkey.publication]`, DDK builds one `agent` asset `<group_id>:order-support-agent:<version>`. It contains the name, description, endpoint, protocol and the agent card details (skills).
- The asset has a digest of that content. With `--if-changed` (the default), an asset whose latest published version has the same digest is skipped. `--always` publishes anyway.
- Exchange versions cannot be overwritten. When the content changes, bump `version`, or the publish fails for a version that already exists.
- The dry run lists every problem at once, e.g. `missing-group-id` when neither `group_id` nor `ANYPOINT_ORG_ID` is set.

### 4. Expose behind Omni Gateway

Uncomment `[donkey.expose]` in `.donkey-kit.toml` and set `target` to your gateway's name. Then:

```sh
donkey preflight                    # read-only: can it be exposed? Reports each step
donkey expose --dry-run             # the same, printing what would be created
donkey expose order-support-agent
```

`donkey expose` runs a fixed list of steps and reports each one as `present`, `created`, `planned` (dry run), `differs`, `missing`, `failed` or `skipped` (an earlier step did not succeed):
1. **environment** and **gateway**: the environment and the named gateway must exist and be running. They are never created. The gateway's ingress port is the listener port.
2. **registry**: the Exchange asset, published as `donkey publish --if-changed` would.
3. **instance**: the API Manager instance, found by its label (`label`, default the asset id). It is created only when there is none, with `upstream` (default: the endpoint) as its upstream.
4. **policy**: each policy declared in `[[donkey.expose.services.order-support-agent.policies]]` that the instance does not have yet (inbound, or with `outbound = true` on its upstreams). Nothing else is attached.
5. **deployment**: the instance is deployed to the gateway, then polled until the gateway applies it.

Every step only adds and can be run again. An existing instance is never edited or moved, an existing policy is never reconfigured, and nothing is deleted. What differs from the declaration is reported as `differs` and left alone.

### 5. Verify

```sh
donkey verify .                     # read-only: the published asset against the live agent
```

### When things change

- **Logic only:** edit the code. Nothing to do for DDK.
- **Skills added, removed or changed:** update the declaration, then run `donkey scan .`, bump `version` and run `donkey publish .`.
- **New deployment URL:** update `endpoint` (and `upstream`), publish, then expose again. An existing instance keeps its old upstream and `donkey expose` reports it as `differs`: change it in API Manager, or use a new `label`.

Docs: https://docs.donkey-kit.dev/publishing
