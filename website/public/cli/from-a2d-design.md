# Start from an A2D design

Status: Live. Shipped, and verified against a real governed gateway.

An A2D design can become a DDK project in two ways: a governed MCP server, or an
A2A agent. The A2D extension writes the project. Once it is written, it is an
ordinary DDK project, and the `donkey` commands on this page run on it the same
way they run on one you wrote by hand.

The A2D extension is a separate install from `donkey-kit`. This page uses
version **0.5.6** of it. Using the extension needs an A2D account with the
design you want to scaffold. The `donkey` commands do not.

## Before you start

- The A2D extension, version 0.5.6, installed, and an A2D account that holds the design.
- Python 3.10 or later, and `pip install "donkey-kit[cli]"` in the environment you run `donkey` from.

The steps below name the extension's command palette entry and its pickers as
they appear in version 0.5.6. Each section links to the recording of its steps.

## An MCP server from a design

The recording of these steps plays on [Ship](https://docs.donkey-kit.dev/cli/ship.md).

1. Run **A2D: Scaffold Project** from the command palette.
2. Pick the design for the MCP server, then choose **Other framework**, then **FastMCP + DDK**.
3. Keep the defaults: the project folder goes next to the design, and the server listens on port 8082.

The project folder is named after the design. The example below uses a design
called Order Tools, so the folder is `order-tools-fastmcp-ddk`.

```bash
cd order-tools-fastmcp-ddk
donkey scan .
```

[`donkey scan`](https://docs.donkey-kit.dev/cli/ship.md#donkey-scan) reads the project and finds what it
declares, without running any of your code. The summary reports the tools and
the MCP server. For this project it reads `found 0 agents, 2 tools, 1 MCP server`.

Two files say what the server is:

- `implementation.py` declares each function as a tool of the server, with the tool decorator and `server="order-tools"`.
- `.donkey-kit.toml` has a `[donkey.mcp_servers.order-tools]` table that sets how the server is reached, streamable HTTP on port 8082, and a publication table that carries the name and description from the design.

## An A2A agent from a design

The recording of these steps plays on [Serve & expose an A2A agent](https://docs.donkey-kit.dev/registry/serve.md).

1. Run **A2D: Scaffold Project** from the command palette.
2. Pick the design for the agent, then choose **Other framework**, then **DDK (Donkey Development Kit)**.
3. Keep the defaults: the project folder goes next to the design, and the agent listens on port 8083.

The example uses a design called Order Support Agent, so the folder is
`order-support-agent-ddk`. Serve it with `donkey dev`, which takes the module,
the function and the port:

```bash
cd order-support-agent-ddk
donkey dev agent:handle --port 8083
```

Wait for `Uvicorn running`, then, in a second terminal, read the agent card and
send it a request. The card lists the skill, `order-status`.

```bash
curl -s localhost:8083/.well-known/agent-card.json | jq .skills
```

Write the request to `request.json`:

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "SendMessage",
  "params": {
    "message": {
      "messageId": "m1",
      "role": "ROLE_USER",
      "parts": [{"text": "Where is order A-1001?"}]
    }
  }
}
```

Then call the agent the way any A2A client would:

```bash
curl -s localhost:8083/ -H "A2A-Version: 1.0" \
  -H "content-type: application/json" \
  -d @request.json \
  | jq -r '.result.task.artifacts[0].parts[0].text'
```

Until you replace the handler, the agent answers from the mock scenarios in the
design. That lets it run before any logic exists. For the other ways to serve
and expose an agent, see [Serve & expose an A2A agent](https://docs.donkey-kit.dev/registry/serve.md).

## Debug an MCP server and plan its publication

The recording of these steps plays on [Scan & publish](https://docs.donkey-kit.dev/registry/publish.md).

Install the project's requirements into its own environment first:

```bash
cd order-tools-fastmcp-ddk
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Press **F5** in the editor. The project ships a launch configuration, and it
starts the server under the debugger on port 8082. Set a breakpoint in
`lookup_order`, then save a tools call as `call.json`:

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "lookup_order",
    "arguments": {"order_id": "A-1001"}
  }
}
```

Send it to the running server from a second terminal:

```bash
curl -s localhost:8082/mcp -H "content-type: application/json" \
  -d @call.json | jq -r '.result.content[0].text'
```

Then plan the publication. A dry run checks everything and sends nothing:

```bash
donkey publish . --dry-run
```

Without a group id, the plan reports `missing-group-id`, says that nothing was
sent, and exits with code `1`. Set the organization's id in the environment and
plan again:

```bash
ANYPOINT_ORG_ID=<your-org-id> donkey publish . --dry-run
```

The plan now prints the full name of the asset, `<your-org-id>:order-tools:1.0.0`.
For what a real publish needs, see [Scan & publish](https://docs.donkey-kit.dev/registry/publish.md).

## Next steps

- [CLI: ship](https://docs.donkey-kit.dev/cli/ship.md) for `donkey scan`, `donkey scaffold`, `donkey publish` and `donkey verify`.
- [Serve & expose an A2A agent](https://docs.donkey-kit.dev/registry/serve.md) for serving the agent beyond your laptop.
- [Scan & publish](https://docs.donkey-kit.dev/registry/publish.md) for the publication steps and CI.
