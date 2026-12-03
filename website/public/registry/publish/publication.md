# Publication & verify()

Status: Live. Shipped, and verified against a real governed gateway.

## The `Publication` object

The publication types are in `donkey_kit.experimental`, not `donkey_kit`, and may
change in any release. [`verify()`](#verifying-at-runtime-verify) works today for
MCP servers and A2A agents. `preview()`, `export()` and `publish_if_changed()` are
declined (#1963): they raise `NotImplementedError`, and `donkey publish` is the
publish path. Every such refusal is listed in the
[known gaps](https://docs.donkey-kit.dev/reference/unsupported-boundary.md#known-gaps).

```python
from donkey_kit.experimental import Contact, Publication, PublicationAssetType

pub = Publication(
    asset_type=PublicationAssetType.MCP_SERVER,  # MCP_SERVER | A2A_AGENT | AGENT | API
    group_id="${ANYPOINT_ORG_ID}",
    asset_id="hr-tools-mcp",
    version="1.3.0",                          # semver
    name="HR Tools",
    description="Employee lookup and leave-balance tools for HR agents.",

    # Discovery metadata
    tags=["hr", "internal", "agent-tool"],
    categories={"Domain": "People", "Lifecycle": "Production"},
    contact=Contact(team="People Platform", email="people-plat@acme.com"),

    # Type-specific descriptor — exactly one, matching asset_type
    descriptor="auto",                        # introspect the live server

    # Documentation pages, published alongside the asset
    docs=[
        ("home", "docs/exchange/overview.md"),
        ("getting-started", "docs/exchange/quickstart.md"),
    ],

    # Where it actually lives — metadata only
    endpoint="https://hr-tools.internal.acme.com/mcp",
)
```

## Not built: descriptor derivation

Declined (#1963). A `Publication` does not derive a descriptor. It names no
entrypoint, so nothing in the SDK reads a tool manifest or an A2A card from your
code for it, and the `descriptor` field has no effect. To publish a scanned MCP
server or agent, use `donkey publish`, which reads the repository (see
[Scan & publish](https://docs.donkey-kit.dev/registry/publish.md)). `donkey scan` already fails on a missing or
tautological tool description.

## Verifying at runtime: `verify()`

`Publication.verify(donkey)` is the read-only runtime check that a live MCP
server or A2A agent still matches what its version was published with. It writes nothing:
there is no runtime publish.

```python
from donkey_kit import Donkey
from donkey_kit.experimental import Publication, PublicationAssetType

pub = Publication(
    asset_type=PublicationAssetType.MCP_SERVER,
    group_id="${ANYPOINT_ORG_ID}",
    asset_id="hr-tools-mcp",
    version="1.3.0",
    name="HR Tools",
    description="Employee lookup and leave-balance tools for HR agents.",
)

async with Donkey.from_env() as donkey:
    drift = await pub.verify(donkey)                     # warns, returns the differences
    await pub.verify(donkey, raise_on_drift=True)        # raises PublicationDrift instead
```

It reads the `tools` of the version's `mcp-metadata` file from Exchange, and
lists the live server's tools through its gateway instance, with the same
governance check and credential as a [`donkey.tools`](https://docs.donkey-kit.dev/tool-access.md) binding:
an ungoverned server raises `UngovernedMcpServer` and is sent nothing. A tool
added or removed, a changed description, or a changed set of parameter names
is drift. So is a parameter whose `type` or `enum` changed, or a tool whose
`annotations` (such as `readOnlyHint` or `destructiveHint`) changed, wherever
the published tool records them. `donkey publish` records a parameter's type
only for a plain `str`, `int`, `float`, `bool`, `list` or `dict` annotation,
and records no enums or annotations, so for its assets those checks cover the
plain types only.

`verify()` checks that the catalog still describes the server. It is not an
integrity control. To catch any change to the descriptors your agent binds,
including `outputSchema` and the rest of each schema, pin them with a
[lockfile](https://docs.donkey-kit.dev/registry/lockfile.md) and bind with `discover(locked=True)`.

For an `AGENT` (or `A2A_AGENT`) publication it reads the card the version was
published with (its `a2a-v1-card` file, or the `a2a-card` of a version published
before A2A 1.0) and the card the agent serves at
`.well-known/agent-card.json` through its gateway instance, with the same
governance check and gateway credential: an ungoverned agent raises
`RegistryError` and is sent nothing, and so does one whose gateway URL is not
[`https://`](https://docs.donkey-kit.dev/registry/discovery/mcp.md#resolving-an-mcp-server). A changed card description, a changed set
of default input or output modes, a skill added or removed, or a skill whose
description changed is drift. The fields that say where and how this deployment
serves the agent are not compared: `url`, `supportedInterfaces`,
`preferredTransport`, `protocolVersion`, `version` (your code's version, not the
asset's) and the security fields (`securitySchemes`, `security`,
`securityRequirements`), which the upstream declares and the gateway enforces.

You can read the live side yourself, with the same governance check and
credential and no cache: `live_tools()` returns what the MCP server's
`tools/list` returns now, and `live_card()` the card the A2A agent serves now.
Each takes the asset version as `group_id/asset_id/version`:

```python
tools = await donkey.tools.live_tools("${ANYPOINT_ORG_ID}/hr-tools-mcp/1.3.0")
card = await donkey.tools.live_card("${ANYPOINT_ORG_ID}/hr-agent/0.1.0")
```

Both methods are **provisional**: unlike the rest of `donkey.tools`, they may
change in a minor release, with a migration note in the release notes. See
[Stability](https://docs.donkey-kit.dev/reference/api.md#stability).

By default each difference is logged at `WARNING` and returned, so a drifted
catalog is loud without taking down production traffic. With
`raise_on_drift=True` it raises `PublicationDrift`, whose message
lists every difference. `API` publications are not verified and raise
`NotImplementedError` (a [known gap](https://docs.donkey-kit.dev/reference/unsupported-boundary.md#known-gaps)).

[`donkey verify`](https://docs.donkey-kit.dev/cli/ship.md#donkey-verify) runs the same check from CI, for every MCP
server and `a2a_v1` agent in the repository.

Both read the live side at a gateway URL that discovery read from the control
plane at `base_url`, so the gateway credential follows `base_url`'s rule. If
`base_url` comes from the working directory's `.donkey-kit.toml` or
`.donkey-kit.local.toml` and isn't a regional Anypoint host, the credential is
sent only when it comes from those files too, or when `DONKEY_TRUST_PROJECT_CONFIG`
is set. Otherwise `verify()` raises `ConfigError` before anything is sent, and
`donkey verify` reports each such asset as an `error` with that message and
exits `1`. See
[Which credentials a URL receives](https://docs.donkey-kit.dev/reference/configuration.md#which-credentials-a-url-receives).

## Next steps

- [Scan & publish](https://docs.donkey-kit.dev/registry/publish.md): how a publish is planned and run.
- [CI pipelines](https://docs.donkey-kit.dev/registry/publish/ci.md): run the publish from your pipeline.
