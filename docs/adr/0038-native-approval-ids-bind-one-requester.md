# ADR 0038: A native approval id binds one requester; a conflicting pause is refused

- **Status:** Accepted
- **Amended by:** [ADR 0041](0041-a-refused-native-resume-refuses-the-pause.md)
  (2026-12-04, #2085): rule 3. A native resume refused for another user
  refuses the pause for good.
- **Date:** 2026-12-03
- **Issue:** GHSA-6fgj-jvch-rmww (private security remediation). Amends
  [ADR 0026](0026-approval-snapshots-and-requester-loss.md) rule 6.

## Context

A framework pause of a `@donkey.tool(approval="required")` call records its
requester in process memory, keyed by the framework's approval id
(`core/approvals.py`, `record_pending`), and the approved call runs as that
requester (#1416). ADR 0026 rule 6 says a repeated registration never
overwrites the retained evidence. It did not say what happens when the repeat
comes from a different requester: the repeat was silently ignored, so the
second call shared the first requester's evidence. The LangGraph adapter
derived its id from the thread, the tool and the arguments only
(`integrations/langgraph.py`, `approval_interrupt`), so two pauses of the same
call on one thread shared an id. The other adapters use per-call framework ids.

## Decision

1. A native approval id binds exactly one requester: the user token (compared
   in constant time) and the attribution captured at the first registration
   (`core/identity.py`, `check_same`). Registering a retained id again with the same
   requester keeps the origin, as ADR 0026 rule 6 says.
2. Registering a retained id with a different requester raises `AuthError`
   naming the approval and tool, never a token. The retained origin is kept,
   and the new call is not paused, so it can never run as the earlier requester.
3. A rejection (`record_decision(approved=False)`) releases the id's retained
   requester. A rejected call never runs, so nothing needs that evidence.
   An approval keeps it: a framework may run the approved call more than once
   (LangGraph re-runs a node on resume), and each run must still find its
   requester. Approved evidence leaves by the existing 1,024-entry bound.
4. The LangGraph approval id also includes the task's checkpoint namespace
   (`configurable["checkpoint_ns"]`), which LangGraph keeps from a pause to its
   resume and gives every later run of the node anew (read from the installed
   `langgraph` 1.2.24 and the 0.4.0 floor). The same call asked for again on a
   thread pauses under a new id.

Enforced by `tests/unit/test_approval_requester.py` and
`tests/unit/test_langgraph_approvals.py`.

### Alternatives considered

- Replace the retained requester with the latest one: lets a later caller take
  over a pause someone else's approver may be about to decide.
- Release on approval too: breaks LangGraph's node re-run on resume, which
  would then fail closed with "no recorded requester".
- Use LangGraph's `Interrupt.id` as the approval id: it is not known before
  `interrupt()` raises, and the gate needs the id first.

## Consequences

- A framework that reuses one id for calls by different requesters gets an
  `AuthError` at the second pause instead of a silent shared binding. The DDK
  adapters' ids are per call, so this is a defence in depth.
- LangGraph approval ids change. A pause checkpointed by an earlier version
  and resumed after the upgrade computes a different id, finds no retained
  requester and fails closed with `AuthError`, as any pause resumed after a
  restart already does (ADR 0026). Request a fresh approval.
