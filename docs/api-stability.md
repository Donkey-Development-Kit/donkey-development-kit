# API stability

This page says which parts of `donkey-kit` you can depend on, and how they change.
The rules are in [ADR 0006](adr/0006-api-tiers-and-deprecation.md) and
[ADR 0020](adr/0020-provisional-members-of-stable-classes.md). The
[migration guide](../MIGRATION.md) lists every change that broke users.

## The three tiers

Every name in the package is in exactly one tier.

| Tier | What is in it | What a change looks like |
| --- | --- | --- |
| **Stable** | The names listed below. | Breaks only in a minor release (`0.N` to `0.N+1`), and only after an earlier minor release shipped the old name as a working shim that emits a `DeprecationWarning`. Patch releases never break a stable name. |
| **Provisional** | Public and documented, but not yet ruled stable (see [Open rulings](#open-rulings)). | Can change in a minor release with a migration note, without a deprecation cycle. |
| **Internal** | Any name that starts with `_`, at any depth (`_on_request`, `_transport`, `donkey_kit._testing`), and any submodule path not listed as stable or provisional. | Changes without notice. Do not import these. |

From `1.0`, a stable break waits for a major release, with the same one-release
shim.

## Stable

- **`donkey_kit.__all__`**: the names exported from the top-level package.
  A sorted `__all__` is enforced for each public module.
- **The public methods and accessors of `Donkey`**, such as `donkey.tools`,
  `donkey.registry`, `donkey.approvals` and `donkey.llm`. Members that are
  marked provisional are listed below.
- **The exception taxonomy and `classify()`.** Every class that descends from
  `DonkeyError`, with its inheritance. `classify()` maps a rejection to a type.
- **The `donkey.*` OpenTelemetry span attributes**, including the dynamic
  families (`donkey.run.*`, `donkey.publication.*`, `donkey.approval.*`,
  `donkey.policy.*`, `donkey.routing.*`, `donkey.usage.*`, `donkey.cost.*`).
  The `gen_ai.*` keys are pinned to the semantic-conventions version in
  `GEN_AI_SEMCONV_VERSION`. Changing that pin is a called-out change.
- **The `donkey` CLI commands and their flags**, including the global options
  (`--version`, `--config`, `--env`, `--json`). The `--json` documents carry
  their own format key (for example `publish_format`), which is versioned
  separately.
- **The conformance pytest plugin options.**
- **The `KNOWN_LIMITATIONS` schema.**
- **Each adapter's `__all__`** under `donkey_kit.integrations.<framework>`: the
  adapter class and its module-level factories. Each adapter has one of the
  three documented forms (see [ADR 0003](adr/0003-core-runtime.md)).

The snapshot test in `python/tests/unit/test_public_api_snapshot.py` compares
the stable names and public signatures with a committed snapshot. A PR that
changes the surface has to update that snapshot, which is how the change is
declared. `python/tests/unit/test_public_api_surface.py` checks the shape of
each `__all__`.

## Provisional

- **`donkey_kit.core.*`.** It holds transport internals that are being moved,
  so it is not frozen yet.
- **The keys inside each adapter's `connection_kwargs()`.** The shape of the
  dict is provisional. Use the keys, and expect a minor release to rename one
  with a migration note.
- **`donkey_kit.simulator` and `donkey_kit.conformance`**, outside the stable
  names above. The simulator's `simulate()` and `donkey mock` are shipped
  features, but their module surface is not frozen.
- **`donkey_kit.experimental`.** Types for surfaces still blocked on
  verification. Its docstring says they "may change in any release"
  (ADR 0006); do not rely on them.
- **`ToolLockDrift` and `A2AFacade`.** Provisional root exports, an exception to
  the stable-root rule (ADR 0024, ADR 0022).
- **`donkey new agent`, `donkey new mcp` (#2194) and the projects they write.**
  The commands' names, options,
  exit codes and `--json` document (`new_format` 1) are shipped but not frozen,
  and neither are the starter files' contents: a release may change them with a
  migration note. The generated project's own declarations are not a
  compatibility promise. If project-level commands accumulate, they may move to
  a `project` group, with `donkey new agent` kept as a documented alias. The MCP
  starter's `mcp>=2.0` floor is the generated project's, not the SDK's: the
  `[mcp]` extra keeps its own floor (ADR 0042).
- **Provisional members of stable classes.** A public member of a stable class is provisional when its docstring says `Provisional (ADR 0020)` and the
  snapshot test lists it in `PROVISIONAL_MEMBERS`
  (`python/tests/unit/test_public_api_snapshot.py`). That list is the source
  of truth for which members are provisional.

## Deprecation

A stable name that is going away follows this sequence:

1. The release `0.N` ships the replacement and keeps the old name as a shim.
   The shim emits a `DeprecationWarning` that names the replacement and the
   release that removes the old name.
2. The release `0.N+1` may remove the old name. Its migration guide entry
   says what to change.

The shared helper that would build that message is not implemented yet. Each
shim writes its own `DeprecationWarning`, and today none of them names the
removal release (ADR 0006 rule 3, still open under #236). Deprecations
already shipped under this rule:

- `Donkey.run_context()`, and `donkey_kit.core.run_context()`. Use
  `donkey.run(id=...)`.
- The `donkey_kit.registry.governance` alias. Use `donkey_kit.registry`.
- `donkey_kit.simulator.scenarios.Scenario`. Use `FaultScenario`.
- The conformance `--agent` option. Use `--donkey-agent`.
- The `donkey_kit.<name>` spelling of the names that moved to
  `donkey_kit.experimental` (#730), and the `donkey_kit.experimental.<name>`
  spelling of the ones that moved back up in 0.2.0 (#1425).

Removals that shipped without a shim before this policy are listed in
[MIGRATION.md](../MIGRATION.md) under their release.

A change to the tiers or to this policy needs an ADR
([`docs/adr/README.md`](adr/README.md)).

## Open rulings

These are public and documented, but this page does not place them yet. Until
a ruling lands they are treated as provisional.

- **`DonkeyConfig` field names and the `DONKEY_*` environment variables.** The
  top-level `DonkeyConfig` object is stable. Its field names and the variables
  that set them are not yet ruled on.
- **`donkey_kit.registry` and `donkey_kit.tools` submodule paths.** They are
  used in the docs, but only the top-level names above are listed as stable.

## Where the rules are enforced

| Rule | Enforced by |
| --- | --- |
| Sorted `__all__`, public signatures importable from `donkey_kit` | `python/tests/unit/test_public_api_surface.py`, ruff `RUF022` and `SLF001` |
| The stable surface does not change unannounced | `python/tests/unit/test_public_api_snapshot.py` |
| Breaking changes are listed with a migration | [MIGRATION.md](../MIGRATION.md), and the GitHub Release `## Breaking changes` section ([`docs/releasing.md`](releasing.md)) |
