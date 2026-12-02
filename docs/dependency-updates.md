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
| Patch, or an Actions digest | 7 days | yes |
| Minor | 14 days | yes |
| Major | 30 days | no: a maintainer reviews it |
| Python lock (one resolve, so one cutoff) | 7 days | only when every changed pin is a patch bump ([ADR 0029](adr/0029-lock-refresh-patch-only-automerge.md)); otherwise a maintainer merges the refresh PR |
| Framework release (one of the eight extras) | 7 days before it can enter the lock | no: it enters through the lock-refresh PR |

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
  cutoff --> lpr["bot/lock-refresh PR"]
  lpr --> lgate{"Every changed pin a patch bump<br/>and ci-ok green?"}
  lgate -->|yes| lmerge["Squash auto-merge into develop"]
  lgate -->|no| person

  watch --> issue["framework-release issue<br/>marked cooling down until 7 days old"]
  issue -->|"once aged, the lock refresh may take it"| lock
```

## Where each rule lives

| Surface | Rule | Mechanism | Status |
| --- | --- | --- | --- |
| GitHub Actions | 7-day wait for every update | `cooldown: default-days: 7` in `.github/dependabot.yml` | In place |
| `website/` npm | 7-day wait for every update | `cooldown: default-days: 7` in `.github/dependabot.yml` | In place |
| GitHub Actions and `website/` npm | 7, 14 and 30 days by update type, bot merge of patch and minor | `.github/renovate.json5` | In place |
| `website/` npm install | none in the repository; a contributor passes `--min-release-age=7` per command | [ADR 0028](adr/0028-no-repo-npm-cooldown.md) | Decided |
| Python lock | 7-day cutoff | `--exclude-newer` in `python/scripts/compile_constraints.py` | In place |
| Python lock | bot merge of a patch-only refresh | `python/scripts/classify_lock_refresh.py` and the lock bot GitHub App in `lock-refresh.yml` | In place (#1925). The app is configured and its token step runs; the arming path has not yet run on a real eligible diff |
| Framework releases | "cooling down" until 7 days old, kept out of the lock | `python/scripts/check_framework_releases.py` | In place |
| Nightly canary and the fresh-resolve jobs | none, on purpose | [ADR 0007](adr/0007-dependency-policy.md) rule 4 | In place |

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

The lock-refresh PR merges itself on the same `ci-ok` gate, by squash into
`develop`, only when the lock bot GitHub App opened it and
`python/scripts/classify_lock_refresh.py` approved its commit
([ADR 0029](adr/0029-lock-refresh-patch-only-automerge.md)). The classifier
approves only when every changed pin is a patch bump (`X.Y.Z` to `X.Y.Z+n`).
It refuses a minor, any `0.x` minor, `0.0.x`, a calendar or two-part version,
a pre-release, an added or removed package, and any change to the release
toolchain lock. The PR body lists its reasons. Most refreshes carry at least
one of these, so most still wait for a maintainer.

```mermaid
flowchart TD
  nightly["Nightly matrix green on develop<br/>or manual dispatch"] --> compile["compile_constraints.py<br/>7-day cutoff, a committed pin younger than it is kept"]
  compile --> down{"A pin moved backwards?"}
  down -->|yes| fail["No PR: the run fails and the<br/>lock-refresh-failure issue is opened or updated"]
  down -->|no| diff{"Did python/constraints/ change?"}
  diff -->|no| current["The lock is current: nothing to refresh"]
  diff -->|yes| commit["Regenerate the docs and llms outputs, commit"]
  commit --> classify["classify_lock_refresh.py<br/>HEAD~1 to HEAD"]
  classify -->|"exit 2: git error"| fail
  classify -->|"exit 0 eligible, exit 1 not eligible"| push["Disarm any armed auto-merge, force-push bot/lock-refresh,<br/>open or update the PR with the verdict and its reasons"]
  push --> arm{"Eligible, and the token<br/>came from the lock bot app?"}
  arm -->|no| person["A maintainer merges once CI is green"]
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
2. Is the config valid? The `renovate-config-validator` job in `ci.yml` fails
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
  with one deliberate difference: a bot here never merges a major, and merges
  the lock only when every pin in it moved by a patch.
