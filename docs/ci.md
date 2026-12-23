# CI/CD: how the workflows are organised and the rules they follow

This page is the map of the repository's GitHub Actions setup: what each
workflow is for, which signal it is meant to give, and the conventions every
workflow change should follow. It is the design reference for the CI/CD epic
(#711). Each convention below is marked **in place** or **target**, and a
target links the issue that delivers it. When that issue lands, update the
convention's status here in the same PR.

For the commands to run before opening a PR, see the
[pre-PR gate in `CONTRIBUTING.md`](../CONTRIBUTING.md#the-pre-pr-gate). For how
a release reaches PyPI, see [`releasing.md`](releasing.md). For the dependency
policy behind the locks and the nightly run, see
[ADR 0007](adr/0007-dependency-policy.md). For how new releases are aged
before we take them and which bot PRs merge themselves, see
[`dependency-updates.md`](dependency-updates.md).

<!-- toc -->
**Contents**

- [The signals](#the-signals)
  - [ci.yml: the PR gate](#ciyml-the-pr-gate)
  - [nightly-matrix.yml: the canary](#nightly-matrixyml-the-canary)
  - [lock-refresh.yml: the lock bump](#lock-refreshyml-the-lock-bump)
  - [framework-release-watch.yml: one release at a time](#framework-release-watchyml-one-release-at-a-time)
  - [live-contract-check.yml: the gateway contract](#live-contract-checkyml-the-gateway-contract)
  - [rerun-unstarted-jobs.yml: jobs that never got a runner](#rerun-unstarted-jobsyml-jobs-that-never-got-a-runner)
- [Scenario maps](#scenario-maps)
  - [Feature or fix (normal path)](#feature-or-fix-normal-path)
  - [Hotfix (into main, then back to develop)](#hotfix-into-main-then-back-to-develop)
  - [Error scenarios and recovery](#error-scenarios-and-recovery)
- [Conventions](#conventions)
  - [1. PR CI resolves from a lock; the nightly run resolves fresh. In place (#982)](#1-pr-ci-resolves-from-a-lock-the-nightly-run-resolves-fresh-in-place-982)
  - [2. One required status check: ci-ok. In place (#755)](#2-one-required-status-check-ci-ok-in-place-755)
  - [3. CI runs on develop, not just on PRs. In place (#755)](#3-ci-runs-on-develop-not-just-on-prs-in-place-755)
  - [4. Every scheduled workflow alerts on failure. Partly in place](#4-every-scheduled-workflow-alerts-on-failure-partly-in-place)
  - [5. One task runner mirrors CI. In place (#765)](#5-one-task-runner-mirrors-ci-in-place-765)
  - [6. Jobs are bounded and superseded runs are cancelled. In place (#761)](#6-jobs-are-bounded-and-superseded-runs-are-cancelled-in-place-761)
  - [7. Least-privilege workflows. Partly in place (#757, #771)](#7-least-privilege-workflows-partly-in-place-757-771)
  - [8. The site is built on PRs, on a supported Node. In place (#759)](#8-the-site-is-built-on-prs-on-a-supported-node-in-place-759)
  - [9. Release gates are code, not prose. Target (#767)](#9-release-gates-are-code-not-prose-target-767)
  - [10. Workflow names follow one style. In place (#1009)](#10-workflow-names-follow-one-style-in-place-1009)
- [Changing a workflow](#changing-a-workflow)
<!-- tocstop -->

## The signals

Each workflow answers exactly one question. Mixing two signals in one job makes
a red run ambiguous, so a workflow that starts answering a second question
should be split.

| Question | Answered by | When it runs |
| --- | --- | --- |
| Did this change break something? | `ci.yml` (PR-gating jobs, resolving from the committed lock) | Every PR; pushes to `main` and `develop` |
| Did an upstream release break us? | `nightly-matrix.yml`, plus the fresh-resolve jobs in `ci.yml` (`all-extra-resolves`, `anthropic-stacks`, `adk-stacks`) | Daily 06:00 UTC; every PR for the `ci.yml` jobs |
| Can the lock move to the newest releases? | `lock-refresh.yml` (opens a full bump PR and a smaller auto PR; their CI answers) | After each green nightly on `develop`; manual |
| Which new framework release breaks which adapter? | `framework-release-watch.yml` (one `framework-release` issue per release ahead of the lock) | Daily 05:30 UTC; manual, optionally for one package or a replay of one past release; a dry run on PRs that change it |
| Did the live gateway's contract drift? | `live-contract-check.yml` (the `openai-model-routing` proxy only) | Mondays 07:00 UTC |
| Did a dependency-bot PR stay open too long? | `stale-bot-prs.yml` (one `stale-bot-pr` tracking issue, listing each stuck PR and its likely cause, #1951) | Mondays 08:00 UTC; manual |
| Is a team issue still waiting for its standards rating? | `unrated-standards.yml` (lists each open `standards/needs-rating` issue older than two days in the job summary, read-only, #2078) | Daily 09:00 UTC; manual |
| Did a `CI` job fail only because no runner came for it? | `rerun-unstarted-jobs.yml` (reruns that run, at most three times, #1966) | After every failed `CI` run |
| How does the public repo score on OpenSSF Scorecard (branch protection, token permissions, pinning, dependency updates)? | `scorecard.yml` (SARIF to the Security tab, category `scorecard`; a signal, not in `ci-ok`; failure opens a `scorecard-failure` issue, #2093) | Tuesdays 04:43 UTC; pushes to `develop`; manual |
| Did a secret get committed? | `secret-scan.yml` (gitleaks over the full history) | Every PR; pushes to `main` and `develop` |
| Does the SDK's Python or the website's JS/TS carry a code-scanning finding? | `codeql.yml` (CodeQL, `python` and `javascript-typescript`; alerts in the Security tab; advisory, not in `ci-ok` until a clean baseline, #2089) | Every PR; pushes to `main` and `develop`; Mondays 05:17 UTC |
| Is the published site current? | `docs.yml` (build and deploy to GitHub Pages) | Pushes to `main` under `website/**`; every 6 hours; manual |
| Is the artifact fit to publish? | `publish-testpypi.yml`, `publish-pypi.yml` | Manual dispatch on `develop` / a published GitHub Release |
| Does a version tag get a draft GitHub Release with its SBOM attached, before anyone publishes it? | `release-draft.yml` (the release gates, then a draft Release carrying the CycloneDX SBOM; never uploads to an index and never publishes, #2122) | A pushed `v*` tag |
| Does the PR carry its issue's labels? | `pr-labels.yml` | PR events (`pull_request_target`) |
| Did the PR answer "ADR needed?" where it must? | `adr-reminder.yml` (advisory: a warning, never a failure, not in `ci-ok`) | PRs that change `ARCHITECTURE.md`, `docs/dependency-updates.md`, `.github/renovate.json5`, `.github/dependabot.yml` or `python/pyproject.toml` |
| Did an SDK surface change without its website page? | `docs-sync-reminder.yml` (advisory: annotates the PR with each surface whose code changed without its mapped `website/content/` page; never fails, not in `ci-ok`, #797) | PRs that change `python/src/donkey_kit/**`, `docs/verified-apis.md`, `docs/unsupported-boundary.md` or `README.md` |
| Does a new issue meet the team's standards? | `issue-standards.yml` (advisory: one sticky "DDK standards check" comment, never closes or edits an issue, not in `ci-ok`, #2022) | Issues opened, edited or reopened by a person |
| Can a Dependabot security PR merge itself? | `dependabot-security-merge.yml` (arms squash auto-merge only on a website npm lock bump that is a patch or stable minor into `develop`, and disarms it when the PR stops qualifying; the merge still waits for `ci-ok`, ADR 0040, #2083) | Dependabot PRs into `develop` (`pull_request_target`) |

### `ci.yml`: the PR gate

The jobs, grouped by what they protect:

- **Layering and packaging.** `base-only` installs the base package plus the
  dev group and runs `tests/unit`, including the library's blocked-import
  checks. CLI test tooling may bring its own optional dependencies. The built
  wheel is then installed without extras or dev tooling in a clean environment,
  where the no-Pydantic dependency check and packaged-fixture checks run (#1708).
  `all-extra-resolves` dry-runs `pip install ".[all]"` on every supported
  Python (#697). `new-dependencies` checks that any direct dependency new to
  the PR exists on PyPI (#936). `commit-identities` fails a PR whose commits
  carry a placeholder git identity such as `x <x@x>` (#1048). `video-sync`
  fails a PR that changes code a published gallery video shows until the PR
  also carries that video's refreshed entry in `website/public/videos.json`.
  A video's map entry may list the code it shows (`code` globs), so code its page
  describes but it does not show leaves it alone (#2231). A `symbols` map narrows a
  matched file to the top-level names the video shows, so an edit to another
  definition in it leaves the video alone (#2407).
- **Static checks.** `typecheck-and-lint` runs `mypy`, `ruff check`,
  `lint-imports`, the verification-claim and doc-link checkers, the fixture
  scrub check and `vulture`.
- **Behaviour.** `test` is the Python 3.10–3.14 matrix and includes the
  `local_gateway` suite. `openai-1x` runs the same suites with `openai<2`, the
  1.x range the `llm` extra's floor allows (#769). `adapter-contract` runs one leg per `ADAPTERS` extra
  with its real framework installed (#742). The framework-specific jobs
  (`anthropic-stacks`, `adk-stacks`, `agent-framework-middleware`,
  `llamaindex-transport`, `agents-strands-last-call`) cover tests that only
  mean something with that framework present. `starter-templates` runs one leg
  per `donkey new agent` starter (LangGraph, the OpenAI Agents SDK, Google ADK,
  Strands Agents, Microsoft Agent Framework, LlamaIndex, the Anthropic SDK, #2189): it installs the extra at its own lock
  (`constraints/starter-templates-<extra>-py3.12.txt`), generates the project
  into a temporary directory and runs `scripts/check_starter_templates.py`,
  which fails unless the written tree equals the template, ruff and
  `mypy --strict` pass on it, its tests and `donkey test --agent agent:build`
  pass offline and `donkey scan` finds one agent and one tool. A scope step
  skips the legs unless the PR touches the adapters, the simulator, the
  conformance kit, the registry, the CLI files a starter uses, the templates, a
  lock, `pyproject.toml` or the workflow itself, and `ci-ok` counts the skip as
  a pass. `tests/unit/test_noxfile.py` and `test_adapter_roster.py` fail when the
  legs and the shipped starters drift apart. `mcp-starter-template` does the
  same for the `donkey new mcp` server starter (#2194): it installs `[cli]` and
  the starter's own `mcp>=2.0` floor at
  `constraints/mcp-starter-template-py3.12.txt` and runs
  `check_starter_templates.py mcp`, which also requires the SDK's descriptor
  introspection to list the tool and `donkey scaffold --expose` to report it
  ready once its placeholders are filled.
- **Promises made in the docs.** `benchmark` enforces a fixed latency budget for
  the transport, `classify()`, budget parsing and the span (BG §1.6, #234), against the
  local simulator, prints the numbers on the job summary, and trends them across runs. `quickstart`, `langgraph-demo`,
  `openai-agents-demo`, `adk-demo`, `strands-demo`, `agent-framework-demo`, `anthropic-demo` and `llamaindex-demo` run the documented examples against the local simulator. `docs-llms-drift`
  regenerates `llms.txt` and fails on any diff. `docs-site` builds the site
  and checks its internal links and anchors (#759). `action-self-test` dry-runs
  the scan-and-publish action from the checkout on Linux, macOS and Windows
  (#219). Its scope is decided first, by `action-self-test-scope`, one step on
  one ubuntu runner: when a PR leaves `action/**`, `python/src/**`,
  `python/pyproject.toml` and `ci.yml` alone, `action-self-test` is skipped
  whole, so no macOS or Windows runner is requested and `ci-ok` counts the
  skip as a pass (#1930). A step-level test, as `docs-site` uses (convention
  8), still made every cell wait for a runner, and a macOS cell that never got
  one failed `ci-ok` (#1442). Pushes to `main` and `develop` always run it.
- **Supply chain.** `pip-audit` audits a fresh resolve of the base install
  and of `.[all]` for known vulnerabilities, blocking (#757).
  `dependency-review` flags a PR that adds a vulnerable dependency or one
  under a GPL/AGPL licence, and runs on PRs only. `workflow-lint` runs
  actionlint and zizmor over `.github/`, and zizmor over `action/` (convention 7).
- **The gate itself.** `ci-ok` needs every other job and fails unless each one
  succeeded or was skipped. It is the one required status check (convention 2).

### `nightly-matrix.yml`: the canary

The nightly run resolves fresh against the newest upstream releases, with no
constraints (ADR 0007 rule 4). `matrix` re-verifies the conformance-tested
adapters (LangGraph, the OpenAI Agents SDK, Google ADK, Strands Agents, Microsoft Agent Framework, the Anthropic SDK, LlamaIndex) against the [`verified-apis.md` §8](verified-apis.md) signatures, and `framework-legs` runs every
`ADAPTERS` entry (#748). `lowest-direct` installs base, the framework-free
extras and each framework extra at their declared floors (`uv pip install
--resolution lowest-direct`, Python 3.10), runs their suites, and fails a leg
whose installed versions are not its declared floors
(`scripts/check_floors.py`, ADR 0007 rule 1). `co-installability` re-resolves
every framework extra pair and fails when `docs/co-installability.md` no longer
matches (#769). `starter-templates` runs the same starter check as the PR job
twice per starter, on a fresh resolve (Python 3.12) and at the extra's floors
(`uv --resolution lowest-direct`, Python 3.10, then `check_floors.py`), so an
upstream release or a floor that breaks a generated project fails here before a
user finds it (#2190). `mcp-starter-template` does the same for the MCP server
starter, and its floors leg requires `mcp` at exactly 2.0 (ADR 0042).
`pip-audit` repeats the PR job's vulnerability audit, so an
advisory published between PRs still reaches a human (#757). A live proxy
round-trip is available only through
`workflow_dispatch` with `live: true`. A red nightly is an upstream signal: fix
it by adapting the code or by moving the lock, never by adding a ceiling
(`§8.4`; the one compile-only exception is ADR 0039). Any failed run, scheduled or manual, opens one issue labelled
`nightly-failure`, or comments on it if it is already open (#755). Close that
issue once the nightly is green again.

### `lock-refresh.yml`: the lock bump

After every green nightly on `develop`, and on manual dispatch, this workflow
reruns `python scripts/compile_constraints.py` on `develop` (#763,
[ADR 0011](adr/0011-nightly-lock-refresh-pr.md)). The script also moves the
ruff-pre-commit `rev:` and the lint-imports hook's `import-linter` pin in
`.pre-commit-config.yaml` to the new typecheck-and-lint lock, so a ruff release
doesn't fail `tests/unit/test_noxfile.py` on the bump PR (#1206). When any file under
`python/constraints/` changed, it regenerates the docs that restate the lock
(`python scripts/generate_docs.py`, which writes the
[framework version pages](framework-support.md), #1068) and the site's llms
outputs, force-pushes the result and opens a PR to `develop`, or updates the
body of the one already open. It does this in two lanes, one matrix leg each
(#1941, [ADR 0031](adr/0031-lock-refresh-two-lanes.md)): the full refresh on
`bot/lock-refresh` (the manual lane), and a smaller one on
`bot/lock-refresh-auto` (the auto lane). Merge the manual PR once its CI is
green. The auto PR merges itself when auto-merge is armed (below). A red bump PR is an upstream
change the lock can't take yet: fix the code, or leave the PR open until the
next refresh replaces it. Never add a ceiling (`§8.4`), except the compile-only cap ADR 0039 allows. The branch belongs to
the workflow, so don't push to it by hand. A failed run opens or updates one
issue labelled `lock-refresh-failure`.

**The job that runs the new lock holds no write token (#1979).** Each lane is
two jobs. `resolve` compiles the lock, installs it, regenerates the docs and
writes the result as a patch artifact. It has `contents: read`, no secret and
no persisted credentials. `publish` checks out `develop`, installs nothing,
and runs only `python scripts/apply_lock_refresh.py`, which applies the patch
only when it edits text in `python/constraints/*.txt`, `.pre-commit-config.yaml`
and the `.md`, `.mdx` and `.txt` pages the refresh regenerates. It refuses
binary hunks, mode changes, symlinks, other paths and a lock that no longer
parses. A patch built on an older `develop` tip is dropped, and the next run
rebuilds it. Only after that does `publish` mint the lock bot token, commit,
push and open the PR. The classifier then checks the regenerated files by
their content, not their path: `.pre-commit-config.yaml` must equal the
ruff and import-linter sync of the new lint lock, and a regenerated page may
change only version numbers, each to a version some lock pin moved to.
Anything else makes the auto PR wait for a maintainer.

The script refuses a refresh that moves any pin backwards (#1880). `uv` backtracks
to older releases when a new one can't resolve, for instance when a framework caps
a shared dependency (#1858), and committing that would ship a downgrade as a bump.
On a downgrade the script names the packages (`httpx 0.29.0 -> 0.28.1`), writes
nothing and exits non-zero, so the run opens no PR and files the
`lock-refresh-failure` issue instead. The committed lock stays as it was until the
upstream cap lifts. For a downgrade you want, such as a yanked release, run the
script by hand with `--allow-downgrade <package>` (repeatable).

**The refresh waits (#1902).** `compile_constraints.py` passes a rolling 7-day
cutoff to `uv pip compile`, so a release younger than a week cannot enter the
lock, and `--allow-newer <package>` lifts it for one package, for a security
fix. The nightly stays fresh. See
[`dependency-updates.md`](dependency-updates.md).

**The auto lane merges itself (#1925, #1941,
[ADR 0029](adr/0029-lock-refresh-patch-only-automerge.md),
[ADR 0031](adr/0031-lock-refresh-two-lanes.md)).** The auto leg runs
`python scripts/compile_constraints.py --auto-lane`, which keeps only the pins
that are a patch aged 7 days or a stable minor aged 14 days (a `1.x` or later
release; no added or removed package; never the release toolchain lock) and
holds every other pin at its committed version. A file it cannot settle stays
as committed, with a `::notice::`. After the commit, the job runs
`python scripts/classify_lock_refresh.py --base HEAD~1 --head HEAD --allow-minor`,
which exits 0 only when every changed pin is a patch or a stable minor and every
regenerated file matches the lock (above), and puts
its verdict in the PR body. Before the force-push it disarms any auto-merge on
the open PR. When the classifier approved and the token came from the lock bot
app, it then arms squash auto-merge pinned to the commit it pushed, so `ci-ok`
decides. With any other token it arms nothing. The manual leg is never
classified and never arms a merge. Run the classifier locally on an auto commit
to see why it was refused. Nothing the auto lane skips is lost: the manual PR
carries it.

**One-time setup.** A PR opened with the default `github.token` doesn't start
`pull_request` workflows, so its CI never runs on its own. A maintainer with
admin rights on the repository picks one; the workflow uses the first that
exists:

1. **The lock bot GitHub App (recommended; the only option that auto-merges).**
   Create a GitHub App owned by the organization with **Contents** and **Pull
   requests** read and write and no webhook. Install it on this repository
   only. Add its client ID as the repository *variable* `LOCK_BOT_CLIENT_ID`
   and a private key as the repository *secret* `LOCK_BOT_PRIVATE_KEY`. The PR
   is then authored by the app and its CI starts.
2. A `LOCK_REFRESH_TOKEN` repository secret: a fine-grained token with
   **Contents** and **Pull requests** write access to this repository only.
   CI runs on the bump PR, but the PR shows as that person's and never
   auto-merges. Remove the secret once the app works.
3. Or, with neither, allow the default token to open PRs: **Settings →
   Actions → General → Workflow permissions → Allow GitHub Actions to create
   and approve pull requests**. Then close and reopen each bump PR to start
   its CI.

Without either, the PR step fails and the run files the
`lock-refresh-failure` issue. Check the setup with
`gh workflow run lock-refresh.yml --ref develop`.

### `framework-release-watch.yml`: one release at a time

The nightly resolves everything fresh at once, so a red nightly doesn't say
which upstream release broke which adapter. This workflow tests each new
release on its own (#1066). `detect` runs
`python scripts/check_framework_releases.py`, which lists every direct
requirement of each framework extra whose newest stable PyPI release is ahead
of its pin in `python/constraints/adapter-contract-<extra>-py3.12.txt`.
Pre-releases and yanked releases don't count. `evaluate` runs one leg per
release. It installs the `adapter-contract` job's line with that one pin moved.
If that doesn't resolve, it installs the release unconstrained and marks it
"needs co-bump". Then it runs the `adapter-contract` checks:
`verify_frameworks.py --require-installed`, the whole suite with the skip guard
armed, and the example smoke. A red check is a result, not a red run.

`alert` keeps one open issue per release, titled
`framework-release: <package> <locked> → <latest>` and labelled
`framework-release` and `dependencies`. The issue lists the versions, the bump
kind, the release date and notes, the result of each check, the run link and
the next action. A rerun refreshes the body and comments only when the results
changed. A newer release of the same package closes the older issue as
superseded. Once the lock reaches the release, the next run closes the issue
with a link to the lock commit.

```mermaid
flowchart TD
  daily["Daily 05:30 UTC or manual dispatch"] --> detect["detect: check_framework_releases.py<br/>newest stable release ahead of the lock pin"]
  detect --> evaluate["evaluate: one leg per release<br/>the adapter-contract line with that one pin moved"]
  detect --> review["ai-review: advisory, read-only"]
  evaluate --> alert["alert: one open framework-release issue per release"]
  review --> alert
  alert --> age{"Release under 7 days old?"}
  age -->|yes| cooling["Issue says cooling down<br/>and names the date the lock refresh takes it"]
  age -->|no| aged["Issue says aged: the lock refresh may take it"]
  cooling --> lock
  aged --> lock["lock-refresh.yml moves the pin<br/>(ADR 0027 cutoff, ADR 0031 two lanes)"]
  lock --> close["The next run closes the issue<br/>with a link to the lock commit"]
  alert -->|"a newer release of the same package"| superseded["The older issue is closed as superseded"]
```

What to do with an issue:

- **All green: safe to bump.** The next `lock-refresh.yml` PR may already
  carry it. If not, from `python/` run `python scripts/compile_constraints.py`,
  then `python scripts/generate_docs.py`, then
  `python scripts/verify_frameworks.py --only <framework> --emit-verified`, and
  then the pre-PR gate.
- **Anything red.** Adapt the adapter to the release, or record the
  incompatibility in [`verified-apis.md` §8.1](verified-apis.md). Never add a
  ceiling (`§8.4`).

**Impact review (AI, advisory).** The checks say *whether* a release breaks the
adapter; they don't say what in the changelog did. Beside `evaluate`, the
`ai-review` job runs one leg per release (#1067). It gives
`anthropics/claude-code-action` (pinned by SHA, model `claude-sonnet-5-5`) a
prompt that `python scripts/review_framework_release.py --prompt` builds: the
package and both versions, the release notes and the GitHub compare link, the
adapter module, its `FRAMEWORKS` rows in `verify_frameworks.py`, and its
[`verified-apis.md`](verified-apis.md) §8 rows with all of §8.1 and §8.2. The
model answers in a fixed schema: **Risk** (none, low or high), the **affected
symbols**, each with an upstream citation, the **recommended action** (bump,
adapt adapter, record §8.1, or watch) and its **confidence**. `alert` puts the
answer in the issue under "Impact review (AI, advisory)".

- *It is advisory.* It is never verification (§0.3), and it never changes a §8
  row or the next action the checks give. Confirm a finding against the cited
  source before acting on it.
- *It is read-only.* The job has `contents: read` and no write token. The model
  can read files (never `/proc`, where its key lives) and fetch pages from
  github.com, raw.githubusercontent.com and pypi.org, nothing else: no shell,
  no edits, no subagents and no GitHub tools, and in-repo Claude settings are
  ignored. The prompt says fetched pages are data, not instructions. Only
  `alert` writes, and the answer is untrusted: the script keeps only the
  schema's fields, escapes Markdown, strips HTML and comment markers,
  neutralises `@` mentions and `#` references, keeps only `http(s)` citations,
  and drops an answer that holds anything shaped like a credential.
- *It never fails the run.* No key, a failed action or an answer outside the
  schema leaves "Impact review unavailable" in the issue and a notice in the
  run. A rerun without a review keeps the review an earlier run wrote.
- *It runs once per release.* The review is cached by extra, package and
  version (`actions/cache`), so the daily rerun of an open issue costs nothing.
  To review a release again, delete its `ai-review-v1-…` cache under
  **Actions → Caches**.

**One-time setup for the review.** The key is an environment secret, never a
repository secret, and the environment admits only `develop`:

1. Create an `ai-review` environment in **Settings → Environments**. Under
   deployment branches, allow only `develop`; leave required reviewers off,
   because the daily run is unattended.
2. Add the environment secret `ANTHROPIC_API_KEY`:
   `gh secret set ANTHROPIC_API_KEY --env ai-review` prompts for the value.
   `tests/unit/test_ci_workflows.py` holds `ai-review` as the only job on that
   environment, and keeps it off pull requests.

Run it for one package with
`gh workflow run framework-release-watch.yml --ref develop -f package=crewai`.
To check the review against a release with a known outcome, replay that
release as a dry run:
`gh workflow run framework-release-watch.yml --ref develop -f package=anthropic -f replay=0.116.0..1.0.0`
evaluates and reviews `anthropic` 1.0.0 as if the lock still pinned 0.116.0,
and puts the planned issue in the job summary without writing it. A PR that
changes the workflow or either script gets a dry run too: the planned issue
bodies go to the job summary, nothing is written, and the review doesn't run. A
failed run opens or updates one issue labelled `framework-release-watch-failure`.

### `live-contract-check.yml`: the gateway contract

Every Monday this workflow runs the `sandbox` suite (`tests/sandbox/`) against
one real proxy, `openai-model-routing`. From the repository secrets it writes a
`tests/sandbox/proxies.toml` with that one entry, so tests for every other proxy
skip. The drift guard is `test_openai_routing_response_shape_matches_fixture`.
Any failure opens one issue labelled `live-contract-drift`, or updates it if it
is already open (#753).

**One-time setup.** The workflow names the environment; repository settings
supply its contents. A maintainer with admin rights on the repository sets them
up (#999):

1. Create a `live-sandbox` environment in **Settings → Environments**. Under
   deployment branches, allow only `develop`; scheduled runs use the default
   branch. Leave required reviewers off, because the Monday run is unattended.
   A reviewer would hold every run until someone approved it.
2. Add three environment secrets:

   | Secret | Value |
   | --- | --- |
   | `DONKEY_LLM_PROXY_URL` | The proxy base URL, `https://<gateway-host>/<base-path>`. No `/v1`, same shape as the SDK's `.env` |
   | `DONKEY_LLM_PROXY_CLIENT_ID` | The `client_id` of a consumer app with a contract on that proxy |
   | `DONKEY_LLM_PROXY_CLIENT_SECRET` | That app's `client_secret` |

   `gh secret set <NAME> --env live-sandbox` prompts for each value, so the
   value never reaches your shell history.
3. Check the setup with a manual run, without waiting for Monday:
   `gh workflow run live-contract-check.yml --ref develop`. A healthy run
   passes the `openai-model-routing` tests and skips the rest.

**Reading a red run.**

- *Missing secret(s).* The first step fails the run when a secret is empty.
  Without it, every sandbox test would skip and the run would go green having
  checked nothing.
- *`InvalidURL` in every test, before any request.* `DONKEY_LLM_PROXY_URL` is
  not a plain URL; it may be a truncated or placeholder value. Set it again.
- *A 401 or 403 from the proxy.* The credentials are wrong, or the consumer
  app's contract was revoked.
- *A fixture or shape mismatch.* The gateway's contract really drifted. Track
  it on the `live-contract-drift` issue.

### `rerun-unstarted-jobs.yml`: jobs that never got a runner

GitHub-hosted macOS runners intermittently never get assigned
([community discussion 211885](https://github.com/orgs/community/discussions/211885),
no reply from GitHub). The job queues for about 15 minutes and is cancelled with
`runner_id` 0, no steps and the annotation "The job was not acquired by Runner of
type hosted even after multiple attempts", and `ci-ok` fails over a test that
never ran (#1924). `action-self-test` is the only job on a macOS runner. It runs
on `macos-15`, not `macos-latest`, so the image doesn't move under it (#1966).
The pin lowers how often a runner doesn't come; the discussion has reports of
`macos-15` failing too.

This workflow follows a finished `CI` run. When the run's conclusion is
`failure` and its attempt number is below 4, it runs
`python/scripts/rerun_unstarted_jobs.py` over the attempt's jobs and reruns the
failed jobs when:

- at least one job ended `cancelled` or `failure` on no runner, with no steps
  and the "not acquired by Runner" annotation; and
- every other failed job is `ci-ok`, whose failure only restates its needs.

So a real test failure, a run cancelled by a person or a newer push (its
conclusion is `cancelled`), and a `fail-fast` sibling are never rerun. A run
that has a newer `CI` run on its branch is left alone: rerunning it would
cancel the newer run through the per-PR concurrency group. At most three
automatic reruns are made, so a run gets four attempts. The job holds
`actions: write` and `checks: read`, checks out only the script from `develop`,
and a fork PR's rerun keeps the fork's read-only token. If a real failure and a
stuck job fail together, nothing is rerun: fix the failure and push.

When it still fails after four attempts, or you want a run sooner, rerun the
job by hand with the rerun icon (GitHub allows 50 reruns per run) and spread the
attempts over the day: allocation was reported better in the morning (CET). Past
the cap, push an empty commit (`git commit --allow-empty -m "ci: retrigger"`).

## Scenario maps

Which workflows fire for a change, and what to do when a run goes red. Merge
mechanics (squash vs rebase vs no-ff) live in
[`CONTRIBUTING.md` §1](../CONTRIBUTING.md#1-branch-pr--release-workflow);
these diagrams only show the Actions side.

### Feature or fix (normal path)

Branch from `develop`, PR into `develop`, later promote when a milestone is
ready. `docs.yml` and the publish workflows are optional legs on that path.

Grey boxes are human / git steps. Coloured boxes are workflows: blue =
PR/push gates (`ci.yml`, `secret-scan.yml`), violet = PR hygiene
(`pr-labels.yml`), green = site deploy (`docs.yml`), amber = publish.

```mermaid
flowchart TD
  issue[Issue filed] --> branch["Branch from develop<br/>feat|fix|docs|chore/#-slug"]
  branch --> push[Push commits]
  push --> pr[Open PR → develop]
  pr --> prci["ci.yml + secret-scan.yml"]
  pr --> labels["pr-labels.yml"]
  prci -->|ci-ok green| review[Review + squash merge]
  review --> developPush["Push to develop"]
  developPush --> developCi["ci.yml + secret-scan.yml<br/>again on develop"]
  developCi --> wait[More issues / milestone → 0 open]
  wait --> promo["Promotion PR: develop → main<br/>merge commit, no fast-forward"]
  promo --> mainPush["Push to main"]
  mainPush --> mainCi["ci.yml + secret-scan.yml"]
  mainPush -->|website/** or docs.yml changed| docs["docs.yml<br/>build + deploy Pages"]
  mainPush --> tag["Tag main, push the tag<br/>see releasing.md"]
  tag --> draft["release-draft.yml<br/>gates, then a draft Release + SBOM"]
  draft -->|maintainer publishes it: final, non-prerelease| pypi["publish-pypi.yml"]
  developPush -.->|manual workflow_dispatch| testpypi["publish-testpypi.yml<br/>.devN dry-run"]

  classDef gate fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef hygiene fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
  classDef deploy fill:#dcfce7,stroke:#16a34a,color:#14532d
  classDef publish fill:#fef3c7,stroke:#d97706,color:#78350f
  class prci,developCi,mainCi,draft gate
  class labels hygiene
  class docs deploy
  class pypi,testpypi publish
```

Scheduled workflows (`nightly-matrix.yml`, `live-contract-check.yml`, the
`docs.yml` cron) are independent of this path; they keep running on their own
cadence.

### Hotfix (into `main`, then back to `develop`)

The exception when `main` must move without waiting for a full promotion —
usually a broken live docs site (`website/**` / `docs.yml`), sometimes a
package patch. Branch from `main`, rebase-merge one commit, then cherry-pick
onto `develop` via a second PR. A docs hotfix never bumps the version; a
package hotfix does (see [`releasing.md` → Hotfix releases](releasing.md#hotfix-releases)).

Same colour key as the feature path: blue gates, green deploy.

```mermaid
flowchart TD
  break["Live main broken<br/>or urgent package patch"] --> issue[Issue filed]
  issue --> branch["Branch from main<br/>hotfix/#-slug"]
  branch --> prMain["PR → main"]
  prMain --> prci["ci.yml + secret-scan.yml<br/>required on the PR"]
  prci -->|ci-ok green| rebase["Rebase-merge<br/>one commit on main"]
  rebase --> mainCi["ci.yml + secret-scan.yml<br/>on the push"]
  rebase -->|website/** or docs.yml| docs["docs.yml<br/>rebuilds live site"]
  rebase --> cherry["Cherry-pick SHA onto<br/>hotfix/#-cherry-pick-develop"]
  cherry --> prDev["PR → develop"]
  prDev --> prDevCi["ci.yml + secret-scan.yml"]
  prDevCi -->|ci-ok green| squash["Squash-merge into develop"]
  squash --> developCi["ci.yml + secret-scan.yml<br/>on develop"]

  classDef gate fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef deploy fill:#dcfce7,stroke:#16a34a,color:#14532d
  class prci,mainCi,prDevCi,developCi gate
  class docs deploy
```

Never merge `main` back into `develop` as a branch merge — only the
cherry-pick PR. Never push straight to `main` without a PR.

### Error scenarios and recovery

Red / orange / pink boxes are the failing workflow; grey boxes are the
recovery steps.

```mermaid
flowchart TD
  red{Which signal is red?}

  red -->|PR: ci-ok or secret-scan| prFail["ci.yml / secret-scan.yml"]
  prFail --> prFix["Fix on the branch and push.<br/>Concurrency cancels the previous PR run."]
  prFix --> prGate["Re-run is the same gates.<br/>Do not open a second PR."]

  red -->|Push to develop after merge| developFail["ci.yml on develop"]
  developFail --> developRed["Two green PRs can still break develop.<br/>That is why convention 3 exists."]
  developRed --> developRecover["Fix-forward PR, or<br/>git revert the squash SHA on develop."]

  red -->|Push / PR to main hotfix| mainFail["ci.yml on main / hotfix PR"]
  mainFail --> mainRed["main ruleset requires ci-ok.<br/>Fix the hotfix branch; do not force-push past a red gate."]
  mainRed --> mainRecover["If already merged: git revert the hotfix SHA<br/>and revert the cherry-pick on develop too."]

  red -->|nightly-matrix.yml| nightly["nightly-matrix.yml<br/>opens or updates nightly-failure"]
  nightly --> nightlyFix["Adapt the code or refresh the lock.<br/>Never add an upper ceiling ADR 0007 / §8.4."]
  nightlyFix --> nightlyClose["Close the issue when the next nightly is green."]

  red -->|live-contract-check.yml| live["live-contract-check.yml<br/>opens or updates live-contract-drift"]
  live --> liveRead["Read Reading a red run above:<br/>empty secret, bad URL, 401/403, or real drift."]
  liveRead --> liveClose["Fix env/creds or the fixture;<br/>close the issue when Monday or a manual run is green."]

  red -->|docs.yml deploy| docsRed["docs.yml"]
  docsRed --> docsPath["If visitors are broken and promotion cannot wait:<br/>use the hotfix path above.<br/>Else fix on develop and ride the next promotion."]

  classDef failGate fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
  classDef failNightly fill:#ffedd5,stroke:#ea580c,color:#7c2d12
  classDef failLive fill:#fce7f3,stroke:#db2777,color:#831843
  classDef failDeploy fill:#fecaca,stroke:#b91c1c,color:#7f1d1d
  class prFail,developFail,mainFail failGate
  class nightly failNightly
  class live failLive
  class docsRed failDeploy
```

A red PR is expected during development; a red `develop` after merge, a red
nightly, or a red live-contract run is a maintainer signal — track it on the
labelled issue those workflows open, and close that issue only when the signal
is green again.

## Conventions

### 1. PR CI resolves from a lock; the nightly run resolves fresh. **In place** (#982)

PR-gating jobs install with
`-c python/constraints/<job>-py3.NN.txt`. There is one file per job's exact
extras, dev group and Python combination, never merged across combinations
(the reason is in `python/scripts/compile_constraints.py`). Jobs whose purpose
*is* a fresh resolve keep resolving fresh. To refresh the lock, run
`python scripts/compile_constraints.py`, and keep its `_COMBOS` in sync with the
install lines in `ci.yml`.

The lock also covers tools (#763). The `release` dependency group (`build`,
`twine`, `hatchling`) and the `lock` group (`uv`) compile to
`constraints/release-py3.11.txt` and `constraints/lock-py3.11.txt`. Every
`python -m build` step installs from the release file and builds with
`--no-isolation`, so a published dist is built by the locked `hatchling`. The
release file is the one lock with hashes (#2113, ADR 0007's amendment): it is
installed with `pip install --require-hashes -r`, not `-c`.
`lock-refresh.yml` opens the PR that moves the lock after each green nightly
([ADR 0011](adr/0011-nightly-lock-refresh-pr.md); Dependabot would raise the
floors and bump pins one at a time). `mypy` never follows an optional extra
(`follow_imports = "skip"`), so its result doesn't depend on which extras are
installed. The declared floors are not locked: the nightly `lowest-direct` job
installs them fresh (#769). One tool stays unlocked: `NOX_VERSION` pins nox
itself, but each job's `pipx run` resolves nox's own dependencies fresh
(convention 5).

### 2. One required status check: `ci-ok`. **In place** (#755)

An aggregate `ci-ok` job `needs:` every other job, runs with `if: always()`, and
fails if any dependency did not succeed (`skipped` counts as a pass, because
`new-dependencies`, `commit-identities` and `video-sync` run on PRs only). The `develop` and `main` rulesets require
only `ci-ok`, so renaming a job or changing a matrix never silently drops a
required check. A new job is added to `ci-ok`'s `needs:` in the same PR;
`tests/unit/test_ci_workflows.py` fails when one is missing.

### 3. CI runs on `develop`, not just on PRs. **In place** (#755)

`ci.yml` also runs on pushes to `develop`, so two individually green PRs that
combine into a broken `develop` are caught at merge time instead of at
promotion. `secret-scan.yml` covers `develop` too. There is no merge queue, so
`ci.yml` has no `merge_group:` trigger; add one if a queue is adopted.

### 4. Every scheduled workflow alerts on failure. **Partly in place**

Each cron workflow ends with an `if: failure()` job or step that opens or
updates one labelled tracking issue (never one issue per run), using
`issues: write` on that job only. `live-contract-check.yml` does this with the
`live-contract-drift` label (#753), `nightly-matrix.yml` with the
`nightly-failure` label (#755), `lock-refresh.yml`, which follows the
nightly, with the `lock-refresh-failure` label (#763), and
`framework-release-watch.yml` with the `framework-release-watch-failure` label
(#1066). `stale-bot-prs.yml` reports through its own `stale-bot-prs-failure`
label (#1951), and `unrated-standards.yml` through `unrated-standards-failure`
(#2078), and `scorecard.yml` through `scorecard-failure` (#2093). `docs.yml`'s cron
still needs the same step, and so does `codeql.yml`'s weekly run (#2089): its findings
reach the Security tab, but a run that fails to start or finish is not reported
anywhere yet.

### 5. One task runner mirrors CI. **In place** (#765)

`python/noxfile.py` has one session per `ci.yml` job, named after the job
(`ci-ok` aside), and the CONTRIBUTING gate documents sessions instead of raw
commands, so `nox` from `python/` reproduces every blocking job. Each job keeps
its install and cache steps (its lock lives there, convention 1) and then runs
its session in place: `pipx run --spec "nox==$NOX_VERSION" nox --no-venv
--no-install -s <job>`. Locally, the session installs the same line into its own
virtualenv. `tests/unit/test_noxfile.py` checks that every job has a session,
calls it, installs what the session's `CI_INSTALLS` entry says, and runs no
check inline (a check tool, a repo script, npm, node or `timeout`). The
exceptions are named in that test and in the noxfile's docstring:

- **CI-only steps.** The benchmark's trend alert reads the artifacts of the last
  five `main` runs and compares with their median (#2168), and `workflow-lint` downloads actionlint and zizmor (each
  verified by sha256) onto the Linux runner. Locally the session takes both
  linters from `PATH`.
- **`uses:` actions stay steps.** `pip-audit`'s session writes the exact pin
  list that the pinned `pypa/gh-action-pip-audit` step then audits, and run
  locally it installs pip-audit and audits the list itself.
  `dependency-review` is a single action with no checkout, and the dependency
  graph diff it reads exists only on GitHub, so its job calls no session. The
  session of the same name only skips, saying so. `action-self-test` is the
  same: its point is running the composite action (`uses: ./action`), which
  only a runner can do, so its session skips too (#1442). So does
  `action-self-test-scope`, which reads the PR's merge commit (#1930).
- **The site's `npm ci`.** `docs-site` installs nothing through
  `CI_INSTALLS`: its session runs `npm ci` itself, under `--no-install` too,
  so the job keeps only its Node setup.

`.pre-commit-config.yaml`
runs gitleaks, ruff, ruff format, lint-imports and the `llms.txt` regeneration
at commit time, with the byte-exact fixtures excluded from the formatter. The
nightly matrix and the publish workflows are not sessions.

### 6. Jobs are bounded and superseded runs are cancelled. **In place** (#761)

- Every job in every workflow sets `timeout-minutes`: 5 for the light
  reminder and report jobs, 10–15 for most others, 20 for `live-contract-check.yml`
  and one `lock-refresh.yml` job, and 30 for jobs that resolve dependencies fresh
  (`all-extra-resolves`, `anthropic-stacks`, `adk-stacks` and the nightly jobs)
  and for CodeQL.
- Every matrix sets `fail-fast: false`, so each leg reports on its own.
- `ci.yml` has one `concurrency:` group per PR (per ref for pushes). A new push
  to a PR cancels the PR's previous run. Branch pushes are never cancelled.
- Each `ci.yml` job that installs packages restores a pip cache, but only
  pushes to `main` and `develop` save one (#1005). A PR's own cache would be
  readable by that PR alone, so PRs restore what `develop` saved and add
  nothing to the repository's 10 GB cache quota. The key is the Python minor
  (not the patch, #1004), the job, and the job's constraints file, or
  `python/pyproject.toml` for the fresh-resolve jobs. The cache stores
  downloaded wheels only, so a fresh-resolve job still resolves against the
  index. On #1002, a warm cache did not shorten the run (5m06s warm, 4m39s
  cold): the point is staying under the quota, not speed.

`tests/unit/test_workflow_bounds.py` fails on a job without a timeout of 30
minutes or less, a matrix without `fail-fast: false`, a `ci.yml` without the
concurrency group, or a `ci.yml` cache that a PR run can save. `docs.yml` and `live-contract-check.yml` deliberately
serialise their runs and never cancel one mid-flight.

### 7. Least-privilege workflows. **Partly in place** (#757, #771)

Every workflow declares `permissions:` at the top, and elevated permissions go
only on the job that needs them. The publish workflows grant `id-token: write`
to the publish job alone, and `docs.yml` grants `pages: write` and
`id-token: write` to its deploy job alone; its build job, which runs
third-party npm code, has `contents: read` only (#757). `release-draft.yml`
grants `contents: write` to its `draft-release` job alone, which runs no
checkout and only drafts the Release and uploads the SBOM (#2122). Values from `${{ }}`
are bound to `env:` and used as quoted shell variables, never interpolated
into a `run:` body. In place:

- Every `uses:` is pinned to a full commit SHA with a `# vX.Y.Z` comment, and
  every checkout sets `persist-credentials: false`.
- `.github/dependabot.yml` no longer opens version updates
  (`open-pull-requests-limit: 0`). It keeps Dependabot security updates routed to
  `develop` for every ecosystem. Renovate (`.github/renovate.json5`, #1903)
  opens the version updates for GitHub Actions and `website/` npm, with a 7, 14
  and 30 day wait for patch and digest, minor and major. It merges patch, minor
  and digest PRs once `ci-ok` passes, except an update of an action that runs
  with a credential: those come as one `github-actions-privileged` PR that
  never merges itself
  ([ADR 0027](adr/0027-dependency-cooldown-and-bot-automerge.md),
  [ADR 0036](adr/0036-no-bot-merge-of-credentialed-actions.md),
  [`dependency-updates.md`](dependency-updates.md)). Majors and the manual
  lock-refresh PR stay with a maintainer; the auto lane's PR merges itself. pip version updates stay off: `lock-refresh.yml`
  moves the lock (#763, [ADR 0011](adr/0011-nightly-lock-refresh-pr.md)), and the
  floors in `pyproject.toml` are never raised on a schedule (`§8.4`).
- `ci.yml`'s `renovate-config` job runs Renovate's own validator on
  `.github/renovate.json5` (#1903). It runs when the config, its validator, the
  noxfile or `ci.yml` changes, and `ci-ok` requires it.
- `.github/workflows/dependabot-security-merge.yml` arms squash auto-merge into
  `develop` on a Dependabot security PR that `python/scripts/classify_dependabot_pr.py`
  approves: a website npm lock bump that is a patch or stable minor, with no other
  file changed (#2083, [ADR 0040](adr/0040-bot-merges-npm-security-lock-bumps.md)).
  It runs under `pull_request_target`, so it checks out `develop` only, never the
  PR head, and it reads the PR's lock files as text. Two jobs keep the write
  scope off that code (#2400): `classify` is read-only and reports a verdict, and
  `arm` holds `contents: write` and `pull-requests: write`, which
  `gh pr merge --auto` needs, and takes the verdict from `classify`'s output.
  Its zizmor waiver matches
  `pr-labels.yml`. `tests/unit/test_dependabot_security_merge_workflow.py` pins its shape.
- `.github/CODEOWNERS` covers `.github/`, `python/pyproject.toml`,
  `python/scripts/`, `python/src/donkey_kit/core/` and `python/tests/fixtures/`.
  GitHub requests the owners' review, but nothing requires it: the `develop`
  and `main` rulesets leave "Require review from Code Owners" off and ask for
  no approvals, so the dependency bots can merge once `ci-ok` passes
  ([ADR 0027](adr/0027-dependency-cooldown-and-bot-automerge.md)). Turning it
  on would stop Renovate's Actions PRs, which touch `.github/`, from merging
  themselves.
- `ci.yml`'s `workflow-lint` runs actionlint and zizmor over `.github/`, and zizmor
  over `action/` (#219).
- `tests/unit/test_workflow_supply_chain.py` fails on an unpinned `uses:`, a
  checkout that keeps the token, an OIDC or Pages grant outside the publish
  and deploy jobs, or a missing Dependabot, CODEOWNERS or binary-image rule.
- The publish workflows and `release-draft.yml` install the release toolchain (`build`, `twine`,
  `hatchling`, `cyclonedx-bom`) with
  `pip install --require-hashes -r constraints/release-py3.11.txt` and build
  with `--no-isolation` (#763, #2113). The lock carries each file's sha256, so
  pip rejects an artifact that is not in it. The `test` jobs' editable project
  install (`pip install -e ... -c constraints/test-py3.11.txt`) stays unhashed:
  `--require-hashes` cannot hash an editable install.
- `docs.yml` always builds `main`, so a manual run from another branch can't
  publish unreleased docs (#771).
- The model call in `framework-release-watch.yml`'s `ai-review` job reads its
  key from the `ai-review` environment, which admits only `develop`. The job has
  `contents: read`, and the model gets read and fetch tools only; its output
  reaches an issue only through `alert`, after validation (#1067).

### 8. The site is built on PRs, on a supported Node. **In place** (#759)

The `docs-site` job in `ci.yml` builds the site on every PR that touches it,
so broken MDX, a bad import or a dead internal link fails there instead of in
the release deploy. Its `docs-site` nox session (convention 5) runs `npm ci`,
`npm run typecheck`, `npm run lint`, a production build with
`DOCS_BASE_PATH=/donkey-development-kit` (the project prefix the Pages deploy
uses), and `npm run check:links` over `out/`. Only the build sees
`GITHUB_TOKEN`, for the roadmap fetch. The
check is a job-level path test on `website/**` and the two docs workflows, not
a workflow-level `paths:` filter: a skipped workflow would never report
`ci-ok`, the required check (convention 2). The job always starts and its steps
no-op when the PR leaves the site alone. Pushes to `main` and `develop` always
run it. `ci.yml` and `docs.yml` both use Node 24, since Node 20 reached end of
life on 2026-04-30.

### 9. Release gates are code, not prose. **Partly in place** (#767)

The version is declared once, as `__version__` in
`python/src/donkey_kit/__init__.py`; `pyproject.toml` reads it from there.
Before either publish workflow uploads anything, its `test` job runs the suite
at that commit, and its `build` job checks that every built dist carries the
declared version (and, on `publish-pypi.yml`, that a final Release's tagged
commit is on `main`, checked before the build (#1442), that the tag equals
`v<version>` and a final Release carries a final `X.Y.Z`), then installs the
built wheel into a clean virtualenv and imports it. The build also writes a
validated CycloneDX SBOM of that wheel (#2092). A published GitHub Release is
immutable and takes no new assets, so the SBOM is attached while the Release is
still a draft: `release-draft.yml` runs the same gates on a pushed tag and drafts
the Release with the SBOM on it, and the maintainer's publish of that draft is
what fires `publish-pypi.yml` (#2122). The upload generates PEP
740 attestations. The acceptance run against the TestPyPI build is a listed
gate in [`releasing.md`](releasing.md#release-gates): after the TestPyPI
upload, `publish-testpypi.yml`'s `acceptance` job dispatches
`published-gate.yml` in the acceptance repository, which runs its offline groups
against the published version and reports them as the `acceptance (published)`
commit status, which the promotion PR shows (#1082). Still by hand: required
reviewers on the `pypi` environment are a repository setting, so no workflow
can enforce them, and the live acceptance groups are run and recorded on the
promotion PR by the maintainer.

### 10. Workflow names follow one style. **In place** (#1009)

The same rules apply in every Donkey-Development-Kit repo:

- **Display name.** The top-level `name:` is what the Actions tab and the PR
  checks show. Write it in sentence case, keep acronyms upper case (CI, PR,
  SDK, UI, PyPI), and use at most four words. No kebab case, no parentheses,
  and no hosting detail such as "GitHub Pages". Start with a verb when the
  workflow does something (`Deploy docs`, `Publish to PyPI`). Use a noun phrase
  when it checks something (`Secret scan`, `Nightly matrix`).
- **Filename.** Kebab case, and don't rename an existing one. PyPI Trusted
  Publishing pins the `publish-*.yml` filenames, docs and scripts refer to
  workflows by filename, and a rename splits the Actions run history.
- **Shared workflows.** A workflow that exists in several repos has the same
  filename and display name in each, such as `ci.yml` / `CI` and
  `sdk-alignment.yml` / `SDK alignment`. The latter lives in the
  `donkey-development-kit-demos` and `donkey-development-kit-acceptance`
  repositories, not in this one.
- **Job names.** Renaming a workflow must not rename its jobs. Required status
  checks match on job names: `ci-ok` here, and `<branch> ↔ SDK <branch>` in
  the demos repo.

## Changing a workflow

- Keep each job's header comment accurate. It is the job's spec. Say which
  issue added it and what it protects, and correct it in the same PR when the
  behaviour changes (#755 found comments promising behaviour that did not
  exist).
- A new PR-gating job installs from its own constraints file, gets a
  `_COMBOS` entry in `compile_constraints.py` and a place in `ci-ok`'s
  `needs:`. Its checks go in a `python/noxfile.py` session of the same name,
  with its install line in `CI_INSTALLS`, and the job runs that session
  (convention 5). Change a check in the session, not in the workflow. A new
  job in `nightly-matrix.yml` goes in `alert`'s `needs:`.
- A new scheduled workflow ships with its failure-alert step (convention 4).
- A new `uses:` is pinned to the full commit SHA of a release, with the
  release's `# vX.Y.Z` as a trailing comment, and a new checkout sets
  `persist-credentials: false` (convention 7). Run `actionlint` and
  `zizmor .github/ action/` locally before pushing a workflow change; `workflow-lint`
  runs both on the PR.
- A change to which tests run where updates the test-surface table in
  [`CONTRIBUTING.md` §2](../CONTRIBUTING.md#2-testing-strategy).
- A change to the dependency policy itself needs an ADR (see
  [`adr/README.md`](adr/README.md)).
