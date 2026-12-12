# Start a new project

Status: Live. Shipped, and verified against a real governed gateway.

Video: [Start a new agent](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-new-agent.mp4) (2:39)

`donkey new agent` writes a small agent project into a new folder, so you can go
from nothing to a governed agent that runs, tests and serves locally. It writes
local files only: it never contacts a gateway and needs no credentials.

```bash
pip install "donkey-kit[cli]"
donkey new agent my-agent --framework langgraph
```

`--framework` is `langgraph`, `openai-agents`, `adk`, `strands`, `agent_framework`, `llamaindex` or `anthropic`. Other frameworks follow
one at a time, once their adapter passes conformance; asking for one without a
starter exits with code `2` and lists the supported set.

```text
created my-agent (langgraph): 6 files
  .donkey-kit.toml
  .gitignore
  README.md
  agent.py
  pyproject.toml
  test_agent.py
added to my-agent/.donkey-kit.toml: 5 tables, 6 placeholders to fill in
readiness, offline from the committed file (live credentials and reachability not checked: donkey doctor, donkey preflight)
  scan: valid
  publish: incomplete
      missing  [donkey.publication] version: a semantic version, such as 1.0.0
  ...
next: cd my-agent && pip install -e . --group dev && donkey test --agent agent:build
```

The summary and the next step go to stderr, so `--json` leaves stdout as one
document.

Run [`donkey doctor`](https://docs.donkey-kit.dev/cli/setup.md#in-a-generated-project) inside the project
to check its `donkey-kit` floor, its `.gitignore` and what `publish` and
`expose` still need, offline.

## What you get

| File | What it is |
|---|---|
| `agent.py` | One `Donkey` instance, one `@donkey.tool`, one `@donkey.agent` handler and `build(donkey)`, which returns an object with an awaitable `run(text)`. The model comes from the framework's own adapter. |
| `test_agent.py` | An offline test that runs the agent against the [local simulator](https://docs.donkey-kit.dev/simulator.md). |
| `pyproject.toml` | Depends on `donkey-kit[<framework>,a2a,local,cli]` at the version you generated with, and a `pytest` dev group. |
| `.donkey-kit.toml` | The connection stub and the agent and tool declarations that [`donkey scaffold`](https://docs.donkey-kit.dev/cli.md#command-reference) already filled in. |
| `.gitignore`, `README.md` | Keeps `.donkey-kit.local.toml` out of git, and the next steps. |

The starter is deliberately minimal: one tool and one model call. The
[demos](https://github.com/Donkey-Development-Kit/donkey-development-kit-demos)
are where depth belongs.

## Run it

```bash
cd my-agent
pip install -e . --group dev
pytest                            # the starter's own offline test
donkey test --agent agent:build   # the conformance scenarios, offline
donkey scan                       # finds one agent and one tool
donkey dev agent:handle           # serve it over A2A behind a simulated gateway
```

No step needs a credential or a network beyond the loopback simulator. Publishing
and exposing the agent against a real gateway is the next step, once you fill in
the placeholders: see [Ship](https://docs.donkey-kit.dev/cli/ship.md).

## Start an MCP server

Video: [Start an MCP server](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-new-mcp.mp4) (2:30)

`donkey new mcp` writes a starter MCP server instead of an agent: one tool,
served by the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)'s
own `MCPServer`. The SDK has no MCP server API of its own. The server is plain
MCP SDK code, and you govern it by putting it behind a gateway with
[`donkey expose`](https://docs.donkey-kit.dev/cli/ship.md), not by changing its code. It takes no
`--framework`.

```bash
donkey new mcp order-tools
```

```text
created order-tools (mcp): 6 files
  .donkey-kit.toml
  .gitignore
  README.md
  pyproject.toml
  server.py
  test_server.py
added to order-tools/.donkey-kit.toml: 3 tables, 4 placeholders to fill in
readiness, offline from the committed file (live credentials and reachability not checked: donkey doctor, donkey preflight)
  scan: valid
  publish: incomplete
      missing  [donkey.publication] version: a semantic version, such as 1.0.0
  ...
next: cd order-tools && pip install -e . --group dev && pytest
```

| File | What it is |
|---|---|
| `server.py` | An `MCPServer` with one tool, `lookup_order`. The tool is marked `@Donkey.tool(server="starter-mcp")` so `donkey scan` finds it without running the code. `python server.py` serves it over streamable HTTP at `http://127.0.0.1:8000/mcp`. |
| `test_server.py` | Offline tests: the MCP SDK's in-memory client lists and calls the tool over the MCP protocol, with no network. |
| `pyproject.toml` | Depends on `donkey-kit` at the version you generated with and on `mcp>=2.0`, plus a `pytest` dev group. |
| `.donkey-kit.toml` | The connection stub and the `[donkey.mcp_servers.starter-mcp]` and publication tables that [`donkey scaffold`](https://docs.donkey-kit.dev/cli.md#command-reference) filled in, with the deployment facts left as placeholders. |
| `.gitignore`, `README.md` | Keeps `.donkey-kit.local.toml` out of git, and the next steps. |

```bash
cd order-tools
pip install -e . --group dev
pytest              # lists and calls the tool in memory
donkey scan         # finds one MCP server and one tool
```

The starter needs `mcp` 2.0 or later: `MCPServer` and the in-memory
`mcp.Client(server)` are 2.x names, and 1.x code does not import on 2.x. The
SDK's own `[mcp]` extra is separate: it is the client binding for the MCP tools
an agent calls.

To plan putting the server behind a gateway once it is deployed, set
`transport`, `endpoint` and the publication `version` in `.donkey-kit.toml`,
name the gateway with `donkey scaffold --expose --set expose.target=<gateway>`,
then run `donkey expose --dry-run`. The dry run reads the control plane with
your Anypoint credentials and changes nothing. Without `--dry-run`,
`donkey expose` publishes the server and creates its API instance: see
[Ship](https://docs.donkey-kit.dev/cli/ship.md).

## Options and refusals

| Option | Meaning |
|---|---|
| `NAME` | Lowercase letters, digits and single hyphens, starting with a letter. It is data, never code: it reaches only `pyproject.toml`, the README and the application name. |
| `--dir PATH` | Write the project to `PATH/NAME` instead of `./NAME`. |
| `--force` | Write into a `NAME` folder that already has files, replacing the files the starter provides, except that your `.gitignore` keeps its rules and gains the starter's missing lines, and an authored `.donkey-kit.toml` is kept. Without it the command refuses and writes nothing. |
| `--json` | Print one machine-readable document on stdout. |

The options are the same for `donkey new agent` and `donkey new mcp`; only
`new agent` takes `--framework`. The `--json` document is the same too, except
that `new mcp` has no `framework` key.

An invalid name or an unsupported framework exits with code `2`. A folder that
isn't empty, or a destination that is a symlink or a file, exits with code `1`
and writes nothing. The command never deletes a file, and never replaces one
without `--force`.

`donkey new` is a provisional command: its flags and the generated files can
change in a minor release.
