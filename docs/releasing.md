# Releasing `donkey-kit` to PyPI

Maintainer-facing reference for how a release becomes an installable package:
the **version & naming convention** it follows, and the **PyPI publish** wired as
two workflows, `.github/workflows/publish-pypi.yml` and
`.github/workflows/publish-testpypi.yml` (#206, #410, #674), with a third,
`.github/workflows/release-draft.yml`, that drafts the GitHub Release for a
pushed tag (#2122). The branch model and the
**promotion merge** that puts release content on `main` (squash to `develop`,
no-fast-forward merge to `main`) live in
[`CONTRIBUTING.md` §1](../CONTRIBUTING.md#1-branch-pr--release-workflow).
The exception path, a fix that lands on `main` without waiting for a
promotion, is covered under [Hotfix releases](#hotfix-releases).

Everything below is self-contained — you should not need any other document to
cut a release.

<!-- toc -->
**Contents**

- [Versioning & naming](#versioning--naming)
  - [The pre-release ladder](#the-pre-release-ladder)
  - [Tags](#tags)
  - [The version string lives in one file](#the-version-string-lives-in-one-file)
- [How a release reaches PyPI](#how-a-release-reaches-pypi)
  - [Cutting the Release](#cutting-the-release)
- [Release gates](#release-gates)
  - [The acceptance run](#the-acceptance-run)
  - [Docs-only promotions](#docs-only-promotions)
- [Hotfix releases](#hotfix-releases)
  - [Merge mechanics](#merge-mechanics)
  - [Docs hotfix: no version](#docs-hotfix-no-version)
  - [Package hotfix: next patch, milestones shift](#package-hotfix-next-patch-milestones-shift)
- [The public API surface semver governs](#the-public-api-surface-semver-governs)
- [One-time human setup: register the Trusted Publisher](#one-time-human-setup-register-the-trusted-publisher)
<!-- tocstop -->

## Versioning & naming

`donkey-kit` version strings are **PEP 440** (not raw SemVer), so they normalise
cleanly on PyPI. The version is **not invented per release** — it is the version
of the **milestone being shipped**. The milestone titles are the ground truth
(quote them verbatim, em-dash included):

| Milestone (exact title) | Ships version |
| --- | --- |
| `Phase 1 — Build the MVP (0.1.0)` | `0.1.0` |
| `Phase 1.1 — Stabilize the MVP (0.1.1)` | `0.1.1` |
| `Phase 1.2 — Stabilize the MVP (0.1.2)` | `0.1.2` |
| `Phase 1.3 — Stabilize the MVP (0.1.3)` | `0.1.3` |
| `Phase 2 — Differentiate, go beyond (0.2.0)` | `0.2.0` |
| `Phase 2.1 — Consolidate Phase 2 (0.2.1)` | `0.2.1` |
| `Phase 2.2 — Consolidate Phase 2 (0.2.2)` | `0.2.2` |
| `Phase 2.3 — CLI onboarding and scaffolding (0.2.3)` | `0.2.3` |
| `Phase 3 — Platform capabilities (0.3.0)` | `0.3.0` |
| `Phase 4 — Enterprise readiness (0.4.0)` | `0.4.0` |
| `Phase 4.1 — Consolidate Phase 4 (0.4.1)` | `0.4.1` |
| `Phase 4.2 — Consolidate Phase 4 (0.4.2)` | `0.4.2` |
| `Phase 5 — Ecosystem rollout (0.5.0)` | `0.5.0` |
| `Phase 5.1 — Consolidate Phase 5 (0.5.1)` | `0.5.1` |
| `Phase 5.2 — Consolidate Phase 5 (0.5.2)` | `0.5.2` |
| `Phase 5.3 — Consolidate Phase 5 (0.5.3)` | `0.5.3` |
| `Phase 6 — TypeScript port (0.6.0)` | `0.6.0` |
| `Release 1.0.0` | `1.0.0` |

Patch milestones (`Phase N.M`) are added as they're created, so keep this
table in step with them: add a row for each new milestone, and rename the rows
when a [package hotfix](#package-hotfix-next-patch-milestones-shift) shifts
their versions.

A milestone ships its **final** version only when it reaches **0 open issues**.
The `Verification` and `Upstream gaps` milestones have no version and never ship
— they are standing verification discipline gates, not releases.

### The pre-release ladder

Before a milestone is complete, promotions still land on `main` (docs, spec, and
scaffolding ahead of the feature work), and each gets a **pre-release** version
on the ladder toward the milestone's final version. The PEP 440 segments sort so
every pre-release is strictly less than the final, and PyPI orders them
correctly:

```
X.Y.Z.dev0  <  X.Y.Z.dev1  <  …  <  X.Y.Za1  <  X.Y.Zb1  <  X.Y.Zrc1  <  X.Y.Z
   dev0            devN            alpha 1       beta 1      rc 1        final
```

Every rung can reach TestPyPI, by a manual dispatch from `develop`: `.devN`
snapshots, `aN` / `bN` / `rcN` candidates, and a final `X.Y.Z` staged there
for the acceptance run before its production upload. Only a final `X.Y.Z`
reaches production PyPI, through a non-pre-release GitHub Release. Amber boxes
are indexes a build lands on. The grey box is the dead end for pre-release
GitHub Releases.

```mermaid
flowchart LR
  dev0["X.Y.Z.dev0"] --> devN["X.Y.Z.devN"]
  devN --> a1["X.Y.Za1"]
  a1 --> b1["X.Y.Zb1"]
  b1 --> rc1["X.Y.Zrc1"]
  rc1 --> final["X.Y.Z<br/>milestone at 0 open issues"]

  dev0 -.->|manual dispatch| testpypi[("TestPyPI")]
  devN -.->|manual dispatch| testpypi
  a1 -.->|manual dispatch| testpypi
  b1 -.->|manual dispatch| testpypi
  rc1 -.->|manual dispatch| testpypi
  final -.->|manual dispatch, staging| testpypi
  a1 -.->|pre-release Release| nowhere["Publishes nowhere"]
  b1 -.->|pre-release Release| nowhere
  rc1 -.->|pre-release Release| nowhere
  final ==>|non-pre-release Release| pypi[("PyPI")]

  classDef publish fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef dead fill:#f3f4f6,stroke:#9ca3af,color:#374151,stroke-dasharray: 4 3
  class testpypi,pypi publish
  class nowhere dead
```

- **`.devN`** — dev snapshots toward the next version: work in progress on the
  way to the milestone's release, not yet promoted to a pre-release or final.
- **`aN` / `bN`** — alpha/beta: real feature surface exists, still unstable.
- **`rcN`** — release candidate: milestone all-but-complete, final validation.
- **final** (`X.Y.Z`) — the milestone hit 0 open issues and was promoted.

Spell pre-releases in the **normalised PEP 440 form** — `0.1.0a1`, never
`0.1.0-alpha.1` — so the git tag and the PyPI package version match.

### Tags

A release is an **annotated, `v`-prefixed git tag on `main`'s tip** (e.g.
`v0.1.0a1`), one per promotion, plus a GitHub Release. Tags are claims about
`main`, never `develop` or a feature branch. Everything below the milestone's
final version is flagged **pre-release** on its GitHub Release; only a final
`X.Y.Z` drops that flag.

### The version string lives in one file

The version is declared **once**, as `__version__` in
`python/src/donkey_kit/__init__.py`. `python/pyproject.toml` declares the
version `dynamic` and hatch reads it from that line (`[tool.hatch.version]`), so
the built wheel, the sdist and `donkey_kit.__version__` cannot disagree.
`tests/unit/test_release_version.py` fails if `pyproject.toml` declares a
version of its own again.

Bump it on `develop`, in the PR that finishes a version's work, **before** the
promotion PR — so the code on `main` already reads the version its tag will
carry. `scripts/bump-version.sh` does the bump: it asks for the issue that
tracks it (`--issue N`) or, given none, files one (`chore(release): bump
version to <version>`, reusing an open issue with that title), names the branch `chore/<issue#>-bump-version-<version>`
per the branch convention, edits `__version__`, and opens the PR that closes
that issue. It links the PR to the release's milestone (`--milestone`, else the
issue's milestone, else the open milestone titled for the new version, else it
asks), and sets that milestone on the issue too if the issue has none. A tag whose version disagrees with `__version__` at that commit
fails the publish before any upload (see [Release gates](#release-gates)).

A bump to a new **minor** line also updates the supported row in
[`SECURITY.md`](../SECURITY.md#supported-versions) (`0.3.x` becomes `0.4.x`) in the
same PR. Only the latest minor line gets fixes, and that table is where users
check it.

## How a release reaches PyPI

Publishing uses **PyPI Trusted Publishing (OpenID Connect)** on both indexes —
there is **no long-lived API token** stored in the repo or in Actions secrets.
PyPI mints a short-lived token for the workflow run, keyed on the repository, the
workflow filename, and the GitHub Environment.

There are **two workflows, one per destination** (#410, #674), and they never
overlap:

```mermaid
flowchart TD
  start{What are you shipping?}

  start -->|any ladder version<br/>to TestPyPI| bump["Bump __version__<br/>and land it on develop"]
  bump --> dispatch["Actions → Publish to TestPyPI<br/>→ Run workflow"]
  dispatch --> ref{Dispatched from develop?}
  ref -->|no| skipped["publish job skipped"]
  ref -->|yes| tbuild["publish-testpypi.yml<br/>test + build gates"]
  tbuild --> testpypi[("TestPyPI<br/>env: testpypi")]
  testpypi --> accept["Acceptance run against<br/>the TestPyPI version"]

  start -->|final X.Y.Z| finish["Bump X.Y.Z on develop<br/>milestone at 0 open issues"]
  finish --> promote["Promotion PR develop → main<br/>no-fast-forward merge"]
  promote --> tag["Annotated vX.Y.Z tag on main's tip<br/>pushed to origin"]
  tag --> draft["release-draft.yml<br/>gates, then a draft Release + SBOM"]
  draft --> publish["Maintainer curates the notes<br/>and publishes the draft"]
  publish --> pre{Release flagged<br/>pre-release?}
  pre -->|yes| nowhere["Publishes nowhere<br/>prerelease == false guard"]
  pre -->|no| pbuild["publish-pypi.yml<br/>test + build gates"]
  pbuild --> approve["pypi environment<br/>required-reviewer approval"]
  approve --> pypi[("PyPI<br/>env: pypi")]

  classDef gate fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef publish fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef dead fill:#f3f4f6,stroke:#9ca3af,color:#374151,stroke-dasharray: 4 3
  class tbuild,draft,pbuild,approve,accept gate
  class testpypi,pypi publish
  class skipped,nowhere dead
```

- **Any ladder version → TestPyPI, via `publish-testpypi.yml`'s manual
  `workflow_dispatch`.** The workflow takes whatever `__version__` reads, as
  long as it is a normalised ladder version: a `.devN` snapshot, an
  `aN` / `bN` / `rcN` candidate, or a final `X.Y.Z` staged for its acceptance
  run before the production upload. None of these builds is a GitHub Release, because the Releases page is
  reserved for tagged releases on `main`. To publish one: bump `__version__` (see
  [Versioning & naming](#versioning--naming); `scripts/bump-version.sh`), land
  it on `develop`, then **Actions → Publish to TestPyPI → Run workflow** on
  `develop`. The publish job is guarded to `refs/heads/develop` — a dispatch
  from any other ref is skipped. It publishes to
  `https://test.pypi.org/legacy/` via OIDC — the same trusted-publishing path
  prod uses. Each upload needs a version TestPyPI has not seen: a filename,
  once uploaded to TestPyPI, can never be reused, even after deletion.
- **Final release → production PyPI, via `publish-pypi.yml` reacting to a
  published GitHub Release.** The **first published GitHub Release is
  `0.1.0`**; that and every later final `X.Y.Z` route to prod. Finish the
  version's work on `develop`, promote `develop → main` (the no-fast-forward
  merge in
  [`CONTRIBUTING.md` §1](../CONTRIBUTING.md#1-branch-pr--release-workflow)),
  then tag `main`'s tip and push the tag. `release-draft.yml` runs the release
  gates on it and drafts a **non-pre-release** GitHub Release with the SBOM
  attached; you curate its notes and publish it (see
  [Cutting the Release](#cutting-the-release)).
  Publishing it fires the prod path. A pre-release GitHub Release, if one is
  ever cut, publishes **nowhere** — `publish-pypi.yml`'s `publish-pypi` job
  still gates on `prerelease == false`, and `publish-testpypi.yml` has no
  `release:` trigger at all, so nothing picks it up. Prod stays protected
  rather than a mis-flagged pre-release being silently routed anywhere.

The final-release path end to end, from the version bump to the upload:

```mermaid
sequenceDiagram
  autonumber
  actor M as Maintainer
  participant D as develop
  participant Main as main
  participant Dr as release-draft.yml
  participant GH as GitHub Release
  participant W as publish-pypi.yml
  actor R as pypi reviewer
  participant P as PyPI

  M->>D: PR bumping __version__ (scripts/bump-version.sh)
  M->>Main: Promotion PR, no-fast-forward merge (records the acceptance run)
  M->>Main: Annotated tag vX.Y.Z on main's tip, pushed
  Main-->>Dr: push: tags v*
  Dr->>Dr: test + build: the same gates as publish-pypi.yml, and the SBOM
  Dr->>GH: Draft Release, generated notes, SBOM attached
  M->>GH: Curate the notes (incl. Breaking changes), publish the draft
  GH-->>W: release: published
  W->>W: test: the suite at the tagged commit
  W->>W: build: sdist + wheel, twine check, tag = v<version>,<br/>scrub check, floors-never-ceilings, clean-install smoke test
  W->>R: publish-pypi job waits on pypi environment
  R-->>W: Approve
  W->>P: Upload via OIDC trusted publishing, with attestations
```

Each workflow runs its own `test` and `build` jobs first, and uploads via
`pypa/gh-action-pypi-publish` only when both pass. The gates are listed in
[Release gates](#release-gates).
Each is **structurally incapable** of reaching the other's destination:
`publish-pypi.yml` has no `workflow_dispatch` trigger, so a manual run can
never fire it; `publish-testpypi.yml` has no `release:` trigger, so a
published Release can never fire it. Neither workflow creates tags or
releases — they only react to them.

`release-draft.yml` runs the same `test` and `build` jobs on a pushed `v*` tag,
then drafts the Release. It has **no upload job** and no `id-token`
permission, so it can reach neither index, and it never publishes the Release:
publishing is your act, and it is what fires `publish-pypi.yml`.

### Cutting the Release

The repository's releases are **immutable**: once a Release is published, its
assets are locked and GitHub rejects new uploads (HTTP 422). The SBOM is
therefore attached while the Release is still a draft (#2122). After the
promotion merge:

```bash
git tag -a v<VERSION> -m "v<VERSION>" origin/main
git push origin v<VERSION>
# Wait for the "Draft the GitHub Release" run, then review the draft:
gh release view v<VERSION>
gh release edit v<VERSION> --notes-file notes.md   # Breaking changes, Performance
gh release edit v<VERSION> --draft=false           # publish: fires publish-pypi.yml
```

What the notes must hold is set out under
[The public API surface semver governs](#the-public-api-surface-semver-governs).
A tag that is not a final `vX.Y.Z` is drafted as a pre-release, which
publishes nowhere. If a gate fails, no draft is made: fix the cause and cut the
next version, because a tag is a claim (see [Tags](#tags)). Re-running the
workflow for a tag whose draft exists reuses that draft and replaces its SBOM.
It refuses a tag whose Release is already published, because that Release can
take no asset. Deleting a published immutable Release does not free its tag
name either, so a broken published Release is fixed forward with a new tag.

To read the SBOM, download `donkey-kit-<tag>.cdx.json` from the Release's assets
(`gh release download v<VERSION> -p '*.cdx.json'`) and open it in
[CycloneDX Sunshine](https://cyclonedx.github.io/Sunshine/), a browser-based
viewer. For a quick list, use
`jq -r '.components[] | "\(.name) \(.version)"' donkey-kit-<tag>.cdx.json`.

## Release gates

A PyPI upload cannot be undone (a release can only be yanked), so every check
that can run before the upload does. The automated ones run in both publish
workflows, and in `release-draft.yml` before it drafts the Release; the last
two are human.

| Gate | Where | Fails when |
| --- | --- | --- |
| Test suite at the release commit | `test` job | `pytest -q` fails on the exact commit being uploaded (same install as `ci.yml`'s `test` job, 3.11). |
| Commit on `main` | `publish-pypi.yml`'s `build` job, `git merge-base --is-ancestor` | A non-pre-release Release's tagged commit is not on `main` (checked before the build). |
| One version, matching tag | `build` job, `scripts/check_release_version.py` | A built dist's metadata carries a version other than `__version__`, or the version isn't a normalised ladder version. On `publish-pypi.yml`, also when the tag isn't exactly `v<version>`, or a non-pre-release Release carries a pre-release version. |
| `twine check`, no tenant identifiers, floors never ceilings | `build` job | The long description doesn't render, a dist carries a tenant identifier or live platform host, or the built metadata has an upper pin. |
| Clean-install smoke test | `build` job, `scripts/smoke_test_wheel.py` | The built wheel doesn't install into a fresh virtualenv, or `import donkey_kit` there fails, imports from anywhere but that virtualenv, or reports a `__version__` other than the installed version. |
| SBOM | `build` job, `scripts/finalize_sbom.py` | The CycloneDX SBOM of the wheel (installed with the `test` job's extras and lock, generated by `cyclonedx-py` from `constraints/release-py3.11.txt`) can't be generated, names a project or version other than the wheel's, lists no dependencies, has no `metadata.authors` (the maintainers, read from `pyproject.toml`'s `[project].authors`) or no `metadata.lifecycles` (phase `build`: the SBOM describes the installed wheel; the author and generation-context checks of CISA's 2026 minimum elements, #2167), or doesn't validate against the CycloneDX 1.6 JSON schema. It is uploaded as the `sbom` workflow artifact on every workflow (#2092). `release-draft.yml`'s `draft-release` job attaches its copy to the draft GitHub Release as `donkey-kit-<tag>.cdx.json`, because a published Release is immutable and takes no assets (#2122); `publish-pypi.yml` builds and validates its own copy as a gate but never touches the Release. A TestPyPI run has no Release, so there it is the artifact only. |
| Attestations | publish job | Not a check: the upload carries [PEP 740](https://peps.python.org/pep-0740/) attestations signed with the workflow's OIDC identity (`attestations: true`). |
| Required reviewer | `pypi` environment | A maintainer doesn't approve the production deployment. This is a repository setting (see [One-time human setup](#one-time-human-setup-register-the-trusted-publisher)); the workflow can't enforce it. |
| Acceptance run | `publish-testpypi.yml`'s `acceptance` job for the offline groups; by hand for the live groups, before the promotion PR | The `acceptance (published)` status on the published commit isn't green, or the live run fails. See below. |

### The `donkey new agent` starters at a release

The starters ship in the wheel (`cli/_templates/`), so a template fix needs a
release. Each one is rendered with `$donkey_kit_version` set to the installed
`__version__` and written as the generated project's floor
(`donkey-kit[...]>=<version>`): a project made by `0.5.0` asks for at least
`0.5.0`, never a ceiling, so bumping `__version__` needs no template edit. The
release commit already passed the `starter-templates` legs in `ci.yml` (every
PR that could affect a starter) and the nightly's fresh and floor legs, and the
unit suite pins the packaging config (`test_the_wheel_ships_the_template_tree`:
the wheel packages all of `src/donkey_kit`, no `exclude` drops the template
tree, and the sdist includes `/src`). Running `donkey new agent` from the
published package is the sibling acceptance harness's job (#2192).

### The acceptance run

Every gate above tests the source tree or a freshly built wheel. The
maintainers' acceptance suite, kept in a separate private repository, is the
only one that installs the **published** artifact from an index and exercises
it against a live gateway. It catches the release where all of CI is
green and consumers still can't use the package.

Half of it runs itself (#1082). After the TestPyPI upload,
`publish-testpypi.yml`'s `acceptance` job dispatches the suite's offline groups
(public surface, packaging, verification-blocked surfaces: no credentials, no
gateway) against the version it just published, waits for them, and posts the
result as the `acceptance (published)` commit status on the published commit.
That commit is the promotion PR's head, so the PR shows the result. A red,
errored or missing status blocks the promotion the same way a failed run does.
If `develop` moved after the publish, the status sits on the older commit:
publish again from the new tip, or check the status on that commit.

The live groups stay manual, because they call a real gateway. Run them
against the same version before you open the promotion PR. How to run them, and
how to tell a run that tested something from one that skipped everything, is
documented in that repository.

Record the live result in the promotion PR body: the version tested, the
index, and whether it passed. A promotion with no recorded acceptance run is a promotion
nobody checked. If the run fails, don't promote until you know which side is
wrong, and assume the package is at fault until you have shown otherwise.

### Docs-only promotions

A promotion whose whole diff is documentation or video skips the TestPyPI
publish and the acceptance run described above. Nothing a consumer installs
changes: the wheel is built from `python/src/donkey_kit` alone, and
`website/**` and `docs/**` don't ship in it.

`python/scripts/release_scope.py` makes the call. It diffs
`origin/main...origin/develop` and prints `docs-only` when every changed path
is under `website/` or `docs/`, or is a root-level `.md` file. It prints `full`
for anything else. An empty diff, an unknown ref or any git error also prints
`full`, with a warning on stderr, so the gate runs whenever the classifier is
unsure. To see the verdict before you open a promotion:

```bash
python python/scripts/release_scope.py --base origin/main --head origin/develop
```

A docs-only promotion still needs `ci-ok` green on its PR and still merges
with a no-fast-forward merge commit. It gets no tag, no GitHub Release and no
PyPI upload, like a [docs hotfix](#docs-hotfix-no-version). Only `website/**`,
`docs/**` and root-level `.md` files count as docs here. A change to
`.github/workflows/docs.yml`, which a docs hotfix may also touch, is code to the
classifier, so a promotion carrying it is `full`. A promotion with one code
change anywhere in its diff is `full` and runs the whole gate, including the
acceptance run.

## Hotfix releases

A hotfix moves `main` without waiting for the next `develop → main`
promotion. Use it only when the fix can't wait: a security fix, production
down, or a broken live docs site (`docs.donkey-kit.dev`, which `docs.yml`
builds from `main`). Everything else waits for the next promotion.

### Merge mechanics

Both kinds of hotfix land the same way. Each step still needs its issue and
its PR.

1. Branch from `main` as `hotfix/<#>-<slug>` and keep the PR to **one
   commit**.
2. PR into `main` and **rebase-merge** it. The `main` ruleset allows only
   merge and rebase, so a squash is rejected. A one-commit rebase lands
   exactly one revertable commit on `main`.
3. Cherry-pick that commit onto `develop` straight away, through a PR:
   branch `hotfix/<#>-cherry-pick-develop` from `origin/develop`, run
   `git cherry-pick -x <sha-on-main>`, and squash-merge the PR. `develop`
   has a pull-request rule, so a direct push is rejected.
4. Never merge `main` back into `develop`. Skipping the cherry-pick means
   the next promotion reverts the hotfix.

### Docs hotfix: no version

A hotfix that touches only `website/**` and/or `.github/workflows/docs.yml`
changes no published artifact. It gets **no version bump, no tag, no GitHub
Release and no PyPI publish**: leave `__version__` alone. It is done when
the `docs.yml` run for the merge commit on `main` is green and the live site
serves the fix. A manual redeploy must run with
`--ref main`, because the `github-pages` environment rejects any other ref.

### Package hotfix: next patch, milestones shift

A hotfix that changes the published package ships the **next patch**: a
hotfix on `vX.Y.Z` ships `vX.Y.(Z+1)`. That breaks the usual rule that a
version is the milestone's, so the milestones move to make room:

- If an open milestone already targets `X.Y.(Z+1)`, the hotfix takes that
  version. That milestone and every later open patch milestone on the same
  `X.Y` line move up one patch. Only the version in parentheses changes in
  each title, and their issues stay where they are. Update the
  [milestone table](#versioning--naming) to match in the same change.
- The hotfix PR bumps `__version__` to `X.Y.(Z+1)`, so `main` already reads
  the version its tag will carry.
- After the rebase-merge, tag `main`'s tip `vX.Y.(Z+1)`, push the tag and
  publish the drafted Release as usual (see
  [Cutting the Release](#cutting-the-release)). A hotfix on a final release is itself final, so it is a
  non-pre-release Release and `publish-pypi.yml` publishes it to PyPI. A
  hotfix on a pre-release (`main` at `X.Y.Za1`, say) keeps climbing the
  ladder (`X.Y.Za2`) instead, takes no milestone version and shifts nothing.
- The cherry-pick PR to `develop` conflicts on the `__version__` line. Resolve it
  by setting `develop` to `X.Y.(Z+2).dev0`, the next unshipped version, so
  `develop` always sorts above `main`.

For example, with `main` at `v0.1.1` and `develop` at `0.1.2.dev2`, a
package hotfix ships `v0.1.2`. `Phase 1.2 (0.1.2)` becomes `(0.1.3)`,
`Phase 1.3 (0.1.3)` becomes `(0.1.4)`, and `develop` moves to `0.1.3.dev0`.

Grey boxes are human / git steps. Blue boxes are gates, amber boxes are
publish targets, and the dashed grey box is a path that publishes nothing.

```mermaid
flowchart TD
  need["Fix can't wait for the next promotion"] --> branch["hotfix/#-slug from main<br/>one commit"]
  branch --> kind{"Touches only website/**<br/>or docs.yml?"}

  kind -->|yes: docs hotfix| docsPr["PR → main<br/>no version change"]
  docsPr --> docsCi["ci.yml + secret-scan.yml"]
  docsCi -->|ci-ok green| docsMerge["Rebase-merge into main"]
  docsMerge --> docsYml["docs.yml rebuilds the live site"]
  docsMerge --> noRelease["No bump, no tag,<br/>no Release, no PyPI"]

  kind -->|no: package hotfix| bump["Bump __version__<br/>to the next patch"]
  bump --> milestones["Shift later open patch<br/>milestones up one patch"]
  milestones --> pkgPr["PR → main"]
  pkgPr --> pkgCi["ci.yml + secret-scan.yml"]
  pkgCi -->|ci-ok green| pkgMerge["Rebase-merge into main"]
  pkgMerge --> tag["Tag main's tip vX.Y.Z+1<br/>publish the drafted Release"]
  tag --> publish["publish-pypi.yml<br/>pypi environment approval"]
  publish --> pypi[("PyPI")]

  docsMerge --> cherry["Cherry-pick -x onto<br/>hotfix/#-cherry-pick-develop"]
  pkgMerge --> cherry
  cherry --> devPr["PR → develop, squash-merge"]
  devPr -.->|package hotfix only| devVersion["Set develop to<br/>X.Y.Z+2.dev0"]

  classDef gate fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
  classDef deploy fill:#dcfce7,stroke:#16a34a,color:#14532d
  classDef publish fill:#fef3c7,stroke:#d97706,color:#78350f
  classDef dead fill:#f3f4f6,stroke:#9ca3af,color:#374151,stroke-dasharray: 4 3
  class docsCi,pkgCi,publish gate
  class docsYml deploy
  class pypi publish
  class noRelease dead
```

## The public API surface semver governs

The package follows semantic versioning (PEP 440 spelling). The stable tier of
the public API is the contract, and the full tier list is in
[`api-stability.md`](api-stability.md). In short, a stable name changes only in a
minor release, after one earlier minor release shipped it as a shim that emits a
`DeprecationWarning` ([ADR 0006](adr/0006-api-tiers-and-deprecation.md)). A patch
release never breaks a stable name. From `1.0`, a break waits for a major
release.

The stable tier includes:

- The **exception taxonomy**: `DonkeyError` and its subclasses (`PolicyViolation`
  and descendants, `AuthError`, `TokenBudgetExceeded`, `UpstreamModelError`,
  `GatewayUnavailable`, …), their inheritance relationships, and the
  `classify()` mapping from a rejection shape to a type.
- The **OpenTelemetry `donkey.*` span attributes** emitted by the telemetry
  layer (the `gen_ai.*` keys are transcribed literals pinned to
  `GEN_AI_SEMCONV_VERSION`; changing that pin is a deliberate, called-out change,
  not a transitive-dependency surprise).
- The public objects reachable from `donkey_kit` top level (`Donkey`,
  `DonkeyConfig`, the `donkey.*` accessors) and each adapter's module-level
  `__all__`.
- The **`donkey` CLI commands and flags** (including `donkey mock`), the
  **conformance pytest options**, and the **`KNOWN_LIMITATIONS` schema**.

The shape of each adapter's `connection_kwargs()` dict is **provisional**: it may
change in a minor release with a migration note. So are `donkey_kit.core.*`, `simulate()`, and
the module surface of `donkey_kit.simulator` and `donkey_kit.conformance`.

Internal names (any name that starts with `_`) and modules that are not listed
above are **not** part of the contract.

There is intentionally **no `CHANGELOG.md`**. The **GitHub Release is the
changelog** (`[project.urls].Changelog` points at the Releases feed); release
notes call out breaking changes, verification-status flips, and extras
changes (the floors-never-ceilings rule). For a pre-release, the notes also state plainly what is *not* yet real
(e.g. "pre-MVP: docs and scaffolding only") so a `.devN` build never reads like a
usable SDK.

Every Release body has a `## Breaking changes` section, even when there are
none: it lists each break with its migration, or says `None.`. It is the first
thing users scan for during the alpha, so it never collapses into a sentence in
the lead.

Every non-pre-release Release body also has a `## Performance` section (#234): the
table of what the SDK adds to a governed call, so the overhead is a documented
number per release. The `benchmark` job in `ci.yml` measures it on every run
against the local simulator, and on `main` pushes uploads the result as the
`benchmark-result` artifact (kept 90 days). Render the one from the CI run at the
release commit:

```bash
gh run list --workflow ci.yml --branch main --commit <release-sha> --json databaseId
gh run download <run-id> -n benchmark-result -D /tmp/benchmark
python python/scripts/render_benchmark_results.py /tmp/benchmark/benchmark-result.json
```

Paste the table under `## Performance`. A release is never held for the numbers
alone: the job already failed the build if any figure passed its fixed budget, so
the table reports a pass. The budgets are in `python/tests/benchmark/`.

The draft's generated notes (`release-draft.yml` runs `gh release create
--generate-notes`) group the raw PR list by label, using
`.github/release.yml` (Breaking changes, Features, Fixes, Docs, Maintenance,
Other). GitHub groups by **PR** labels, and in this repo the labels live on
issues, so `.github/workflows/pr-labels.yml` copies the type labels
(`breaking-change`, `enhancement`, `bug`, `documentation`, `chore`,
`dependencies`) from the issues a PR closes onto the PR. A PR with no
`Closes #N`, or whose issue has no type label, lands under Other. Label the
issue, not the PR, and add `breaking-change` to any issue whose fix breaks the
contract above.

## One-time human setup: register the Trusted Publisher

Trust is registered **per index, and keyed on the workflow filename** — each
index must point at the filename that actually publishes to it, or PyPI
rejects the OIDC token. This is a manual step on the web UI (it cannot be
done from CI), performed **once per index**. `donkey-kit` already exists on
both PyPI and TestPyPI, so edit each project's **existing** trusted publisher
(the project's Settings → Publishing) to point at the workflow filename in the
table below. The **pending publisher** form (account → Publishing) is only the
fallback for an index where the project does not exist yet. Enter, on the
**GitHub** tab:

| Field | On **pypi.org** | On **test.pypi.org** |
| --- | --- | --- |
| PyPI Project Name | `donkey-kit` | `donkey-kit` |
| Owner | `Donkey-Development-Kit` | `Donkey-Development-Kit` |
| Repository name | `donkey-development-kit` | `donkey-development-kit` |
| Workflow name | `publish-pypi.yml` | `publish-testpypi.yml` |
| Environment name | `pypi` | `testpypi` |

These must match the workflow exactly or PyPI rejects the OIDC token.

Then, in the GitHub repo (Settings → Environments), create the `pypi` and
`testpypi` **Environments**. Add **required reviewers** to `pypi`: the publish
job then pauses for a human approval before the irreversible production
upload — the go-ahead gate #339 requires, and one of the
[release gates](#release-gates).

For the automated acceptance run (#1082), add the `ACCEPTANCE_REPO` repository
variable (the acceptance repository, as `owner/name`), create an
`acceptance` **Environment** (the `acceptance` job runs in it), and add the
`ACCEPTANCE_DISPATCH_TOKEN` as an **environment secret** there, not a
repository secret: a fine-grained token scoped to that one repository, with
**Actions: read and write**. The dispatch targets the `published-gate.yml`
workflow in the acceptance repository, on `develop`, which GitHub only accepts once that
file is also on the acceptance repository's default branch. Until both are set,
the `acceptance` job posts an `error` status naming them instead of a run.

> A public PyPI publish is effectively irreversible (names can be squatted;
> releases can only be *yanked*, never deleted). Do not change the
> **production** publisher or approve a `pypi` deployment until the release is
> genuinely ready — #339 was the first-publish checklist (completed 2026-09-25).
