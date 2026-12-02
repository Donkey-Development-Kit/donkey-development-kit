# ADR 0030: Workload identity (SPIFFE, Entra Agent ID) is deferred; the bearer seam is the supported path

- **Status:** Proposed
- **Date:** 2026-12-02
- **Issue:** #240 (spike, Phase 4). Implements nothing; the decision is the deliverable.

## Context

The build plan lists workload identity as a Phase 4 spike: "Optional; output is
a recommendation" (`spec/donkey-development-kit-build-plan.md`, Phase 4). The
question is whether an agent should authenticate to the gateway with a
platform-issued workload identity (SPIFFE/SPIRE JWT-SVIDs, or a Microsoft Entra
Agent ID token) instead of the `client_id`/`client_secret` pair the SDK uses
today.

What the code and the verified ledger do today (`docs/verified-apis.md`, §2 and
§4):

- **Consumer auth is a credential pair.** The LLM proxy authenticates on the
  `client_id` and `client_secret` request headers (`llm_proxy_auth="client-id"`,
  the default, `core/config.py`). This is VERIFIED (LIVE). The pair is also the
  per-agent attribution unit.
- **A bearer token from any issuer already flows.** `llm_proxy_auth="bearer"`
  sends `Authorization: Bearer <token>` from an `AuthProvider` passed as
  `Donkey(llm_auth=…)`. The header and scheme are VERIFIED (LIVE) on the
  model-wallet row. The data-plane test (`test_data_plane_request_carries_the_bearer_token_only`,
  `tests/unit/test_llm_bearer_mode.py`) pins that the SDK sends whatever the
  provider returns, unchanged, and never sends a consumer credential with it.
- **JWT validation at the gateway is generic.** The model-wallet ingress accepts
  an RS256 JWT from an org IdP through the gateway's JWT Validation policy,
  verified live on 2026-09-21 with a Keycloak IdP. The wallet keys on JWT
  claims (`jwtClaim` predicates), not on the issuer. `as_user()` forwards a user
  token the same way.
- **No SPIFFE or Entra code exists** in `python/` and no `verified-apis.md` row
  covers either. The `AuthProvider` protocol (`core/auth.py`) is the only seam
  a token source has to meet.

What the two candidates are, from their public specifications:

- **SPIFFE JWT-SVID** (SPIFFE standard, `standards/JWT-SVID.md`). The `sub`
  claim is the workload's SPIFFE ID. `aud` and `exp` are required, and a
  validator must reject a token without `exp`. The token is **not
  cryptographically bound** to a workload instance: possession is enough, and
  the spec recommends short lifetimes and a single audience to limit replay.
  Verification keys come from a SPIFFE bundle as JWK entries with `use` set to
  `jwt-svid`. Getting an SVID needs the SPIFFE Workload API, a local socket
  served by a SPIRE agent (or equivalent).
- **Microsoft Entra Agent ID** (Microsoft Learn, "What is Microsoft Entra Agent
  ID?", updated 2026-11-17). Agents are Entra identity objects, created from
  agent identity blueprints, and get tokens through OAuth 2.0. Non-Microsoft
  agents join by the Entra ID Auth SDK sidecar or workload identity federation.
  The page says extending Entra security features to agents requires a
  Microsoft Agent 365 license, which is a cost the customer carries and not
  the SDK.

Neither candidate has a gateway capture in this repository. The question the
spike has to answer is therefore not whether the SDK can carry the token (it
can, through `bearer`) but whether the gateway accepts it and what the gateway
identifies the caller as.

### Prototype outcome

The issue allows a prototype or "a documented reason it is not feasible". The
chosen prototype was a Keycloak stand-in: mint a JWT-SVID-shaped token (SPIFFE
ID as `sub`, a single `aud`, a short `exp`) from the DDK reference Keycloak and
run it through a provisioned JWT Validation proxy. It was **not run in this
spike.** The reasons:

- The gateway's JWT Validation of an RS256 token from that Keycloak is already
  VERIFIED (LIVE, model-wallet row). Changing `sub` to a SPIFFE ID changes a
  claim value, not the validation path. The run would confirm a row we have.
- The question the stand-in cannot answer is whether the gateway accepts a SPIRE
  or Entra issuer: its JWKS source, its `iss` and `aud` checks, and which claim
  becomes the wallet predicate. That needs one of those issuers in a sandbox
  with a provisioned proxy. None is available to this repo.

So the prototype is deferred with the question it would not answer. A run
against a real SPIRE bundle or an Entra tenant is the follow-up that would
change this decision.

## Decision

1. **The SDK does not implement a workload-identity token source.** There is
   no SPIFFE Workload API client, no SVID fetch or rotation, and no Entra token
   acquisition in `donkey_kit`. A workload identity reaches the SDK as an
   `AuthProvider` (or `bearer` through `Donkey(llm_auth=…)`) that the platform
   supplies: a SPIRE-backed sidecar, the Entra Auth SDK sidecar, or the
   application's own code. The SDK sends the token and never inspects it,
   which is the existing contract (`bearer` mode, `as_user()`).
2. **`core/` stays framework-free (§1.1).** A SPIFFE client needs a gRPC or
   Unix-socket dependency and an Entra client needs an identity library. Either
   would enter `core/` or a new adapter layer, and neither has a gateway proof
   behind it. Both are rejected for this phase.
3. **The attribution unit does not change.** `client_id`/`client_secret` stays
   the consumer identity for Client ID Enforcement. Under a model wallet the
   caller is the JWT claim the wallet predicates match. A SPIFFE ID or an Entra
   object ID is not a wallet predicate unless the IdP maps it to a claim; that
   mapping is the customer's, and the SDK documents it, not configures it.
4. **Build trigger.** Revisit this decision only when both hold: (a) a customer
   requires a SPIRE or Entra issuer for agent-to-gateway calls, and (b) a live
   capture shows the gateway's JWT Validation accepting that issuer's tokens,
   including the claim the caller is identified by. Until then, the feature has
   no verified surface to build on (§0.3).
5. **Documentation.** `website/content/reference/configuration/auth.mdx` and
   `identity.mdx` may describe `bearer` as the route for a platform-issued
   token, with the caveat that the gateway's acceptance of a given issuer is
   the customer's to verify. No page names SPIFFE or Entra as supported.

### Alternatives considered

- **Build a SPIFFE Workload API client in `core/`.** Rejected: it adds a
  non-httpx dependency to the framework-free core (§1.1), and the output is a
  token the gateway has never been shown to accept.
- **Build an Entra Agent ID acquisition path.** Rejected: it couples the SDK to
  one tenant's blueprint model and a licensed product, and the bearer seam
  already carries an Entra token the platform acquired.
- **Run the Keycloak stand-in prototype now.** Deferred (see Context): it
  re-verifies a live row and leaves the open question untouched.
- **Drop the item.** Rejected: the platform has a real customer-side pull
  toward workload identity, and recording the seam and the trigger costs
  nothing. Dropping it would leave the next question to be asked again from
  scratch.

## Consequences

- No code changes. The PR adds this ADR and its index row. `docs/verified-apis.md`
  is unchanged: the two candidates have no gateway capture to put in it.
- A follow-up Verification issue is needed before the build trigger can fire:
  "verify: gateway JWT Validation accepts a non-Keycloak issuer (SPIRE JWKS or
  Entra) and which claim identifies the caller." It blocks nothing today, so it
  belongs in the Verification milestone. Filing it is a separate, outward-facing
  step and is left to the reviewer.
- If the trigger fires, a new ADR supersedes this one and the SDK change is a
  documentation-only `bearer` example, not a new auth mode, unless the gateway
  needs a header the SDK does not send (then `docs/verified-apis.md` and
  `core/_wire.py` change together, per the verification discipline).
- Harder: a customer who needs a platform-issued token gets no SDK-side helper.
  The docs must say so plainly rather than imply support.
