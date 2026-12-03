# ADR 0033: A locked tool set binds only through a per-tool binding; a whole-server binding refuses it

- **Status:** Accepted
- **Date:** 2026-12-03
- **Issue:** #1981 (part of #1974). It adds a rule to
  [ADR 0024](0024-tool-lockfile-drift-detection.md), whose decision stands.

## Context

`discover(locked=True)` checks the gateway's `tools/list` against `donkey.lock`
when the set first lists its tools (`ToolSet.describe()`, ADR 0024 rule 4). The
per-tool bindings (`langgraph()`, `llamaindex()`, `anthropic()`) build their
native tools from an owned copy of that checked snapshot
(`tools/session.py`, `_locked_descriptors`), so what reaches the model is what
the lock checked.

The whole-server bindings (`adk()`, `strands()`, `openai_agents()`,
`agent_framework()`, `crewai()`) hand the framework a server object and an
allow-list of tool names. The framework then sends its own `tools/list`, later
and outside the SDK, and gives the model whatever that listing returns. The
lock never sees it. A server that changes a tool's description or schema after
the check still reaches the model under a pinned name. Until #1981 the API
accepted that combination silently, and only `registry/lockfile.mdx` said so.
That defeats what the lock is for: catching a changed tool before an agent
uses it.

None of the five frameworks exposes a documented hook to replace or
post-process its tool listing that is common to all five and verified against
their current releases (`docs/verified-apis.md` §9 records only the
constructors the SDK calls).

## Decision

1. A `ToolSet` carrying a lock (`discover(locked=True)`) must never be bound by
   a whole-server binding. `ToolSet._plan()` raises `ConfigError` for
   `per_tool=False` when `_lock` is set, before the governance-checked listing,
   before any credential is fetched and before any request is sent. The error
   names the binding and its remediation names the per-tool bindings.
2. A locked set binds through `langgraph()`, `llamaindex()` or `anthropic()`,
   which build tools from the checked snapshot (unchanged from ADR 0024).
3. An unlocked set binds through every binding as before.
4. A future change may lift the refusal for one framework only by re-checking
   that framework's own listing against the lock (each tool's `digest()`, with
   `ToolLockDrift` on a mismatch) through a hook verified per §0.3, with a test
   that serves a changed descriptor on the framework's listing.

Rule 1 is enforced by `tests/unit/test_toolset_lock.py`
(`test_whole_server_binding_refuses_*`). Rules 2 and 3 are enforced by the
same file and `tests/conformance/test_locked_binding_snapshot.py`. Rule 4 is
enforced by review.

### Alternatives considered

- **Wrap each framework's listing and re-check it.** Rejected for now: it needs
  a different seam inside each of five frameworks (CrewAI's listing runs
  inside `mcpadapt`, on its own thread), and none of them is recorded in
  `docs/verified-apis.md` as a supported extension point. Rule 4 leaves room
  to add one framework at a time.
- **Keep accepting the combination and document it.** Rejected: a security
  control that silently does nothing on five of eight bindings is the failure
  #1981 reports. A typed refusal is the least surprising outcome.
- **Warn and bind.** Rejected: a warning is easy to miss, and the bound agent
  would still see unchecked descriptors.

## Consequences

- Code that called `discover(locked=True)` and then a whole-server binding now
  gets `ConfigError` at bind time. `MIGRATION.md` (0.4.0) says what to change.
- `registry/lockfile.mdx` and the `ToolSet.describe()` and binding docstrings
  describe the refusal instead of the old limitation.
- The lock APIs stay Provisional (ADR 0024 rule 7), so this change is allowed in
  a minor release with a migration note.
