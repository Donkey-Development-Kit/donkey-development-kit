# Architecture decision records

An architecture decision record (ADR) is a short file that records one design
decision: the problem, what was decided, what was rejected, and what follows
from it. [`ARCHITECTURE.md`](../../ARCHITECTURE.md) states the rules the code
follows today. The ADRs say why each rule was chosen and what was considered
instead, so a later change can argue with the reasons and not only with the
rule.

The process was introduced in #731 (part of the architecture epic #707).

## When an ADR is required

A pull request needs an ADR (a new one, or a new one that supersedes an older
one) when it changes any of these:

1. **An `ARCHITECTURE.md` invariant.** A rule that document states as holding
   for the whole package: the layered stack and the framework-free core, the
   transport as the single attachment point, the error-taxonomy invariants, the
   verification discipline, the three ergonomic forms per adapter, and so on.
   Correcting a description so it matches what the code already does is not a
   change to the invariant and needs no ADR.
2. **An import-linter contract.** Adding, removing or loosening a
   `[[tool.importlinter.contracts]]` entry in
   [`python/pyproject.toml`](../../python/pyproject.toml), including its
   `ignore_imports` exceptions.
3. **The API stability tiers.** Which names are stable, provisional or
   internal, and the deprecation policy that governs them
   ([ADR 0006](0006-api-tiers-and-deprecation.md)).
4. **The dependency policy.** How floors are chosen, whether ceilings are
   allowed, and what CI resolves against
   ([ADR 0007](0007-dependency-policy.md)).

Anything else may have an ADR when the reasoning is worth keeping, but doesn't
have to. The PR template asks the question on every PR
([`.github/pull_request_template.md`](../../.github/pull_request_template.md)).
A reviewer can ask for an ADR on any PR whose change matches the list above.
The `ADR reminder` workflow ([`adr-reminder.yml`](../../.github/workflows/adr-reminder.yml),
#1950) reads the answer: it warns, and never fails the PR, when a PR changes
`ARCHITECTURE.md`, a dependency-policy file or an import-linter contract and ticks
No, ticks nothing, or ticks Yes with no ADR in the diff or named in the body.

## How to write one

1. Copy [`template.md`](template.md) to `docs/adr/NNNN-<slug>.md`. `NNNN` is the
   next unused number, zero-padded to four digits; `<slug>` is a few
   kebab-case words. Numbers are never reused, even when an ADR is rejected.
2. Fill in the context, the decision, the alternatives you rejected, and the
   consequences. Cite files and issues (`core/runtime.py`, `#725`) and the spec
   the way the rest of the repo does (`BG §N.N`, a standing invariant such as
   `§8.4`, or a `Phase N`). Don't state anything about a platform API that
   [`docs/verified-apis.md`](../verified-apis.md) doesn't back up (§0.3).
3. Add a row to the index below in the same PR.
4. Open the PR with the change the ADR describes, or on its own if the
   decision comes first.

## Status

| Status | Meaning |
| --- | --- |
| **Proposed** | The decision is agreed as the direction, and the code may not do it yet. The ADR names the issue that implements it. |
| **Accepted** | The decision is in effect: the code does what the ADR says. |
| **Superseded by NNNN** | A later ADR replaced this one. The old file stays, with its status changed and a link to the new one. |
| **Rejected** | The decision was considered and not taken. The file stays, so the reasoning isn't lost. |

A proposed ADR becomes accepted in the PR that makes the code match it: that
PR changes the status line and the index row. Once an ADR is accepted, its
decision doesn't change. To change it, write a new ADR that supersedes it.
Fixing a typo, a broken link, or a file path that moved is fine at any time.
When a later ADR makes a *consequence* of an accepted ADR untrue but leaves its
decision standing, the older file gets an "Amended by" note under its status
line and a dated "Amendment" section after its consequences; the decision text
is not rewritten.

## Index

| ADR | Title | Status | Issue |
| --- | --- | --- | --- |
| [0001](0001-value-objects.md) | Value objects are frozen dataclasses; pydantic only at external-schema boundaries | Accepted (consequences amended by [0008](0008-legacy-quarantine-and-cli-home.md)) | #723 |
| [0002](0002-typed-refusal-bridge.md) | One framework-agnostic typed-refusal bridge | Accepted (amended by #950, #969) | #724 |
| [0003](0003-core-runtime.md) | A core `Runtime` with a process default | Accepted (amended by #949) | #725 |
| [0004](0004-adapter-protocol-and-roster.md) | The adapter contract and a single roster | Accepted | #726 |
| [0005](0005-config-precedence.md) | Config precedence: kwargs, env, local file, project file, user file, default | Accepted | #727 |
| [0006](0006-api-tiers-and-deprecation.md) | API stability tiers and the 0.x deprecation policy | Accepted (rule 1 amended by [0020](0020-provisional-members-of-stable-classes.md); root-export tier amended by [0022](0022-scoped-a2a-outbound-plane.md), Proposed) | #236 |
| [0007](0007-dependency-policy.md) | Dependency policy: verified floors, locked PR CI, the nightly run as the canary | Accepted (amended by [0011](0011-nightly-lock-refresh-pr.md), [0027](0027-dependency-cooldown-and-bot-automerge.md), [0039](0039-compile-only-httpx-cap-for-upstream-ceiling.md)) | #731 |
| [0008](0008-legacy-quarantine-and-cli-home.md) | Quarantine the legacy provisioning code and give the CLI its own package | Accepted | #730 |
| [0009](0009-sans-io-transport.md) | A sans-IO transport policy, and no default retry of model POSTs on 502/504 | Accepted (extended by [0022](0022-scoped-a2a-outbound-plane.md), Proposed) | #728 |
| [0010](0010-no-hidden-global-side-effects.md) | No hidden global side effects: the OTel provider | Accepted | #732 |
| [0011](0011-nightly-lock-refresh-pr.md) | A green nightly opens the lock-refresh PR, and the release toolchain is locked too | Accepted (amended by [0027](0027-dependency-cooldown-and-bot-automerge.md), [0029](0029-lock-refresh-patch-only-automerge.md), [0031](0031-lock-refresh-two-lanes.md), [0034](0034-lock-refresh-privilege-split.md)) | #763 |
| [0012](0012-custom-policy-registry.md) | Customer-registered refusal shapes, in one process-wide registry behind a hook slot | Accepted | #210 |
| [0013](0013-ungoverned-mcp-binding.md) | Binding refuses an MCP server that is not governed, with no opt-out | Superseded by [0017](0017-governed-discovery-default.md) | #1150 |
| [0014](0014-a2a-server-package.md) | `donkey.serve()` wraps the official a2a-sdk, in a top-level `a2a` package beside `integrations` | Accepted (extended by [0022](0022-scoped-a2a-outbound-plane.md), Proposed) | #224 |
| [0015](0015-provisioning-boundary.md) | The SDK creates only the ingress instance in front of the developer's own agent or MCP server, never a control plane | Accepted | #319 |
| [0016](0016-policy-source-evidence-class.md) | A gateway response shape read from the policy's own source may be typed, at `VERIFIED (POLICY SOURCE)` | Accepted | #1429 |
| [0017](0017-governed-discovery-default.md) | Discovery is governed by default; binding still refuses an ungoverned server, with no opt-out | Accepted | #1424 |
| [0018](0018-per-client-approvals.md) | Each Donkey owns its pending approvals; a gated call records on the client that runs it, else the one it was declared on | Accepted (decision 4's fallback superseded by [0026](0026-approval-snapshots-and-requester-loss.md)) | #1423 |
| [0019](0019-derived-endpoint-trust.md) | A URL read from a configured endpoint follows that endpoint's trust rule, for every credential sent to it | Accepted | #1479 |
| [0020](0020-provisional-members-of-stable-classes.md) | A public member of a stable class may be provisional, when its docstring and the snapshot both say so | Accepted (amends 0006; provisional list since grown, see its Amendment) | #1499 |
| [0021](0021-jsonrpc-refusal-matching.md) | JSON-RPC refusals share the custom-policy registry through an explicit opt-in | Accepted | #1385 |
| [0022](0022-scoped-a2a-outbound-plane.md) | Outbound A2A uses a scoped credential plane and a provisional facade over the official SDK | Proposed (implementation and API tier enforcement present; user acceptance pending) | #1395 |
| [0023](0023-simulate-mcp-declared-discovery.md) | `Donkey.simulate_mcp()` answers discovery from declared servers and lazily imports the simulator | Accepted | #1391 |
| [0024](0024-tool-lockfile-drift-detection.md) | The tool lockfile pins gateway-visible tool descriptors and detects drift; it never controls access | Accepted (rule added by [0033](0033-locked-sets-bind-per-tool-only.md)) | #1646 |
| [0025](0025-simulate-a2a-declared-agents.md) | `Donkey.simulate_a2a()` resolves declared agents offline and lazily imports the simulator | Accepted | #1652 |
| [0026](0026-approval-snapshots-and-requester-loss.md) | Approval snapshots are isolated; missing native requesters fail closed (supersedes ADR 0018 decision 4's fallback) | Accepted (amended by [0038](0038-native-approval-ids-bind-one-requester.md)) | #1693 |
| [0027](0027-dependency-cooldown-and-bot-automerge.md) | Dependencies age before adoption, and a bot merges the patch and minor PRs that pass `ci-ok` (`website/.npmrc` removed by 0028; lock-refresh merge amended by 0029 and 0031; credentialed actions held by 0036; npm security lock bumps merged by 0040) | Accepted | #1901 |
| [0028](0028-no-repo-npm-cooldown.md) | The repository sets no npm cooldown; the bot's wait and its security exemption come from Renovate | Accepted | #1916 |
| [0029](0029-lock-refresh-patch-only-automerge.md) | A bot merges the lock-refresh PR when every changed pin is a patch bump (amended by 0031, 0034) | Accepted | #1925 |
| [0030](0030-workload-identity-deferred.md) | Workload identity (SPIFFE, Entra Agent ID) is deferred; the bearer seam is the supported path | Proposed | #240 |
| [0031](0031-lock-refresh-two-lanes.md) | The lock refresh runs in two lanes, and a bot merges the auto lane's patches and 14-day minors (amends 0029) | Accepted (amended by [0034](0034-lock-refresh-privilege-split.md)) | #1941 |
| [0032](0032-otlp-log-records.md) | The SDK ships its own events as OTLP log records, opt-in, scoped and redacted | Accepted | #1945 |
| [0033](0033-locked-sets-bind-per-tool-only.md) | A locked tool set binds only through a per-tool binding; a whole-server binding refuses it | Accepted | #1981 |
| [0034](0034-lock-refresh-privilege-split.md) | The lock refresh runs the new lock without a write token, and checks what it regenerates by content (amends 0029) | Accepted | #1979 |
| [0035](0035-governance-headers-follow-credentials.md) | Attribution, cost and cache headers go only where the credentials go, and a run id must be header-safe | Accepted | #1994 |
| [0036](0036-no-bot-merge-of-credentialed-actions.md) | A bot never merges an update of an action that runs with a credential (amends 0027) | Accepted | #1980 |
| [0037](0037-inbound-correlation-is-untrusted-by-default.md) | A served agent does not adopt its caller's correlation ID or trace by default | Accepted | #1988 |
| [0038](0038-native-approval-ids-bind-one-requester.md) | A native approval id binds one requester; a conflicting pause is refused (amends 0026) | Accepted (amended by [0041](0041-a-refused-native-resume-refuses-the-pause.md)) | GHSA-6fgj-jvch-rmww |
| [0039](0039-compile-only-httpx-cap-for-upstream-ceiling.md) | A compile-only cap may hold the agent_framework locks while an upstream cap is open (amends 0007) | Accepted | #2080 |
| [0040](0040-bot-merges-npm-security-lock-bumps.md) | A bot merges a Dependabot security PR that only bumps a patch or stable minor in the website npm lock, into `develop` (amends 0027) | Accepted | #2083 |
| [0041](0041-a-refused-native-resume-refuses-the-pause.md) | A native resume refused for another user refuses the pause for good (amends 0038) | Accepted | #2085 |
| [0042](0042-mcp-starter-on-the-official-mcp-sdk-2x.md) | The `donkey new mcp` starter runs on the official MCP SDK's 2.x server, floored at `mcp>=2.0` | Accepted | #2194 |
