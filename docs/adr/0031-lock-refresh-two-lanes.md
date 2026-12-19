# ADR 0031: The lock refresh runs in two lanes, and a bot merges the auto lane's patches and 14-day minors

- **Status:** Accepted (2026-12-02, with #1941)
- **Amended by:** [ADR 0034](0034-lock-refresh-privilege-split.md)
  (2026-12-03, #1979): each lane is two jobs, and the job that runs the new
  lock holds no write access.
- **Date:** 2026-12-02
- **Issue:** #1941 (follows #1925). Amends
  [ADR 0029](0029-lock-refresh-patch-only-automerge.md) decision 1 and its
  single-PR assumption, and
  [ADR 0027](0027-dependency-cooldown-and-bot-automerge.md) rule 4.

## Context

[ADR 0029](0029-lock-refresh-patch-only-automerge.md) lets a bot merge the
lock-refresh PR when every changed pin is a patch bump. The PR is one
all-or-nothing diff, so one pin that needs a person keeps the others waiting.
Replaying the 18 refreshes merged between 2026-10-14 and 2026-11-26, the
classifier approved none. Allowing stable minors in that same single PR would
have approved one: 8 of the 18 carried a major, 8 added or removed a package,
and 8 changed the release toolchain lock.

[ADR 0027](0027-dependency-cooldown-and-bot-automerge.md) already lets
Renovate merge a minor of an Action or a website package 14 days after its
release. The lock had no equivalent, because one resolve has one cutoff
(7 days) for every pin.

## Decision

1. **Two lanes, two branches, two PRs.** `lock-refresh.yml` runs one matrix leg
   per lane, and a failure in one leg does not cancel the other.
   - The **manual lane** is the full refresh, as before, on `bot/lock-refresh`.
     It is never classified and never arms auto-merge. A maintainer merges it.
   - The **auto lane** is on `bot/lock-refresh-auto`. It carries only eligible
     pins, and merges itself on `ci-ok`.
2. **An eligible pin** is a pin in the auto lane's diff that:
   - is a plain stable `X.Y.Z` on both sides, with the same major, a major of
     at least 1 and below 1000 (so no `0.x`, `0.0.x` or calendar version);
   - is already in the file it moves in (no package is added or removed);
   - is not in the release toolchain lock
     ([ADR 0011](0011-nightly-lock-refresh-pr.md) rule 3);
   - for a patch, was released at least 7 days ago;
   - for a minor, was released at least 14 days ago.
3. **The compile step enforces the ages.**
   `compile_constraints.py --auto-lane` compiles like a full refresh, then
   holds back every pin that is not eligible, by keeping its committed version
   (`--exclude-newer-package <pkg>=<upload time of the committed pin + 1 s>`),
   and recompiles until nothing it moves needs a hold. A pin held by the
   14-day rule is held at the 14-day mark, so a patch that has aged still
   moves. The loop is bounded (6 rounds). The mode refuses `--check`,
   `--allow-newer` and `--allow-downgrade`.
4. **The classifier checks the commit.** `classify_lock_refresh.py
   --allow-minor` is the auto lane's second look, from git alone: it approves
   a patch or a stable minor and refuses what ADR 0029 refuses otherwise. It
   cannot see release dates, which is why the ages are enforced in step 3.
5. **The arming guard is ADR 0029's, for the auto lane only.** The app token,
   a classifier verdict of eligible on the pushed commit, disarm before the
   force-push, and squash auto-merge pinned to the commit with
   `--match-head-commit`.
6. **The framework watch shows both dates** for a minor of a release that is 1.x
   or later: when the manual lane takes it (7 days) and when the auto lane does
   (14 days). A unit test holds the watch's ages equal to the compile step's.

### Deviation from the issue: a file that cannot be settled stays as committed

The issue says that when the hold-back loop does not settle or does not
resolve, there is no auto lane that night. It is per file instead: that file is
kept as committed, a `::notice::` names the reason, and the other files still
move. A package added or removed in one file, or a hold that makes one file
unsolvable, then costs that file its night, not every file's. The toolchain
files are always kept. The manual lane is unaffected either way.

### Alternatives considered

- **Allow minors in the single PR.** Rejected: 1 of 18 refreshes would have
  qualified, because the other pins in it need a person.
- **A patch lane only.** Rejected: the Renovate surfaces already take minors
  after 14 days, and a stable minor that has passed every check is the same
  case in the lock.
- **Enforce the 14 days in the classifier.** Rejected: the classifier reads git
  and has no network, so it could not tell a minor of day 8 from one of day 15.

## Consequences

- **A major holds back its package's patches.** To keep a package out of a
  major, the auto lane holds it at its committed version, so a patch that
  would have moved it waits until the manual lane merges the major. This lag is
  the price of one resolve per file.
- **Two PRs are open on a busy night.** The manual PR carries the full
  refresh, including pins the auto PR also carries. When the auto PR merges,
  the next night's manual PR is rebuilt from `develop` and carries only what is
  left. A night with no auto move leaves an earlier auto PR as it is, as a
  night with no move always has: the run ends at "nothing to refresh" and
  touches no branch.
- **The trust boundary does not move.** The auto lane takes only releases the
  repository already admits after a cooldown, behind `ci-ok`, through the
  same app token and arming guard as ADR 0029. The xz-style attack that
  outlasts 14 days is a residual risk of ADR 0027, unchanged.
- **Not covered.** The security fast path for a pin an advisory names, `0.x`
  minors, majors, a package added or removed, the toolchain lock, the
  Renovate surfaces and the un-cooled nightly canary
  ([ADR 0007](0007-dependency-policy.md) rule 4).
- **Tests hold the policy.** `tests/unit/test_lock_refresh_auto_lane.py` covers
  the ages, the holds, the fallback per file and the flag conflicts with a model
  of uv.
  `tests/unit/test_classify_lock_refresh.py` covers the minor rule.
  `tests/unit/test_ci_workflows.py` checks one matrix leg per lane and that only
  the auto lane arms.
- The agent carve-out in `ddk-merge-strategy` and `ddk-pr-workflow` names the
  auto lane only, in the private `donkey-development-kit-ai-config`
  repository. An agent still never arms, disarms or runs a merge without
  approval.
