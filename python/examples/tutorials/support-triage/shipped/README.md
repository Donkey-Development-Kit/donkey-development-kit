# Support triage: the shipped tools

The MCP tool server behind the support-triage agent, published to Exchange,
exposed through a gateway, and called back through that gateway. The walkthrough
is in the [support triage scenario](https://docs.donkey-kit.dev/scenarios/support-triage)
(the shipped path).

## Files

- `tools.py`: a FastMCP server with `lookup_customer` and `find_article`. It
  serves streamable HTTP at `/mcp/` on `$PORT`.
- `Procfile`, `requirements.txt`: what a host needs to run it as a web process.
- `.donkey-kit.toml`: the publication and gateway facts. The endpoint and
  gateway are placeholders until you replace them.
- `call_tools.py`: binds the tools through the gateway and calls
  `lookup_customer`.
- `test_tools.py`: offline tests. They call the tools in memory, check the scan
  and the publish dry run, and run the agent against the simulator.

## Run it

1. **Deploy `tools.py`** to a host that runs a Python web process. Note the
   public `https://<host>/mcp` URL.
2. **Set the endpoint** in `.donkey-kit.toml` under `[donkey.mcp_servers.support-tools]`,
   and the gateway under `[donkey.expose] target`. Keep secrets out of this file:
   put the local values in a `.donkey-kit.local.toml` that is not committed.
3. **Publish and expose:**

   ```bash
   donkey publish .
   donkey expose .
   donkey verify .
   ```

   A re-run with nothing changed reports `unchanged`. If the server changes,
   bump `version` (or change `asset_id`): a published version cannot be
   republished with different content.
4. **Call it through the gateway:**

   ```bash
   export TRIAGE_GATEWAY=<the gateway's name in your org>
   python call_tools.py
   ```

   `TRIAGE_GATEWAY` names the gateway the agent discovers tools through. The
   script also reads `ANYPOINT_ORG_ID`, and `Donkey.from_env()` reads the gateway
   credentials from the environment.

## Test it

```bash
python -m pytest -q test_tools.py
```

The tests need no Anypoint credentials and no deployed server.

## Tear down

Remove what the run created, in this order:

1. The gateway instance for `support-tools-demo` (API Manager).
2. The Exchange asset for `support-tools-demo` (every version you published).
3. The hosting app for `tools.py`.

Check each one by name before you delete it. Nothing else in the org should
change.
