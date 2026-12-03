# ADR 0034: A served agent does not adopt its caller's correlation ID or trace by default

- **Status:** Accepted (2026-12-03, with #1988)
- **Date:** 2026-12-03
- **Issue:** #1988 (security review, epic #1974). Changes the governed-inbound
  contract of BG §2.9.1 (#225, #308).

## Context

Since #225, a task served by `donkey.serve()` (and `donkey dev`) adopts the
caller's `X-Correlation-Id` when it is 1 to 128 of `[A-Za-z0-9._:-]`, and
parents its `donkey.a2a.task` span on the caller's W3C `traceparent`. The design
assumed the gateway's agent proxy is the only caller. Nothing enforces that: an
agent reachable on its own address accepts the headers from any client.

Such a client chooses the run ID every downstream governed call sends. The
gateway joins its logs on that ID, and run ledgers, approval correlation and
audit trails key on it. So a caller can write its activity into another run's
records, or split one run's activity so it is harder to follow. A forged
`traceparent` does the same to the trace. The served agent can't tell a trusted
hop from an untrusted one, so the safe default is the one that trusts no one.

Whether an Omni Gateway A2A proxy forwards the caller's `X-Correlation-Id` to
the upstream agent is not verified (`docs/verified-apis.md`, the inbound
correlation row), so the SDK can't key trust on "came through the gateway".

## Decision

1. **New setting, off by default.** `trust_inbound_correlation`
   (`DONKEY_TRUST_INBOUND_CORRELATION`), default `false`, resolved like every
   other field (`_FIELDS`, `_PRECEDENCE`). `Donkey.serve()` and `donkey dev`
   pass it to `build_app(trust_inbound_correlation=...)`, which defaults to
   `False` too.
2. **Untrusted: mint, record and link.** Each task mints a fresh correlation ID
   (`donkey.correlation_id.source = minted`). A well-formed offered ID is
   recorded on the task span as `donkey.correlation_id.caller`, a new stable
   key, and is never sent downstream. The task span starts a new trace and
   carries an OTel link to the caller's span when a valid `traceparent` came
   in, so the hop can still be followed without the caller choosing the trace.
3. **Trusted: today's behaviour.** With the setting on, the task adopts the
   offered ID (`source = adopted`) and parents its span on the caller's
   `traceparent`, exactly as before. A missing or malformed ID is still
   replaced, never forwarded.
4. **`run_from_headers()` is unchanged.** It is an explicit call the developer
   makes on a request they chose to trust, so it keeps adopting. The setting
   governs the server DDK runs for you.
5. **Cost headers stay unadopted** in both modes (unchanged since #225).

## Alternatives considered

- **Keep adopting by default and document the risk.** Rejected: the risk lands
  on whoever relies on the gateway's records, and a default that's safe only on
  a network you've locked down is the wrong way round for a security control.
- **Trust only requests that came through the gateway.** Rejected for now: no
  verified signal tells a served agent a request came through an Omni Gateway
  A2A proxy (§0.3). Revisit once one is captured.
- **Drop the caller's ID entirely.** Rejected: recording it as an attribute
  keeps the cross-hop join for investigation without letting it steer the run.
- **Ignore `traceparent` instead of linking it.** Rejected: a link costs
  nothing and keeps the hop navigable in a trace viewer.

## Consequences

- **Behaviour change in 0.4.0.** A supervisor's run no longer carries into a
  served sub-agent's downstream calls unless the sub-agent sets
  `trust_inbound_correlation`. `MIGRATION.md` names the symptom and the fix.
- Traces of a served agent are separate traces linked to the caller, not one
  trace, unless trust is on.
- `donkey.correlation_id.caller` joins the public telemetry keys, pinned by
  `tests/unit/test_telemetry.py`.
- `run_from_headers()` trusts the headers the developer passes it
  unconditionally, and `trust_inbound_correlation` does not govern it. Its
  docstring and the correlation page say so: use it only on a request from a
  caller you trust to choose the run (for example one that came through the
  gateway), and `donkey.run()` for any other.
- A TypeScript port carries the same default and setting.
