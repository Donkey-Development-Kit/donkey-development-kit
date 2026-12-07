# ADR 0041: A native resume refused for another user refuses the pause for good

- **Status:** Accepted
- **Date:** 2026-12-04
- **Issue:** #2085. Amends
  [ADR 0038](0038-native-approval-ids-bind-one-requester.md) rule 3.

## Context

An approved framework pause runs its tool as the requester recorded at the
pause (#1416). A resume inside `donkey.as_user()` with another token is refused
with `AuthError` and a `donkey.approval.resume_refused` span event
(`core/approvals.py`, `_native_requester`). The check runs when the gated tool
is reached, which is after the framework has accepted the resume. A framework
may keep what it accepted, so a refused resume must not leave the pause open to
a later resume.

## Decision

1. A native pause whose resume was refused for running as another user is
   refused for good: every later resume of that approval id raises `AuthError`,
   the requester's own and an unbound one included, and records
   `donkey.approval.resume_refused` again. The tool is not run.
2. The refusal mark is kept with the pause's retained requester and leaves with
   it, by eviction from the 1,024 latest pauses or by a rejection. A pause whose
   requester is gone already fails closed with "no recorded requester" (ADR
   0026), so losing the mark never reopens a refused pause.
3. The registry path (`donkey.approvals.resolve`) is unchanged: DDK holds that
   approval itself and nothing is consumed by a refused `resolve()`, so it stays
   pending for a proper resolve.

Enforced by `tests/unit/test_approval_requester.py` (the shared gate) and the
retry tests in `test_langgraph_approvals.py`, `test_adk_approvals.py`,
`test_strands_approvals.py` and `test_openai_agents_approvals.py`.

### Alternatives considered

- **Check the requester before the framework accepts the resume.** Rejected:
  the adapters' resume points are framework objects that DDK sees only when the
  gated tool runs again; there is no earlier hook in all four.
- **Release the requester on refusal, as a rejection does.** Rejected: with the
  requester gone, a later `record_pending` for the same id registers whoever
  runs it as a fresh requester.
- **Clear the framework's stored resume value.** Rejected: no framework offers a
  supported way to drop it.

## Consequences

- After a refused resume the requester cannot finish that pause. They request
  the approval again; in LangGraph, by invoking the graph again with its input,
  which pauses under a new id. The docs say so
  (`website/content/hitl/index.mdx`, "Who a resumed call runs as").
- The LangGraph adapter records `donkey.approval.approved` before the gate's
  requester check, so the trail shows an approved event for a refused resume,
  followed by `donkey.approval.resume_refused`. The tool never ran.
