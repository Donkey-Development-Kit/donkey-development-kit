# CLI Architecture

Maintainer-facing explanation of the shipped `donkey` CLI, reviewed against
`27d7e6a25d3c79052ee1b013a5dfb3915d488c2a` on 2026-11-14. The `donkey new agent`
(#2184) and `donkey new mcp` (#2194) material postdates that baseline and was
added afterwards, not re-reviewed against it. This is not a new
architecture invariant or a claim that milestone 28 has shipped. The
[consumer CLI reference](https://docs.donkey-kit.dev/cli) explains usage;
[CLI design guidance](cli-design.md) explains the review and testing bar.
Implementation plans and unresolved decisions belong in
[milestone 28](https://github.com/Donkey-Development-Kit/donkey-development-kit/milestone/28),
not this file. Scope follows BG §1.9, BG §2.5 and BG §2.9.

## Entry Point And Layers

The console script in `python/pyproject.toml` is
`donkey = "donkey_kit.cli:main"`. `cli/__init__.py` imports `_app` first, then
imports command modules for their registration side effects. `_app.app` is the
single Typer application; `expose.py` registers both `expose` and `preflight`.
This is eager command registration, not dynamic plugin discovery.

**Command execution boundaries**

```mermaid
flowchart TD
    Entry[donkey console script] --> App[Typer parsing and command dispatch]
    App --> Local[init, new, scan and scaffold]
    App --> Plans[publish and exposure planning]
    App --> Runtime[doctor and local runtime commands]
    Local --> Config[core config and static registry scan]
    Plans --> Offline[publish dry-run: offline]
    Plans --> Reads[verify and preflight: remote reads]
    Plans --> Writes[publish and expose: remote writes]
```

`cli` is the highest package layer and may call the SDK's lower layers. No
library module may import it back. Typer and Rich belong to `[cli]`, never the
base SDK import path. Import-linter enforces that no library module imports
`donkey_kit.cli` in two ways: the `layers` contract puts `cli` on top of every
other package (it is `exhaustive`, so `a2a` is covered too), and a `forbidden`
contract names the library layers one by one. It also explicitly forbids `core`
from importing Typer or Rich. It does not prohibit
every other library layer from importing those dependencies directly; keeping
terminal concerns out of those layers is also a review responsibility. The
existing contracts are documented in
[the package architecture](../ARCHITECTURE.md#layered-architecture).

Command functions own arguments, stream rendering and exit statuses. Domain
models and validation remain in `core` and `registry`: no Typer contexts or
terminal formatting should enter those layers. Reuse a small helper when
behavior genuinely repeats; a command bus, plugin system or new generic
service layer is not required by onboarding.

## Module Responsibilities

Paths below are relative to `python/src/donkey_kit/`.

| Module and symbol | Responsibility |
| --- | --- |
| `cli/_app.py`: `app`, `_global`, `main` | Registration, global options, version output and a final `DonkeyError` boundary. |
| `cli/_common.py`: `document`, `print_issues`, `ci_source` | Publication document adaptation, issue rendering and optional CI attribution. Not a universal output schema. |
| `cli/init.py`: `init`, `_render_toml`, `_checked` | Resolve connection configuration, render an explicit non-secret allowlist (auth mode included) into escaped project TOML, refuse credential-bearing URLs, and validate the complete candidate before writing. |
| `cli/_files.py`: `check_destination`, `create_new`, `replace` | CLI-only destination policy and staged publication for generated files: no symlink/directory/secret-holder targets, no-clobber creation, mode-preserving same-directory replace. |
| `cli/scan.py`: `scan` | Render `registry.scan.scan` results without executing application code. |
| `registry/scan.py`: `scan`, `ScanResult` | AST discovery with lexical receiver resolution, literal argument validation and project service metadata. `local_overlay=False` reads the project file alone. |
| `cli/scaffold.py`: `scaffold` | Write `registry.scaffold.build_scaffold`'s candidates through `cli/_files.py`, or render them as a TOML preview, a summary and versioned JSON. |
| `registry/scaffold.py`: `build_scaffold`, `Scaffold` | Overlay-free candidate declaration tables for scanned services, with commented placeholders for deployment facts; `Scaffold.apply` appends them to the project text and proves the result parses to the old tables plus the new. |
| `cli/new.py`: `new_app`, `agent`, `mcp`, `NEW_FORMAT` | `donkey new agent` (#2184, epic #2183) and `donkey new mcp` (#2194): validate NAME (and, for `agent`, the framework), render a starter (`cli/_starter.py`: `_templates/agent/<extra>/` or `_templates/mcp/`), write it through `cli/_files.py` (every destination checked before the first write), then call `build_scaffold` on the new folder and write its tables with `scaffold`'s own writer and summary. Both commands share that write-and-report path, so their refusals, exit codes and `--json` document are the same; only `agent`'s document has a `framework` key. |
| `cli/_starter.py`: `render`, `frameworks`, `validate_name`, `template_root` | Locate and render the packaged templates (#2185). `string.Template` over three tokens (`$project_name`, `$donkey_kit_version`, `$framework`); a token outside the set is a `TemplateError`. The framework set is the template directories restricted to conformance-tested `ADAPTERS` extras. No framework import. |
| `cli/_templates/agent/<extra>/` | Package data, one directory per framework extra: `agent.py`, `test_agent.py`, `pyproject.toml`, `.donkey-kit.toml` (a stub; `build_scaffold` appends the declaration tables), `.gitignore`, `README.md`. Real, valid files with default values, excluded from mypy, ruff, vulture and coverage, and checked by `scripts/check_starter_templates.py` instead. |
| `registry/readiness.py`: `assess`, `Readiness` | Offline, overlay-free readiness per workflow: scan validity, publication and per-service exposure status, with missing values named by table and key. |
| `registry/remedy.py`: `scaffold_command`, `set_argument`, `table_name` | One wording for a missing declaration (#1750): the table header and an executable, shell-quoted `donkey scaffold [--expose] [--set ...] [PATH]` command. Planners add the command only when the responsible table is absent. |
| `core/toml_text.py`: `basic_string`, `key`, `comment` | Hand-written TOML text for generated files; callers parse the result back. |
| `registry/publish_plan.py`: `plan_publication`, `PublishPlan` | Offline publication validation and deterministic asset planning. |
| `registry/expose_plan.py`: `plan_exposure`, `ExposePlan` | Validate and select one service for exposure through an existing gateway. |
| `cli/publish.py`: `publish`, `_publish` | Plan first, then execute publication through a `Runtime` only for a live run. |
| `cli/verify.py`: `verify` | Compare published assets with their live service, using existing verification APIs. |
| `cli/expose.py`: `_run`, `_expose` | Shared exposure/preflight path; read-only or additive live execution. |
| `cli/doctor.py`: `doctor`, `_probe_checks` | A real governed LLM probe and evidence-based diagnostic checks. |
| `cli/mock.py`, `cli/dev.py`, `cli/test.py` | Simulator, A2A local development and pytest front ends; these are not static scanning. |

Async command operations are bridged with `asyncio.run`; the command helpers
that own a `Runtime` close it in `finally`. Optional framework/server/test
dependencies must remain deferred until execution, so command help is available
without those extras. `dev` and `test` intentionally load user targets; the
static scanner does not.

## Configuration And Paths

`DonkeyConfig.resolve` owns per-field precedence: explicit overrides,
environment variables, project-local overlay, project file, user file, defaults.
It also owns endpoint provenance and credential trust. A renderer must not
duplicate these rules or bypass them by reconstructing a runtime configuration.

Current global options go **before** the command. `--config` selects the output
for `init` (never read as its input), but the input project file for `doctor`. Other commands reject it.
`--env` applies globally only to `init`; exposure commands have their own local
`--env`. `--json` is global, and several commands also accept it locally.
`--version` is eager plain-text output, not a JSON document.

Current `init` resolves from the working directory via `DonkeyConfig.from_env()`:
the `--config` destination does not select its input. It returns successfully
without resolving configuration or changing an existing file unless `--force`
requests regeneration.
Regeneration replaces the entire document, including any unrelated declarations;
it is not a merge, and `init` names the dropped tables on stderr. Since #1746 the
write is staged in the destination directory and published by `os.link`
(creation: a file that appears meanwhile is never clobbered) or `os.replace`
(regeneration: atomic for readers, last writer wins against a concurrent editor).
The final destination component may not be a symlink, a directory or a
secret-holder name, with or without `--force`; ancestor symlinks are allowed.

For scan/publication/exposure, PATH is a directory or a single Python file.
Current declaration readers load `.donkey-kit.toml` at that root or file's
parent, then merge the adjacent `.donkey-kit.local.toml` over it key by key.
They do not read user-wide declaration tables. Publication always separately
resolves connection config, even for `--dry-run`, using the working directory's
project config when the scanned project file is absent. Environment variables
and user config also participate, and the resolved `org_id` supplies the plan's
default group ID. The same source tree can therefore produce different offline
plans in different shells; offline does not mean context-free. This is not the
declaration merge. These distinctions must be made
explicit before adding scaffold output selection: a non-default scan root must
not silently acquire the working directory's declarations, and an overlay-free
scaffold must not reuse the current merged readers without separating inputs.
`scaffold` keeps that separation: it calls `scan(..., local_overlay=False)` and
parses only the root's project file itself, resolves no connection config, and
reads no environment variable or user file.

## Side Effects And Readiness

| Command | Network | Writes or executes |
| --- | --- | --- |
| `init` | No | Creates missing destination parent directories and writes a connection config file; resolves existing config sources only on the write path. An existing target without `--force` returns before resolution; an unsafe destination is refused first. |
| `new agent`, `new mcp` | No | Creates `PATH/NAME` and the starter's files through `cli/_files.py` (no symlink, directory or secret-holder destination, no-clobber creation, a non-empty target refused unless `--force`, which replaces files the starter provides and deletes nothing), then appends the declaration tables to its `.donkey-kit.toml`. Reads no credential, resolves no connection config and never imports the target framework or the MCP SDK. |
| `scan` | No | No writes; AST parsing and declaration reads only. |
| `scaffold --dry-run` | No | No writes; AST parsing and a project-file read only. |
| `scaffold` | No | Creates the scanned root's `.donkey-kit.toml` or appends missing tables to it, through `cli/_files.py`: no symlink or secret destination, no-clobber creation, and a refusal if the file changed while the write was staged. Never touches the local overlay. |
| `publish --dry-run` | No | No writes; offline publication plan. |
| `publish` | Yes | Publishes assets and associated metadata. |
| `verify` | Yes | Remote reads and service comparisons. |
| `preflight`, `expose --dry-run` | Yes | Remote reads; neither means offline. |
| `expose` | Yes | Additive publication, API instance/policy/deployment operations under ADR 0015. |
| `doctor` | Yes | A real model request, potentially consuming tokens or budget. |
| `mock`, `dev` | Local listener | Starts a server; `dev` executes an imported application target. |
| `test` | Depends on test selection | Executes pytest and the user's selected test/agent code. |

Valid TOML, a clean static scan, a complete publication declaration, and a
reachable or governed service are different facts. An MCP server may scan
cleanly without a transport. Agent publication can legitimately use protocol
`other`; A2A verification/exposure needs its more specific declarations.
Readiness must respect the selected workflow instead of inventing one universal
required-field list. Unknown or untested facts must stay unknown.

`scaffold` proposes offline candidates from the scanner (#1747) and appends
them to the project file (#1748). The append is text-only, so no TOML writer
dependency is needed and the authored bytes survive. A representation it cannot
extend safely, such as an inline table, is refused rather than normalized.
Its summary ends with workflow-scoped readiness (#1749,
`registry/readiness.py`): scan validity, project-wide publication readiness
and per-service exposure readiness, each a separate status. It reuses
`plan_publication` and `plan_exposure` with `local_overlay=False` instead of
restating their rules, so it reads the same committed file as the candidates
and never the overlay, environment or connection config. A group ID the
resolved `org_id` could supply is therefore a non-required note, and live
state is always `not-checked`. The consumer walkthrough and the sibling
published-package acceptance suite (#1751) cover the installed journey from
`init` to `publish --dry-run`.

`scaffold --set TABLE.KEY=VALUE` (#1750) turns a placeholder of a proposed
table into an active key. It is not an editor: it fills only keys in
`CandidateTable.unresolved`, refuses a table the project file already has, a
secret-looking key (`looks_like_credential_param`) and anything not proposed,
and validates values with the planners' own rules (`_SEMVER`,
`MCP_TRANSPORTS`, `AGENT_PROTOCOLS`, `scan._endpoint_problem`). `InvalidSet`
names the table and key, never the value, and the CLI exits 2 before writing.
Because the filled values change what planners read, the CLI assesses
readiness again after a write that used `--set`.

Missing-declaration messages from scan, publish, verify, preflight and expose
name the exact table and key; when the table is absent they append one
`registry/remedy.py` command carrying a `--set` for every key that table
still lacks, since a second scaffold run would not touch the table once it
exists. Other failures carry no scaffold advice. Endpoint and provider URLs
are checked for credentials (`core/endpoints.url_credential_problem`) before
any other rule that would quote them.

`new agent` (#2184) reuses `scaffold` rather than add a second declaration
generator. The starter's `.donkey-kit.toml` is a non-secret stub (application
name, no connection values); `new` then runs `build_scaffold` on the folder it
just wrote and applies the result with `cli/scaffold.py`'s writer, so the agent
and tool tables are the ones `donkey scaffold` would propose for that code, and
`donkey scan` finding exactly one agent and one tool is true by construction.
Its summary is the same offline readiness: version and endpoint placeholders
stay unfilled and the README points to `donkey scaffold --set`. `scaffold`'s own
behavior, output and exit codes are unchanged. `new` is the only command whose
input is no existing code, so the writer's refusals run on a target the command
itself is about to create: the whole file set is checked before the first write.

A starter is only useful while it keeps running, so the same files are checked
as code. `scripts/check_starter_templates.py <extra>` (the `starter-templates`
nox session and `ci.yml` job, path-filtered, one leg per extra, #2189)
generates the project into a temporary directory and fails unless the written
tree equals an independent render of the template, ruff and `mypy --strict`
pass on it, its own pytest passes, `donkey test --agent agent:build` passes,
the handler imports and `donkey scan` reports one agent and one tool, with the
environment stripped of credentials. The nightly `starter-templates` job runs
the same script on a fresh resolve and at the declared floors (#2190).
`tests/unit/test_adapter_roster.py` ties the template directories to the
conformance-tested adapters, with `_NO_STARTER_YET` recording each exemption.
`check_starter_templates.py mcp` (the `mcp-starter-template` session and job,
#2194) checks the MCP server starter the same way, with `[cli]` and the
starter's own `mcp>=2.0` floor installed. It requires the tree, ruff,
`mypy --strict`, the project's own tests (an in-memory `list_tools` and
`call_tool`), a scan of no agent and one tool on the one MCP server,
`derive_descriptor("server:server", mode="auto:live")` listing the tool, and,
once the placeholders are filled, `donkey scaffold --expose` reporting it ready
to expose. That is the offline half of `donkey expose --dry-run`, whose plan
against a fake control plane `tests/unit/test_cli_expose.py` pins. The nightly
`mcp-starter-template` job adds `--floors`, which requires `mcp` at exactly
2.0.

`doctor` confirms only what a typed refusal proves (#1749):
`ModelNotRoutable` and `UpstreamModelError` fail the model, a
`PolicyViolation` stays INFO (exit 0) and names the model as routed only from
the `x-llm-proxy-llm-provider` header, and any other error fails a `probe` line
with credentials and model not confirmed.

## Output And Failure Contracts

Commands already have distinct machine contracts: `scan_format`,
`scaffold_format`, `new_format`, `plan_format`, `publish_format`,
`verify_format` and `expose_format`, currently version 1. `new --json` prints one
document (`project`, `framework`, `files`, `forced` and the nested `scaffold`
result); the summary and the next command go to stderr.
`init` and `doctor` do not carry those format keys. Do not silently wrap all
existing documents in a new envelope.

Declaration failures generally produce the command's JSON document and exit 1.
`scan` and `scaffold` use exit 2 for a missing path; malformed declarations
are scan issues with exit 1, as is a refused `scaffold` write (a
`scaffold-refused` issue in the document), and `scaffold`'s unfilled
placeholders exit 0; a refused `--set` exits 2. Publication/verification/exposure commands use exit 2 for missing
paths or invalid connection config, without a document. A config file that
cannot be read, is not UTF-8 or is not valid TOML is a `ConfigError` from
`core/config._read_table` (#1750) that names the file and shows no bytes, so it
takes that exit-2 path instead of a traceback. Named exceptions are
`doctor`, which exits 1 on config failures, and `init`, whose command body has
no exit-2 path: write failures and refused destinations or values exit 1 to stderr without a JSON document, and escaping `DonkeyError` is handled by
`main`. Parser/global-option usage errors may still exit 2 before those command
bodies run. The precise command contract wins over a proposed global rule.
`test` forwards pytest's exit status. `_app.main` handles otherwise
escaping `DonkeyError` as stderr plus exit 1, not a universal JSON error handler.

`new agent` and `new mcp` exit 2 for a usage error (an invalid NAME, a
framework with no starter, a missing option) and 1 for a refusal (an unsafe or non-empty target, a
write conflict), with nothing on stdout in either case. A starter whose
scaffold reports issues also exits 1, but it was written, so `--json` still
prints its document.

The 2026-11-14 review found gaps, not new supported behavior: `init` string
escaping and destination protection (closed by #1746, which also refuses
credential-bearing URLs in what `init` writes), credential-bearing public URLs
elsewhere, decoding errors escaping config handling, static scanner ambiguity, and `doctor`'s
false-green fallback. Issues #1746 through #1750 remediated them, each with
regression tests; #1751 repeats the credential, invalid UTF-8 and invalid TOML
cases against the published package. Other cases still need their own
tests: passing unrelated tests does not establish that they are safe.

## Maintaining This Map

Update this explanation when registration, paths, dependency boundaries,
workflow effects or output contracts change. CLI changes should explicitly
review this map alongside the consumer docs to prevent the dated baseline from
silently drifting. Update consumer examples in `website/content/cli/` by
hand, and regenerate only its `cli-reference` command-reference region with
`python/scripts/generate_docs.py`. Published-surface changes also
need the sibling acceptance harness; contributor docs are not a substitute.

Changing an invariant, dependency policy or import-linter contract requires a
new [ADR](adr/README.md). Describing the current design and documenting
issue-owned improvements changes none of those contracts.
