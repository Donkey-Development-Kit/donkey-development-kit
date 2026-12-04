# ADR 0027: Dependencies age before adoption, and a bot merges the patch and minor PRs that pass `ci-ok`

- **Status:** Accepted (2026-12-01, with #1903)
- **Amended by:** [ADR 0028](0028-no-repo-npm-cooldown.md) (2026-12-01, #1916):
  the repository sets no npm cooldown, so `website/.npmrc` is removed.
- **Amended by:** [ADR 0029](0029-lock-refresh-patch-only-automerge.md)
  (2026-12-01, #1925): rule 4's lock-refresh clause. A bot merges the refresh
  PR when every changed pin is a patch bump; a maintainer merges the rest.
- **Amended by:** [ADR 0031](0031-lock-refresh-two-lanes.md) (2026-12-02,
  #1941): rule 4's lock-refresh clause again. An auto lane merges patches and
  14-day minors; a manual lane keeps the rest for a maintainer.
- **Amended by:** [ADR 0036](0036-no-bot-merge-of-credentialed-actions.md)
  (2026-12-03, #1980): rule 4. A bot never merges an update of an action that
  runs with a credential.
- **Amended by:** [ADR 0040](0040-bot-merges-npm-security-lock-bumps.md)
  (2026-12-04, #2083): rule 4. A bot merges a Dependabot security PR that only
  bumps a patch or stable minor in the website npm lock, into `develop`.
- **Date:** 2026-12-01
- **Issue:** #1901 (part of #1900). The code that makes it true is #1902 (the
  Python lock and the framework-release watch) and #1903 (Renovate and
  auto-merge).

## Context

A release is most dangerous in the hours after it is published. The recent
supply-chain attacks on package registries and Actions (chalk and debug, the
Bitwarden CLI, tj-actions, Nx, Ultralytics) were found and pulled within hours
to days. In the ten attacks Woodruff timed, a 7-day wait avoids eight,
and a 14-day wait avoids all but the xz-utils backdoor, which sat for about five
weeks ([We should all be using dependency
cooldowns](https://blog.yossarian.net/2025/11/21/We-should-all-be-using-dependency-cooldowns),
[cooldowns, redux](https://blog.yossarian.net/2025/12/13/cooldowns-redux)).
Bologna's [Wait a week before you
update](https://www.michelebologna.net/2026/wait-a-week-before-you-update/)
turns that into a policy: wait by update type, skip the wait for a security
fix, and merge automatically once CI is green.

What the repository does today:

- **Actions and website npm.** `.github/dependabot.yml` sends weekly, grouped
  version updates for both, with `cooldown: default-days: 7`. Nothing
  auto-merges: no workflow enables auto-merge, and every PR is merged by
  hand.
- **Python lock.** `.github/workflows/lock-refresh.yml` runs
  `python/scripts/compile_constraints.py` after a green nightly and opens one
  PR ([ADR 0011](0011-nightly-lock-refresh-pr.md)). The script calls
  `uv pip compile` with no age limit, so a release published an hour before
  the nightly can enter the lock.
- **Framework releases.** `.github/workflows/framework-release-watch.yml`
  opens an issue for each new release of a framework extra's direct
  requirement and evaluates it the day it appears
  (`python/scripts/check_framework_releases.py`). Nothing delays its entry to
  the lock.
- **Python floors.** `pyproject.toml` carries `>=` floors only
  ([ADR 0007](0007-dependency-policy.md), `§8.4`), and the nightly resolves
  fresh on purpose, so it finds breakage early.
- **Branch rules.** The `develop` ruleset requires a pull request and the
  `ci-ok` check, with no required approvals and no code-owner review. The
  repository allows auto-merge.
- **Agent rule.** The `ddk-merge-strategy` and `ddk-pr-workflow` skills forbid
  an agent to merge without explicit approval.

[ADR 0011](0011-nightly-lock-refresh-pr.md) rejected Dependabot and Renovate
for the Python lock, because they would raise the floors and bump one pin at a
time. That reasoning still holds, and this ADR does not reopen it.

## Decision

1. **No automated path adopts a release before it has aged.** The wait is 7
   days for a patch, 14 for a minor and 30 for a major. For the Python lock,
   which is one resolve and cannot tell a patch from a major per package, the
   wait is one rolling 7 days (rule 5).
2. **Renovate, not Dependabot, owns version updates for GitHub Actions and
   `website/` npm.** Dependabot cannot set a different wait per update type
   for Actions, and it cannot merge on its own. Renovate never touches
   `python/`: not `pyproject.toml`, not `python/constraints/`.
3. **A security fix skips the wait.** Dependabot security updates stay on for
   every ecosystem, including pip, where Renovate is not used. #1903 decides,
   and records here, whether Renovate also raises security fixes for npm and
   Actions, so that one advisory does not open two PRs. A security fix that
   is a major update is reviewed, not merged by a bot.
4. **A bot merges only patch, minor and digest PRs, only into `develop`, and
   only when `ci-ok` passes.** The merge is a squash. The `develop` ruleset
   stays as it is: the required check is the control, and no approval is
   required. A major update is never merged by a bot. The lock-refresh PR is
   not merged by a bot either: it bundles every bump the resolve took,
   including majors, so a maintainer merges it once its CI is green.
5. **The Python lock ages too.** `compile_constraints.py` passes a rolling
   7-day cutoff to `uv pip compile`, with an `--allow-newer <package>` escape
   hatch that mirrors `--allow-downgrade`. The framework-release watch still
   evaluates a new release on the day it appears, since that is early warning,
   but marks it "cooling down" and keeps it out of the lock until it has aged.
   The job that installs a release that has not aged holds no secret and no
   write token.
6. **The canary stays fresh.** The nightly, `all-extra-resolves`,
   `anthropic-stacks` and `adk-stacks` keep resolving the newest releases, as
   [ADR 0007](0007-dependency-policy.md) rule 4 says. Their protection is
   that they hold no secret and publish nothing.
7. **The policy is checked, not assumed.** A CI job validates the Renovate
   config, and `tests/unit/test_workflow_supply_chain.py` keeps the SHA-pinning
   check and checks that the update config exists. A bot that silently stops
   merging, or silently merges everything, is the failure to guard against.
8. **Changing a wait, or widening what a bot merges, needs an ADR.**

### Alternatives considered

- **Dependabot only.** Rejected: its per-update-type waits do not apply to
  Actions, and merging needs a `pull_request` workflow that acts on bot PRs,
  which is one more workflow to write, secure and keep in step.
- **Renovate for Python too.** Rejected by
  [ADR 0011](0011-nightly-lock-refresh-pr.md), for the reasons above.
- **Let a bot merge majors after 30 days**, as Bologna does with a denylist.
  Rejected: an SDK's dependency choices reach its users, and a major is the
  update most likely to need a code change that CI does not catch.
- **No auto-merge.** Rejected: the wait protects against a bad release, and a
  merge queue of green patch PRs protects against nothing. Human attention is
  better spent on majors, on the lock and on red PRs.
- **One long wait for everything (14 or 30 days).** Rejected: it delays
  security-adjacent patches for no gain over 7 days on the data above, and the
  one attack that outlasts 14 days (xz-utils) outlasts any wait we would accept.

## Consequences

- #1902 changes `compile_constraints.py` and `check_framework_releases.py`.
  #1903 adds `.github/renovate.json5` and a validator job in `ci.yml`
  (listed in `ci-ok`), removes the Dependabot version-update entries, adds
  `website/.npmrc`, and changes `test_workflow_supply_chain.py`, which asserts
  a Dependabot config today. This ADR becomes Accepted in the PR that finishes
  both, and that PR adds the "Amended by" notes to ADR 0007 (rule 3, the lock
  no longer takes the newest release) and ADR 0011 (the refresh waits).
- [`docs/dependency-updates.md`](../dependency-updates.md) is the working
  description: the table, the overrides and the checklist.
- The agent rule in `ddk-merge-strategy` and `ddk-pr-workflow` gets a carve-out
  for these bot PRs, in the private `donkey-development-kit-ai-config`
  repository. An agent still merges nothing else without approval.
- A maintainer installs the Renovate GitHub App once, after the config is on
  `develop`.
- Residual risks: an attack that stays hidden longer than the wait; a CI pass
  does not prove a release is benign, so the wait is the control and `ci-ok`
  is only the quality gate; a green PR can still be merged in a state
  that is stale against `develop`, because the ruleset does not require
  branches to be up to date, so the Renovate config rebases onto the base
  branch before it merges.
- A new gate must fail loudly. The silent failures Bologna lists apply here:
  a wait written as `0 days`, a registry that publishes no release dates, a
  repository rule that overrides the shared one, and a required check that
  never reports.

## Amendment (2026-12-01, ADR 0029, #1925)

Rule 4's last two sentences no longer hold for every refresh. When the lock bot
GitHub App is configured and `python/scripts/classify_lock_refresh.py` finds
that every changed pin in the refresh is a patch bump, the workflow arms squash
auto-merge on `ci-ok`, as Renovate does. Any other refresh, including one with a
minor, still waits for a maintainer. The decision above is unchanged.

## Amendment (2026-12-02, ADR 0031, #1941)

Rule 4's lock-refresh clause changes again. The refresh runs in two lanes. The
auto lane carries only a patch aged 7 days or a stable minor aged 14 days, and
merges itself on `ci-ok`. The manual lane carries the full refresh and a
maintainer merges it. The 14-day minor wait is Renovate's, applied per pin.
