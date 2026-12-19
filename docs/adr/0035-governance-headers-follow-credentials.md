# ADR 0035: Attribution, cost and cache headers go only where the credentials go, and a run id must be header-safe

- **Status:** Accepted (2026-12-15, #2322: the transport guard, the run-id check and their tests were already in)
- **Date:** 2026-12-03
- **Issue:** #1994

## Context

The shared transport (`core/transport/pipeline.py`, `_stamp`) stamps every
request with the correlation and call IDs and, on the data plane, the
attribution headers (`X-Anypoint-Client-Application`,
`X-Anypoint-Business-Group`), the cost tags (`X-Anypoint-Cost-*`, which can
carry an end-user ID) and the `x-cache-*` controls (which can carry a
`principal_id`). `_CheckedEndpoints._guard` already removes the credential
headers from a request to an origin the client was not checked for, including
every redirect hop (`ARCHITECTURE.md`, "checked endpoints"). The other headers
were still sent there, and
`website/content/reference/configuration/control-plane.mdx` said so: "The
correlation, attribution and other headers in the next table still go." An
end-user ID or a cache principal sent to a host the configuration never named
is a data leak of the same kind as a credential.

The run id given to `donkey.run(id=...)` is sent as the `X-Correlation-Id`
header on every call. It was not validated, while an inbound id is adopted only
when it matches `[A-Za-z0-9._:-]{1,128}` (`core/inbound.py`).

## Decision

1. A request to an origin that is not a checked endpoint (the plane's
   configured URL or an `allow_endpoint` override) never carries attribution,
   cost or cache headers. The transport doesn't add them, and it removes them
   when a framework set them, including a cost header renamed in config and any
   other `X-Anypoint-Cost-*` header. Enforced by
   `tests/unit/test_transport_origin_guard.py`.
2. The correlation and call IDs still go to every origin. They are join keys
   with no user data, and dropping them would break the join for a hop the
   user asked for.
3. A run id is 1 to 128 characters of `[A-Za-z0-9._:-]`, the inbound adoption
   rule, held in one place (`core.correlation._RUN_ID_PATTERN`, used by
   `core.inbound`). An explicit id outside it raises `ConfigError` when the
   run scope is created. Enforced by `tests/unit/test_run_id_validation.py`.

### Alternatives considered

- **Strip the correlation IDs off-origin too.** Rejected: they carry no user
  data, and a redirect the caller asked for should still be joinable.
- **Sanitise a bad run id (drop or replace characters).** Rejected: the id is
  the user's join key; silently changing it breaks the join without telling
  anyone. A clear error at the call site is cheaper to fix.
- **Warn instead of raising for a bad run id.** Rejected: a CR/LF id is a header
  injection attempt, and httpx would raise later anyway, far from the cause.

## Consequences

- Code that sends model requests to a URL it changed outside the factories
  stops sending attribution, cost and cache headers there. Pass the URL to a
  factory (`base_url`, `api_base`, ...) so it is checked, and the headers go.
- `donkey.run(id=...)` with an id outside the rule (an empty string, spaces, a
  slash, non-ASCII, over 128 characters) raises `ConfigError`.
- CrewAI's header snapshot is not covered: its `interceptor` removes only the
  credential headers. Left as follow-up scope.
- Docs: `reference/configuration/control-plane.mdx`, `correlation.mdx` and `ARCHITECTURE.md` state the
  new rule.
