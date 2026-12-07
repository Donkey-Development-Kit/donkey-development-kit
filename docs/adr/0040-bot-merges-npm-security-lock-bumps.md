# ADR 0040: A bot merges a Dependabot security PR that only bumps a patch or stable minor in the website npm lock

- **Status:** Accepted (2026-12-04, with #2083)
- **Date:** 2026-12-04
- **Issue:** #2083 (follows #2081, the first transitive npm security PR merged by
  hand). Amends [ADR 0027](0027-dependency-cooldown-and-bot-automerge.md) rule 4.

## Context

ADR 0028 says Renovate does not raise a transitive npm advisory. Those arrive
only as Dependabot security PRs (`.github/dependabot.yml`, version updates off),
and until now a maintainer merged each one by hand. #2081 was one: a 3-line
`website/package-lock.json` change, `dompurify` 3.4.17 to 3.5.1, with every check
green.

ADR 0027 rule 3 already says a security fix skips the age wait. Rule 4 says a
bot merges only patch, minor and digest PRs into `develop`, once `ci-ok` passes.
A Dependabot security PR is not in that list: the bot does not merge it, so a
maintainer does, even when it is the same kind of change Renovate would merge
after 7 or 14 days.

The base branch is `develop`, not `main`. A merge there releases nothing: the
next promotion to `main` is still a maintainer's act. That is what keeps the
blast radius of this carve-out small.

## Decision

1. **A bot may arm auto-merge on a Dependabot security PR that changes only the
   website npm lock, when the lock change is a patch or stable minor bump.**
   The merge is a squash into `develop`, and it still waits for `ci-ok`. The
   workflow is `.github/workflows/dependabot-security-merge.yml`, and the
   decision is `python/scripts/classify_dependabot_pr.py`.
2. **The classifier approves only when every one of these holds**, and it prints
   each reason it does not:
   - the PR is open, opened by `dependabot[bot]` from a branch of this
     repository (`dependabot/npm_and_yarn/website/...`), and targets `develop`;
   - the only changed file is `website/package-lock.json`, modified in place, so
     no `website/package.json` edit (a direct dependency is a maintainer's
     decision), no workflow, and no file added, removed or renamed;
   - the lock has the same set of packages before and after, and the root entry
     is untouched;
   - every changed package moved only its `version`, `resolved` and `integrity`,
     by a patch or stable minor bump (`classify_lock_refresh.bump_kind`: no major,
     no `0.x` minor, no pre-release, no downgrade, no calendar version);
   - each changed `resolved` is a `registry.npmjs.org` tarball for the new
     version, and each changed `integrity` is a `sha512` digest;
   - at least one package moved.
3. **The age wait does not apply.** Rule 3 skips the wait for a security fix,
   and a Dependabot security PR is one. The classifier does not read release
   dates. A patch or stable minor that is itself a security fix has no age
   requirement to meet.
4. **Everything else stays with a maintainer.** That covers a major bump, a
   `0.x` minor, a `package.json` edit, a new or removed package, a non-npm
   ecosystem (pip and Actions security PRs, and in particular a credentialed
   action under [ADR 0036](0036-no-bot-merge-of-credentialed-actions.md)), and any
   PR into `main`. The `develop` ruleset does not change.
5. **The workflow never runs PR code.** It checks out `develop` only and reads
   the PR's files and lock files through the API, as text parsed as JSON. Its
   token can arm and disarm auto-merge on that PR and nothing else. A PR that the
   classifier no longer approves after a new push is disarmed, and auto-merge is
   pinned to the head commit that was classified (`--match-head-commit`).

### Alternatives considered

- **Keep the hand merge.** Rejected for these PRs: the change is mechanical and
  bounded, and the maintainer merge adds latency to a security fix without
  adding a check the classifier does not already make. A maintainer still merges
  everything else.
- **Let the bot merge any Dependabot security PR that passes `ci-ok`.**
  Rejected: a major, a `package.json` edit or a credentialed Action would pass
  CI and still need a human. The classifier is what makes the rule narrow enough
  to state.
- **Allow `main`.** Rejected: a merge to `main` is a release, and this ADR only
  covers `develop`.
- **Disable Dependabot.** Rejected, as #2081 found: it is the only route for
  transitive npm security fixes.

## Consequences

- A `dompurify`-style transitive security patch or stable minor reaches `develop`
  without waiting for a maintainer, once `ci-ok` passes. It reaches users only
  when a maintainer promotes `develop` to `main`, as before.
- The `.github/dependabot.yml` header and the rule in
  `docs/dependency-updates.md` now say a bot merges Dependabot security PRs in
  this narrow case. The agent rule in `ddk-merge-strategy` and `ddk-pr-workflow`
  (private `donkey-development-kit-ai-config`) gets the same carve-out.
- The workflow is one more `pull_request_target` job. It is waived for zizmor the
  same way `pr-labels.yml` is (#757), and its shape is pinned by
  `tests/unit/test_workflow_supply_chain.py`.
- Residual risks: a malicious release that is a patch or stable minor and passes
  `ci-ok` merges on `develop` within minutes, because a security fix has no wait.
  Its exposure is limited to `develop` and the next promotion. The classifier
  checks the shape of the change, not the code in the package, so `ci-ok` and
  the maintainer's promotion remain the controls.
- Auto-merge needs the repository setting `allow_auto_merge` (on today). If that
  setting is turned off, the job still runs and reports the verdict, but nothing
  merges.
- A new gate must fail loudly. A classifier that cannot read its inputs exits 2
  and fails the job, and a verdict of "not eligible" is printed in the job summary.
