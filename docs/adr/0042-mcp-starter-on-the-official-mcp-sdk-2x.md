# ADR 0042: The `donkey new mcp` starter runs on the official MCP SDK's 2.x server, floored at `mcp>=2.0`

- **Status:** Accepted (2026-12-15, #2322: the starter template and the `mcp-starter-template` CI job were already in)
- **Date:** 2026-12-11
- **Issue:** #2194 (part of #2193)

## Context

`donkey new mcp` (#2194) writes a starter MCP server: one tool, offline tests,
and the `.donkey-kit.toml` tables `donkey scan`, `donkey scaffold` and
`donkey expose` read. The SDK ships no MCP server API of its own and must not
gain one: a starter is the user's code, built on a library the user picks up
next to `donkey-kit`. Two Python libraries could serve it:

- **The official `mcp` SDK.** Its server class is `mcp.server.fastmcp.FastMCP`
  on 1.x and `mcp.server.mcpserver.MCPServer` on 2.x. 2.0.0 shipped on
  2026-07-28 and 2.3.0 is current. 2.x has no `mcp.server.fastmcp` module, and
  `mcp.Client(server)` (the in-memory client) exists only on 2.x. It needs
  Python 3.10, the SDK's own floor. `registry/introspect.py` reads both the
  1.x and 2.x server classes (docs/verified-apis.md §10), and the SDK's
  `[mcp]` extra is `mcp>=1.24`, for the client binding.
- **The standalone `fastmcp` package** (4.2.8 on 2026-12-11). It needs
  Python 3.11. It ships two release lines (3.4.x and 4.2.x) about weekly, on
  its own split `fastmcp-slim` distribution. docs/verified-apis.md §10 records
  its server objects as UNSUPPORTED for descriptor introspection.

Checked by installing on 2026-12-11. A generated project passes its own tests
and `mypy --strict` on mcp 2.0.0 and 2.3.0 (Python 3.12) and on 2.0.0
(Python 3.10, `uv --resolution lowest-direct`). On mcp 1.30.0 it fails at
import.

## Decision

1. The MCP starter uses the official `mcp` SDK's 2.x server class,
   `mcp.server.mcpserver.MCPServer`, and the 2.x in-memory `mcp.Client(server)`
   in its tests. It never imports the standalone `fastmcp` package or a
   Donkey-owned server API. `tests/unit/test_starter_templates.py` enforces
   this.
2. The generated `pyproject.toml` declares `mcp>=2.0`: a floor, never a
   ceiling (ADR 0007). 2.0 is the first release with both `MCPServer` and
   `mcp.Client(server)`. The floor moves only when the starter needs a newer
   call, and the nightly `mcp-starter-template` floors leg
   (`check_starter_templates.py mcp --floors`) requires it to be installable
   and to pass exactly at the floor.
3. The SDK's dependencies do not change. The starter names its own `mcp`
   floor, and the `[mcp]` extra keeps its 1.x-compatible floor for the client
   binding. Every `mcp` call the starter makes has a row in
   docs/verified-apis.md §8.0.
4. A new `mcp` major is supported by changing the template in its own PR,
   gated by the `mcp-starter-template` CI job and its nightly fresh leg. It is
   never supported by an import fallback in the template.

### Alternatives considered

- **Standalone `fastmcp`.** Rejected. It needs Python 3.11, above the SDK's
  3.10 floor, so a 3.10 user could not run the starter. Its release cadence is
  faster and split across two lines. The ledger records its objects as
  UNSUPPORTED for introspection.
- **The 1.x `FastMCP` class (`mcp>=1.24`, the `[mcp]` extra's floor).**
  Rejected. 1.x is no longer the current line, and 1.x code fails to import on
  2.x, so the starter would break on any fresh resolve.
- **One template for both majors (try 2.x, fall back to 1.x).** Rejected. The
  fallback import breaks `mypy --strict` on one major or the other (an unused
  or a missing `type: ignore`), and the two majors' in-memory test clients
  differ. The template would carry two code paths that each major's gate runs
  only half of.

## Consequences

- `donkey new mcp` ships with `cli/_templates/mcp/`, the
  `mcp-starter-template` CI job and lock, and a nightly job with fresh and
  floors legs.
- The `mcp-starter-template` CI job and nightly job fail on the `mcp` release
  that breaks `MCPServer`, which is how a future major (rule 4) is found.
- `donkey doctor` does not yet recognise a generated MCP server project. It
  detects a project by a conformance-tested framework extra in
  `donkey-kit[...]`, and this starter has none. That needs a follow-up issue.
