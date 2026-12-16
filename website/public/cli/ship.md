# Ship

Status: Live. Shipped, and verified against a real governed gateway.

Video: [Scan and scaffold](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-scan-scaffold.mp4) (1:46)

Starting from an A2D design instead? This one scaffolds a governed MCP server from it, then runs `donkey scan` on it:

Video: [Scaffold an MCP server](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-a2d-scaffold-mcp.mp4) (2:00)

The steps and commands are in [Start from an A2D design](https://docs.donkey-kit.dev/cli/from-a2d-design.md).

## From code to a publish plan

This walkthrough takes a project from decorated code to a publish plan. Every
step up to the plan is offline: no credentials are checked and nothing is sent.
The live checks come after, as a separate gate. The project has one MCP tool
and one agent:

```python filename="app/main.py"
from donkey_kit import Donkey

donkey = Donkey.from_env()

@donkey.tool(server="sku-manager")
def lookup_sku(sku: str) -> dict:
    """Look up a SKU's price and stock level by its code."""
    ...

@donkey.agent(name="support-triage", skills=["triage"])
async def triage(task):
    """Triage a support ticket and draft a reply for a human to send."""
    ...
```

**1. Write the connection config.** Set the values you have, such as
`ANYPOINT_ORG_ID`, in the environment, then run `donkey init` from the project
root. It writes the non-secret ones to `.donkey-kit.toml` and names every
required value still missing, with its environment variable:

```
$ donkey init
Wrote /path/to/support-desk/.donkey-kit.toml.

Still missing (set before the SDK can reach the platform):
  - client_id (env ANYPOINT_CLIENT_ID)
  - client_secret (env ANYPOINT_CLIENT_SECRET)
  - llm_proxy_url (env DONKEY_LLM_PROXY_URL)
  - llm_proxy_client_id (env DONKEY_LLM_PROXY_CLIENT_ID)
  - llm_proxy_client_secret (env DONKEY_LLM_PROXY_CLIENT_SECRET)
```

The missing values don't block the offline steps. Secrets never go in this
file: put them in the environment or a gitignored `.donkey-kit.local.toml`. If
you set an LLM proxy auth mode (`DONKEY_LLM_PROXY_AUTH`), a model-wallet client
ID or a dynamic-key header, `init` keeps them too. See
[`donkey init`](https://docs.donkey-kit.dev/cli/setup.md#donkey-init) for the connection modes.

**2. See what the code declares.** `donkey scan` reads the decorators without
running your code. A gap is named with the table and key that fill it:

```
$ donkey scan
  agent  support-triage  (app/main.py:13)
  mcp    sku-manager  (1 tool: lookup_sku)  transport undeclared (set transport in [donkey.mcp_servers.sku-manager]; `donkey scaffold` adds the table if .donkey-kit.toml lacks it)
found 1 agent, 1 tool, 1 MCP server
```

**3. Preview the declarations.** `donkey scaffold --dry-run` prints the tables
the project still needs and writes nothing. What the code says becomes a key.
What it can't say is a commented placeholder:

```
$ donkey scaffold --dry-run
# agent triage, app/main.py:13
[donkey.agents.support-triage]
# protocol = "<a2a_v1 or other>"
# endpoint = "<the URL the agent is served at; required for a2a_v1>"

# MCP server with tools: lookup_sku
[donkey.mcp_servers.sku-manager]
# transport = "<stdio, streamable-http or sse>"
# endpoint = "<the server's http or https URL; none for stdio>"

# Exchange coordinates for `donkey publish`
[donkey.publication]
# version = "<a semantic version, such as 1.0.0>"
# group_id = "<the Exchange group; the configured org_id when unset>"
...
5 tables for .donkey-kit.toml, 6 placeholders to fill in
readiness, offline from the committed file (live credentials and reachability not checked: donkey doctor, donkey preflight)
  scan: valid
  publish: incomplete
      missing  [donkey.publication] version: a semantic version, such as 1.0.0
      ...
```

Add `--json` for the same result as one document (`scaffold_format: 1`): the
TOML as `toml`, the `candidates` and already-`declared` tables, the number of
`unresolved` placeholders, the `readiness` report and `written: false`.

**4. Write them, with the values you know.** The deployment facts (the
version, where each service is served, which protocol the agent speaks) are
yours to state. Pass the ones you know with `--set`, and scaffold writes them
as real keys:

```
$ donkey scaffold --set publication.version=1.0.0 \
    --set mcp_servers.sku-manager.transport=streamable-http \
    --set mcp_servers.sku-manager.endpoint=https://sku.example.com/mcp \
    --set agents.support-triage.protocol=a2a_v1 \
    --set agents.support-triage.endpoint=https://triage.example.com
added to .donkey-kit.toml: 5 tables, 1 placeholder to fill in
readiness, offline from the committed file (live credentials and reachability not checked: donkey doctor, donkey preflight)
  scan: valid
  publish: ready
      note  [donkey.publication] group_id: not declared: publish uses the configured org_id (ANYPOINT_ORG_ID), which is not checked offline
  expose sku-manager: incomplete
      missing  [donkey.expose] target: the gateway to deploy to, or pass --target
  expose support-triage: incomplete
      missing  [donkey.expose] target: the gateway to deploy to, or pass --target
```

The tables are appended after what `init` wrote, which stays as it was. A
placeholder left open, here `group_id`, stays commented. Edit the file to
fill it in, then uncomment the line. Running `donkey scaffold` again prints
`nothing to add to .donkey-kit.toml` and leaves the file alone. Readiness only
counts what the committed file says. `publish: ready` doesn't mean your
credentials work or your services are up. Exposure stays incomplete until you
declare a gateway, which this walkthrough doesn't need.

**5. Review the publish plan.** `donkey publish --dry-run` prints each asset
it would register, with its coordinates and digest, and sends nothing:

```
$ donkey publish --dry-run
  mcp    <org-id>:sku-manager:1.0.0  sku-manager  sha256:5bfdcf57…
  agent  <org-id>:support-triage:1.0.0  support-triage  sha256:515b312e…
would publish 2 assets (dry run: nothing was sent)
```

If you skip step 4, the plan says what is missing and how to add it, and exits
`1`:

```
1 issue
  .donkey-kit.toml:0  missing-version  donkey.publication: set version in [donkey.publication] to a semantic version, such as 1.0.0; `donkey scaffold --set publication.version=1.0.0` adds the table with it
```

The plan still resolves your connection config for the default group ID, so
`ANYPOINT_ORG_ID` (or `org_id` in the file) must be set. That's the end of the
offline journey: commit `.donkey-kit.toml`.

**6. The live gate.** These commands need the missing credentials from step 1,
and they reach the platform:

- `donkey doctor` makes one real governed model request. It can consume
  tokens or model budget.
- `donkey preflight --service sku-manager`, and `donkey expose --dry-run`,
  make only reads, but they read the live control plane and gateway. Read-only
  isn't offline. They need a `[donkey.expose]` table: add it with
  `donkey scaffold --expose`.
- `donkey publish` registers the assets in Exchange, and `donkey verify`
  checks them against their live side.

## `donkey scan`

Reads your repository's source and reports every `@donkey.agent`, every
`@donkey.tool`, and the MCP servers those tools name with `server=`. The scan is
**static**: it parses each `.py` file and never imports or runs it, so a module
with side effects at import time is safe to scan. It needs no extra and no
credentials, and it writes no file.

```
$ donkey scan .
  agent  support-triage  (app/main.py:13)
  mcp    sku-manager  (1 tool: lookup_sku)  streamable-http https://sku-manager.acme.com/mcp
  unattributed  issue_refund  (set @donkey.tool(server=...))
found 1 agent, 2 tools, 1 MCP server
1 issue
  app/main.py:9  tautological  tool issue_refund: description equals identifier 'issue_refund'
```

- A marker counts only when its receiver is a `Donkey`: the class imported from
  `donkey_kit`, an instance built with `Donkey(...)` or `Donkey.from_env()`, or
  such an instance imported from another module in the repository, resolved
  by Python's scoping rules. Other frameworks' `@mcp.tool()` decorators are
  ignored. A receiver scan cannot be sure of, such as a name bound both to a
  `Donkey` and to something else, or a parameter called `donkey` that hides the
  module's, is an `ambiguous-receiver` issue rather than a guess.
- Decorator arguments are read only when they are **literals**.
  `server=SERVER_ID` or `**options` is reported as a `non-literal-argument`
  issue rather than guessed. An argument the decorator would reject when the
  module is imported, such as a positional argument, an unknown keyword, or an
  `approval`, `risk` or `approval_timeout` value it does not accept, is an
  `invalid-argument` issue. A marker with either issue is left out of the model.
- A tool without `server=` is listed as **unattributed**. Scan never infers a
  server from a module or function name.
- How each MCP server is reached, its transport and endpoint, comes from a
  `[donkey.mcp_servers.<id>]` table in `.donkey-kit.toml`, never from code. A
  server without one is shown as `transport undeclared`, which is not an issue.
  The line names the key to set and the `donkey scaffold` command that adds the
  table. A value the scan rejects, such as an unknown transport or an endpoint
  with a credential in it, is shown as `transport invalid` or `endpoint
  invalid` instead, next to the `invalid-transport` or `invalid-endpoint`
  issue that says why. The rejected value is never printed:

  ```
  $ donkey scan .
    agent  support-triage  (app/main.py:13)
    mcp    sku-manager  (1 tool: lookup_sku)  streamable-http endpoint invalid (see the invalid-endpoint issue)
  found 1 agent, 1 tool, 1 MCP server
  1 issue
    .donkey-kit.toml:0  invalid-endpoint  mcp server sku-manager: endpoint has a query parameter 'api_key' that looks like a credential; the governed transport supplies credentials, so remove them from the URL
  ```

  See [Declaring how an MCP server is reached](https://docs.donkey-kit.dev/registry/publish.md#declaring-how-an-mcp-server-is-reached).
- An agent's protocol and endpoint come the same way from a
  `[donkey.agents.<name>]` table. See
  [Declaring how an agent is reached](https://docs.donkey-kit.dev/registry/publish.md#declaring-how-an-agent-is-reached).
- Issues cover a missing, tautological or too-short description, an invalid
  service ID or skill list, a service ID used twice, two tools with the same
  name on one server, a file that fails to parse, and an invalid
  `[donkey.mcp_servers]` or `[donkey.agents]` declaration. `donkey scan` exits `1`
  when it finds any of them, so it works as a CI gate, `0` when there are none,
  and `2` when the path does not exist.

`donkey scan --json` (or the global `donkey --json scan`) prints the model as
canonical JSON: keys and entries are sorted and paths are relative, so the same
code always gives the same bytes and a CI diff shows only real changes. The
`digest` field hashes what would be published and leaves out file paths and
line numbers, so moving code around does not change it.

Scan is the first half of [Scan & publish](https://docs.donkey-kit.dev/registry/publish.md): the model it builds is
the input `donkey publish` reads.

## `donkey scaffold`

Adds the `.donkey-kit.toml` tables your scanned services still need: an
`[donkey.agents.<name>]` or `[donkey.mcp_servers.<id>]` table for each service,
and the `[donkey.publication]` tables `donkey publish` reads. With `--expose` it
adds the `[donkey.expose]` tables too. It builds on the same static scan, so it
never imports or runs your code, needs no credentials and makes no network
call.

```
$ donkey scaffold --dry-run
# Generated by `donkey scaffold` from a static scan: no code was imported or run.
# Commented keys are deployment facts the code does not say: replace each
# <placeholder> with the real value, then uncomment the line.

# MCP server with tools: lookup_sku
[donkey.mcp_servers.sku-manager]
# transport = "<stdio, streamable-http or sse>"
# endpoint = "<the server's http or https URL; none for stdio>"
...
5 tables for .donkey-kit.toml, 6 placeholders to fill in
```

- What the code says becomes a key. What it cannot say, such as an endpoint, a
  protocol, a version or a gateway, is a commented placeholder. Scaffold never
  invents a deployment fact.
- It reads only the code and the committed `.donkey-kit.toml`. It never reads
  your `.donkey-kit.local.toml`, your user config or environment variables, so
  every checkout of a commit gets the same output.
- A table the project file already has is left alone, even if it is only partly
  filled in, and is listed as already declared.
- It exits `0` even when placeholders are left to fill in, `1` when the scan
  reports an issue or the write is refused, and `2` when the path does not
  exist, `--service` names a service the scan didn't find, or a `--set` is
  refused.

`donkey scaffold` writes the tables to the `.donkey-kit.toml` next to the code
it scanned, not the one in your working directory:

- With no file there, it creates one. Otherwise it **appends** the missing
  tables after what you wrote, which it keeps byte for byte, comments and line
  endings included. It never rewrites or reorders your text.
- Running it again adds nothing and leaves the file as it is.
- It writes nothing when the scan reports an issue. It also refuses, leaving the
  file untouched, when the file is not valid TOML, when the file is a symlink,
  when an inline table or dotted key means the appended tables would not parse
  or would change a value, and when the file changes while the write is being
  prepared. Each refusal is a `scaffold-refused` issue that says why; add the
  tables from `--dry-run` by hand in that case.
- The write is staged beside the file and switched in one step, so a reader
  never sees half a file. An edit saved in the instant between the final check
  and the switch is still lost, so don't run it while you have unsaved edits to
  the file open.
- The summary goes to stderr. `--json`, or the global `donkey --json scaffold`,
  prints one document (`scaffold_format: 1`) with the TOML as `toml` and
  `written: true` when it wrote it.

`--dry-run` writes nothing: it prints the TOML to stdout and the summary to
stderr, and its JSON document says `written: false`.

## What each workflow still needs

A file that parses is not yet one you can publish or expose: a commented
placeholder declares nothing, and an MCP server scans cleanly without a
transport. So the summary ends with a readiness report that keeps three facts
apart: whether the scan is valid, whether `donkey publish` has what it needs,
and, for each service, whether `donkey expose` does. Each missing value is named
by its table and key:

```
readiness, offline from the committed file (live credentials and reachability not checked: donkey doctor, donkey preflight)
  scan: valid
  publish: incomplete
      missing  [donkey.publication] version: a semantic version, such as 1.0.0
      note  [donkey.mcp_servers.sku-manager] transport: not declared: the server is published without a transport
      note  [donkey.publication] group_id: not declared: publish uses the configured org_id (ANYPOINT_ORG_ID), which is not checked offline
  expose sku-manager: incomplete; publish is not ready, and expose publishes first
      missing  [donkey.expose] target: the gateway to deploy to, or pass --target
      missing  [donkey.expose.services.sku-manager] upstream: the URL the gateway reaches it on, or set endpoint in [donkey.mcp_servers.sku-manager]
```

| Status | Meaning |
| --- | --- |
| `ready` | Everything the workflow reads is declared. Live state is still not checked. |
| `incomplete` | A required value is missing. Each one is a `missing` line. |
| `invalid` | A declaration is wrong. The line says what to fix. |
| `blocked` | The scan reports an issue, so the workflow can't be assessed until you fix it. |
| `not-exposable` | The gateway doesn't front this service: an agent declared with a protocol other than `a2a_v1`. |

- `note` lines are gaps that don't stop the workflow, such as a group ID the
  configured `org_id` supplies at publish time.
- A value still shaped like a placeholder, such as `"<org id>"`, counts as
  missing.
- A value the scan rejects is reported as invalid, never as not declared: the
  workflow is `blocked` by its `invalid-*` issue, and a line that depends on
  it says to fix the value rather than set it.
- Publication covers the whole project, since one publish registers every
  service. Exposure is assessed per service, so one service can be ready while
  another is not exposable.
- It reads the committed `.donkey-kit.toml` only and makes no network call. It
  never says a service is verified: run `donkey doctor`, `donkey preflight` and
  `donkey expose --dry-run` for the credentials, the gateway and the upstreams.
- An incomplete workflow doesn't change the exit code.

`--service ID` limits the proposed service tables and the exposure report to
that service; repeat it for more. The shared `[donkey.publication]` and
`[donkey.expose]` tables and the publication report stay project-wide. An ID the
scan didn't find exits `2` and lists the IDs it did find.

The JSON document carries the same report as `readiness`: `scan` (`valid` or
`invalid`), `publication` and one `exposure` entry per service, each with a
`status`, its `missing` values (`table`, `key`, `detail`, `required`) and its
`problems`, plus `live: "not-checked"`.

## Filling a placeholder with `--set`

`--set TABLE.KEY=VALUE` writes a value you know into a table scaffold adds, as
a real key instead of a commented placeholder. Repeat it for more. The
`donkey.` prefix is optional:

```
$ donkey scaffold --set publication.version=1.0.0 \
    --set mcp_servers.sku-manager.transport=streamable-http \
    --set mcp_servers.sku-manager.endpoint=https://sku-manager.acme.com/mcp
```

- It fills only a placeholder scaffold itself leaves open: `protocol` and
  `endpoint` for an agent, `transport` and `endpoint` for an MCP server,
  `version` and `group_id` for `[donkey.publication]`, and with `--expose`,
  `target` and each service's `upstream`.
- Each value is checked the way `donkey publish` and `donkey expose` check it:
  a semantic version, a known transport or protocol, an http or https URL with
  no credential in it, no endpoint for a `stdio` server, and an endpoint for an
  `a2a_v1` agent.
- Setting an agent's `protocol` to `a2a_v1` with `--expose` also proposes its
  `[donkey.expose.services.<name>]` table.
- It refuses a table that `.donkey-kit.toml` already has (edit the file
  instead), a key that looks like a secret (keep secrets in the environment or
  `.env`), and a key or table scaffold doesn't propose. A refused `--set` exits
  `2`, writes nothing and never echoes the value.
- After a write, the readiness report counts the values you set. A
  `--dry-run` reports the committed file's readiness and says so.

## `donkey publish`

```bash
donkey publish --dry-run .   # the assets a publish would register; no network call
donkey publish .             # publish the MCP servers and agents that changed
```

Registers each MCP server and agent that `donkey scan` finds as an Exchange
asset, in the group and at the version declared in `[donkey.publication]`. An
asset whose latest published version has the same digest is left unchanged;
one changed without a version bump is refused before anything is published. It reads
the `ANYPOINT_*` control-plane credentials.

With `--json` it prints the publish document (`publish_format: 1`; with
`--dry-run`, the plan, `plan_format: 1`). Each asset carries a `status` and a
`detail`, also when the publish fails:

| `status` | Meaning |
|---|---|
| `published` | A new version was published, or a rerun finished an `incomplete` one. |
| `unchanged` | The latest version already has this digest, and its publish is complete. |
| `incomplete` | The version is published, but its endpoint, page, or name and description were refused. A rerun finishes it. |
| `failed` | Exchange refused the asset, and nothing was published for it. The detail ends with the fix. |
| `not_attempted` | An earlier asset failed, or an issue stopped the publish, so this one was not tried. |

It exits `0` when every asset is `published` or `unchanged`, `1` on an issue
or when an asset is `failed` or `incomplete` (what was published before stays
published), and `2` on a missing path, invalid config or missing credentials.
See [Scan & publish](https://docs.donkey-kit.dev/registry/publish.md#when-a-publish-fails).

## `donkey verify`

```bash
donkey verify .          # each published MCP server and A2A agent against its live side
donkey --json verify .   # the same, with each asset's outcome as JSON
```

Runs [`Publication.verify()`](https://docs.donkey-kit.dev/registry/publish/publication.md#verifying-at-runtime-verify) on each
MCP server and `a2a_v1` agent `donkey publish` would register, at the version
declared in `[donkey.publication]`: the tools an MCP server's version was
published with against the tools it lists through its gateway, and the card an
agent's version was published with against the card it serves there. It writes
nothing. Each asset is reported as `match`, `drift` (with each difference) or
`error`; an agent with protocol `other` or none declared is `skipped`, since it
has no card to compare. With `--json` it prints the verify document
(`verify_format: 1`), where a declaration issue makes every asset
`not_attempted`.

It reads the `ANYPOINT_*` control-plane credentials for Exchange and the
gateway credential (`DONKEY_LLM_PROXY_CLIENT_ID` and
`DONKEY_LLM_PROXY_CLIENT_SECRET`) for the live side, and exits `0` when at least one
asset was verified and every verified asset matches, `1` on drift, a failed
read, a declaration issue (nothing is read then), or when no asset could be
verified at all (every one `skipped`, or none declared; `--allow-empty` makes
that `0`), and `2` on a missing path, invalid config, or missing
control-plane credentials or gateway credential. The CLI has no token
provider, so in `jwt` or `bearer` mode it has no gateway credential: verify
with `DONKEY_LLM_PROXY_AUTH=client-id`, or call `Publication.verify()` from
code.
Run it in CI after a deploy to catch a server that changed without a new
published version.

## `donkey expose`

```bash
donkey preflight --service sku-manager          # what expose would do; reads only
donkey expose --service sku-manager --dry-run   # the same
donkey expose --service sku-manager             # publish, create, add policies, deploy
```

The argument is the path to scan (`.` by default), and `--service` names the
service, which you can leave out when the project has exactly one. The 0.2.0
form, with the service ID as the argument (`donkey preflight sku-manager`), was
removed in 0.3.0: that argument is read as a path, so the command stops with
`nothing to scan at sku-manager` and suggests `--service sku-manager`. The
`--path` option was removed too.

Puts one MCP server or A2A agent behind a gateway that already exists, in the
environment `ANYPOINT_ENV` (or `--env`) names. It runs one step at a time and
prints one line per step:

```
  ✓ environment         present  Sandbox (…)
  ✓ gateway             present  shared-omni-gateway, ingress port 8081
  ✓ registry            created  sku-manager: published 1.0.0
  ✓ instance            created  sku-manager (90549005), upstream https://sku.example.com/mcp
  ✓ policy mcp-support  created  inbound mcp-support 1.1.1
  ✓ deployment          created  applied on shared-omni-gateway
MCP server sku-manager is exposed at https://<gateway>/sku-manager/
```

- **registry** publishes the service's Exchange asset, as `donkey publish`
  does.
- **instance** creates the API Manager instance for that version, labelled
  with the service ID unless the declaration sets a `label`, and proxying to the
  service's `endpoint` unless it sets an `upstream`.
- **policy** adds each declared policy the instance lacks. Policies come only
  from the declaration: there are no defaults.
- **deployment** deploys the instance to the gateway and waits until the gateway
  has applied it.

What the run needs comes from the `[donkey.expose]` table in
`.donkey-kit.toml`; see [A2A agents](https://docs.donkey-kit.dev/registry/serve.md) for the keys.

The command adds what is missing and nothing else:

- A re-run changes nothing that is there; each step reports `present`.
- It never deletes, never edits a policy's configuration, and never moves an
  instance to another gateway. Something that is there but differs from the
  declaration, such as another upstream or a policy at another version, is
  reported as `differs` and left alone, and the command exits `1`.
- It never creates the environment or the gateway. A missing one is reported as
  `missing`, with where to create it, and nothing else is tried.
- A failed step is reported as `failed`, with what to do, and the steps after it
  are `skipped`. A step that did not happen is never reported as done.

`donkey preflight`, like `--dry-run`, makes only the reads and reports what
would be created as `planned`. Run it in CI before a deploy: it exits `1` when
the gateway, the environment or a connected-app scope is missing.

Both exit `0` when every step is present, created or planned; `1` when a step
is missing, differs or failed, or the declaration has an issue (nothing is
sent then); and `2` on a missing path, invalid config or missing control-plane
credentials. With `--json` both print the report (`expose_format: 1`), with
the declaration's issues when it has any. The connected-app scopes they need are in
[Connected-app scopes](https://docs.donkey-kit.dev/reference/scopes.md#for-donkey-expose).

## Next steps

- [Scan & publish](https://docs.donkey-kit.dev/registry/publish.md): the publish flow in depth, including CI pipelines.
- [Overview & reference](https://docs.donkey-kit.dev/cli.md): every global flag, exit code and JSON document.
