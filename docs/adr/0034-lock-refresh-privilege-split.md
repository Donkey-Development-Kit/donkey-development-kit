# ADR 0034: The lock refresh runs the new lock without a write token, and checks what it regenerates by content

- **Status:** Accepted (2026-12-03, with #1979)
- **Date:** 2026-12-03
- **Issue:** #1979 (part of #1974). Amends
  [ADR 0029](0029-lock-refresh-patch-only-automerge.md) decision 1 (the files
  that ride along) and the one-job shape of
  [ADR 0011](0011-nightly-lock-refresh-pr.md) and
  [ADR 0031](0031-lock-refresh-two-lanes.md).

## Context

`lock-refresh.yml` resolved a new lock, installed it, ran
`python scripts/generate_docs.py` (which imports the package and its
dependencies), and then committed, pushed and opened the PR in the same job.
That job held `contents: write` and `pull-requests: write`, and minted the lock
bot app token before the install. So code from a freshly resolved release ran
in a job that could write to the repository.

`scripts/classify_lock_refresh.py` let `.pre-commit-config.yaml`, `docs/`,
`website/content/` and `website/public/` ride along on an auto-merge by path
alone, so a change in one of them merged with the lock unread.

## Decision

1. **The job that runs the new lock holds no write access.** Each lane is two
   jobs. `resolve` compiles, installs and regenerates, with `contents: read`,
   no secret and `persist-credentials: false`, and uploads the result as a
   patch artifact. `publish` holds the write scopes and the lock bot token,
   checks out `develop`, installs no package and runs only this repository's
   stdlib scripts. Enforced by `tests/unit/test_ci_workflows.py`.
2. **`publish` treats the patch as untrusted data.**
   `python scripts/apply_lock_refresh.py` applies it only when it is text
   edits to `python/constraints/*.txt`, `.pre-commit-config.yaml` and the
   `.md`, `.mdx` and `.txt` files under the derived paths, with no binary hunk,
   mode change, symlink, rename or path outside the repository, and when every
   constraints file still parses. A patch built on an older `develop` tip is
   dropped. The token is minted only after the patch passes. Enforced by
   `tests/unit/test_apply_lock_refresh.py`.
3. **A derived file rides along on its content, never its path.** The
   classifier approves `.pre-commit-config.yaml` only when it equals
   `sync_pre_commit_pins` of the base config and the head lint lock, and a
   regenerated page only when each changed line differs from the base only in
   version numbers, each one a version some constraints file moved to. A page
   added or removed, a non-text file under a derived path, or any other change
   is refused, and the PR waits for a maintainer. Enforced by
   `tests/unit/test_classify_lock_refresh.py`.

### Alternatives considered

- **Keep one job and mint the token after the install.** Rejected: the
  installed code still runs in a job whose `GITHUB_TOKEN` has write scopes, and
  can leave state on the runner that later steps pick up.
- **Regenerate the docs in `publish` without installing.** Rejected:
  `generate_docs.py` imports the package to read its surface, so it needs the
  install.
- **Drop the derived files from the auto lane.** Rejected: the drift tests
  fail a lock PR without its regenerated pages, so every auto PR would need a
  person.

## Consequences

- `sync_pre_commit_pins` moved from `compile_constraints.py` to
  `classify_lock_refresh.py`, so the stdlib-only `publish` job can import it
  without the refresh toolchain. `compile_constraints.py` imports it from there.
- A regenerated page that changes more than versions (a new row, a reworded
  note) no longer auto-merges. That is the intended trade: it reaches the
  manual lane's reviewer.
- A run whose `develop` moved between the two jobs opens nothing, and the next
  nightly rebuilds the patch.
- Not covered: the cooldown on the auto lane
  ([ADR 0027](0027-dependency-cooldown-and-bot-automerge.md)), and repository
  settings such as secret scoping to environments.
