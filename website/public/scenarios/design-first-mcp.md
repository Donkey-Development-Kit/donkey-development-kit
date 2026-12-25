# From an A2D design to a governed MCP tool

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

Video (coming soon): From an A2D design to a governed MCP tool

The design-first path, told from the DDK side. An MCP server is designed in A2D, the
A2D extension writes the project, you implement its tools, and the `donkey`
commands take it from code to a governed gateway. Then a LangGraph agent finds the
tool and handles the refusals the gateway can answer with.

The finished project is `python/examples/tutorials/design-first-mcp/` in the SDK
repository: `order-tools-fastmcp-ddk/` is the server and `agent/` is the agent
and its end-to-end test.

The extension step is shown with A2D extension **0.5.6**, the version
[Start from an A2D design](https://docs.donkey-kit.dev/cli/from-a2d-design.md) documents. The tutorial's
tracking issue names 0.6.0, which has not been released, so nothing here
depends on it. The scaffolded project is the one that page describes: a
`implementation.py` with the tools, and a `.donkey-kit.toml` with the server and
publication tables. The `server.py` that serves them over FastMCP is written to
match; the extension itself is proprietary and is not run or redistributed by
the test.

## What is offline-verified, and what is not

| Step | Status here |
|---|---|
| Scaffold with the A2D extension (0.5.6) | Shown, not run in CI. It needs an A2D account. The project it writes is committed and tested. |
| Tools in memory over the MCP protocol, `donkey scan`, `donkey publish --dry-run` | **Offline-verified**, in CI. |
| `donkey preflight` and `donkey verify` | Offline-verified only as far as exit `2` without credentials. They are **not run** against a gateway here. |
| `donkey publish` and `donkey expose` | **Not run** offline: they write to Exchange and a gateway. |
| LangGraph agent: `donkey.tools.discover()` and the refusal | **Offline-verified** against a simulated catalog and `donkey mock`. A real gateway is not part of this page. |

## Scaffold the project

In the editor, run **A2D: Scaffold Project**, pick the Order Tools MCP design, then
**Other framework**, then **FastMCP + DDK**, and keep the defaults. The steps are in
[Start from an A2D design](https://docs.donkey-kit.dev/cli/from-a2d-design.md#an-mcp-server-from-a-design).
The folder is `order-tools-fastmcp-ddk`.

## The two files that make it a DDK project

`implementation.py` declares each function as a tool of the server with
`@Donkey.tool`:

```python filename="implementation.py"
@Donkey.tool(server="order-tools")
def lookup_order(order_id: str) -> dict[str, str]:
    """Look up an order's status, carrier and delivery date by order ID."""
    order = ORDERS.get(order_id)
    if order is None:
        return {"order_id": order_id, "status": "unknown"}
    return {"order_id": order_id, **order}
```

`@Donkey.tool` records the function and its docstring, which becomes the tool
description. `server="order-tools"` ties it to the server. `donkey scan` reads the
decorator from source and never runs your code. The design's mock scenarios
answered before there was any logic. The body above is the implementation you add.

`.donkey-kit.toml` says how the server is reached and what is published. Code can't
say these, so scan reads them from the file:

```toml filename=".donkey-kit.toml"
[donkey.mcp_servers.order-tools]
transport = "streamable-http"
endpoint = "http://localhost:8082/mcp/"

[donkey.publication]
version = "1.0.0"

[donkey.publication.assets.order-tools]
asset_id = "order-tools"
name = "Order Tools"
description = "Look up an order and list orders by status."
```

`server.py` is the FastMCP server. It registers the two functions, so the code the
gateway calls is the code the decorator described:

```python filename="server.py"
server = FastMCP("order-tools", host="127.0.0.1", port=8082, streamable_http_path="/mcp/")
server.add_tool(lookup_order)
server.add_tool(list_orders)
```

## Ship it

### Test and scan (offline)

```bash
pip install "donkey-kit[llm,cli,langgraph,local,otel]" "mcp>=1.24,<2"
cd order-tools-fastmcp-ddk
python -m pytest -q test_server.py
donkey scan .
```

```text
  mcp    order-tools  (2 tools: list_orders, lookup_order)  streamable-http http://localhost:8082/mcp/
found 0 agents, 2 tools, 1 MCP server
```

### Plan the publication (offline)

```bash
ANYPOINT_ORG_ID=<your-org-id> donkey publish --dry-run .
```

```text
  mcp    <your-org-id>:order-tools:1.0.0  Order Tools  sha256:c9e1ca26…
would publish 1 asset (dry run: nothing was sent)
```

Without a group ID the plan reports `missing-group-id` and exits `1`.

### Publish, verify, preflight, expose (needs a sandbox org)

These four write to or read from a live Anypoint organization, so the CI test
does not run them. In order:

```bash
donkey publish .                        # registers order-tools 1.0.0 in Exchange
donkey verify .                         # published tools against the gateway's live list
donkey preflight --service order-tools  # what expose would do; reads only
donkey expose --service order-tools     # publish, create the instance, add policies, deploy
```

Each exits `0` when it succeeds. A second run with nothing changed reports
`unchanged` for `publish` and `present` for each `expose` step. The gateway and
environment must exist already, and `[donkey.expose] target` names the gateway.
Without control-plane credentials, `preflight` and `verify` stop at exit `2` and
name `ANYPOINT_CLIENT_ID`. See [Ship](https://docs.donkey-kit.dev/cli/ship.md#donkey-verify) for the exit codes and
the [connected-app scopes](https://docs.donkey-kit.dev/reference/scopes.md#for-donkey-expose) they need.

To tear down, remove the API Manager instance, then the Exchange asset, then the
host of the server, checking each by name first.

## The agent finds the tool

The agent asks the registry for governed tools, keeps the server it needs and
binds its tools as native LangGraph tools:

```python filename="agent/order_agent.py"
tools = await donkey.tools.discover()
tools = tools.filter(servers=[server])
bound = await tools.langgraph()
agent = build(donkey, bound)
```

The graph has three nodes. `lookup` calls the bound `lookup_order` tool, `draft`
asks the model for a one-line reply, and `hand_off` answers when the tool call was
refused. The call is wrapped in `typed_refusals()`, so the gateway's answer arrives as a typed
exception instead of a framework error:

```python filename="agent/order_agent.py"
try:
    with typed_refusals():
        result = await by_name["lookup_order"].ainvoke({"order_id": match.group()})
except (PIIDetected, ToolNotInProfile) as refused:
    return {"refusal": type(refused).__name__}
```

`ToolNotInProfile` is the gateway saying this agent's profile does not include the
tool. `PIIDetected` is the PII policy blocking the call. Either way the agent
routes to `hand_off`, replies that a person will follow up and carries on. The
next question goes through.

## Run the test

The test starts `donkey mock` for the model and uses
[`donkey.simulate_mcp()`](https://docs.donkey-kit.dev/simulator/mcp.md) to declare the catalog and refuse the
first tool call with a captured gateway refusal. No gateway, Exchange or
credentials are involved.

```bash
cd agent
python -m pytest -q test_order_agent.py
donkey test --agent order_agent:build
```

The test asserts, for each of `abac-denied` and `pii-request`, that the first
question is handed off with `ToolNotInProfile` or `PIIDetected` and the second is
answered. It also scans the server project, plans its publication and checks that
`preflight` and `verify` stop at exit `2` without credentials. `donkey test` runs
the conformance suite over the same `build` factory: four checks, all passing.

  **Honest note on the refusal.** The simulator injects a captured refusal on the
  next `tools/call`, whichever tool and arguments it carries. It replays the
  gateway's answer. It does not evaluate the policy. See
  [MCP faults & captures](https://docs.donkey-kit.dev/simulator/mcp.md).

## Where to go next

- [Start from an A2D design](https://docs.donkey-kit.dev/cli/from-a2d-design.md): the extension steps, and the A2A agent route.
- [Ship](https://docs.donkey-kit.dev/cli/ship.md): `donkey scan`, `scaffold`, `publish`, `verify` and `expose`.
- [Discovery, search & filter](https://docs.donkey-kit.dev/registry/discovery/mcp.md): `donkey.tools.discover()`.
- [MCP faults & captures](https://docs.donkey-kit.dev/simulator/mcp.md): `simulate_mcp()` and the capture names.
- [Support triage](https://docs.donkey-kit.dev/scenarios/support-triage.md): the same MCP shipping path, for a support tool server.
