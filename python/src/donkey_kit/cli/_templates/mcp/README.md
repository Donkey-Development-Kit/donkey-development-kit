# $project_name

A governed MCP server: one tool, served by the official MCP SDK (`mcp` 2.x, `MCPServer`), built on the Donkey Development Kit. Its tests run offline, with no gateway and no credentials.

## Try it

```bash
pip install -e . --group dev
pytest                      # offline: lists and calls the tool in memory
donkey scan                 # finds one MCP server and one tool
python server.py            # serves it over streamable HTTP at http://127.0.0.1:8000/mcp
```

`donkey` comes with `pip install "donkey-kit[cli]"`.

## Files

- `server.py`: the `MCPServer` and its one tool, `lookup_order`, marked with `@Donkey.tool(server="starter-mcp")` so `donkey scan` finds it without running the code.
- `test_server.py`: offline tests over the MCP SDK's in-memory client.
- `.donkey-kit.toml`: the server's declaration tables, with the deployment facts left as commented placeholders. No secrets; use `.donkey-kit.local.toml` or the environment.

## Govern it with `donkey expose`

The server is governed by putting it behind an existing gateway, not by code in it. Once it is deployed where the gateway can reach it:

1. In `.donkey-kit.toml`, set `transport = "streamable-http"` and the `endpoint` the gateway reaches it on in `[donkey.mcp_servers.starter-mcp]`, and a `version` in `[donkey.publication]`.
2. Name the gateway: `donkey scaffold --expose --set expose.target=<gateway>`. The readiness summary then says `expose starter-mcp: ready`.
3. Check what would happen: `donkey expose --dry-run` (or `donkey preflight`). It needs the Anypoint control-plane credentials (`ANYPOINT_CLIENT_ID`, `ANYPOINT_CLIENT_SECRET` and `ANYPOINT_ORG_ID` in the environment; set `group_id` in `[donkey.publication]` to publish to another Exchange group) and only reads: it prints the steps it would take and changes nothing.

Running `donkey expose` without `--dry-run` publishes the server to Exchange and creates its API instance on the gateway. Do that deliberately, against an environment you own.

## Next

`lookup_order` is a stand-in. Replace it with your own tools, each marked with `@Donkey.tool(server="starter-mcp")` under `@server.tool()`.
