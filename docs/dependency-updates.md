# Dependency updates: the wait, the fast path and what merges itself

This page describes how the repository takes in new releases of its own
dependencies: GitHub Actions, the docs site's npm packages, the Python lock and
the agent frameworks the adapters wrap. It is the working description of
[ADR 0027](adr/0027-dependency-cooldown-and-bot-automerge.md), which has the
reasons. It is about what *we* adopt, not about what the SDK lets its users
install: the floors in `python/pyproject.toml` stay floors, never ceilings
(`§8.4`, [ADR 0007](adr/0007-dependency-policy.md)).

Each rule is marked **in place** or **target**, and a target names the issue
that delivers it. When that issue lands, change the mark here in the same PR.

<!-- toc -->
**Contents**

- [The policy](#the-policy)
- [Where each rule lives](#where-each-rule-lives)
- [A security fix skips the wait](#a-security-fix-skips-the-wait)
- [What a bot merges, and what stops it](#what-a-bot-merges-and-what-stops-it)
- [Overrides and pausing](#overrides-and-pausing)
- [Contributors: install with the same wait](#contributors-install-with-the-same-wait)
- [Checking that it works](#checking-that-it-works)
- [Why these numbers](#why-these-numbers)
<!-- tocstop -->

## The policy

A new release waits before we adopt it. Most poisoned releases are found and
pulled within hours or days, so the wait is the control. A green CI run proves
a release works, not that it is safe.

| Change | Wait | Merged by a bot into `develop` |
| --- | --- | --- |
| Security fix | none | yes, unless it is a major update |
| Patch, or an Actions digest | 7 days | yes, except an action that runs with a credential (`github-actions-privileged`): a maintainer merges it ([ADR 0036](adr/0036-no-bot-merge-of-credentialed-actions.md)) |
| Minor | 14 days | yes, with the same exception |
| Major | 30 days | no: a maintainer reviews it |
| Python lock, auto lane (a patch) | 7 days | yes, in its own PR ([ADR 0031](adr/0031-lock-refresh-two-lanes.md)) |
| Python lock, auto lane (a stable minor, `1.x` or later) | 14 days | yes, in its own PR ([ADR 0031](adr/0031-lock-refresh-two-lanes.md)) |
| Python lock, manual lane (everything else: a major, a `0.x` minor, a package added or removed, the toolchain lock) | 7 days | no: a maintainer merges the full refresh PR |
| Framework release (one of the eight extras) | 7 days before the manual lane takes it; a minor waits 14 for the auto lane | a patch or a stable minor through the auto lane; anything else through the manual PR |

A bot merges only when `ci-ok` passes, only by squash, and only into
`develop`. Nothing here changes `main`, the release process or who may publish.

Which mechanism takes a release in depends on the surface it lands on:

```mermaid
flowchart TD
  release[New upstream release] --> surface{Which surface?}

  surface -->|"GitHub Actions or website npm"| renovate["Renovate<br/>.github/renovate.json5"]
  surface -->|"Python lock"| lock["lock-refresh.yml<br/>compile_constraints.py"]
  surface -->|"One of the eight framework extras"| watch["framework-release-watch.yml<br/>check_framework_releases.py"]

  renovate --> rwait["Waits by update type<br/>patch or digest 7 d, minor 14 d, major 30 d<br/>a security fix does not wait"]
  rwait --> rpr["Renovate PR"]
  rpr --> rgate{"Patch, minor or digest<br/>and ci-ok green?"}
  rgate -->|yes| rmerge["Renovate squash-merges into develop"]
  rgate -->|"no, or a major"| person["A maintainer reviews and merges"]

  lock --> cutoff["7-day cutoff on every pin<br/>--allow-newer lifts it for one package"]
  cutoff --> mpr["Manual lane: bot/lock-refresh PR<br/>the full refresh"]
  cutoff --> apr["Auto lane: bot/lock-refresh-auto PR<br/>patches aged 7 d, stable minors aged 14 d"]
  mpr --> person
  apr --> lgate{"ci-ok green?"}
  lgate -->|yes| lmerge["Squash auto-merge into develop"]
  lgate -->|no| person

  watch --> issue["framework-release issue<br/>marked cooling down until 7 days old"]
  issue -->|"once aged, the lock refresh may take it"| lock
```

## Where each rule lives

| Surface | Rule | Mechanism | Status |
| --- | --- | --- | --- |
| GitHub Actions | 7-day wait for every update | `cooldown: default-days: 7` in `.github/dependabot.yml` | Inert: Dependabot version updates are off there (`open-pull-requests-limit: 0`), so the Renovate row below sets the wait |
| `website/` npm | 7-day wait for every update | `cooldown: default-days: 7` in `.github/dependabot.yml` | Inert: same as above, superseded by the Renovate row below |
| GitHub Actions and `website/` npm | 7, 14 and 30 days by update type, bot merge of patch and minor, except the actions that run with a credential | `.github/renovate.json5` | In place |
| `website/` npm install | none in the repository; a contributor passes `--min-release-age=7` per command | [ADR 0028](adr/0028-no-repo-npm-cooldown.md) | Decided |
| Python lock | 7-day cutoff | `--exclude-newer` in `python/scripts/compile_constraints.py` | In place |
| Python lock | bot merge of the auto lane's patches and 14-day minors | `compile_constraints.py --auto-lane`, `python/scripts/classify_lock_refresh.py --allow-minor` and the lock bot GitHub App in `lock-refresh.yml` | In place (#1925, #1941). The app is configured and its token step runs; the arming path has not yet run on a real eligible diff |
| Framework releases | "cooling down" until 7 days old, kept out of the lock | `python/scripts/check_framework_releases.py` | In place |
| `donkey new agent` starters | every starter is generated and run offline against each lock bump or floor change that reaches its extra: a bump PR's `starter-templates` legs (locks `constraints/starter-templates-<extra>-py3.12.txt`, moved by the same lock refresh) and the nightly's fresh and floor legs | `python/scripts/check_starter_templates.py`, `ci.yml` and `nightly-matrix.yml` (#2189, #2190) | In place |
| Nightly canary and the fresh-resolve jobs | none, on purpose | [ADR 0007](adr/0007-dependency-policy.md) rule 4 | In place |
| Bot PRs still open after 10 days | a weekly report, one `stale-bot-pr` issue listing each stuck PR and its likely cause | `.github/workflows/stale-bot-prs.yml` and `python/scripts/check_stale_bot_prs.py` (#1951) | In place |

The canary stays fresh because its job is to find a breaking release early. It
is safe to do so only because those jobs hold no secret and publish nothing.

## A security fix skips the wait

The wait must not delay a fix for a vulnerability we are exposed to.

- **Python.** `pip-audit` is blocking in `ci.yml`. When it names a fix, refresh
  the one package past the cutoff by hand: from `python/`, run
  `python scripts/compile_constraints.py --allow-newer <package>` (#1902).
- **Actions and npm.** Renovate's vulnerability alerts open the fix with no
  wait and outside the weekly schedule, and Dependabot security updates stay on
  for every ecosystem, both into `develop`. If both open a PR for one advisory,
  close the duplicate (ADR 0027).
- **Transitive npm.** Renovate does not raise a transitive npm advisory
  ([ADR 0028](adr/0028-no-repo-npm-cooldown.md)), so the Dependabot security PR is
  the fix. When it only bumps a patch or stable minor in `website/package-lock.json`
  and `ci-ok` passes, `dependabot-security-merge.yml` arms auto-merge into
  `develop` ([ADR 0040](adr/0040-bot-merges-npm-security-lock-bumps.md), #2083).
  Any other Dependabot security PR (a major, a `package.json` edit, pip, or an
  Action) is merged by a maintainer.
- A security fix that is a major update is reviewed, not merged by a bot.

## What a bot merges, and what stops it

A bot PR merges itself when all of these hold:

1. It is a Renovate PR for GitHub Actions or `website/` npm, and the update is
   a patch, a minor or a digest. A major is never merged by a bot.
2. It has aged: 7 days for a patch or a digest, 14 for a minor.
3. `ci-ok` passes on a head that is up to date with `develop`. The ruleset does
   not require up-to-date branches, so the Renovate config rebases the PR onto
   `develop` before it merges.
4. It does not touch `python/`. Renovate ignores that path. The Python lock
   moves only through `lock-refresh.yml`.
5. It does not update an action that runs with a credential: any action in a job
   that reads a secret, runs in an environment or mints an OIDC token, or
   `actions/upload-pages-artifact`. Those updates come as one
   `github-actions-privileged` PR, and a maintainer merges it
   ([ADR 0036](adr/0036-no-bot-merge-of-credentialed-actions.md), #1980).

The one Dependabot PR a bot may merge is the transitive npm security bump above,
and only into `develop`, under its own rule
([ADR 0040](adr/0040-bot-merges-npm-security-lock-bumps.md)). It has no wait,
because a security fix skips it (rule 3 of ADR 0027).

```mermaid
flowchart TD
  pr[Renovate PR] --> sec{"Security fix?"}
  sec -->|yes| major
  sec -->|no| age{"Aged?<br/>patch or digest 7 d, minor 14 d"}
  age -->|"not yet"| held["Held until it ages"]
  held --> age
  age -->|"no publish date"| person
  age -->|yes| major{"Major update?"}
  major -->|yes| person["Waits for a maintainer"]
  major -->|no| ci{"ci-ok green on a head<br/>up to date with develop?"}
  ci -->|no| person
  ci -->|yes| merge["Renovate squash-merges into develop"]
```

The lock refresh runs in two lanes
([ADR 0031](adr/0031-lock-refresh-two-lanes.md), which amends
[ADR 0029](adr/0029-lock-refresh-patch-only-automerge.md)). The **manual lane**
is the full refresh on `bot/lock-refresh`. It never arms auto-merge, and a
maintainer merges it. The **auto lane** is on `bot/lock-refresh-auto`. It carries
only the pins that are safe to merge unread, and merges itself on the same
`ci-ok` gate, by squash into `develop`, when the lock bot GitHub App opened it
and `python/scripts/classify_lock_refresh.py --allow-minor` approved its commit.

A pin is eligible for the auto lane when it is:

- a plain stable `X.Y.Z` on both sides, in the same major, with a major of 1 or
  more (so not a `0.x` minor, `0.0.x`, a calendar or two-part version, or a
  pre-release);
- already in the file it moves in, and not in the release toolchain lock;
- a patch that was released 7 days ago, or a minor that was released 14 days ago.

`compile_constraints.py --auto-lane` enforces the ages: it compiles, holds every
other pin at its committed version, and recompiles until nothing it moves needs
a hold. If a file cannot be settled (a package would be added or removed, or the
holds make it unsolvable), that file stays as committed and the run prints a
`::notice::`. A package with a major available also stays at its committed
version in the auto lane, so its patches wait until a maintainer merges the
major through the manual lane. The classifier is a second look at the commit:
it has no release dates, so it cannot enforce the ages, and the PR body lists its
reasons.

```mermaid
flowchart TD
  nightly["Nightly matrix green on develop<br/>or manual dispatch"] --> legs{"Matrix leg"}

  legs --> mcompile["Manual lane<br/>compile_constraints.py<br/>7-day cutoff, a committed pin younger than it is kept"]
  legs --> acompile["Auto lane<br/>compile_constraints.py --auto-lane<br/>holds back every pin that is not eligible"]

  mcompile --> mdown{"A pin moved backwards?"}
  acompile --> adiff

  mdown -->|yes| fail["No PR: the run fails and the<br/>lock-refresh-failure issue is opened or updated"]
  mdown -->|no| mdiff{"Did python/constraints/ change?"}
  mdiff -->|no| current["The lock is current: nothing to refresh"]
  mdiff -->|yes| mpush["Commit, force-push bot/lock-refresh,<br/>open or update the PR"]
  mpush --> person["A maintainer merges once CI is green"]

  adiff{"Did python/constraints/ change?"} -->|no| current
  adiff -->|yes| acommit["Regenerate the docs and llms outputs, commit"]
  acommit --> classify["classify_lock_refresh.py --allow-minor<br/>HEAD~1 to HEAD"]
  classify -->|"exit 2: git error"| fail
  classify -->|"exit 0 eligible, exit 1 not eligible"| apush["Disarm any armed auto-merge, force-push bot/lock-refresh-auto,<br/>open or update the PR with the verdict and its reasons"]
  apush --> arm{"Eligible, and the token<br/>came from the lock bot app?"}
  arm -->|no| person
  arm -->|yes| armed["Arm squash auto-merge,<br/>pinned to the pushed commit"]
  armed --> ci{ci-ok green?}
  ci -->|yes| merged["Squash-merged into develop"]
  ci -->|no| person
```

Anything else waits for a person: a red PR, a major, a lock refresh the
classifier refuses, a PR whose release has no publish date.

The PR gate is `ci-ok`, so the checks that make an automatic merge safe are the
ones that already run on every PR: the test and type jobs, `pip-audit`,
`dependency-review` (known vulnerabilities and GPL or AGPL licences),
`new-dependencies` (a package that does not exist, is very new or looks like a
lookalike), and `workflow-lint`. A bot PR gets no lighter gate
than a human PR.

## Overrides and pausing

- **Pause Renovate** for a while, or for one package, in
  `.github/renovate.json5` (`enabled: false` on the rule, or on the whole
  config). Say why in the commit message. The Dependency Dashboard issue shows
  what is held back.
- **Take one release early.** For Python, `--allow-newer <package>` as above.
  For npm or Actions, merge the PR by hand once you have read the release; the
  wait is a default, not a lock.
- **Hold a package back.** Add an `ignoreDeps` or an update-type rule in the
  Renovate config (the existing `@types/node` major and `typescript >= 7`
  exclusions are examples). Never add a ceiling to `pyproject.toml` (`§8.4`).
- **Never disable `ci-ok`, or skip it, to get a bot PR through.**

## Contributors: install with the same wait

The bots only cover what they open. A direct install on your machine bypasses
them, so apply the same wait there:

```bash
# uv: a rolling window
uv pip install --exclude-newer "7 days" -e ".[llm,cli]"

# pip 26.1 and later: an ISO 8601 duration
PIP_UPLOADED_PRIOR_TO=P7D pip install -e ".[llm,cli]"

# npm 11.10 and later, for website/: in days
npm install --min-release-age=7
```

`uv` takes a relative duration from release 0.9.17. A pip older than 26.1 takes
only an absolute timestamp. If a tool rejects the option, upgrade it rather
than drop the wait.

## Checking that it works

A bot that stops merging, or merges too much, makes no noise. When something
looks wrong, check in this order:

1. Is Renovate running? Open the Dependency Dashboard issue and the Renovate
   app's recent activity.
2. Is the config valid? The `renovate-config` job in `ci.yml` fails
   on errors (#1903). It checks the shape, not the meaning, so run
   `renovate --platform=local --dry-run` with debug logging to see which rule
   matches which package.
3. Is a "no wait" rule written as `0 days`? That reads as "no value", so use a
   small floor such as `1 minute` with `timestamp-optional`.
4. Does the release have a publish date? A registry that publishes none holds
   the update for ever under the default, so it needs `timestamp-optional` on
   that rule alone, or a manual review.
5. Does a repository rule override the shared rule? The last matching rule
   wins.
6. Does `ci-ok` report on the bot's PR? A PR that runs no checks is never
   green.
7. Is the queue full? The PR limit hides new updates once it is reached.
8. Is a bot PR stuck? The `stale-bot-prs.yml` watch lists every bot PR open for
   more than 10 days in one `stale-bot-pr` issue, with its `ci-ok` state,
   whether auto-merge is armed, and the likely cause. The watch runs Mondays;
   run it on demand from the Actions tab.

## Why these numbers

- Of ten timed supply-chain attacks, a 7-day wait avoids eight and a 14-day
  wait avoids nine. The tenth, the xz-utils backdoor, was found after about five
  weeks, and no wait we would accept stops it
  ([William Woodruff, "We should all be using dependency
  cooldowns"](https://blog.yossarian.net/2025/11/21/We-should-all-be-using-dependency-cooldowns)).
- Waits grow with the size of the change because a major is the update that
  most often needs a code change, and the one nobody reads line by line.
- The policy follows Bologna's [Wait a week before you
  update](https://www.michelebologna.net/2026/wait-a-week-before-you-update/),
  with one deliberate difference: a bot here never merges a major, and it
  merges the Python lock only through the auto lane, which takes patches aged 7
  days and stable minors aged 14 days, each in its own PR
  ([ADR 0031](adr/0031-lock-refresh-two-lanes.md)).
