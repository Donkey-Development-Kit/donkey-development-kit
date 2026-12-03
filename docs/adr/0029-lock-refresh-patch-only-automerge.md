# ADR 0029: A bot merges the lock-refresh PR when every changed pin is a patch bump

- **Status:** Accepted (2026-12-01, with #1925)
- **Date:** 2026-12-01
- **Amended by:** [ADR 0031](0031-lock-refresh-two-lanes.md) (2026-12-02, #1941):
  the refresh runs in two lanes, and the auto lane also takes stable minors that
  have aged 14 days. [ADR 0034](0034-lock-refresh-privilege-split.md)
  (2026-12-03, #1979): the files regenerated from the lock ride along on their
  content, not their path.
- **Issue:** #1925 (part of #1900). Amends
  [ADR 0027](0027-dependency-cooldown-and-bot-automerge.md) rule 4 and
  [ADR 0011](0011-nightly-lock-refresh-pr.md) (who merges the refresh PR).

## Context

[ADR 0027](0027-dependency-cooldown-and-bot-automerge.md) rule 4 says a
maintainer merges the lock-refresh PR, because one resolve can move many pins
at once, majors included. Rule 8 says that widening what a bot merges needs an
ADR. This is that ADR.

What holds today:

- `compile_constraints.py` already keeps any release younger than 7 days out of
  the lock (#1902). The wait is the supply-chain control, as it is for Renovate.
- The `develop` ruleset requires a pull request and the `ci-ok` check, with no
  approvals. Anyone who can push to `bot/lock-refresh` can already merge a
  green refresh PR.
- `lock-refresh.yml` opens the PR with `LOCK_REFRESH_TOKEN`, a personal token.
  The PR shows as authored by that maintainer, and an auto-merge armed with it
  would read as that maintainer's merge.
- One refresh PR stays open and is rebuilt from `develop` every night, so a
  bump it carries stays in it until someone merges it.

## Decision

1. **A classifier decides.** `python/scripts/classify_lock_refresh.py` reads
   the refresh commit and approves only when every changed pin is a patch bump:
   plain `X.Y.Z` on both sides, the same `X.Y`, and a higher `Z`. These are not
   approved:
   - a minor or major bump, and so any `0.x` minor, which by convention can
     break;
   - `0.0.x`, a calendar version (`X` of 1000 or more), and any pre-release,
     post-release, dev release, local version or two-part version;
   - an added or removed package or constraints file;
   - a change to the release toolchain lock, `release-py3.11.txt` or
     `lock-py3.11.txt` ([ADR 0011](0011-nightly-lock-refresh-pr.md) rule 3);
   - a file outside `python/constraints/` and the files the workflow
     regenerates from the lock;
   - a commit that moves no pin.

   The PR body lists each reason.
2. **A GitHub App is the bot.** The workflow mints an installation token with
   `actions/create-github-app-token`, scoped to contents and pull-requests
   write, when the repository variable `LOCK_BOT_CLIENT_ID` is set. The PR is
   then authored by the app, and its CI starts. Only that token arms
   auto-merge. With `LOCK_REFRESH_TOKEN` or `github.token`, the workflow
   behaves as before and arms nothing.
3. **The gate is Renovate's.** On an approved commit the workflow arms squash
   auto-merge pinned to that commit (`--match-head-commit`). `ci-ok` stays the
   required check, and the merge goes only into `develop`. Each run disarms
   before it force-pushes, and re-arms only when the new commit qualifies.

### Alternatives considered

- **Keep a maintainer on every refresh.** Rejected as the only path: a
  patch-only refresh that has aged 7 days and passes `ci-ok` is the case
  ADR 0027 already lets Renovate merge.
- **Approve minors after 14 days**, as Renovate does. Rejected: one resolve has
  a single cutoff of 7 days, so a minor in the lock has not waited 14
  (ADR 0027 rule 1).
- **Arm with `LOCK_REFRESH_TOKEN`.** Rejected: the merge would be attributed to
  a person who did not make it.
- **Split the refresh into a patch lane and a review lane.** Not now: every
  constraints file must stay one resolve of its combo (`compile_constraints.py`),
  and `uv` has no patch-only upgrade mode.

## Consequences

- **Few refreshes will qualify.** Run against the 18 lock-refresh PRs merged
  into `develop` between 2026-10-14 and 2026-11-26, the classifier approved
  none. Each moved at least one minor, a calendar version (`certifi`, `regex`),
  a two-part version (`grimp`), or a package in or out. Most refreshes still
  need a maintainer. The classifier saves review only on quiet nights.
- **A non-eligible refresh blocks the ones after it.** The PR is rebuilt from
  `develop`, so a minor stays in every later refresh until a maintainer merges
  it. Merging promptly is what keeps later refreshes small enough to qualify.
- **The trust boundary does not move.** A person with write access could
  already merge a green refresh, so a push of theirs to the branch while
  auto-merge is armed gains them nothing. The next run disarms before it
  force-pushes.
- **One-time maintainer step.** Create a GitHub App with Contents and Pull
  requests write, install it on this repository only, and set the repository
  variable `LOCK_BOT_CLIENT_ID` and the secret `LOCK_BOT_PRIVATE_KEY`
  ([`docs/ci.md`](../ci.md), "`lock-refresh.yml`"). Until then nothing merges
  itself. `LOCK_REFRESH_TOKEN` can be removed once the app works.
- **Tests hold the policy.** `tests/unit/test_classify_lock_refresh.py`
  covers each refusal and keeps the classifier's ride-along files equal to the
  workflow's `git add`. `tests/unit/test_ci_workflows.py` checks that only the
  app token arms a merge and that disarming comes before the push.
- The agent carve-out in `ddk-merge-strategy` (ADR 0027 Consequences) is
  extended to the lock bot's own auto-merge, in the private
  `donkey-development-kit-ai-config` repository. An agent still never arms,
  disarms or runs a merge without approval.

## Amendment (2026-12-02, ADR 0031, #1941)

Decision 1's classifier no longer judges the whole refresh. The refresh now runs
in two lanes. A manual lane, on `bot/lock-refresh`, carries everything and is
merged by a maintainer. An auto lane, on `bot/lock-refresh-auto`, carries only
eligible pins and arms auto-merge on `ci-ok`. The classifier gains an
`--allow-minor` mode for the auto lane, which also approves a stable minor
(compile age: 14 days; a patch keeps 7). The "Approve minors after 14 days"
alternative above is taken, per pin, in the auto lane. The arming guard in
decision 3 and the app token in decision 2 are unchanged.
