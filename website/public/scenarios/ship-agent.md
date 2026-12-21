# From an existing agent to an Exchange asset

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

You already have the support-triage agent: a plain async function and one tool,
with nothing about shipping in it. This tutorial is the code-first path that
turns it into an [Exchange](https://docs.donkey-kit.dev/registry/publish.md) asset: `donkey scan` →
`donkey scaffold` → `donkey publish --dry-run` → `donkey publish` →
`donkey verify`, and then the asset in Exchange.

The first three steps run offline: no credentials, no gateway, no network. The
last two, and the Exchange view, need a sandbox Anypoint org. They are written
out below with their exact commands and marked **not run in CI**.

The finished project is `python/examples/tutorials/ship-agent/` in the SDK
repository. The same agent runs in the other support-triage tutorials, so you
can compare the paths: see [Support triage](https://docs.donkey-kit.dev/scenarios/support-triage.md).

Video: [From an existing agent to an Exchange asset](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-tutorial-ship-agent.mp4) (2:32)

## What it demonstrates

- **Marking code you already have.** `@Donkey.agent` and `@Donkey.tool` only
  record a name, skills and a docstring. They change nothing about how the
  functions run.
- **A static scan.** `donkey scan` reads the decorators without importing your
  code, and names what the code can't say.
- **Declarations written for you.** `donkey scaffold` appends the
  `.donkey-kit.toml` tables the project still needs, and `--set` fills the
  values you know. Run it again and it changes nothing.
- **A publish plan before anything is sent.** `donkey publish --dry-run` prints
  each asset with its coordinates and digest.
- **Tested.** The project's pytest runs the agent against `donkey mock` and
  runs scan, scaffold (twice) and `publish --dry-run` for real on a scratch copy.
  It runs in CI.

## The agent you already have

```python filename="agent.py"
from __future__ import annotations

import os

from donkey_kit import Donkey

@Donkey.tool(server="support-tools")
def lookup_customer(customer_id: str) -> dict[str, str]:
    """Look up a customer's plan and support tier by customer ID."""
    return {"customer_id": customer_id, "plan": "team", "tier": "priority"}

@Donkey.agent(name="support-triage", skills=["triage"])
async def triage(donkey: Donkey, ticket: str) -> str:
    """Triage a support ticket and draft a one-line reply for a human to send."""
    customer = lookup_customer("C-1001")
    reply = await donkey.openai().chat.completions.create(
        model=os.environ.get("TRIAGE_MODEL", "gpt-4o"),
        messages=[
            {"role": "system", "content": f"You triage support tickets. Customer: {customer}."},
            {"role": "user", "content": f"Draft a one-line reply to: {ticket}"},
        ],
    )
    return reply.choices[0].message.content or ""
```

It answers through the gateway like any [`donkey.openai()`](https://docs.donkey-kit.dev/frameworks.md) call.
To see it work first, start the [local simulator](https://docs.donkey-kit.dev/simulator.md) with
`donkey mock --port 8080` and point `DONKEY_LLM_PROXY_URL` at it.

## Run it

### Install the extras

```bash
pip install "donkey-kit[llm,cli,local,otel]"
```

The org id below is a placeholder: `donkey publish --dry-run` only needs one to
fill in the default group, and sends nothing.

```bash
export ANYPOINT_ORG_ID=00000000-0000-4000-8000-000000000000
```

### Scan

```
$ donkey scan .
  agent  support-triage  (agent.py:21)
  mcp    support-tools  (1 tool: lookup_customer)  transport undeclared (set transport in [donkey.mcp_servers.support-tools]; `donkey scaffold` adds the table if .donkey-kit.toml lacks it)
found 1 agent, 1 tool, 1 MCP server
```

The scan found the agent and the tool's MCP server. It can't know how that
server is reached, so it says which key is missing.

### Scaffold

`donkey scaffold --dry-run` previews the tables and writes nothing. Then write
them, with the values you know. The endpoints here are examples:

```
$ donkey scaffold \
    --set publication.version=1.0.0 \
    --set mcp_servers.support-tools.transport=streamable-http \
    --set mcp_servers.support-tools.endpoint=https://support-tools.example.com/mcp \
    --set agents.support-triage.protocol=a2a_v1 \
    --set agents.support-triage.endpoint=https://triage.example.com
created .donkey-kit.toml with 5 tables, 1 placeholder to fill in
readiness, offline from the committed file (live credentials and reachability not checked: donkey doctor, donkey preflight)
  scan: valid
  publish: ready
      note  [donkey.publication] group_id: not declared: publish uses the configured org_id (ANYPOINT_ORG_ID), which is not checked offline
  expose support-tools: incomplete
      missing  [donkey.expose] target: the gateway to deploy to, or pass --target
  expose support-triage: incomplete
      missing  [donkey.expose] target: the gateway to deploy to, or pass --target
```

`.donkey-kit.toml` now holds the declarations. Run scaffold again and nothing
changes:

```
$ donkey scaffold
nothing to add to .donkey-kit.toml
  already declared  donkey.agents.support-triage, donkey.mcp_servers.support-tools, donkey.publication.assets.support-tools, donkey.publication.assets.support-triage
```

### Review the publish plan

```
$ donkey publish --dry-run .
  mcp    00000000-0000-4000-8000-000000000000:support-tools:1.0.0  support-tools  sha256:217d83ad…
  agent  00000000-0000-4000-8000-000000000000:support-triage:1.0.0  support-triage  sha256:594726a4…
would publish 2 assets (dry run: nothing was sent)
```

Run it twice: the plan, digests included, is the same, because neither the code
nor the declarations changed. Skip the scaffold step and the plan exits `1` with
`missing-version` and the command that adds it.

### Publish (sandbox org, not run in CI)

```bash
export ANYPOINT_ORG_ID=<your sandbox org id>
export ANYPOINT_CLIENT_ID=<connected app client id>
export ANYPOINT_CLIENT_SECRET=<connected app client secret>
donkey publish .
```

Each asset is reported as `published`. Run the same command again and each is
`unchanged`, because the latest version already has the digest, and the command
exits `0`. See [Scan & publish](https://docs.donkey-kit.dev/registry/publish.md#when-a-publish-fails) for
the other outcomes.

### Verify (sandbox org, not run in CI)

```bash
export DONKEY_LLM_PROXY_CLIENT_ID=<gateway client id>
export DONKEY_LLM_PROXY_CLIENT_SECRET=<gateway client secret>
donkey verify .
```

`donkey verify` compares what each asset was published with against what is live
behind the gateway, and exits `0` when every verified asset is `match`. It needs
the services to be reachable at the endpoints you declared, so on a real run
replace the example endpoints above with where the MCP server and the agent are
actually served.

### See it in Exchange (sandbox org, not run in CI)

Open the org's Exchange. The two assets, `support-tools` (MCP server) and
`support-triage` (agent), are listed at version `1.0.0` with the page
`donkey publish` generated.

## Offline verification

The project's pytest (`python/examples/tutorials/ship-agent/test_ship.py`) runs
in CI, on a clean runner with no credentials:

- the agent answers through `donkey mock`;
- `donkey scan` finds the agent and the tool's server, and shows the transport
  as undeclared before scaffold;
- `donkey publish --dry-run` before scaffold exits `1` with `missing-version`;
- `donkey scaffold` writes exactly the committed `.donkey-kit.toml`, and a
  second run reports `nothing to add`;
- `donkey publish --dry-run` plans two assets and prints identical output
  twice;
- `donkey publish` without control-plane credentials exits `2` before anything
  is sent.

  **Honest status.** Scan, scaffold and `publish --dry-run` are
  **offline-verified**. The real `donkey publish`, `donkey verify` and the
  Exchange view need a sandbox Anypoint org and are **not run in CI**: the
  commands above are the documented ones, but this page doesn't show their
  output. The `unchanged` outcome of a second publish is documented in
  [Scan & publish](https://docs.donkey-kit.dev/registry/publish.md), not asserted here. No page here claims a
  run against a live gateway.

## Where to go next

- [Ship](https://docs.donkey-kit.dev/cli/ship.md): every flag of the five commands.
- [Scan & publish](https://docs.donkey-kit.dev/registry/publish.md): the publish flow in depth, including CI.
- [Support triage](https://docs.donkey-kit.dev/scenarios/support-triage.md): the same job, local and shipped.
