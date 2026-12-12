# ADR 0036: A bot never merges an update of an action that runs with a credential

- **Status:** Accepted (2026-12-03, with #1980)
- **Date:** 2026-12-03
- **Issue:** #1980 (part of #1974). Amends
  [ADR 0027](0027-dependency-cooldown-and-bot-automerge.md) rule 4.

## Context

ADR 0027 rule 4 lets Renovate merge every patch, minor and digest update of a
GitHub Action once it has aged and `ci-ok` passes (`.github/renovate.json5`).
`ci-ok` exercises an action's behaviour, not what it does with what it is
handed, and some actions are handed a credential on `develop` or `main`:

- `actions/create-github-app-token` takes the lock bot's private key
  (`lock-refresh.yml`);
- `anthropics/claude-code-action` takes the AI review key
  (`framework-release-watch.yml`);
- `pypa/gh-action-pypi-publish`, `actions/download-artifact`,
  `actions/configure-pages` and `actions/deploy-pages` run in jobs that mint an
  OIDC token to publish (`publish-pypi.yml`, `publish-testpypi.yml`,
  `docs.yml`), and `actions/upload-pages-artifact` builds what the Pages deploy
  serves.

A merged update of one of these runs with that credential on the next
scheduled run, before anyone has read it.

## Decision

1. **A bot never merges an update of an action that runs with a credential.**
   The `github-actions-privileged` rule in `.github/renovate.json5` groups the
   non-major updates of the actions above in one PR with `automerge: false`,
   and a maintainer reads and merges it. Every other action keeps rule 4.
   Enforced by `tests/unit/test_renovate_config.py`.
2. **The list follows the workflows.** Every action in a job that reads a
   secret other than `GITHUB_TOKEN`, runs in an `environment:` or has
   `id-token: write` must be in the list, whether or not its own step is handed
   the secret: a secret is in the runner process for every step after it is read
   (the tj-actions/changed-files vector, CVE-2025-30066, #2260).
   `tests/unit/test_renovate_config.py` scans `.github/workflows/` and fails
   when one is missing.

### Alternatives considered

- **Keep auto-merge and rely on the 14-day minor wait.** Rejected: a
  compromised release that goes unnoticed for the wait still merges itself.
- **Hold every Actions update.** Rejected: most actions run in jobs with a
  read-only token and no secret, and holding them all brings back the review
  load ADR 0027 removed.

## Consequences

- The list now includes `actions/checkout`, `setup-python`, `cache` and
  `upload-artifact`, so most Actions bumps wait for a maintainer; the dependency
  PRs are one group, not one each.
- One more Renovate PR a week at most, for a maintainer to merge.
- `upload-pages-artifact` holds no credential itself. It is listed because the
  deploy publishes its output, and the scan does not find it, so the list is
  kept by hand for it.
- Not covered: repository settings (environment protection, action allowlists,
  required SHA pinning), which are not in the repository.
