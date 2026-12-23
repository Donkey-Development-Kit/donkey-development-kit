# Contributing

Thanks for working on the Donkey Development Kit. This guide is the contributor-facing
runbook for the repo: how a change moves from an issue to `main`, how the code is
tested and linted, and the conventions that keep the package trustworthy. It
serves both **internal** contributors (org members with push access) and
**external** ones (contributing via a fork + PR); where the two diverge is
spelled out in [§1](#who-can-contribute-internal-vs-external).

For *how the SDK is built* — the layer boundaries, the verification discipline,
the error taxonomy, adapter support depth — read [`ARCHITECTURE.md`](ARCHITECTURE.md)
first; this guide assumes it. The authoritative specs behind both live in
[`spec/`](spec/): the build plan owns phases and invariants, the build guide
owns feature scope (cited `BG §N.N`). A bare `§` label names one of the build
plan's five standing invariants (`§0.3`, `§1.1`, `§2.1`, `§8.1`, `§8.4`); the
archived v1 plan the old bare `§N.N` numbers pointed into was deleted (#266),
so don't add new bare `§` numbers. When a rule here feels arbitrary, read the
cited section.

> **This file is the canonical contributor guide.** Some maintainers use
> AI-agent tooling (prompts, skills) that restates these rules for agents. That
> tooling is optional, is not part of this repository, and never outranks this
> file: if it disagrees with anything here, this file wins and the tooling is
> the bug.

All Python work happens in `python/`; commands below are run from there unless
noted. There is no Makefile: the task runner is nox (`python/noxfile.py`, see
[the pre-PR gate](#the-pre-pr-gate)), and every other command runs directly.

> **Found a vulnerability?** Don't open an issue or a PR for it. Report it
> privately as described in [`SECURITY.md`](SECURITY.md).

> **What you are contributing to.** DDK is an independent, community-maintained
> project, not a Salesforce or MuleSoft product, with no SLA. The
> [support and maintenance page](https://docs.donkey-kit.dev/community/support) states what the
> maintainers aim for (reply and triage times, release cadence, which versions
> get fixes) and what they don't cover.

---

<!-- toc -->
**Contents**

- [1. Branch, PR & release workflow](#1-branch-pr--release-workflow)
  - [Who can contribute: internal vs external](#who-can-contribute-internal-vs-external)
  - [The issue is the plan](#the-issue-is-the-plan)
  - [Branch model](#branch-model)
  - [The lifecycle](#the-lifecycle)
  - [The pre-PR gate](#the-pre-pr-gate)
  - [The PR](#the-pr)
  - [Architecture decision records](#architecture-decision-records)
  - [Merging](#merging)
- [2. Testing strategy](#2-testing-strategy)
  - [tests/unit/ — the framework-free gate](#testsunit--the-framework-free-gate)
  - [tests/typecheck/ — downstream static contracts](#teststypecheck--downstream-static-contracts)
  - [The conformance kit — "never a silent skip"](#the-conformance-kit--never-a-silent-skip)
  - [Proposing a new adapter: the conformance bar](#proposing-a-new-adapter-the-conformance-bar)
  - [Adding a framework adapter: the integration checklist](#adding-a-framework-adapter-the-integration-checklist)
  - [Fixture-driven tests — captures, not conveniences](#fixture-driven-tests--captures-not-conveniences)
  - [local_gateway and sandbox — infra-gated, clean-skip by default](#local_gateway-and-sandbox--infra-gated-clean-skip-by-default)
  - [scripts/verify_frameworks.py — signatures, outside pytest](#scriptsverify_frameworkspy--signatures-outside-pytest)
  - [Commands](#commands)
- [3. Coding conventions](#3-coding-conventions)
  - [Rule-to-enforcement map](#rule-to-enforcement-map)
  - [Logging](#logging)
- [4. Docs-sync rule](#4-docs-sync-rule)
  - [The one deliberate duplication — and its drift risk](#the-one-deliberate-duplication--and-its-drift-risk)
<!-- tocstop -->

## 1. Branch, PR & release workflow

### Who can contribute: internal vs external

This repo is **public** and takes contributions two ways. There is only one
workflow; what differs is *where your branch lives and who can triage and merge
it* — not the discipline.

- **Internal contributors** — members of the `Donkey-Development-Kit` org with push
  access. You branch directly in this repo, push your `<type>/<issue#>-<slug>`
  branch to `origin`, set your own milestone/labels/assignee, and (after review)
  merge. The rest of this document is written from this seat.
- **External contributors** — anyone without push access. You work from a
  **fork** and open a PR from your fork into this repo's `develop`. Everything
  substantive is identical — issue-first, the same branch naming, the same
  pre-PR gate, the same docs-sync rule — with the exceptions called out as
  **(fork)** notes throughout this section.

**The fork flow, end to end.** Fork `Donkey-Development-Kit/donkey-development-kit` on
GitHub, then clone your fork and add this repo as `upstream`:

```bash
git clone https://github.com/<you>/donkey-development-kit.git
cd donkey-development-kit
git remote add upstream https://github.com/Donkey-Development-Kit/donkey-development-kit.git
```

Branch from `upstream/develop` (not your fork's possibly-stale copy), keep the
`<type>/<issue#>-<slug>` name, and push the branch to your fork (`origin`):

```bash
git fetch upstream
git checkout -b docs/13-verified-apis-update upstream/develop
git push -u origin docs/13-verified-apis-update
```

Open the PR from `<you>:docs/13-verified-apis-update` →
`Donkey-Development-Kit:develop`, and **tick "Allow edits by maintainers"** so a
maintainer can rebase or push a small fix without a round-trip. Keep your branch
current by rebasing on `upstream/develop` (`git fetch upstream && git rebase
upstream/develop`), the same default as an internal branch.

What a fork contributor **can't** do — a maintainer does each instead, so don't
block waiting on it:

- **Triage fields.** You can file an issue, but setting its milestone, labels,
  and assignee needs write access. File it, then say in the issue that you plan
  to work it, so it isn't picked up by someone else.
- **Merging and promotion** — squashing a branch into `develop` and promoting
  `develop` → `main` are maintainer-only.
- **Secret-gated CI and live/sandbox verification** — see
  [the pre-PR gate](#the-pre-pr-gate) and [§2](#2-testing-strategy).

**(fork)** **Several PRs against one shared file.** When your contribution
spans multiple PRs that all touch a single shared file — typically
`docs/verified-apis.md` — open them **one at a time, each rebased on
`develop` after the previous merges**, not as a parallel stack. Parallel PRs
against the same file guarantee rebase conflicts and re-review of the same
context. Fold closely related small changes into one PR.

### The issue is the plan

**No code change lands without a GitHub issue and a branch named after it.**
Small changes are exactly where this discipline gets skipped and history gets
unanchored, so there is no "too small for an issue" exception. Plan content
lives in the issue (edit the body or comment) — not in committed `plans/*.md`
scratch files. CI rejects any tracked file under a `plans/` directory in
`docs/` (`scripts/check_doc_links.py`).

**File it with the form.** `.github/ISSUE_TEMPLATE/` has a form each for a bug
report, a feature request and a new framework adapter. The bug report asks for
the SDK version, the extras and framework versions, and a correlation ID (the
run id from `donkey.run(id=...)`, or the `correlation_id` on a typed refusal),
because a maintainer can join that id to the gateway's own record and
reproduce without a round trip. A pull request that fixes a bug repeats the
three in its **Reproduced with** section. Blank issues are off, and a
vulnerability goes through [`SECURITY.md`](SECURITY.md), never an issue.
Maintainers who file with `gh issue create` use the same sections.

**The standards check comment.** Every new or edited issue gets one automated
comment from the `Issue standards` workflow
([`scripts/check_issue_standards.py`](python/scripts/check_issue_standards.py)).
It is a keyword net, not a reviewer: it finds candidates and a person decides.
For maintainers it is a table of categories (security, the do-not-build list,
layering, API stability, verification, cross-surface docs, dependencies,
completeness), each with what the net detected and a rating cell left for a
maintainer or an agent to fill in with ✅, ⚠️, ❌ or n/a and one line of why.
The rating goes in a new comment that starts with `<!-- ddk-standards-rating -->`,
because the table is a bot comment that keeps refreshing when the issue is
edited; rating also swaps the label `standards/needs-rating` for
`standards/rated`. The `Unrated standards` workflow
(`.github/workflows/unrated-standards.yml`) lists every issue still labelled
`standards/needs-rating` after two days in its daily job summary. Everyone else gets a
short note with only the actionable items (a pasted credential, a report that
should go through [`SECURITY.md`](SECURITY.md), empty bug-form fields), or no
comment at all. It adds `standards/needs-rating` to a maintainer's issue and
`standards/flagged` when it sees a credential or a vulnerability-shaped report.
It never closes, edits or assigns an issue and is not a merge gate.

### Branch model

Two long-lived branches, each with a different job:

- **`develop`** — the integration branch. Its log reads as an **issue log**: one
  commit per closed issue/PR. All feature/fix branches target it.
- **`main`** — the release branch. Its log reads as a **release log**: one merge
  commit per promotion. It moves only when `develop` is promoted.

**Always branch from `develop`; never branch from or PR into `main`.** If you
find yourself on `main` about to start work, `git checkout develop` first.

### The lifecycle

1. **Find or file the issue.** Search first (`gh issue list --repo
   Donkey-Development-Kit/donkey-development-kit --search "<keywords>"`); file one if none
   matches. Every issue carries exactly one **milestone** — that milestone is the
   release the branch targets. Triage is by milestone + labels; there is no
   Projects board. The issue's type label (`enhancement`, `bug`,
   `documentation`, `chore`, `breaking-change`) is copied onto the PR that
   closes it and decides its section in the release notes, so keep `Closes #N`
   in the PR body ([`docs/releasing.md`](docs/releasing.md)). **(fork)** File
   the issue, but leave milestone/labels/assignee to a maintainer — setting
   them needs write access; note in the issue that you plan to work it.
2. **Cut the branch from `develop`:**
   ```bash
   git fetch origin
   git checkout develop && git pull --ff-only
   git checkout -b <type>/<issue#>-<slug>
   ```
   Branch name format is `<type>/<issue#>-<slug>` — the issue number is
   mandatory. `<type>` is one of `feat` (new capability), `fix` (something that
   should have worked), `docs` (README, website, comments), or `chore`
   (tooling, deps, refactors). The slug is 2–5 kebab-case words describing *what*
   changes, e.g. `fix/42-proxy-url-trailing-slash`. **(fork)** Branch from
   `upstream/develop` and push to your fork (`origin`) instead — see the fork
   flow above.
3. **Re-confirm the boundaries before writing code** (see
   [`ARCHITECTURE.md`](ARCHITECTURE.md)): the change stays within the layering
   (`integrations → tools → registry → llm → core`, lower never imports higher);
   `core/` stays framework-free; and any endpoint/header/class name it depends on
   is already `VERIFIED` in [`docs/verified-apis.md`](docs/verified-apis.md) — if
   not, that is a verification question (`_verify.blocked(...)` or an
   `Unverified(...)` placeholder), not a place to guess (verification discipline).
4. **Commit, push, open a PR into `develop`.** Once you're on a correctly-named
   branch, commit and push autonomously — the branch is the isolation boundary.
   Commit messages cite the spec (`BG §N.N`, an invariant, or a `Phase N`) when
   the change implements or modifies spec-governed behavior, e.g.
   `fix(llm): correct proxy base URL handling (§2.1)`.

**Use a worktree when there's any chance of a parallel session** (another editor
window, a running dev server, a `pytest --looponfail` holding files): one issue =
one branch = one worktree. A fresh worktree has no installed venv/extras — run
`pip install -e ".[llm,cli]" --group dev -c constraints/typecheck-and-lint-py3.11.txt`
in its `python/` before testing. On Python 3.11 that installs the same pinned
versions as the `typecheck-and-lint` job, so `mypy`, `ruff` and `lint-imports`
give CI's result (#763).

**No workarounds for prerequisites.** If work on issue #N turns out to need an
out-of-scope change first (a missing `core/` primitive, a verification unblock),
**stop and surface it** — file a linked issue rather than silently expanding #N's
scope or guessing at an unverified value.

### The pre-PR gate

CI's checks live in one file, `python/noxfile.py`. Every job in
`.github/workflows/ci.yml` (except the `ci-ok` aggregate) is a
[nox](https://nox.thea.codes/) session of the same name, and the job runs that
session, so one command reproduces every blocking CI job. Install the two tools
once, then run the gate from `python/` before drafting the PR. Any non-zero exit
means stop and fix before opening the PR:

```bash
pipx install nox pre-commit     # or: pip install nox pre-commit
pre-commit install              # once per clone, from the repository root (hooks below)
cd python
nox                             # every session: the whole blocking CI gate
nox -s typecheck-and-lint test-3.11   # the quick loop: lint, types, one test leg
nox -l                          # list the sessions
```

Each session that installs something builds its own virtualenv and installs
exactly what its job installs, with the job's `-c constraints/...` lock, so its
result is the job's result. The ten that install nothing (`new-dependencies`,
`commit-identities`, `video-sync`, `docs-llms-drift`, `docs-site`, `renovate-config`,
`workflow-lint`, `dependency-review`, `action-self-test-scope`, `action-self-test`) run on
your current interpreter and `PATH`; the last three only skip locally. The ones that run
Python (`new-dependencies`, `commit-identities`, `video-sync`) call bare `python`, not
`python3`, so a virtualenv must come first on `PATH`, or nox fails with `Program python
not found`. `nox -s test` runs all five test legs
(3.10 to 3.14), each in a fresh virtualenv, so it is slow; `nox -R -s <session>` reruns one in its existing virtualenv without
reinstalling. CI installs into the runner's Python and runs the same session
with `nox --no-venv --no-install`; `tests/unit/test_noxfile.py` fails when a job
and its session drift apart.

| Session | What it checks |
| --- | --- |
| `typecheck-and-lint` | `mypy --strict`, then each `examples/` package; `ruff check .`; `ruff format --check .`; `lint-imports`; the verification-claim, doc-link and fixture-scrub scripts; `vulture` |
| `test` (`test-3.10` to `test-3.14`) | the default suite and `-m local_gateway`; the offline seams under a dead proxy; the default suite under a dead proxy and OTLP collector; on 3.11, branch coverage and its floor |
| `base-only` | base + dev tooling: `import donkey_kit` and `tests/unit`; a clean base wheel install: no pydantic and the packaged fixtures |
| `all-extra-resolves` | `pip install --dry-run ".[all]"` resolves within 5 minutes, per Python |
| `anthropic-stacks(...)`, `adk-stacks(...)`, `agent-framework-middleware`, `llamaindex-transport`, `agents-strands-last-call` | each framework's tests, with that framework installed |
| `adapter-contract(<extra>)` | the whole suite and the strict example smoke, one leg per `ADAPTERS` extra |
| `starter-templates(<extra>)` | a `donkey new agent` starter renders, type-checks and passes its own tests and conformance against the simulator, with that framework installed from this checkout |
| `mcp-starter-template` | the `donkey new mcp` server starter renders, type-checks, passes its own tests, scans as one MCP server and is ready to expose offline, with the MCP SDK at its 2.x floor or later |
| `benchmark`, `quickstart`, `langgraph-demo`, `openai-agents-demo`, `adk-demo`, `strands-demo`, `agent-framework-demo`, `anthropic-demo`, `llamaindex-demo` | the span-overhead budget, the gateway-free quickstart, and the deep adapters' Scenario-A demos with their conformance runs |
| `new-dependencies`, `commit-identities` | a new direct dependency exists on PyPI; no placeholder git identity in the branch's commits. Both compare against `origin/develop`, so `git fetch origin` first |
| `video-sync` | no published gallery video is made stale by the diff: code a video shows changed without its entry in `website/public/videos.json` (compares against `origin/develop`) |
| `openai-1x` | `[llm]` with openai held below 2: the default suite and `-m local_gateway` (#769) |
| `docs-llms-drift` | the website's `npm test`, and the committed llms artifacts match a fresh generation (needs Node) |
| `docs-site` | the website's `npm ci`, typecheck, lint, production build and internal-link check (needs Node; the build fetches the roadmap from the GitHub API, and `GITHUB_TOKEN` lifts its rate limit) |
| `renovate-config` | `.github/renovate.json5` is a valid Renovate config: `npm ci --ignore-scripts` installs the pinned Renovate validator from `tools/renovate-validator`, then `renovate-config-validator --strict --no-global` (needs Node). It checks the file's shape; `tests/unit/test_renovate_config.py` asserts the policy |
| `pip-audit(base)`, `pip-audit(all)` | resolve the base and `[all]` installs to exact pins, then audit them for known vulnerabilities |
| `workflow-lint` | `actionlint` and `zizmor --format=github .github/ action/`, from the repository root (both on `PATH`) |
| `dependency-review` | nothing locally: it skips. The job is GitHub's dependency-review action over the PR's dependency graph diff |
| `action-self-test-scope` | nothing locally: it skips. The job decides on one ubuntu runner whether a PR touches what the action self-test covers; when it does not, that self-test is skipped |
| `action-self-test` | nothing locally: it skips. The job dry-runs the scan-and-publish action (`uses: ./action`) on Linux, macOS (`macos-15`) and Windows; `test-3.11` covers `action/run.py`. A macOS cell that never gets a runner is rerun by `rerun-unstarted-jobs.yml` (docs/ci.md) |

Where a green local `nox` and a red CI run can still differ:

- **Interpreters you don't have.** A session whose Python is not installed is
  skipped, not failed (`nox --error-on-missing-interpreters` fails it instead).
  CI runs 3.10 to 3.14; `uv python install 3.10 3.11 3.12 3.13 3.14` gets them.
- **CI-only steps.** Each job's install and pip-cache steps, the
  `new-dependencies` base-branch fetch, the benchmark's artifact upload and
  trend comparison (on `main` pushes), `workflow-lint`'s linter downloads, the
  `pip-audit` action that audits the session's pin list, and the whole
  `dependency-review`, `action-self-test-scope` and `action-self-test` jobs stay in the workflow.
- **Other workflows.** `secret-scan`, the nightly matrix and the publish
  workflows are not sessions. `secret-scan` scans a PR's own commits and, on a
  push, the pushed branch's history. To scan your branch as a PR would, run
  `gitleaks git --log-opts="origin/develop..HEAD" .` from the repository root.

The `test-3.11` session's coverage step fails below the floor (`fail_under` in
`[tool.coverage.report]`, `python/pyproject.toml`, #751); in CI it also posts the
report to the job summary. The floor only goes up. Raise it in the PR whose
tests lift the total past the next integer, and never lower it to make a PR
pass.

**Commit hooks.** Run `pre-commit install` once per clone; the hooks then
apply in every worktree of that clone. They run the checks that are fast on
staged files at each commit: gitleaks (secrets, configured in `.gitleaks.toml`),
`ruff check`, `ruff format`, `lint-imports`, and the llms regeneration when a
website page changes. When a hook rewrites a file (`ruff format`, the llms
generator), the commit fails; stage the change and commit again. The byte-exact
fixtures (`src/donkey_kit/simulator/_fixtures/`, `tests/fixtures/`) are excluded
from the formatter. `pre-commit run --all-files` runs every hook over the whole
tree. The hooks are an early warning: CI runs the same checks, so skipping them
only moves the failure to the PR.

The commits that only reformatted the tree are listed in
`.git-blame-ignore-revs` at the repository root, so `git blame` shows the
commit that last changed a line's meaning. Turn that on once per clone with
`git config blame.ignoreRevsFile .git-blame-ignore-revs`. A future
formatting-only commit gets a line there, with a comment.

If the diff touches an adapter or framework wiring, also run the signature check
(the executable form of the `docs/verified-apis.md §8` verification step, and the nightly-matrix gate):

```bash
python scripts/verify_frameworks.py
```

If the diff adds, removes, or re-pins a dependency (`pyproject.toml`,
`dependency_allowlist.toml`), refresh the PR-CI lock in the same PR (ADR 0007
rule 3 — [§3](#3-coding-conventions) above has the full rule):

```bash
python scripts/compile_constraints.py   # needs `uv` on PATH; writes constraints/<combo>-py3.NN.txt
```

If you added or touched an adapter, `nox -s base-only` checks that a bare
`pip install -e . --group dev` still imports `donkey_kit` and passes
`tests/unit`: that is the CI job that catches a framework import leaked into a
lower layer.

**(fork)** GitHub withholds repository secrets from pull requests opened from a
fork, so the secret-gated jobs (the `--live` framework round-trip and anything
reading the `DONKEY_LLM_PROXY_*` env vars) do **not** run on your PR — a
maintainer runs them before merge. Run everything that needs no secrets locally
so the gate is green on what CI *can* check on a fork: every nox session above
(none needs a secret) and offline `python scripts/verify_frameworks.py` (no
`--live`). The `sandbox` suite needs a real
Anypoint sandbox you likely don't have, and `local_gateway` needs the optional
`[local]` extra installed (no Docker, no Omni/Flex Gateway — donkey-development-kit
does not support Local Mode as a test surface, #661); both clean-skip when their
prerequisite is absent, which is correct (Section 2). And **never flip a `docs/verified-apis.md` row or promote an `Unverified(...)`
placeholder from a fork** — that requires a real sandbox round-trip only a maintainer can run
(verification discipline). What you *can* contribute from a fork is the
**fixture** for a new shape: capture it in your own sandbox following the
provenance and byte-exact rules in
[§2](#fixture-driven-tests--captures-not-conveniences), and propose the ledger
row **left `UNVERIFIED`**, noting in the PR that the capture came from a
contributor sandbox rather than the DDK team sandbox. A maintainer then
re-captures the same shape on the team sandbox and flips the row — your
capture is what makes that fast, but it is not itself the verification.

### The PR

The PR targets `develop` and its body includes `Closes #<issue#>`, a `## Summary`
(with `BG §N.N` / invariant references where relevant), a `## Test plan`, and a mandatory
`## Post-deploy steps` section. That last section is real content in most PRs
(new/changed extras → the `pip install` users need; a value flipped to `VERIFIED`
→ note that `docs/verified-apis.md` moved with it; a new adapter/exemption → note
the README table follow-up) — write `None.` explicitly when nothing applies,
never omit the heading. The repo's PR template
([`.github/pull_request_template.md`](.github/pull_request_template.md)) lays
these sections out, plus the **ADR needed?** checkbox below.

Open the PR only once the gate is green — a red PR wastes reviewer attention. If
`develop` advances while the PR is open, rebase (`git rebase origin/develop`) by
default; merge only if a rebase would invalidate in-flight review comments.

### Architecture decision records

Design decisions are recorded as ADRs in [`docs/adr/`](docs/adr/README.md),
one file each: the context, the decision, the alternatives rejected, the
consequences, and a status (proposed, accepted, superseded or rejected). **A PR
needs an ADR when it changes an `ARCHITECTURE.md` invariant, an import-linter
contract, the API stability tiers or the dependency policy.** It adds a new
ADR, or one that supersedes an accepted ADR, since an accepted decision isn't
edited. Correcting a description so it matches what the code already does
needs none. The PR template's **ADR needed?** checkbox asks on every PR, and
a reviewer can ask for one when the answer is wrong. The process, the template
and the index are in [`docs/adr/README.md`](docs/adr/README.md).

### Merging

Merge method is fixed by direction — don't pick per PR:

| Direction | Method | Why |
| --- | --- | --- |
| `<type>/<#>-<slug>` → `develop` | **Squash** | One commit per issue; WIP commits collapse; `git revert <sha>` backs out the whole issue. |
| `develop` → `main` | **Merge commit (no fast-forward)** | Each release is one identifiable, revertable merge commit. |
| `hotfix/<#>-<slug>` → `main` | **Rebase, one commit** | The `main` ruleset allows only merge and rebase; one commit is one revertable fix. |
| `hotfix/<#>-cherry-pick-develop` → `develop` | **Squash** | Carries `main`'s hotfix back to `develop` (`git cherry-pick -x`). |

Never rebase-merge into `develop`, never squash or fast-forward `develop` into
`main`, and never merge `main` back into `develop` (cherry-pick a hotfix onto
`develop` instead). Hotfixes, and when they bump the version, are covered in
[`docs/releasing.md` → Hotfix releases](docs/releasing.md#hotfix-releases). **(fork)** You can't run this step — a maintainer
squash-merges your PR and closes the linked issue with the merge SHA.

**Dependency bot PRs are the one exception to merging by hand.** Under
[ADR 0027](docs/adr/0027-dependency-cooldown-and-bot-automerge.md), a Renovate PR
for GitHub Actions or `website/` npm that is a patch, minor or digest update
merges itself, by squash, after its wait and a green `ci-ok`. The exception is an
action that runs with a credential (the Renovate group `github-actions-privileged`,
`automerge: false` in `.github/renovate.json5`): a maintainer merges it
([ADR 0036](docs/adr/0036-no-bot-merge-of-credentialed-actions.md)). A major update and the `bot/lock-refresh` PR (the manual lane) are merged by a
maintainer. The `bot/lock-refresh-auto` PR merges itself. The rules and the overrides are in
[`docs/dependency-updates.md`](docs/dependency-updates.md).

After a PR merges, **close the linked issue explicitly** with the merge SHA —
don't rely on GitHub auto-close, which can silently miss. Closing the issue is
what advances its milestone's completed count, which is how release readiness is
tracked. A `develop → main` promotion happens when a milestone reaches **0 open
issues**; the release PR's title carries the milestone and version (e.g.
`Release: Phase 1 — Build the MVP (0.1.0)`).

---

## 2. Testing strategy

The repo has **seven distinct test surfaces**, each mapped to a specific CI or
local gate. Getting the surface wrong either weakens a real gate (a framework test
slipped into `tests/unit`) or produces a false negative (a skipped conformance
scenario nobody reviews). Pick by what the change exercises:

| The change exercises… | Surface |
| --- | --- |
| Framework-free logic (`core/`, `registry/`, errors, config, transport) with no agent framework installed | **`tests/unit/`** — the `base-only` CI job |
| An adapter's behavior against a fixed scenario set (any of the eight frameworks) | **`tests/conformance/suite.py`** — the conformance kit |
| Behavior pinned to a **real captured** Anypoint request/response | **fixture-driven** test reading `tests/fixtures/anypoint/**` (test-only captures) or `src/donkey_kit/simulator/_fixtures/**` (captures the simulator ships) |
| The pure-Python local gateway simulator (`donkey mock`, no Docker) | `@pytest.mark.local_gateway` (off by default) |
| A real Anypoint sandbox | `@pytest.mark.sandbox` (off by default, gated by `DONKEY_SANDBOX_TESTS=1`) |
| A framework's constructor signature/kwargs | `scripts/verify_frameworks.py` (not pytest) |
| A downstream package-root import/call combination that source-only analysis cannot exercise | **`tests/typecheck/`** — checked by `mypy`, not pytest |

If a change fits none of these, stop and ask — don't invent an eighth surface.

### `tests/unit/` — the framework-free gate

The `base-only` CI job installs **only** the base package and the `dev`
dependency group (no `llm`, no framework extras), imports `donkey_kit`, then runs `pytest -q tests/unit`. Everything
here must work with zero optional dependencies. **Never add a top-level framework
import to a file under `tests/unit/`** — that's exactly the drift this job
exists to catch. Error-classification changes must keep the taxonomy invariants
provable: `PolicyViolation` stays distinct from the retryable
`UpstreamModelError`, and every `PolicyViolation` carries a non-empty
`remediation` (assert it directly). See [`ARCHITECTURE.md`](ARCHITECTURE.md#error-taxonomy-design-bg-12)
for why.

That job also builds and installs the wheel into an isolated environment, then
verifies the packaged simulator fixtures against their shipped integrity lock.
This is the packaging-path gate; source-checkout tests alone cannot prove those
resources landed in the wheel.

### `tests/typecheck/` — downstream static contracts

`mypy` strict-checks these small, non-pytest modules alongside `src/donkey_kit`.
Use this surface when the contract depends on how a consumer combines public
package-root imports and annotated calls — a composition source-only analysis
cannot exercise. Keep a matching runtime assertion under `tests/unit/` when the
contract also has runtime behavior; a typecheck fixture is not a substitute for
a runtime test.

### The conformance kit — "never a silent skip"

One suite (`python/tests/conformance/suite.py`) runs identically against every
adapter. **A framework is "supported" only if it passes every scenario, or the
scenario is a documented, *asserted* exemption in `KNOWN_LIMITATIONS` with a
specific, falsifiable reason.** There is no `pytest.mark.skip` escape hatch here
— a silent skip is the failure mode this kit exists to prevent, and the
exemptions are published in the README as credibility. When adding an adapter,
wire every scenario; if one genuinely can't pass for a structural reason, add a
`KNOWN_LIMITATIONS` entry (not "not supported yet"). Never add a
framework-specific scenario — a shared-suite invariant must apply to all
frameworks or it doesn't belong there. A scenario is added together with the
tests that run it: `SCENARIO_BODIES` in the same file maps each name to its
tests, and CI fails on a name with no body or a README exemption row that the
code does not assert (#749).

### Proposing a new adapter: the conformance bar

Open an issue with the **New framework adapter** form before writing code. The
maintainers decide there whether the framework's model-call seam can share the
SDK's transport. A pull request without that agreement tends to be rebuilt.

An adapter is **supported** only when it clears all of this:

- **Every conformance scenario passes**, or the scenario is an asserted
  `KNOWN_LIMITATIONS` exemption with a specific, falsifiable reason. "Not
  supported yet" is not a reason, and a silent skip is never allowed (see
  [the conformance kit](#the-conformance-kit--never-a-silent-skip)).
- **The adapter contract suite runs against the real framework in CI**, in the
  `adapter-contract` matrix: governed headers and the correlation id, one send
  on a 429 or 403, a typed refusal, streamed and sync calls, and the curated
  missing-framework error.
- **It has a verified floor.** The extra pins `>=` the lowest version someone
  ran, with a row in `docs/verified-apis.md` §8, and never an upper bound.
- **It ships with its artifacts**: the three call forms, a docs page, an
  `examples/<fw>/main.py` that passes the conformance kit, and a README row
  for each exemption.
- **It is lazy and layered.** The framework is never imported at module level,
  and `lint-imports` passes.

A new adapter is published as **conformance-tested**. **Live-verified** is a
separate claim that needs a run against a real gateway, so it is added only
when a maintainer has done that run. The checklist below turns each item into
the files and tests that CI checks.

### Adding a framework adapter: the integration checklist

An adapter is one entry in `ADAPTERS` (`src/donkey_kit/integrations/__init__.py`)
plus everything below. `tests/unit/test_integration_checklist.py` checks each
item per registry entry, so a new entry that skips one fails CI.

1. **A registry entry.** Its `probe` is a tuple of every module the factories
   need (including a dependency the framework doesn't always install), and its
   `extra` names the pip extra.
2. **An extra with a floor.** Each requirement is `>=` the lowest verified
   version, including any sub-extra the adapter needs (`strands-agents[openai]`).
   It has a matching row in `docs/verified-apis.md` §8 and a §8.3 floor row.
3. **A lazy import.** The adapter module never imports its framework at module
   level (only under `TYPE_CHECKING`). Its factories import through
   `Adapter._native_import`, which raises the curated `missing_framework_error`.
4. **All three forms.** `donkey.<fw>.<factory>()`, `donkey.<fw>.connection_kwargs()`
   and the module-level `donkey_kit.integrations.<fw>.<factory>()`.
5. **The surrounding artifacts.** A `scripts/verify_frameworks.py` row per
   factory, a `website/content/frameworks/` page (the adapter docstring's
   `Docs:` link), an `examples/<fw>/main.py` that exposes `build(donkey)` (one
   governed call through the framework's own entry point, modelled on
   `examples/langgraph/main.py`; `test_example_build_passes_the_conformance_kit`
   runs it through `run_conformance`, with a module-level `KNOWN_LIMITATIONS`
   only where `suite.py` records a structural limit), and an entry in the import-linter independence contract in
   `pyproject.toml`.
6. **The adapter contract suite, run with the real framework in CI.** That
   means a driver per factory in `tests/conformance/contract_drivers.py`, a
   case in `tests/unit/test_framework_retries.py` and
   `tests/unit/test_missing_framework_error.py`,
   and the extra in the `adapter-contract` matrix in `.github/workflows/ci.yml`.
   The suite asserts these things:
   - governed headers and the run's correlation id;
   - exactly one send on a 429 or 403;
   - a typed refusal;
   - streamed and sync calls;
   - a call after the framework closes its client;
   - `last_call` matching `observes_last_call`;
   - the curated missing-framework error.

Wire the adapter by these rules:

- **Use the shared transport.** Hand the framework a non-owning view
  (`self.http_client()` / `self.sync_http_client()`), never a client it can
  close for everyone. Header-only wiring needs a structural reason, recorded in
  `KNOWN_LIMITATIONS`.
- **Turn the framework's own retries off.** The shared transport is the one
  retry layer, so a refusal is sent once.
- **Wire both sync and async**, or let the driver's `no_sync` say why the
  framework is async-only.
- **Use the shared typed-refusal bridge** (`core/refusals.py`, ADR 0002) rather
  than a per-framework copy. A framework that wraps the openai error in a type
  carrying no request or response gets an `AdapterSpec.refusal_translator`.
- **`observes_last_call` is the single source of truth** for whether
  `donkey.last_call` sees the adapter's calls. It holds for every factory and is
  never changed on an instance.

### Adding a `donkey new agent` starter for a framework

A conformance-tested adapter gets a starter so a user can go from an empty
folder to a governed agent in one command (epic #2183). The framework set is
derived, not listed: `donkey new agent` offers exactly the directories under
`python/src/donkey_kit/cli/_templates/agent/` whose name is a
`conformance_tested` adapter's extra. Adding a starter is one PR:

1. **The template directory** `_templates/agent/<extra>/` with `agent.py`,
   `test_agent.py`, `pyproject.toml`, `.donkey-kit.toml` (a stub: never
   hand-write declaration tables, `donkey new` appends them through
   `build_scaffold`), `.gitignore` and `README.md`. Copy the closest existing
   starter. Only non-code files carry tokens (`$project_name`,
   `$donkey_kit_version`, `$framework`); a literal `$` is `$$`. `agent.py` needs
   one `@Donkey.tool`, one `@Donkey.agent`, `build(donkey)` returning an object
   with an awaitable `run(text)`, the model from the adapter's own factory (never
   hand-built, and never a hard-coded model id), and typed refusals. It must run
   offline against the simulator with no credential.
2. **The gate.** Add the extra to `STARTER_EXTRAS` in `python/noxfile.py` and to
   the `starter-templates` matrices in `ci.yml` and `nightly-matrix.yml` (fresh
   and floors legs), add its `starter-templates-<extra>` combo to
   `scripts/compile_constraints.py`, and compile that lock. The tests
   (`test_noxfile.py`, `test_constraints_lock.py`, `test_adapter_roster.py`) fail
   until each of those agrees.
3. **The roster.** Remove the extra from `_NO_STARTER_YET` in
   `tests/unit/test_adapter_roster.py`, and add it to `FRAMEWORKS` in
   `tests/unit/test_starter_templates.py`.
4. **The ledger and the docs.** Record every framework call the template makes
   that no existing row covers in `docs/verified-apis.md` §8.0 (a template never
   uses a kwarg the ledger doesn't cover, BG §0.3); name the starter on the
   framework's `website/content/frameworks/` page and in
   `website/content/cli/new.mdx`.

Run `python scripts/check_starter_templates.py <extra>` in an environment with
the extra installed, or `nox -s "starter-templates(<extra>)"`, before opening
the PR. Starters stay minimal (one tool, one model call): the demos in
`examples/` are where depth belongs.

### Fixture-driven tests — captures, not conveniences

`tests/fixtures/anypoint/` (test-only captures) and
`src/donkey_kit/simulator/_fixtures/` (the captures `simulate()`, `donkey mock`
and the `gateway` fixture replay, shipped in the wheel since #944) hold **real
captures** from a sandbox, not hand-written JSON. The error taxonomy is fixture-derived (BG §1.5), not
assumption-derived. If you need a new response shape, capture it for real — 
never hand-write a synthetic body — and cite the fixture's `§`-section in the
test docstring.

**A live capture is recorded as exactly three things:** the fixture files;
the regenerated integrity lock (`python -m donkey_kit.simulator.fixtures
--relock` — the reviewable "I re-captured this, I meant it" step); and one
row in the `docs/verified-apis.md` ledger carrying the date, the instance ID,
and the **tested** policy + gateway version: the version deployed when you
captured (read from `policy:list` or API Manager), written `deployed <asset>
<version>` and `gateway <version>`, never the version on the docs page (see
*Tested versions* in the ledger legend). If you did not record it, say
`deployed version not recorded`. Nothing else belongs in the repo — no
`docs/evidence/<issue>/` folders, and no committed local gate logs (pytest /
mypy / ruff / import-linter output); CI is the record for those. Deployment,
teardown, and inventory receipts go in the **PR description**, not a committed
file.

**Both fixture trees are integrity-locked, and editing either without
relocking fails CI (#752).** `python -m donkey_kit.simulator.fixtures
--relock` regenerates **two** lock files in one run:
`src/donkey_kit/simulator/_fixtures/fixtures.lock` (the ~25 files the
simulator serves; package data, shipped in the wheel) and
`tests/fixtures/fixtures.lock` (every file under `tests/fixtures/`; test-only,
never shipped — `tests/unit/test_fixture_integrity.py` pins that boundary too).
`--relock` is the **only** way to update either lock: a hand-edited fixture
byte with no matching lock change fails
`tests/unit/test_fixture_integrity.py` loudly, naming the drifted
file. There is no bypass flag.

**One command does the whole capture.** `scripts/capture_fixture.py` sends one
HTTP request, writes the `*.headers.txt` / `*.body.<ext>` pair, appends a
provenance line to the target directory's `README.md`, then runs the scrub and
`--relock` steps below for you:

```bash
python scripts/capture_fixture.py \
    --out-dir tests/fixtures/anypoint/model_wallet \
    --name responses.success \
    --method POST --url https://<sandbox-host>/v1/chat/completions \
    --header "client_id: $DONKEY_LLM_PROXY_CLIENT_ID" \
    --header "client_secret: $DONKEY_LLM_PROXY_CLIENT_SECRET" \
    --data '{"model": "openai/gpt-5.4-mini", "messages": [...]}' \
    --provenance "Captured 2026-10-05 against sandbox instance 123, model-wallet policy v2."
```

This is a **by-hand developer tool, not a CI step**: it makes one real request
to whatever `--url` names, so only a maintainer capturing a real sandbox
response runs it, never an automated agent against a live endpoint. Its own
tests (`tests/unit/test_capture_fixture.py`) exercise every code path offline
through `httpx.MockTransport`. `--out-dir` must sit under `tests/fixtures/` or
`src/donkey_kit/simulator/_fixtures/`, the two trees it scrubs and relocks,
and the script refuses a directory outside them before it sends anything.
`--name` must be a single basename, without separators, drive prefixes,
control characters, or `.` / `..`. Before sending, the script checks every
possible output and the provenance `README.md`: destinations must stay inside
the fixture roots and cannot be symlinks or non-regular files. It
requests `Accept-Encoding: identity` so the body it writes is the bytes on the
wire, and it refuses to write a compressed response. After it runs, review the
diff and confirm `scrub_fixtures.py --check` is still clean before committing
the fixture pair, the `README.md` update, and both regenerated locks together.
The script does not touch `docs/verified-apis.md`. If the capture verifies a
shape, flip its ledger row by hand.

Record **how to reproduce the shape** in the fixture index
(`python/src/donkey_kit/simulator/_fixtures/rejections/README.md`): one line giving the trigger
input and the policy configuration that produced it. If what you observed
differs from what the platform documents, record the discrepancy in the
ledger row (e.g. "schema documents 403, gateway returned 400") — the ledger
tracks reality, not the spec.

**No personal attribution in committed files.** Don't name contributors or
their organizations anywhere in the repo; the PR and git history record
authorship. Describe a non-team environment neutrally (e.g. "a contributor
Anypoint sandbox, not the DDK team sandbox, instance `NNN`") and **omit
organization/environment UUIDs and gateway hostnames**. This is why fixture
provenance records a neutral environment description plus the instance ID —
not an org id.

**Scrub every capture before you commit it.** A raw capture carries the
capturing tenant's identifiers: organization, environment and asset UUIDs,
correlation ids, gateway and identity-provider hostnames, and the upstream
provider's account headers (`openai-organization`, `openai-project`,
`anthropic-workspace-id`). Some fixtures ship in the wheel, and a PyPI release
can't be changed afterwards. So the procedure is **capture → scrub → relock**:

```bash
python scripts/scrub_fixtures.py tests/fixtures src/donkey_kit/simulator/_fixtures   # rewrite in place
python -m donkey_kit.simulator.fixtures --relock
```

Name both fixture trees. With no path the script scans only the files git
already tracks, so it skips a capture you have not yet added.

The scrub is deterministic: the same real value always maps to the same
placeholder (`00000000-0000-4000-8000-…`, `<name>.example.invalid`, an
8-digit `90dddddd` for a numeric API instance ID), so cross-file references
stay consistent. It also leaves every other byte alone, so byte-exact captures
stay byte-exact. An API instance ID maps the capturing tenant's layout, so it is
scrubbed like any other tenant identifier (#1992): a ledger row cites the proxy
by its asset name and the capture date, not the numeric ID. CI runs `scrub_fixtures.py --check`
over every tracked file and over the built wheel and sdist, and fails on any
UUID outside the script's `ALLOWED_UUIDS`, any `*.cloudhub.io` or
`*.herokuapp.com` host, any unscrubbed provider account header, or any API
instance ID (`api-instance-<digits>`, `instance_<digits>`, or a standalone
8-digit number starting with `2`). A UUID that
is genuinely public goes in `ALLOWED_UUIDS`, with a reason.

**Byte-exact captures.** When a capture must keep its exact bytes — CRLF in a
`.headers.txt`, no trailing newline — add a **narrow** `.gitattributes` entry
marking just those paths **`-text`** (never `binary`, which makes re-captures
undiffable in review). `-text` disables newline normalization while keeping
the file reviewable as text.

### `local_gateway` and `sandbox` — infra-gated, clean-skip by default

Both markers are declared in `python/pyproject.toml`. `local_gateway` is
exercised by `tests/conformance/test_simulator_boot.py` (and run in CI's `test`
job via `pytest -q -m local_gateway`); `sandbox` is exercised by
`tests/sandbox/` (#400), which calls the real provisioned proxies and never
runs in PR CI. It is opt-in locally, and the weekly
`.github/workflows/live-contract-check.yml` runs it against the
`openai-model-routing` proxy only, using the protected `live-sandbox`
environment's secrets (#753; see `tests/sandbox/README.md`).

- **`@pytest.mark.local_gateway`** boots the pure-Python local gateway simulator
  (BG §1.4) on a real TCP port — it needs the optional `[local]` extra
  (Starlette + Uvicorn) and nothing else; there is no Docker dependency, and
  donkey-development-kit does not support Omni/Flex Gateway Local Mode as a
  test surface (#661). Bind the simulator to a dynamically allocated port so
  parallel test workers don't collide, and keep the surface **gated behind the
  marker, off by default** — never run in plain unit tests.
  `donkey.simulate()` is **not** this harness: it injects a captured refusal
  in process, with no server and no port, so a plain unit test can use it.
- **`@pytest.mark.sandbox`** needs a real Anypoint sandbox and is gated by
  `DONKEY_SANDBOX_TESTS=1`. The suite (`tests/sandbox/`) calls the LLM Gateway
  proxies provisioned in `donkey-development-kit-provisioning`, each declared in a
  gitignored `proxies.toml` (copy from `proxies.toml.example`) that names a
  `base_url` plus the env vars holding that proxy's consumer creds. See
  `tests/sandbox/README.md`. It is the live twin of the fixture-driven
  `test_llm_proxy_contract.py`, and the path that captured the #253 rejection
  bodies against real proxies.

A test under either marker must **degrade to a clean skip** (not a failure) when
its prerequisite (the `[local]` extra / the env var) is absent — that's what "off by default" means. This
is deliberately *different* from the conformance kit's "never skip" rule: these
markers gate *infra availability*, so a clean skip is correct; the conformance
kit gates *framework support*, where a silent skip is not. Run them explicitly
with `pytest -q -m local_gateway` / `-m sandbox` (with the extra / env var in place).

**The suite is hermetic (#747).** An autouse fixture in `tests/conftest.py`
clears the proxy variables and every `OTEL_*`, `DONKEY_*` and `MULESOFT_*`
variable before each test, so a test that needs one sets it with
`monkeypatch.setenv`. pytest-socket allows only loopback and Unix sockets, so a
real outbound connection fails with `SocketConnectBlockedError`; pytest-timeout
fails any test that runs past 60s (raise it per test with
`@pytest.mark.timeout(...)`). `@pytest.mark.sandbox` tests are exempt from the
env clearing and the socket restriction, because they call the real proxies
with ambient credentials.

### `scripts/verify_frameworks.py` — signatures, outside pytest

This is the executable verification-discipline step for adapters' native constructor
signatures (`docs/verified-apis.md` §8): does the exact class we name exist and
accept the exact kwargs we pass, against the framework as actually installed.
`--live` adds one real completion round-trip (needs the three
`DONKEY_LLM_PROXY_*` env vars). The `adk.gemini` row needs a `Format=Gemini`
proxy, so its live check runs only when `DONKEY_GEMINI_PROXY_URL` is also set,
with a credential pair contracted on that proxy; otherwise it is skipped.
`--only <fw>` restricts scope (`--only adk` covers `adk` and `adk.gemini`);
`--emit-verified` prints `docs/verified-apis.md §8` markdown rows after maintainer sign-off. A
`_verify.blocked(...)`-guarded adapter correctly shows as `BLOCKED (verification discipline)`, not a
failure — don't "fix" the script to make a genuinely-blocked adapter pass.

### Commands

```bash
# from python/
pip install -e ".[llm,cli]" --group dev -c constraints/typecheck-and-lint-py3.11.txt
                                     # a dev env: the typecheck-and-lint job's install (Python 3.11, pip 25.1+)
nox -s <session>                     # one CI job, in its own env (the pre-PR gate)
pytest -q                            # full suite
pytest -q tests/unit                 # unit only (the base-only CI job)
pytest -q -m local_gateway           # opt-in local-gateway tests
pytest -q -m sandbox                 # opt-in sandbox tests
python scripts/verify_frameworks.py [--live] [--only <fw>] [--emit-verified]
```

---

## 3. Coding conventions

Walk this checklist before writing code under `python/src/donkey_kit/`; the
build plan has the rationale behind each rule:

- **`mypy --strict`, blocking.** The whole `src/donkey_kit` tree and the
  downstream public-API contracts under `tests/typecheck/` are strict-checked.
  Annotate every public signature; no untyped defs, no implicit `Any`, and an
  explicit `Any` only for a `*args`/`**kwargs` pass-through or an optional-dep
  seam listed in `pyproject.toml` (ruff `ANN401`). Prefer
  `X | None` over `Optional[X]` (ruff `UP` rewrites the old form), and put
  `from __future__ import annotations` at the top of every module (ruff `I002`).
  Don't silence a real signature mismatch with an unexplained `# type: ignore`
  — the `follow_imports = "skip"` override in `pyproject.toml` already makes
  every optional framework extra `Any`, whether or not it is installed, so
  `mypy` gives the same result in a `.[llm,cli]` venv and in one with every
  extra (#763). The adapters' real framework signatures are checked by the
  `adapter-contract` jobs and `scripts/verify_frameworks.py`, not by mypy.
  A new extra's import module joins that override in the same PR
  (`tests/unit/test_house_style_config.py` checks it).
- **Framework-free core & lazy imports.** `core/` depends on **httpx only** (the
  build plan allows pydantic too, but core imports none) — no agent framework,
  ever. Adapters import their framework **lazily,
  inside the method that uses it**, never at module top level; import the
  framework's *types* only under `if TYPE_CHECKING:`. This is what lets
  `import donkey_kit` succeed with no framework installed, and the `base-only`
  job enforces it. The layering (`integrations → tools → registry → llm → core`,
  lower never imports higher) is enforced by `lint-imports`, which also orders
  the rest of the package (the CLI, the dev-only siblings, `donkey` and
  `experimental`) and the modules inside `core/`. Both layer
  contracts are exhaustive: a new top-level module or core module is placed in
  `pyproject.toml` in the same PR. No library module imports the CLI. See
  [`ARCHITECTURE.md`](ARCHITECTURE.md#layered-architecture).
- **Small core modules.** A module in `core/` stays within 500 lines. The four
  already past it are held at their current size and may only shrink: lower a
  ratchet ceiling in the PR that shrinks the file, and drop the entry once it is
  within budget (`_OVERSIZED_CORE_MODULES` in `tests/unit/test_architecture.py`).
- **Verification guards.** Never invent an endpoint, header, or class
  name. Use `core/_verify.py`: `blocked("…")` where there's no defensible
  placeholder, `Unverified(...)` for an overridable best-guess that warns once.
  When a placeholder is confirmed, flip its row in `docs/verified-apis.md` **and**
  replace it with a plain constant together, never one without the other.
  Outside `core/_verify.py`, cite the ledger (`docs/verified-apis.md §N`) rather
  than restating a status or date; `scripts/check_verification_claims.py`
  enforces this in CI. Details in
  [`ARCHITECTURE.md`](ARCHITECTURE.md#verification-discipline).
- **Extras are floors, never ceilings.** No upper version pins in
  `pyproject.toml` — add `foo>=X`, never `foo<Y`. Known incompatibilities are
  documented in `docs/verified-apis.md §8.1` as dev constraints, not encoded as
  pins; the nightly matrix exists to surface breakage from newest releases early.
  Each floor is the lowest verified release (`docs/verified-apis.md §8.3`),
  and the nightly `lowest-direct` job installs it and runs the suites against
  it (#769). Changing a floor means that job's leg must still pass at the new
  floor: reproduce it with `uv pip install --resolution lowest-direct -e
  ".[local,<extra>]" --group dev` on Python 3.10, then
  `python scripts/check_floors.py --extras <extra>`.
  [ADR 0007](docs/adr/0007-dependency-policy.md) records the dependency
  policy. This does not apply to `python/constraints/*.txt` (below): those
  are exact, CI-only pins for reproducibility, not a `pyproject.toml` ceiling.
- **PR CI resolves from a lock (ADR 0007 rule 3).** The PR-gating jobs in
  `.github/workflows/ci.yml` install with
  `-c python/constraints/<combo>-py3.NN.txt` — one file per job's own exact
  extras/dev-group/Python combo, **never** a file merged or shared across
  combos — so a PR goes red only because of what it changed, never because an
  upstream package released that day. One file per combo, not per Python
  version, is load-bearing: `openai-agents`, `google-adk`, `crewai`, and
  `llama-index-llms-openai(-like)` each put a ceiling on a package
  (`websockets`, `regex`, `openai`) that a *different* combo's own compile
  resolves past, so a file merged across combos is unsatisfiable for whichever
  combo's ceiling it crosses (this shipped broken once, see
  `scripts/compile_constraints.py`'s module docstring — don't reintroduce
  merging to "simplify" the file count). The jobs that are deliberately a
  fresh resolve (`all-extra-resolves`, `adk-stacks`, `anthropic-stacks`, and
  everything in `.github/workflows/nightly-matrix.yml`, the canary ADR 0007
  rule 4 relies on) have no `-c` flag and must keep none. The lock also pins
  the release toolchain (`build`, `twine`, `hatchling`, the `release` group)
  and `uv` (the `lock` group) as tool-only combos; every `python -m build`
  step installs from `constraints/release-py3.11.txt` and builds with
  `--no-isolation` (#763). After each green nightly on `develop`,
  `.github/workflows/lock-refresh.yml` recompiles every file and opens or
  updates a `chore(deps): refresh the PR CI lock` PR (and an `(auto lane)` PR for the pins safe to merge unread)
  ([ADR 0011](docs/adr/0011-nightly-lock-refresh-pr.md),
  [`docs/ci.md`](docs/ci.md#lock-refreshyml-the-lock-bump)). An open
  `framework-release` issue is the other trigger: when
  `.github/workflows/framework-release-watch.yml` marks a framework release
  safe to bump and no bump PR carries it yet, refresh the lock for it
  ([`docs/ci.md`](docs/ci.md#framework-release-watchyml-one-release-at-a-time),
  #1066). **Refresh the lock by hand** in the PR that changes a dependency, or
  for a `framework-release` issue:
  ```bash
  cd python
  python scripts/compile_constraints.py   # needs `uv` on PATH (dev-time only; CI still uses plain pip)
  git diff constraints/ ../.pre-commit-config.yaml   # review before committing
  ```
  The script also moves the pre-commit hooks' ruff `rev:` and `import-linter`
  pin to the new typecheck-and-lint lock, which `tests/unit/test_noxfile.py`
  holds them equal to (#1206); commit that file with the lock.
  `python scripts/compile_constraints.py --check` recompiles every combo and
  exits 1 without writing if any file would change; because each combo is
  compiled on its own, a clean `--check` run also proves every committed file
  is still satisfiable for its own combo (an unsatisfiable combo makes `uv pip
  compile` fail outright, not produce a diff). `tests/unit/test_constraints_lock.py`
  is the cheap offline check that every combo's own direct dependencies are
  pinned in its own file, every `Combo` has its file(s) committed, every
  committed file maps back to a `Combo`, and every `adapter-contract` matrix
  leg has a matching `Combo` — catches drift between `_COMBOS`,
  `pyproject.toml`, and `ci.yml`, not a stale version (that needs the script's
  live `--check`). If you add a new extra or framework to a PR-gating job, add
  its combo to `_COMBOS` in `scripts/compile_constraints.py`, matching that
  job's install line's extras and `--group dev` flag exactly, in the same PR
  and refresh.
- **Every direct dependency is a reviewed decision.** Adding a package to
  `dependencies`, an extra, or a dependency group means adding its entry to
  `python/dependency_allowlist.toml` (why it is needed, and the review date) in
  the same PR, and removing a package means removing its entry. On a PR that
  adds a name, CI also checks that the project exists on PyPI and warns when it
  is young, abandoned, or one or two characters off another allowlisted name.
- **3.10 floor.** `requires-python = ">=3.10"`; CI matrix is 3.10 to 3.14,
  and the version classifiers match it. When the floor moves is set by
  [`docs/python-support.md`](docs/python-support.md).
  `tomllib` is stdlib only on 3.11+, so `tomli` is backfilled below 3.11;
  `typing-extensions` is pulled in below 3.12. Don't use 3.11+ syntax/stdlib
  without a backfill.
- **Value objects are frozen dataclasses** (`@dataclass(frozen=True)`), not
  pydantic models: config, catalog entries, registry assets and results. Change
  one by building a new instance (`dataclasses.replace(...)`, or a typed helper
  such as `DonkeyConfig.with_overrides(...)`), and type keyword-override bags
  with `TypedDict` + `Unpack`. A plain `@dataclass` is only for mutable internal
  state. pydantic is used only at an external-schema boundary, where the SDK
  validates a document it doesn't control. No module has one today, so
  `pydantic` is not a base dependency and the `pydantic.mypy` plugin is off;
  `tests/unit/test_base_install_deps.py` and the `base-only` job keep it that
  way (#730). See
  [ADR 0001](docs/adr/0001-value-objects.md). The package ships `py.typed`
  (PEP 561) — keep the public API fully annotated so downstream users get types.
- **Public API surface.** Every public module (no `_` in its path) declares a
  sorted `__all__` (ruff `RUF022`). Every SDK type in a public `Donkey` or
  `ToolsFacade` signature is exported from `donkey_kit`. Every one in a
  `ToolSet` signature is exported from `donkey_kit` too, or is listed as
  provisional with the public module that exports it. No class name means two
  different types across those `__all__` lists
  (`tests/unit/test_public_api_surface.py`). The stable surface, which is
  `donkey_kit.__all__` plus the public members of `Donkey`, `ToolsFacade` and
  `ToolSet`, is snapshotted in `tests/unit/test_public_api_snapshot.py`
  (ADR 0006 rule 4). The exception is a member whose docstring says
  `Provisional (ADR 0020)`: the snapshot lists it in `PROVISIONAL_MEMBERS`
  instead, and it may change in a minor release with a migration note
  ([ADR 0020](docs/adr/0020-provisional-members-of-stable-classes.md)). A PR
  that changes that surface updates the snapshot in the same diff, using the
  command in the test's failure message. A type that exists only for a
  verification-blocked surface goes in `donkey_kit.experimental`, not
  `donkey_kit.__all__` (#730); a name moved there keeps a deprecated
  `donkey_kit.<name>` alias for a release. Submodule paths are not API. Don't
  reach into another object's private members (ruff `SLF001`): the dev-only
  simulator and conformance siblings go through `donkey_kit._testing`, and each
  remaining exception carries a `# noqa: SLF001` with its reason. No top-level
  package imports another's private names (`from ..core.config import _X`), or
  a private module other than the named seams (`core._verify`, `core._wire`,
  `_testing`, `integrations._base`).
- **Three ergonomic forms per governed surface** — the `donkey.<framework>`
  factory, a `connection_kwargs()` accessor, and a module-level factory. Keep all
  three when adding an adapter (they must stay in lockstep). Hand the framework
  the SDK's shared client wherever its constructor takes one, and pass every
  URL override the factory accepts through `_allow_endpoints(...)` before the
  framework import, so it gets the https check and joins the checked endpoints.
- **One adapter contract, one roster** (#726, ADR 0004). An adapter declares
  `factories`, a read-only mapping from each factory method's name to its
  frozen `AdapterCapabilities`, with the default factory first. Every
  `connection_kwargs()` builds on `self._connection()` (pass the factory name
  for a non-default factory), never on `cfg.validated(...)` directly, so the
  token-mode guards run for it. The adapter set is declared once, in
  `ADAPTERS`. Adding an adapter means a roster entry plus the places
  `tests/unit/test_adapter_roster.py` checks against it: a pyproject extra, the
  import-linter independence contract, a mypy override for the framework, a
  `Donkey` annotation, a `scripts/verify_frameworks.py` row per factory, an
  `examples/<name>/main.py`, and `KNOWN_LIMITATIONS` rows that match its
  capabilities.
- **No classification in an adapter** (#724, ADR 0002). Typed refusals reach
  the caller through the one bridge in `core/refusals.py`
  (`donkey_kit.typed_refusals()`, applied by `donkey.run()` and
  `@donkey.governed`). An adapter never calls `classify()` itself. If the
  framework wraps the client's error in an exception with no request or
  response on it, add a module-level translator that only unwraps it, by
  handing its cause back to `core.refusals.translate()`, and name it in the
  adapter's `AdapterSpec.refusal_translator`. Import the framework lazily
  inside the translator.
- **Citation habit.** When code encodes a spec decision, cite it in the
  docstring/comment so reviewers and future-you can find the rationale: `BG §N.N`
  for build-guide scope (e.g. `# budget parsed at the response hook (BG §1.3)`),
  a standing invariant by its `§` label or name (`§1.1`, verification
  discipline), or a `Phase N`. A principled deviation gets a leading comment
  naming what it trades against.
- **Docstrings on every public symbol.** Each public class, method and function
  in `src/` has a docstring (ruff `D101`-`D103`, blocking; tests, examples and
  scripts are exempt). Say what it does, its key parameters and the errors it
  raises (Google-style `Args:` / `Raises:`), and on a main entry point link its
  page on <https://docs.donkey-kit.dev/>, since that is what `help()` and an IDE
  hover show.
- **Trademark-descriptive language (the trademark/support boundary).** "Agent Fabric", "Anypoint", "Omni
  Gateway", and "MuleSoft" are Salesforce trademarks. Write the package as a
  descriptive, third-party SDK for *consuming* Agent Fabric, never as a
  first-party or official Salesforce product.
- **Never commit secrets.** `.donkey-kit.local.toml`, `donkey.lock.local`, and
  `.env` are gitignored. Put secrets in `.donkey-kit.local.toml` (the SDK
  merges it key by key into `.donkey-kit.toml`) or in environment variables, never in the
  committed `.donkey-kit.toml`; the SDK warns if it finds one there. A URL read
  from either working-directory file only receives credentials from those same
  files (loopback hosts included), unless `DONKEY_TRUST_PROJECT_CONFIG=1` is set (see
  `website/content/reference/configuration/index.mdx`). In `jwt` mode an
  `llm_proxy_url` from those files always needs the environment or the opt-in,
  because the JWT never comes from a file. Both working-directory files must be
  regular files or links that stay inside the working directory. The LLM proxy authenticates on
  a `client_id`/`client_secret` header pair (consumer auth), separate from any
  Anypoint control-plane credential.
  Local tooling config is gitignored too: `.mcp.json`,
  `.claude/settings.local.json` and the `artifacts/` run-output directory. To
  share an MCP client config, commit it under another name (for example
  `.mcp.json.example`) and reference credentials through `${ENV_VAR}`
  interpolation, never inline values. gitleaks scans every commit (pre-commit
  hook and the `secret-scan` CI job), and GitHub push protection is on. To
  silence a false positive, allowlist the exact synthetic value in
  `.gitleaks.toml`, never a path alone. The one path-scoped allowlist (hyphenated
  sentinels such as `csecret-logging-test-9b1e` under a `tests/` directory) also
  requires the value's shape, and covers only the org's own
  `ddk-credential-assignment` rule (#2096), never the upstream rules.
- **No dead parameters or stale suppressions.** An argument a function never
  reads is removed (ruff `ARG`); when an override, protocol or blocked stub fixes
  the signature, it stays with a `# noqa: ARG00x` naming that API, or with a
  `per-file-ignores` entry for a module of blocked stubs; a `# noqa` that suppresses nothing is deleted (ruff `RUF100`); and an
  `except` that only re-raises is dropped (ruff `TRY203`).
- **Error contract.** Every `DonkeyError` subclass ships its own non-empty
  default `remediation` (overridable, never blank) and is exported from
  `donkey_kit`, as is `classify`; an error only a verification-blocked surface
  raises is exported from `donkey_kit.experimental` instead (#730). A domain failure raises a `DonkeyError`
  subclass, never a builtin exception.
- **One source of truth, no dead code.** Gateway header names live only in
  `core/_wire.py`; import them, never retype the string. Each env var is named
  once, in `core/config.py`'s field table. Code nothing in `src/` uses is
  deleted (`vulture`); a name used only from outside `src/` goes in
  `vulture_whitelist.py` (its docstring says when), and a public symbol is
  deprecated with a `DeprecationWarning` before it is removed.

### Rule-to-enforcement map

The style guide is the config (#721): every rule above is enforced by a tool or
a test in the pre-PR gate, or is marked review-only. When you add a
rule, add its row; a rule that nothing can check is a review note, not a rule.

| Rule | Enforced by | Where it runs |
| --- | --- | --- |
| `mypy --strict`, annotated public API | mypy `strict = true` over `src/donkey_kit` and `tests/typecheck/` | `typecheck-and-lint`: `mypy` |
| Examples type-check too | mypy `--strict`, one `python/examples/` directory per run | `typecheck-and-lint` (LangGraph: `langgraph-demo`) |
| No explicit `Any` outside listed seams | ruff `ANN401` (`allow-star-arg-any`; seams in `per-file-ignores`) | `ruff check .` |
| No unexplained `# type: ignore` | mypy `warn_unused_ignores` (part of `strict`) catches stale ones; the explanation is review-only | `mypy` |
| `X \| None`, PEP 585/604 syntax | ruff `UP`, `FA` | `ruff check .` |
| `from __future__ import annotations` in every module | ruff `I002` (`isort.required-imports`) | `ruff check .` |
| Formatting is the formatter's (#765) | `ruff format` (`[tool.ruff.format]`; the byte-exact fixtures excluded) | `typecheck-and-lint`: `ruff format --check .`; pre-commit hook |
| Framework-free core, layering | import-linter contracts in `pyproject.toml` (whole-package and in-core layers, both exhaustive; the CLI on top, so nothing imports it; the root package loads only production layers; core's forbidden third-party packages, #729); `tests/unit/test_architecture.py` (core's third-party imports as an allowlist, imports inside functions included; `import donkey_kit` in a fresh interpreter loads no dev-only module or the CLI) | `lint-imports`, `pytest` |
| Small core modules (#729) | `tests/unit/test_architecture.py` (500-line budget; a ratchet for the five modules already past it) | `pytest` |
| Lazy framework imports | `import donkey_kit` and `tests/unit` with no extras installed | `base-only` job |
| Verification guards | `scripts/check_verification_claims.py` (no status claims outside `core/_verify.py`); not inventing a value is review-only | `typecheck-and-lint` |
| Extras are floors, never ceilings | `tests/unit/test_house_style_config.py` (only `>=`/`!=` specifiers) | `pytest` |
| Declared floors are the tested floors (#769) | `scripts/check_floors.py` after a `--resolution lowest-direct` install, per extra; `tests/unit/test_support_matrix.py` keeps the legs in step with `ADAPTERS` | `lowest-direct` (nightly) |
| Which framework extras co-install is generated, not prose (#769) | `scripts/coinstall_matrix.py --check` against `docs/co-installability.md` | `co-installability` (nightly) |
| Every direct dependency is a reviewed decision (#936) | `tests/unit/test_house_style_config.py` (every declared name has a `dependency_allowlist.toml` entry with a reason and date, and no stale entry); `scripts/check_new_dependencies.py` (a new name exists on PyPI; age, staleness and lookalike warnings) | `pytest`; `new-dependencies` (PRs) |
| No placeholder git identities in PR commits (#1048) | `scripts/check_commit_identities.py` (author, committer and `Co-authored-by` trailers; a squash merge turns each PR-commit author into a trailer on `develop`) | `commit-identities` (PRs) |
| 3.10 floor | `requires-python`, ruff `target-version = "py310"`, mypy `python_version = "3.10"`, the 3.10 leg of the `test` matrix | `ruff`, `mypy`, `test` |
| `py.typed` shipped | `py.typed` presence in `tests/unit/test_house_style_config.py` | `pytest` |
| Value objects are frozen dataclasses; pydantic only at external-schema boundaries (#723) | Review-only: ADR 0001 records the decision; no tool checks it. That no base module imports pydantic is checked by `tests/unit/test_base_install_deps.py` and the `base-only` job | review, `pytest`, `base-only` job |
| An ADR for any change to an `ARCHITECTURE.md` invariant, an import-linter contract, the API stability tiers or the dependency policy (#731) | The **ADR needed?** checkbox in `.github/pull_request_template.md`; `scripts/check_adr_needed.py` (the `ADR reminder` workflow) warns when a PR changes `ARCHITECTURE.md`, the dependency-policy files or an import-linter contract and the box says No, says nothing, or says Yes with no ADR. Advisory, never a gate; process in `docs/adr/README.md` | `adr-reminder` (advisory) |
| Every issue is checked against the standards, and a pasted credential is flagged (#2022) | `scripts/check_issue_standards.py` (the `Issue standards` workflow) posts one sticky comment on each opened, edited or reopened issue; `tests/unit/test_check_issue_standards.py` covers the rules, the team and community renders, and that a credential is never echoed. Advisory, never a gate | `pytest` |
| Three ergonomic forms per adapter | `tests/unit/test_adapter_ergonomics.py`, `tests/unit/test_adapter_capabilities.py` (every declared factory over the whole roster) | `pytest` |
| One adapter contract, one roster (#726) | `tests/unit/test_adapter_capabilities.py` (`AdapterProtocol`, frozen per-factory capabilities that match the governed kwargs, every `connection_kwargs()` through `_connection()`, token-mode refusals); `tests/unit/test_adapter_roster.py` (`ADAPTERS` against the extras, import-linter, mypy overrides, `Donkey` annotations, exemptions, nightly matrix, examples, `verify_frameworks.py`) | `pytest` |
| No classification in an adapter (#724) | `tests/unit/test_refusal_bridge.py` (no adapter module calls `classify(`; every adapter exposes the shared bridge) | `pytest` |
| Every `donkey new agent` starter runs, offline, on the current and the oldest supported frameworks (#2189, #2190) | `scripts/check_starter_templates.py <extra>` (the written tree equals the template, ruff and `mypy --strict`, the project's tests, `donkey test --agent agent:build`, `donkey scan` finds one agent and one tool, no credential in the environment); `tests/unit/test_noxfile.py`, `test_constraints_lock.py` and `test_adapter_roster.py` keep the legs, locks and roster in step with the shipped starters | `starter-templates (<extra>)`; nightly `starter-templates (<extra>, fresh \| floors)` |
| Citation habit | Review-only: no tool can tell whether a comment should cite a spec section | review |
| Trademark-descriptive language | Review-only | review |
| Never commit secrets | `.gitignore` entries; the committed-file secret warning in `tests/unit/test_config_endpoint_trust.py`; gitleaks (`.gitleaks.toml`, with the seeded-credential check in `tests/unit/test_gitleaks_config.py` and the `secret-scan` job, #2096); GitHub push protection | `pytest`, `secret-scan`, pre-commit hook, `git push` |
| Hardened Actions supply chain (#757) | `tests/unit/test_workflow_supply_chain.py` (every `uses:` on a full SHA with a `# vX.Y.Z` comment, no checkout keeps the token, OIDC and Pages writes on the publish and deploy jobs only, Dependabot, CODEOWNERS and binary-image rules present); actionlint and zizmor over `.github/`, zizmor over `action/`; `pip-audit` on a fresh base and `.[all]` resolve; `dependency-review` (PRs) | `pytest`; `workflow-lint`, `pip-audit`, `dependency-review` |
| No tenant identifiers in tracked files or built dists (#821) | `scripts/scrub_fixtures.py --check` (UUIDs outside `ALLOWED_UUIDS`, platform hosts, provider account headers, API instance IDs) | `typecheck-and-lint`, `base-only` (wheel), publish workflows (wheel + sdist) |
| No dead parameters or stale suppressions | ruff `ARG`, `RUF100`, `TRY203` | `ruff check .` |
| Function complexity ceiling (#2091) | ruff `C901`, `max-complexity = 10`; functions over it before the rule carry a `# noqa: C901` baseline on their `def` line (delete it when you split one; never add one to new code); `tests/unit/test_complexity_gate.py` proves a new over-ceiling function fails. `tests/` and `scripts/` are exempt | `ruff check .`, `pytest` |
| Security lint and no assert guards (#2090) | ruff `S` (flake8-bandit) on `src/`; each ignore in `per-file-ignores` or inline states its reason; a guard on a value that may be `None` is a typed raise (`ConfigError`, `RegistryError`), never an `assert`, which `python -O` strips (`tests/unit/test_typed_guards.py`); an `assert` kept for type narrowing carries `# noqa: S101` and a comment saying why | `ruff check .`, `pytest` |
| Logging convention (#717) | ruff `BLE`, `LOG`, `G`; `tests/unit/test_logging.py` (DEBUG records for retry and 401 refresh; no header value in any record) | `ruff check .`, `pytest` |
| No credential in logs, exceptions, spans or `donkey doctor` output (#2095) | `tests/unit/test_credential_redaction.py` (sentinel secrets sent through the real async and blocking transports; every log record, exception chain, span and the doctor text and JSON output checked, after proving the secrets reached the wire) | `pytest` |
| Public API surface (#719) | ruff `RUF022`, `SLF001`; `tests/unit/test_public_api_surface.py`; `tests/unit/test_public_api_snapshot.py` (the stable surface, #1425); `tests/unit/test_architecture.py` (no cross-package private import, #729) | `ruff check .`, `pytest` |
| Docstrings on public symbols (#722) | ruff `D101`-`D103` on `src/`; `tests/unit/test_public_docstrings.py` (summary + docs link on the headline entry points) | `ruff check .`, `pytest` |
| Error contract (#715) | `tests/unit/test_error_taxonomy.py` (every `DonkeyError` exported from `donkey_kit` or `donkey_kit.experimental`, own non-empty overridable remediation; `classify` exported); "never a builtin exception" is review-only | `pytest` |
| One source of truth, no dead code (#720) | `tests/unit/test_wire_names.py` (no gateway header literal outside `core/_wire.py`); `vulture` with `vulture_whitelist.py`; deprecate-before-remove is review-only | `pytest`, `typecheck-and-lint`: `vulture` |

Self-review before pushing = the pre-PR gate in Section 1 (`nox`, every job;
`nox -s typecheck-and-lint test-3.11` while you work), plus `verify_frameworks.py`
if you touched adapters.

### Logging

- **One logger per module that logs:** `_log = logging.getLogger(__name__)`.
  Never hard-code a logger name. The package root (`donkey_kit/__init__.py`)
  attaches a `NullHandler` to `"donkey_kit"` and nothing else: the application
  owns handlers, levels, and formatting.
- **DEBUG** for what the SDK does on the caller's behalf: each retry (status,
  attempt, delay), the 401 token refresh, fallbacks (a gateway routing fallback
  that is not retried, an auth provider falling through), and the OTLP export
  bootstrap.
- **WARNING** only for a condition the user can act on. A one-time
  configuration problem the user must fix is usually a `warnings.warn(...)`
  category instead (see `TelemetryExportWarning`).
- **Never log a header value**, a request body, or an exception message that
  could echo one. Log the method, host, and path (no query string), the status,
  and type names. `tests/unit/test_logging.py` asserts that no record carries a
  sent credential.
- **No silent swallowing.** An `except` that does not re-raise either logs
  the exception type without its message or traceback when a provider or
  callback can carry secrets, or says inline why the failure is expected.
  Ruff selects `BLE`, `LOG`, and `G`, so a blind `except Exception` needs a
  `# noqa: BLE001 — <reason>` that states the reason. Pass log arguments
  lazily (`_log.debug("%s", x)`), never as an f-string.
- **Keep the docs in step.** The "Debug logging" section of
  `website/content/telemetry.mdx` tells consumers how to turn these records on
  and lists what each module logger records. A new DEBUG record, a renamed
  logger, or a change to what a record may carry updates that table in the same
  PR.

---

## 4. Docs-sync rule

`website/` (Nextra) describes how the SDK behaves from a consumer's
perspective. When code changes what the SDK does — or which platform facts it
depends on — the docs must change *with it*, or the drift is discovered by a
confused adopter instead of at review time.

Some facts are generated, so they can't drift: `python scripts/generate_docs.py`
(from `python/`) writes the PyPI README (`python/README.md`, from the root
`README.md`), the settings index in `reference/configuration/index.mdx`, the CLI
command reference in `cli/index.mdx`, the adapter capabilities table in
`frameworks/index.mdx`, and the whole Python API page (`reference/api.mdx`).
Edit the code, the docstring or the root README, run the script, and commit the
result; never edit a `BEGIN GENERATED` region by hand.
`tests/unit/test_generated_docs.py` fails when a committed copy is stale, and
`--check` reports the same without writing. Everything else is a PR-time
discipline with two automated backstops (#797):

- **The docs-sync reminder.** [`python/scripts/check_docs_sync.py`](python/scripts/check_docs_sync.py)
  holds every row of the table below as data, and the `Docs-sync reminder`
  workflow runs it on every PR that touches `python/src/donkey_kit/`,
  `docs/verified-apis.md`, `docs/unsupported-boundary.md` or `README.md`. A surface
  whose code changed without any of its mapped pages gets a warning annotation
  on the PR. It never fails the build; it is the prompt to do one of the two
  things below. Run it locally with
  `python scripts/check_docs_sync.py --base origin/develop`. When you change a
  row here, change the script's `SURFACES` with it; its unit test fails if a
  mapped page or code path does not exist, or if the workflow's `paths:` filter
  misses a mapped file outside the package.
- **The video-sync gate.** Unlike the reminder above, this one blocks.
  [`python/scripts/check_video_sync.py`](python/scripts/check_video_sync.py)
  reads the same surface -> page map plus the page map `website/data/videos.json`
  (each gallery video's docs `page`) and the published manifest
  `website/public/videos.json`: code that changes under a surface whose page
  carries a **published** video makes that video stale. The `video-sync` job in
  `ci.yml` (part of `ci-ok`) fails the PR until the video is re-recorded and
  republished first (the video-making skill's `gallery/publish.sh`), and the
  video's entry in `website/public/videos.json` changes in the same diff (its
  `dur` and `mb` move on a re-publish, and its `rev`, a hash of the published
  file, moves with every new recording even when those two do not). A video with no manifest entry is
  "coming soon" and never blocks; docs, tests and the ledger are not code.
  A video entry in `website/data/videos.json` may carry a `code` list of globs
  (relative to `python/src/donkey_kit/`) naming the code it actually shows; it is
  then stale only when a changed file matches one. `ddk-new-agent` lists only
  the LangGraph starter, so another framework's starter, a `new mcp` template or
  an additive change to the shared `new.py`/`_starter.py` does not stale it
  (#2231, #2239). Edit the LangGraph starter, or change what `new agent`
  writes, and re-record. The entry may also carry a `symbols` map, from a file
  (relative to `python/src/donkey_kit/`) to the top-level `def`, `class` or
  assignment names the video shows: a changed file that has an entry blocks the
  video only when the syntax tree of one of those names differs from the
  branch's merge base (comments and formatting do not count; a new, deleted or
  unparsable file, and a name the file does not define, count as a change, so a
  bad entry blocks rather than exempts). It cannot see code a listed name calls,
  so list the helpers and constants the video's output depends on. `ddk-init-doctor` and `ddk-scan-scaffold` do not list
  `cli/doctor.py`: the generated-project checks (#2196) run only inside a
  generated project, which those demos never enter. If `donkey doctor` ever
  changes what the init demo prints, re-record and add `cli/doctor.py` back.
  Run it locally with `nox -s video-sync` (or
  `python scripts/check_video_sync.py --base origin/develop`).
  There is no waiver: a refactor that truly leaves the picture unchanged still
  re-publishes the video.
- **The snippet check.** [`python/scripts/check_doc_snippets.py`](python/scripts/check_doc_snippets.py)
  (run by `tests/unit/test_check_doc_snippets.py`) checks every Python fence in
  the READMEs, `MIGRATION.md` and `website/content/` against the installed SDK:
  imports, `donkey.<attr>` chains and call kwargs, so a renamed parameter fails
  CI on the page that still uses the old name. Pages marked `status: roadmap`
  are exempt, and a `status: live` page may not call an API that raises
  `_verify.blocked(...)`. The status vocabulary is in
  [`website/README.md`](website/README.md).

The surface→page map (code paths under `python/src/donkey_kit/` unless they
start with `docs/` or are `README.md`, pages under `website/content/`):

| Code surface | Docs page(s) |
| --- | --- |
| `core/errors.py` | `errors.mdx`, `governance/gateway-policies/models.mdx` |
| `core/config.py`, `core/endpoints.py` | `reference/configuration/index.mdx` |
| `core/auth.py` | `reference/configuration/auth.mdx` |
| `core/_verify.py`, `docs/verified-apis.md` | `reference/unsupported-boundary.mdx`, and any page that states the changed status (`roadmap.mdx`, `frameworks/index.mdx`) |
| `core/budget.py` | `budget.mdx` |
| `core/reactions.py`, `core/transport/*` `_on_refusal` | `refusal-handlers.mdx` |
| `core/approvals.py`, `core/toolspec.py` (`@donkey.tool(approval=...)`, `donkey.approvals`) | `hitl/index.mdx`, `decorators.mdx` |
| `core/telemetry.py` | `telemetry.mdx`, `correlation.mdx` |
| `core/cost.py` | `cost-attribution.mdx` |
| `core/lastcall.py` | `reference/last-call.mdx`, `frameworks/routing.mdx` |
| `llm/*` | `quickstart.mdx`, `feature-overview.mdx` |
| `simulator/*` | `simulator/index.mdx`, `simulator/mcp.mdx`, `simulator/a2a.mdx` |
| `conformance/*` | `testing.mdx` |
| `donkey.py` (the `Donkey` facade: `from_env`, `run`, `simulate()`, `tools`) | `quickstart.mdx`, `testing.mdx`, `reference/configuration/index.mdx` |
| `integrations/<fw>.py` | `frameworks/<fw>.mdx` + `examples/<fw>.mdx` (note `openai_agents.py` → `frameworks/openai.mdx`, `examples/openai-agents.mdx`); `frameworks/index.mdx` if the roster or an adapter's depth changes |
| `registry/criteria.py`, `registry/introspect.py`, `registry/models.py`, `tools/filter.py` | `registry/discovery/mcp.mdx` |
| `registry/publication.py`, `registry/exchange.py` | `registry/publish/publication.mdx`, `registry/publish/index.mdx` |
| `tools/session.py` | `tool-access/binding.mdx` |
| `a2a/_server.py` (the `donkey.serve()` listener) | `registry/serve.mdx` |
| `a2a/client.py` (`donkey.a2a.send()` / `stream()`) | `a2a/call.mdx` |
| `cli/*` (`init`, `doctor`, `mock`, `dev`, `test`, `scan`, `publish`, `verify`, `expose`, `preflight`), except `cli/new.py`, `cli/_starter.py`, `cli/__init__.py` and `cli/_templates/*` | `cli/index.mdx`, `cli/setup.mdx`, `cli/local.mdx`, `cli/ship.mdx` (the site has no provisioning section; don't add one, the control plane is refused, ADR 0008 in `docs/adr/`) |
| `cli/new.py`, `cli/_starter.py`, `cli/__init__.py`, `cli/_templates/*` (`donkey new` and its starters, #2184, #2186; no gallery video shows it yet, #2198) | `cli/index.mdx`, `cli/new.mdx` |
| `experimental.py` | `reference/unsupported-boundary.mdx`, plus the page of the surface whose types moved (`registry/publish/publication.mdx`, `registry/discovery/mcp.mdx`) |
| `README.md` (install/status/extras) | `quickstart.mdx`, `index.mdx` |

`docs/verified-apis.md` is not "engineering-internal" for this purpose: when
a row moves to **`VERIFIED (LIVE)`**, the same PR must remove **every**
remaining "unverified / documented-only / pending capture" claim about that
shape, so one surface never says "live" while another still says "planned" or
"pending." Sweep, in the same PR:

- `classify()` and the related docstrings in `python/src/donkey_kit/core/`
  (notably `core/errors.py`);
- `website/content/reference/unsupported-boundary.mdx` (the one boundary list;
  `docs/unsupported-boundary.md` is only a pointer to it);
- `website/content/**` **and** the generated `website/public/**` copies
  (regenerate with `npm run generate:llms`);
- the fixture index (`python/src/donkey_kit/simulator/_fixtures/rejections/README.md`);
- the affected test module docstrings.

Do **not** touch the top-level `README.md` status banner for an individual
fixture/row flip — that banner tracks milestone/release-level posture, not a
single shape going live, and moves only when the overall status does.

For every surface a PR touches, do **one** of:

1. **Update the mapped page in the same PR** — re-read it top to bottom against
   the diff and rewrite the affected sections. Preferred; follow-ups decay. Do
   this especially when the delta is mechanical or a developer hitting the merged
   change would otherwise be actively misled.
2. **File a `documentation`-labeled follow-up issue** referencing the PR, titled
   `docs: update <page>.mdx for <change> (follow-up to #<pr#>)`, cross-linked
   from the PR. Use this when the delta needs a whole new page or a separate
   review pass, or when the behavior is still behind a `_verify.blocked(...)`
   guard.

**Merging with neither a docs update nor a linked follow-up is not allowed.** The
same rule extends to [`ARCHITECTURE.md`](ARCHITECTURE.md) and this file: a change
that invalidates something they state must update them in lockstep, or record the
divergence as an intentional decision.

### The one deliberate duplication — and its drift risk

The install + env-var *Configure* block and the per-framework "manual equivalent"
snippet are intentionally duplicated between the consumer docs pages and the
`python/examples/<fw>/README.md` files: the docs page is for *reading*, the
example README is for *running it in place*, and that redundancy is a deliberate
definition-of-done item, not an accident. **The website page is canonical**;
the example READMEs cross-link to it. Because nothing enforces this
correspondence automatically, it is a **manual-sync drift risk**: when you change
an install command, an env-var name, or a framework's construction snippet in one
place, update the paired copy in the same PR. When in doubt, treat the website
page as the source of truth and reconcile the example README to it.

---

*"Agent Fabric", "Anypoint", and "Omni Gateway" are Salesforce trademarks; this
project is a descriptive, non-first-party SDK for consuming those capabilities
(the trademark/support boundary).*
