# ADR 0028: The repository sets no npm cooldown; the bot's wait and its security exemption come from Renovate

- **Status:** Accepted (2026-12-01, with #1916)
- **Date:** 2026-12-01
- **Issue:** #1916 (part of #1900). Amends [ADR 0027](0027-dependency-cooldown-and-bot-automerge.md)
  (rule 1 and the Consequences list `website/.npmrc`).

## Context

[ADR 0027](0027-dependency-cooldown-and-bot-automerge.md) added
`website/.npmrc` with `min-release-age=7`, so that a plain `npm install` in
`website/` waits 7 days like the Python lock does. Two things broke that choice
after Renovate was enabled (#1910):

- **Renovate skips its own age flag.** When `.npmrc` sets `min-release-age`,
  Renovate's npm post-update step does not pass `--before`, and so loses the
  per-update exemption that `vulnerabilityAlerts` relies on (`minimumReleaseAge:
  "1 minute"`, ADR 0027 rule 3). A security fix is then held to the file's 7 days.
- **npm refuses the young fix.** A test in a scratch copy of
  `tools/renovate-validator/` with that `.npmrc` failed `npm install
  cross-spawn@7.1.2` with `ETARGET ... No matching version found`, because the
  fix was 2.4 days old. The same file blocks every install of a release younger
  than 7 days, including a security fix. (ADR 0027 rule 3 says a security fix
  skips the wait.)

Renovate's `minimumReleaseAge` already gives the bot its per-type waits (7, 14
and 30 days), and its security path already skips the wait. The repository
config is therefore the only place the bot's waits need to live.

## Decision

1. **The repository sets no npm cooldown in its own config.** `website/.npmrc`
   and any `min-release-age` in a repository `.npmrc` are not used. A
   contributor who wants the wait applies it per command, as
   [`docs/dependency-updates.md`](../dependency-updates.md) describes.
2. **The bot's waits and its security exemption come from
   `.github/renovate.json5`** (ADR 0027 rules 1 and 3). That file is the only
   place a bot's wait is set, and `tests/unit/test_renovate_config.py` holds it
   to the policy.
3. **The file stays absent.** `python/tests/unit/test_renovate_config.py` fails
   if `website/.npmrc` reappears, so a later change has to come through this ADR.

### Alternatives considered

- **Keep `website/.npmrc` and accept that a security PR can be blocked.**
  Rejected: a Renovate security fix younger than 7 days fails to install, which
  contradicts ADR 0027 rule 3.
- **Use Renovate's `lockFileMaintenance` for transitive fixes.** Rejected: it
  deletes `package-lock.json` and rebuilds it. In a scratch run with a 7-day age
  filter, 22 packages moved to older versions, including `cross-spawn` 7.1.2 →
  7.0.6, the vulnerable version. Renovate's alert path also covers only
  packages declared in a `package.json`, so it never raised the transitive alerts
  in `tools/renovate-validator/package-lock.json` (#60, #62, #63).
- **Use `min-release-age` only in CI.** Rejected: it still applies to every
  install that reads the file, and a CI-only setting would not protect a contributor.

## Consequences

- A plain `npm install` in `website/` no longer enforces a 7-day wait. A
  contributor applies it with `npm install --min-release-age=7`
  ([`docs/dependency-updates.md`](../dependency-updates.md), "Contributors").
  That is a weaker guard than a file. Accepted, because a repository-wide
  setting also blocks security fixes.
- The bot's wait is unchanged: 7 days for a patch or digest, 14 for a minor,
  30 for a major, and none for a security fix.
- Transitive npm security fixes in a lockfile are not raised by Renovate. They
  come from Dependabot security PRs, which a maintainer merges, or from an
  explicit `overrides` pin chosen by a maintainer, as for `katex` (#1094).
- If npm gains a per-package exemption for `min-release-age`, this ADR is
  revisited.
