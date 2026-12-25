# Verified APIs — output of the verification discipline

> **Status (last reviewed 2026-12-11): partially verified.** The **management/control-plane**
> contract (OAuth token path, Exchange/API-Manager/gateway REST endpoints,
> provisioning topology, project format, control-plane headers) is now
> `VERIFIED (plugin)` — read from the shipping official client
> (`mulesoft-anypoint-cli-agent-fabric-plugin` v1.0.11 + `anypoint-cli-command`
> 1.6.8); see **§12**. Several sandbox facts are `VERIFIED (CLI)` from live
> `anypoint-cli-v4` runs (§1, §5, §6, §7). The **LLM-proxy data plane** (§2), the
> **attribution model** (§3), and the **policy rejection shapes** (§4) are now
> `VERIFIED (LIVE)` — a real governed proxy (`openai-sdk`) was deployed to
> `agent-network-ingress-gw` and called end-to-end on 2026-08-28 (fixtures in
> `src/donkey_kit/simulator/_fixtures/anypoint/llm_proxy/`). Streaming + `/models` on the proxy
> (§2) and the token-rate-limit (`429`, empty body, header-only budget) + PII
> (`403`, `type:pii_detected`) rejection contracts (§4) are now also
> `VERIFIED (LIVE)` — both policies were applied to `openai-sdk` for capture and
> removed. The regex-prompt-guard (`403` +
> `matched_patterns`) and Azure content-safety (`403` + `…-action: reject`)
> rejection shapes were also `VERIFIED (LIVE)` on 2026-09-22 against the deployed
> `ddk-injection-guard` / `ddk-azure-content-safety` proxies (#253), and the
> Bedrock Guardrails content-safety shape (same `…-action: reject` family) on
> 2026-09-24 against `ddk-bedrock-guardrails` (#568), and the Google Model
> Armor shape (same family) on 2026-10-19 against `ddk-google-model-armor`
> (#1178). The CrowdStrike AIDR shape (same family, #1176) is
> `VERIFIED (POLICY SOURCE)`: read from `crowdstrike-aidr-guardrails-policy`
> 1.0.0, not live-captured (no proxy runs it; capture tracked in #1184), and
> typed by `classify()` under ADR 0016 (#1429).
> The LLM Gateway v2 Prompt Guard `403` and fail-closed `503`
> (`llm-v2-in-prompt-guard-policy` 1.0.0, typed from policy source in #2382) are
> `VERIFIED (LIVE)` on 2026-12-23 against `ddk-prompt-guard-v2` (instance
> 90257814, #2383), in all three wire formats.
> The Injection Protection
> body (`x-injection-protection: blocked`) was itself `VERIFIED (LIVE)` on
> 2026-09-27 against `ddk-injection-protection` (instance 90240972, #669) — a
> real 79-byte body, replacing the honest empty placeholder. The PII and
> token-rate-limit shapes were re-confirmed on 2026-10-07 against
> `ddk-pii-masking` / `ddk-token-rate-limit` (#253). One streaming exception is
> recorded `VERIFIED (LIVE)` but **non-conformant**: chat-completions streaming
> over a Gemini upstream (§2, #830, 2026-10-01) sends whole `chat.completion`
> events with no `delta` and no `[DONE]`. This is an upstream gap. The
> control plane and the tool path are now `VERIFIED (LIVE)` too: Exchange
> search, the publication of scanned MCP servers and agents, and the read-back
> `donkey verify` compares against (§7, #53, #218, #1260, #991, #1354); MCP and A2A
> endpoint resolution and the governed-state reads behind `explain()` (§6,
> #1297, #1298, #1354); the SDK's `ToolSet` bindings through the governed
> gateway (§9, 2026-10-28, #221), over framework binding classes that are
> `VERIFIED (local round-trip)` against a local reference MCP server
> (#636–#652); and the user-token header behind `donkey.as_user()` (§13,
> 2026-10-29, #255). The §10 descriptor-derivation reads are
> `VERIFIED (local capture)` (2026-10-26, #1024). Still `UNVERIFIED`: any other
> unrecognised content-moderation shape (§4, the fall-through;
> federated-guardrail verdicts are tracked in #305), the application-name and
> business-group attribution headers (`X-Anypoint-Client-Application` and the
> business-group header, both SDK-chosen names) and the inbound correlation id on a served request (§3),
> and which policies are Connected-Mode-only (§6). The governed-state search
> filters (`search(governed=, environment=, domain=)`, §6, §7) keep their code
> guards: `domain` is blocked on verification, while `governed=` and `environment=`
> are declined by decision (#1961, 2026-12-02) in favour of `donkey.tools.discover()`. The lockfile (BG §2.7) shipped in #1646 on the §9 contract settled by
> #1642. §11
> records A2D shapes
> (`VERIFIED-SHAPE-ONLY`), used only to validate SDK value types; no blocked
> code path was wired to them.
>
> **Status legend:** `VERIFIED (LIVE)` = observed from a real request against the
> deployed sandbox gateway. `VERIFIED (CLI)` = observed from a live
> `anypoint-cli-v4` run against the real sandbox. `VERIFIED (plugin)` = exact
> signature read from the official compiled client (authoritative, but a live
> request was not additionally replayed). `VERIFIED (build)` = read from an
> artifact produced by `agent-network project build`. `VERIFIED-SHAPE-ONLY` =
> data shape confirmed from an Anypoint-adjacent source (A2D), not the direct
> contract. `VERIFIED (local capture)` = read off a real object of the
> installed framework at the pinned version, committed as a fixture and
> re-asserted by the nightly matrix (no Anypoint involved). `VERIFIED (local
> round-trip)` = exercised end to end against a real local server on
> `127.0.0.1` with the installed framework (no Anypoint or gateway involved);
> the gateway path stays unverified until a live row says so.
> `VERIFIED (POLICY SOURCE)` = a gateway response shape (status, headers, body)
> read from the gateway policy's own source code, at a named policy asset and
> version or commit, not observed from a live response (ADR 0016).
> `UNSUPPORTED` = a deliberate gap, with its reason; its code guard stays.
> `UNVERIFIED` = not yet confirmed; its code guard stays in place. A
> parenthesised or dashed suffix (`UNVERIFIED (signature confirmed; pending
> maintainer --live + sign-off)`, `(exercised offline by the starter gate; ...)`,
> `(accepted boundary)`, `(out of scope)`) qualifies the row, it does not
> upgrade it; the suffix is the whole claim, and the status stays unverified.
>
> **Other words these tables use.** They are not verification levels, and
> none of them is a step toward `VERIFIED`. `OFFLINE-VERIFIED` = confirmed by
> offline tests (conformance suite, installed-framework reads) and not yet by a
> live gateway call. `PARTIAL` = some parts of the row are verified and others
> are not; the row text says which. `OPEN` / `MITIGATED` (§8.1 Status
> column) = an upstream incompatibility that still breaks (`OPEN`) or that the
> SDK works around or caps (`MITIGATED`; `OPEN (upstream)` means the fix is
> upstream's to make). `DOCUMENTED` / `DOCUMENTED (upstream)` (§8.2, §14) = an upstream
> behaviour recorded here, not worked around, with no verification claim.
>
> **Typing a `VERIFIED (POLICY SOURCE)` shape (ADR 0016).** `classify()` may
> type a response shape at this class only when all three hold: (1) the
> shape's ledger row names, in its **Source** column, the policy source it was
> read from: the policy asset and its version or commit; (2) its fixture is
> labelled, in its directory's README, as derived from that source and not
> captured; and (3) the typed exception's remediation, and every docs page that
> describes the type, say the shape is read from the policy source and not
> captured live. A shape that misses any of the three falls through to the
> generic `PolicyViolation`, like any other unconfirmed refusal. The class
> types a response shape only: it never removes a `_verify.blocked(...)` guard
> or flips an `Unverified(...)` value, and it does not close the shape's
> live-capture issue, which stays open until a capture replaces the derived
> fixture and the row moves to `VERIFIED (LIVE)`.
>
> **Tested versions.** A `VERIFIED` row about a versioned platform component
> (a gateway policy, a policy definition or implementation, the gateway
> runtime) records which version the evidence came from, so a later version
> bump can be told apart from the version we tested. Three rules:
>
> 1. **Name the version in the row's evidence, using these labels.**
>    `deployed <asset> <version>` is the version actually applied when the
>    behaviour was observed (read from `policy:list` or API Manager, not from
>    the docs). `gateway <version>` is the Omni/Flex Gateway runtime. For
>    `VERIFIED (POLICY SOURCE)` the version is the policy asset version or
>    commit read (already required by ADR 0016). Where a row carries a
>    dedicated version column (the §4 policy tables' **Exchange asset
>    (verified)**), that column holds the `deployed` version.
> 2. **Never let a docs-page version stand in for a tested one.** A version
>    taken from the documentation is written `docs <version>` and is
>    informational only. If the deployed version was not recorded, write
>    `deployed version not recorded` rather than omitting it or copying the
>    docs version. A row that says nothing is read as untracked.
> 3. **A new version is a new observation, not an edit.** When a policy or
>    gateway version changes and the behaviour is re-checked, add a dated
>    `Re-verified <date> on <asset> <version>` note (as the §2 Ingress Format
>    rows do) and keep the earlier version visible; when it is not re-checked,
>    leave the row as is, because its tested version is then the stale one.
>    A re-check that finds a different shape moves the row to the new status
>    and records the version where it changed.
>
> Rows written before this convention are not backfilled; they are filled in
> as each is next re-verified or touched.
>
> This is the verification ledger. For any row still `UNVERIFIED`, the
> implementing engineer must, against a **real Anypoint sandbox**, confirm the
> signature, then change the row's status, fill in the **Verified value**,
> **Date**, and **Source** columns. A code guard
> (`NotImplementedError("blocked on verification: …")`) or `UNVERIFIED_*`
> placeholder is removed only after its row is confirmed **and** the maintainer
> signs off on scope — for `VERIFIED (plugin)` rows that means one live smoke
> request first (see §12.8).
>
> Working instruction #2: *never invent an endpoint, header name, or class name.*
> A fabricated endpoint that 404s in a customer sandbox destroys trust in the
> whole package (verification discipline).

Placeholder constants that gate behaviour live in
`src/donkey_kit/core/_verify.py`. Each is emitted with a runtime warning until
its status here flips to `VERIFIED`.

---

<!-- toc -->
**Contents**

- [1. Anypoint control plane](#1-anypoint-control-plane)
- [2. LLM Proxy (data plane) — LIVE-VERIFIED 2026-08-28](#2-llm-proxy-data-plane--live-verified-2026-08-28)
  - [Per-upstream route matrix (#894) — LIVE-VERIFIED 2026-10-08](#per-upstream-route-matrix-894--live-verified-2026-10-08)
- [3. Token attribution headers (highest-priority unknown, verification discipline)](#3-token-attribution-headers-highest-priority-unknown-verification-discipline)
- [4. Policy rejection response shapes (capture as fixtures, BG §1.5)](#4-policy-rejection-response-shapes-capture-as-fixtures-bg-15)
- [5. MCP Bridge / Agent Network provisioning — gates whether §5 is viable at all](#5-mcp-bridge--agent-network-provisioning--gates-whether-5-is-viable-at-all)
- [6. Governance / local-mode (the Verification milestone)](#6-governance--local-mode-the-verification-milestone)
- [7. Publication / Exchange (BG §2.5)](#7-publication--exchange-bg-25)
- [8. Framework APIs (BG §1.8) — re-verify every constructor](#8-framework-apis-bg-18--re-verify-every-constructor)
  - [8.0 Native calls the `donkey new agent` starters make (#2191)](#80-native-calls-the-donkey-new-agent-starters-make-2191)
  - [8.1 Known upstream incompatibilities (floors, not ceilings)](#81-known-upstream-incompatibilities-floors-not-ceilings)
  - [8.2 Known upstream runtime limitations](#82-known-upstream-runtime-limitations)
  - [8.3 Extras floors (lowest verified versions)](#83-extras-floors-lowest-verified-versions)
  - [8.4 Docs status roster](#84-docs-status-roster)
  - [8.5 A2A server and outbound client classes (BG §2.9)](#85-a2a-server-and-outbound-client-classes-bg-29)
- [9. MCP tool binding classes (BG §2.7) — verify each name](#9-mcp-tool-binding-classes-bg-27--verify-each-name)
- [10. Descriptor-derivation attributes (BG §2.5) — semi-public, put in nightly matrix](#10-descriptor-derivation-attributes-bg-25--semi-public-put-in-nightly-matrix)
- [11. A2D platform MCP tools — shapes captured 2026-08-28 (NOT the direct Anypoint REST API)](#11-a2d-platform-mcp-tools--shapes-captured-2026-08-28-not-the-direct-anypoint-rest-api)
  - [Open design questions surfaced by the probe (need a platform-team decision)](#open-design-questions-surfaced-by-the-probe-need-a-platform-team-decision)
- [12. Agent-donkey CLI plugin — direct REST contract (static analysis, 2026-08-28)](#12-agent-donkey-cli-plugin--direct-rest-contract-static-analysis-2026-08-28)
  - [12.1 Auth (transport dependency anypoint-cli-command/lib/)](#121-auth-transport-dependency-anypoint-cli-commandlib)
  - [12.2 Control-plane attribution / correlation headers (CLI request headers)](#122-control-plane-attribution--correlation-headers-cli-request-headers)
  - [12.3 Exchange publish / read (dist/utils/exchange.js, dist/utils/facets/asset-facet.js)](#123-exchange-publish--read-distutilsexchangejs-distutilsfacetsasset-facetjs)
  - [12.4 Agent Network gateway setup + Private Space (dist/utils/uris.js, gateway.js)](#124-agent-network-gateway-setup--private-space-distutilsurisjs-gatewayjs)
  - [12.5 API Manager governance + app deploy (dist/utils/facets/*)](#125-api-manager-governance--app-deploy-distutilsfacets)
  - [12.6 LLM proxy — how governance is actually wired](#126-llm-proxy--how-governance-is-actually-wired)
  - [12.7 Agent Network project format (dist/commands/agent-network/project/create.js, templates/)](#127-agent-network-project-format-distcommandsagent-networkprojectcreatejs-templates)
  - [12.8 Unblocking guidance (verification discipline)](#128-unblocking-guidance-verification-discipline)
- [13. On-behalf-of user token (BG §2.4)](#13-on-behalf-of-user-token-bg-24)
- [14. OpenTelemetry log records (BG §1.6, #1945)](#14-opentelemetry-log-records-bg-16-1945)
<!-- tocstop -->

## 1. Anypoint control plane

CLI-verified rows were confirmed against the real sandbox org
`00000000-0000-4000-8000-40e9a964ded9` (user `admin-af`) on 2026-08-28 using
`anypoint-cli-v4` 1.6.26. The CLI confirms **data contracts and the auth model**;
the exact direct-REST paths the SDK calls come from the donkey-kit CLI plugin
analysis (see §11/§12) — do not remove a code guard until its own row is
VERIFIED with a concrete path.

| Item | Where used | Status | Verified value | Date | Source |
|---|---|---|---|---|---|
| Control-plane host (US) | `core/config.py` | VERIFIED (CLI) | `anypoint.mulesoft.com`; overridable via `ANYPOINT_HOST` | 2026-08-28 | `anypoint-cli-v4 conf host` |
| Auth env var names | `core/config.py` | VERIFIED (CLI) | `ANYPOINT_CLIENT_ID`, `ANYPOINT_CLIENT_SECRET`, `ANYPOINT_ORG`, `ANYPOINT_ENV`, `ANYPOINT_BEARER` — match DonkeyConfig | 2026-08-28 | CLI flag defaults (`agent-network:*`) |
| Auth model | `core/auth.py` | VERIFIED (CLI) | connected-app `client_id`/`client_secret` OR direct `bearer` token both accepted | 2026-08-28 | CLI flags |
| Org / business-group as attribution unit | `core/config.py` | VERIFIED (CLI) | root BG `anypoint-cbp-1780648272` = org id (UUID); assets publish under org id as Maven groupId | 2026-08-28 | `account:business-group:list`, `api-mgr:api:describe` |
| Environments | `core/config.py` (environment targeting) | VERIFIED (CLI) | `{Name, Id (UUID), Sandbox: Y/N}`; sandbox has `Design` + `Sandbox` | 2026-08-28 | `account:environment:list` |
| OAuth2 token endpoint path | `core/auth.py` | VERIFIED (plugin) | `POST /accounts/api/v2/oauth2/token`, body `{client_id, client_secret, grant_type}` → `{access_token, expires_in}` | 2026-08-28 | §12.1 (`anypoint-cli-command/lib/login.js`) |
| Control-plane host (EU) | `core/_verify.py` `REGION_HOSTS` | VERIFIED (plugin) | `eu1.anypoint.mulesoft.com`. Live smoke (unauthenticated, #22): `GET /accounts/api/users/me` → `401`, and `POST /accounts/api/v2/oauth2/token` with `{}` → `401 {"error":"invalid_request","error_description":"Invalid grant_type"}`, the same response as the US host. | 2026-10-12 | `anypoint-cli-command` 1.6.6 / `anypoint-cli-command-lib` 1.6.14 `lib/uris.js` `validServers`; [Hyperforce docs](https://docs.mulesoft.com/hyperforce/) |
| Control-plane host (CA Hyperforce) | `core/_verify.py` `REGION_HOSTS` | VERIFIED (LIVE) | `ca1.platform.mulesoft.com` (on `platform.`, **not** `anypoint.`; the previous `ca1.anypoint.mulesoft.com` placeholder does not resolve in DNS, #22). An SDK run with `region="ca"` and no `base_url` against a real ca1 org: `AnypointConnectedApp` minted a client-credentials token at `POST /accounts/api/v2/oauth2/token`, `GET /accounts/api/me` → `200`, `GET /accounts/api/organizations/{org}/environments` → `200` (2 envs). On the same root, `GET /apimanager/api/v1/organizations/{org}/environments/{env}/apis` → `403` JSON (connected app lacks the scope) and `GET /exchange/api/v2/assets/{org}/<missing>` → `404` JSON: both services answer there, but neither contract was exercised. `ca1.omni.mulesoft.com` is not a control-plane API host (`405` on the token path). | 2026-10-12 | live probe, ca1 org, connected app (client credentials); [Hyperforce docs](https://docs.mulesoft.com/hyperforce/) |
| Control-plane host (JP Hyperforce) | `core/_verify.py` `REGION_HOSTS` | VERIFIED (LIVE) | `jp1.platform.mulesoft.com` (on `platform.`, **not** `anypoint.`; the previous `jp1.anypoint.mulesoft.com` placeholder does not resolve in DNS, #22). An SDK run with `region="jp"` and no `base_url` against a real jp1 org: `AnypointConnectedApp` minted a client-credentials token at `POST /accounts/api/v2/oauth2/token`, `GET /accounts/api/me` → `200`, `GET /accounts/api/organizations/{org}/environments` → `200` (2 envs), `GET /apimanager/api/v1/organizations/{org}/environments/{env}/apis` → `200` JSON. `GET /exchange/api/v2/assets/{org}/<missing>` → `404` JSON: Exchange answers on the same root, but its contract was not exercised. Not in the shipping CLI's `validServers`. | 2026-10-12 | live probe, jp1 org, connected app (client credentials); [Hyperforce docs](https://docs.mulesoft.com/hyperforce/) |
| LLM proxy region (residency assertion) | `core/residency.py`, `DonkeyConfig.llm_proxy_region` | UNSUPPORTED | The SDK never derives a gateway's region. A CloudHub ingress host carries a CloudHub region segment (see the governed MCP endpoint row in §6), but nothing recorded here maps it to the four control-plane regions, and a custom domain or self-managed gateway carries none. So the caller declares `llm_proxy_region`, and `DonkeyConfig.validated(need="llm")` checks the declaration against `residency` (#239). Nothing is sent for it: no region header exists. The control-plane half of the check compares the effective host with the verified `REGION_HOSTS` rows above. | 2026-12-02 | #239; region routing across gateways is #381 |
| Connected-app scopes: Exchange read | `registry/_scopes.py`, `registry.exchange`, [`scopes.md`](scopes.md) | VERIFIED (LIVE) | `read:exchange`, granted on the business group only (an `envId` context is rejected), allows the Graph search, `GET /exchange/api/v2/assets/{g}/{a}/{v}` and the API Governance conformance read (which `view:ang_governance_profiles` and `admin:ang_governance_profiles` also allow). Without it the version read is `403` `ForbiddenError`, the governance read `403` with a text body, and the Graph search `200` with no assets. The other registry reads: the environment list takes `view:environment`, `read:orgenvironments` or `read:servers` (`401` text without); the API Manager instance list and describe take `read:api_configuration`, `read:api_policies` or `manage:apis` (`403`); the policy listing takes `read:api_policies` or `manage:api_policies`, **not** `read:api_configuration`; the Gateway Manager read takes `read:servers` only (`403`). `donkey publish` needs `manage:exchange`: `edit:exchange` publishes a version but its endpoint registration answers `404` "The requested instance does not exist.", `create:exchange` likewise on a new asset and `403` on an existing one. Each set was granted to a fresh `client_credentials` app, because a scope removed from an app keeps working for a while; the reads also ran through `search()`, `resolve_mcp()` and `explain()`. Per-operation table: [`scopes.md`](scopes.md). | 2026-10-28 | live run, sandbox, connected app (#23) |
| Connected-app scopes: API Manager write | provisioning, `donkey expose` (#226) | VERIFIED (LIVE) | Fresh app per set, on throwaway instances: the instance create (`POST …/apis`) needs `manage:api_configuration` or `manage:apis` **plus** `read:exchange` (either manage scope alone: `400` "Error while trying to retrieve asset. Reason: Forbidden"); the deploy (`POST /proxies/xapi/v1/…/deployments`) needs `read:servers` **plus** `manage:api_proxies` (`403` with either alone, or with `manage:api_configuration`, `manage:apis` or `manage:servers`); the delete takes `manage:api_configuration` or `manage:apis`. All `client_credentials`, scopes on the business group and environment. `donkey expose` (#226) then ran end to end, for an MCP server and an A2A agent, with a fresh app holding exactly `view:environment`, `read:servers`, `read:exchange`, `manage:exchange`, `manage:api_configuration`, `manage:api_policies` and `manage:api_proxies`: the instance describe and upstreams read work with `manage:api_configuration`, and the deployment status read with `manage:api_proxies`. See [`scopes.md`](scopes.md). | 2026-10-28 | live run, sandbox, connected app (#23, #226) |
| Connected-app scopes: policy management | provisioning, `donkey expose` (#226), `registry.exchange` `explain()` | VERIFIED (LIVE) | Reading `GET …/apis/{id}/policies` takes `read:api_policies` or `manage:api_policies` (`403` `AuthorizationError` with `read:api_configuration`). Writing an inbound policy (`POST …/apis/{id}/policies`) and an outbound one (`POST /apimanager/xapi/v1/…/policies/outbound-policies`) takes `manage:api_policies`: it got past authorization to a `404` for a missing instance id, while `read:api_policies` and `manage:api_configuration` got `403`. The `donkey expose` run (#226) then made both writes with `manage:api_policies`: `201` each. | 2026-10-28 | live run, sandbox, connected app (#23, #226) |
| Which ops require an **admin** connected app w/ user context | `core/auth.py`, [`scopes.md`](scopes.md) | VERIFIED (LIVE) | None. Every SDK control-plane operation (`search()`, `resolve_mcp()`, `explain()`, `donkey.tools.discover()`, `donkey publish`) and the `donkey expose` write path ran with a `client_credentials` app holding only the scopes above. MuleSoft documents that a connected app's data access is bounded by its creator's ([Creating Connected Apps](https://docs.mulesoft.com/access-management/creating-connected-apps-dev), "Endpoint Scopes"). | 2026-10-28 | live run, sandbox, connected app (#23); MuleSoft docs |

## 2. LLM Proxy (data plane) — **LIVE-VERIFIED 2026-08-28**

A real governed ingress LLM proxy (`openai-sdk`, instance `90648222`) was
deployed to `agent-network-ingress-gw` in the sandbox and called end-to-end
(HTTP 200 with a real OpenAI completion). Captures in
`src/donkey_kit/simulator/_fixtures/anypoint/llm_proxy/`. The proxy is an **OpenAI-compatible
passthrough**: the SDK points a framework's OpenAI client at the proxy base and
sends normal OpenAI request bodies; the upstream response is returned verbatim
plus Anypoint governance headers. `VERIFIED (LIVE)` = observed from a real
request against the deployed gateway.

| Item | Where used | Status | Verified value | Date | Source |
|---|---|---|---|---|---|
| Ingress base URL the SDK targets | `llm/client.py` | VERIFIED (LIVE) | `https://<ingress-gw-host>/<instance-path>/` — e.g. `https://agent-network-ingress-gw.example.invalid/openai-sdk/`. **No `/v1` at the ingress**; OpenAI path segment appended directly (`/responses`, and OpenAI-native routes) | 2026-08-28 | live probe |
| Ingress **Format** — Anthropic-native route (#304) | `integrations/anthropic.py`, `llm/client.py` | VERIFIED (LIVE) | A proxy provisioned `Format=Anthropic` exposes a **native Anthropic Messages ingress** at `POST /<base-path>/v1/messages`. The Anthropic request shape (header `anthropic-version: 2023-06-01`, body `{"model":…,"max_tokens":N,"messages":[{"role":"user","content":…}]}`) → **200** with a native Anthropic body (`type:"message"`, `role:"assistant"`, `content[].text`, `stop_reason:"end_turn"`, `usage.input_tokens`/`output_tokens`/`service_tier`) plus native `anthropic-ratelimit-*` / `request-id` / `anthropic-organization-id` response headers. It is a **passthrough, not a transcode** — gateway headers `x-llm-proxy-llm-provider: anthropic`, `x-llm-proxy-llm-model: <model>`, `x-llm-proxy-request-success` (`routingType` stays `model-based`; enabled by the per-upstream `routing[].upstreams[].llmConfigs.format: anthropic` field). An **OpenAI-shaped** request to `/<base-path>/chat/completions` → **404** (empty body) — the OpenAI route is simply not served on a native-Anthropic ingress (differs from Gemini's 400; both prove the ingress rejects the OpenAI wire format). Same `client_id`/`client_secret` CIE auth (no `client_id` → 401 "Client ID is not present", `www-authenticate: Client-ID-Enforcement`). On `model-based-routing` def 1.0.4 native ingress was **single-route only**. **Re-verified 2026-11-03 on def 1.0.5 / impl 1.0.9 (#1404)** with two routes (`anthropic` + `bedrockanthropic`) and a fallback: a bare or `anthropic/`-prefixed model → 200 on `anthropic`, `x-llm-proxy-routing-fallback: false`; an unresolvable bare model → 200 on the format's own identity (`anthropic`, fallback `false`, so `substituted=True`); an unconfigured `openai/` prefix → the policy fallback (`fallback: true`); a `bedrockanthropic/…` model is matched to the Bedrock route (`x-llm-proxy-llm-provider: bedrockanthropic`) and then answered **404** `text/plain` `/v1/messages:post. Are not valid`, so Bedrock is still **not usable** behind this ingress (`classify` → unconfirmed `PolicyViolation`); invalid JSON → **400** `{"error":"Invalid JSON body: …"}` with no routing headers (unconfirmed `PolicyViolation`); `stream=true` → SSE, usage filled from the terminal event. The `donkey.anthropic` adapter targets this route, but the SDK's own DDK proxies are `Format=OpenAI` — point `base_url` at a `Format=Anthropic` proxy to use the native surface. The roadmap "OAuth Client ID/Secret for configuring LLMs" is an **upstream/control-plane credential** concern and does **not** change this verified consumer `client_id`/`client_secret` request-header pair. | 2026-11-03 | live probe against `ddk-anthropic-inbound` (instance `90380032`, DDK/Sandbox) — captured in `python/tests/fixtures/anypoint/anthropic_inbound/`; def 1.0.5 two-vendor proxy (instance `90384475`) on 2026-11-03 — `python/tests/fixtures/anypoint/anthropic_inbound_multiroute/` |
| Ingress **Format** — Gemini-native route (#540, #691) | `integrations/adk.py` (`gemini()`, #691); `core/transport/policy.py` (`_request_model`, model from the URL path) + `core/lastcall.py` (`usageMetadata`) | VERIFIED (LIVE) | A proxy provisioned `Format=Gemini` exposes a **native Gemini ingress** at `POST /<base-path>/models/<model>:generateContent`. The Gemini request shape (`{"contents":[{"role":"user","parts":[{"text":…}]}]}`) → **200** with a native Gemini body (`candidates[].content.parts[].text`, `role:"model"`, `usageMetadata` incl. `thoughtsTokenCount`, `modelVersion`, `responseId`). It is a **passthrough, not a transcode** — response header `x-llm-proxy-model-based-routing-success: "Request passed through without model-based routing."` (`routingType` stays `model-based`; enabled by the per-upstream `routing[].upstreams[].llmConfigs.format: gemini` field). An **OpenAI-shaped** request to `/<base-path>/chat/completions` → **400** with a native-Gemini error envelope (a JSON *array* `[{"error":{"code":400,"status":"INVALID_ARGUMENT",…}}]`), confirming the ingress does not accept the OpenAI wire format. Same `client_id`/`client_secret` CIE auth (no `client_id` → 401 "Client ID is not present"). On def 1.0.4 native ingress was **single-route only**; see the def 1.0.5 note at the end of this row. **Re-probed 2026-09-29 for the ADK native adapter (#691):** (a) `google-genai` always sends the API key as `x-goog-api-key`; a non-empty placeholder alongside `client_id`/`client_secret` does not clash → 200; the gateway echoes `x-correlation-id`. (b) `POST /<base-path>/models/<model>:streamGenerateContent?alt=sse` is routed → `text/event-stream`, each event a Gemini chunk with **cumulative** `usageMetadata` (last event is the total). (c) A `functionCall`/`functionResponse` round-trip works. (d) The gateway **ignores a body `model` field** — absent, `gemini-2.5-flash` and `gemini/gemini-2.5-flash` all → 200 with the same passthrough header; the URL path picks the model, so the SDK reads it from there for `last_call`/spans. On def 1.0.4 no `x-llm-proxy-llm-model`/`-provider` header is emitted, so `served_model`/`served_provider` stay `None`. (e) Refusals: bad secret → **401** (`classify` → `AuthError`); unknown model → Google's **404** `NOT_FOUND` passed through (`classify` → `UpstreamRequestError`). `usageMetadata.totalTokenCount` **includes** `thoughtsTokenCount`. Gemini also remains reachable as an *upstream provider* behind an OpenAI ingress (supported-providers row below). **Re-verified 2026-11-03 on def 1.0.5 / impl 1.0.9 (#1404)** with two routes (`gemini` + `openai`) and a fallback: the gateway now returns `x-llm-proxy-routing-type: ModelBased`, `-routing-fallback`, `-llm-provider: gemini` and `-llm-model`, so `served_provider`/`served_model` are filled. Every path model was served by `gemini` with fallback `false`, including a configured second vendor (`models/openai/gpt-5-mini:generateContent`) and an unresolvable model (both `substituted=True`); the SDK reads a `provider/`-prefixed path model whole. Streaming is unchanged. Invalid JSON → **400** `{"error":"Invalid JSON body: …"}` with no routing headers (unconfirmed `PolicyViolation`). | 2026-11-03 | live probes against `ddk-gemini-inbound` (instance `90363882`, DDK/Sandbox) on 2026-09-23 and 2026-09-29 — captured in `python/tests/fixtures/anypoint/gemini_inbound/`; def 1.0.5 two-vendor proxy (instance `90761004`) on 2026-11-03 — `python/tests/fixtures/anypoint/gemini_inbound_multiroute/` |
| Endpoint/API surface | `llm/client.py`; opt-in on `integrations/langgraph.py` (`use_responses_api=True`) and `integrations/agent_framework.py` (`api="responses"`: `OpenAIChatClient`, agent-framework's Responses client); both adapters default to Chat Completions since #1043 (row below) | VERIFIED (LIVE) | OpenAI **Responses API** works (`POST /openai-sdk/responses`, body `{model, input}`). Upstream registered as `https://api.openai.com/v1/`; `proxyUri http://0.0.0.0:8081/openai-sdk`. The LangGraph and agent-framework adapters target it only on opt-in; both default to `/chat/completions` (#1043). The local simulator serves it and `/chat/completions` (#895) | 2026-08-28 | `api:describe`, live probe |
| Endpoint/API surface — Chat Completions (#793) | `integrations/adk.py` (`model()`: LiteLLM `openai/…`), `integrations/openai_agents.py` (`OpenAIChatCompletionsModel`), `integrations/crewai.py` (`OpenAICompletion`, `api="completions"` default), `integrations/llamaindex.py` (`OpenAILike`, `is_chat_model=True`), `integrations/strands.py` (`OpenAIModel`), `integrations/agent_framework.py` (`chat_client()` default, `api="chat_completions"`: `OpenAIChatCompletionClient`); `integrations/langgraph.py` (default `use_responses_api=False`), both since #1043 | VERIFIED (LIVE) | An OpenAI-format proxy also serves the OpenAI **Chat Completions API**: `POST /<base-path>/chat/completions`, body `{model, messages}` → **200** with a verbatim `object: "chat.completion"` body (incl. `usage`) and the same `x-llm-proxy-*` governance headers. Observed on four proxies: model-wallet (JWT ingress), semantic caching, semantic routing, and Azure OpenAI model-based routing (`ddk-azure-openai-model-routing`, 2026-10-07, #896), whose upstream answers **`/responses` with 404** `Resource not found` after the proxy routed the model (`x-llm-proxy-model-based-routing-success` present, `x-llm-proxy-request-success` absent) and `/chat/completions` with 200. A base path no proxy serves answers an empty 404 with no `x-llm-proxy-*` header; `donkey doctor` reads both 404 shapes. Streaming is now captured per upstream (per-upstream route matrix below, #894); the simulator serves the Azure capture as its `/chat/completions` 200 and OpenAI's public chunk shape, labelled as not a capture, for a stream (#895). The `Format=Anthropic` (404) and `Format=Gemini` (400) ingresses reject this route (rows above) | 2026-10-07 | live probes — `tests/fixtures/anypoint/model_wallet/` (2026-09-21), `semantic_cache/` and `semantic_routing/` (2026-09-24), each `request.success.http` + its 200 body; `src/donkey_kit/simulator/_fixtures/anypoint/azure_openai_routing/` (2026-10-07, moved there in #895) |
| Auth: header name / model | `core/transport/headers.py`, `core/config.py` | VERIFIED (LIVE) | **`client_id` + `client_secret` request headers** (NOT bearer) — enforced by `client-id-enforcement` 1.3.3. A consumer **credential pair**, mapped to an Anypoint client application | 2026-08-28 | live probe + `policy:list` |
| Auth: model-wallet ingress (alt to `client_id`/`client_secret`, #372) | `core/transport/headers.py`, `core/config.py` — contract verified; SDK wiring landed in #509 (`llm_proxy_auth="jwt"` + `llm_proxy_wallet_client_id` + `Donkey(llm_auth=…)`) | VERIFIED (LIVE) | Wallet-backed model proxies auth via an **IdP-issued JWT + a client ID**, with **no `client_secret`**: the client ID travels as the **`X-Client-Id`** request header (exact casing confirmed; value = the wallet's system-generated `clientId`, `ddk-model-wallet` here — read it from the omni API response, don't assume) which selects the wallet (echoed back as response header **`x-model-wallet-selected`**), *and* as a `client_id` **JWT claim** read by the LLM Proxy Core Policy at `#[authentication.properties.claims.client_id]` after the **JWT Validation** policy validates + publishes claims. **The JWT rides as `Authorization: Bearer <JWT>`** — this was an *assumption* from the doc read (Bearer is nowhere quoted on the source page); now **confirmed** (policy `jwtOrigin: httpBearerAuthenticationHeader`; missing header → `400 {"error":"JWT Token is required."}`, `www-authenticate: Bearer`; invalid/expired token → `401 {"error":"Invalid token."}`). No `client_id`/`client_secret` request headers are sent and the call still succeeds → the default **DataWeave Headers Transformation** + **Client ID Enforcement** policies are confirmed **disabled**. Requires an org **IdP** (JWKS URL / signing key — "orgs without an IdP can't use model wallets"). A **parallel** ingress model, NOT a replacement of the LIVE `client_id`/`client_secret` pair above. | 2026-09-21 | live probe — `tests/fixtures/anypoint/model_wallet/` (`ddk-model-wallet`, instance `90729692`, Sandbox); shape corroborates `docs.mulesoft.com/general/exp-model-wallets-manage` |
| Auth: plain bearer token, no wallet (#836) | `core/config.py` (`llm_proxy_auth="bearer"`), `core/transport/headers.py`, `core/runtime.py` | PARTIAL | Sends the token from `Donkey(llm_auth=…)` as **`Authorization: Bearer <token>`**, the header and scheme already VERIFIED (LIVE) on the model-wallet row (`_verify.LLM_PROXY_WALLET_JWT_HEADER` / `_SCHEME`), with no `X-Client-Id` and no `client_id`/`client_secret`. The SDK side is unit-tested against a mock transport (`tests/unit/test_llm_bearer_mode.py`). Not yet captured live: a proxy with JWT Validation on and no model wallet (the shape the model-wallet row implies but did not probe). | 2026-10-01 | unit tests; header shape from the model-wallet live probe |
| Auth: provider key on a Dynamic API Key route (#367, #1253) | `core/config.py` (`llm_proxy_key_header`), `core/transport/headers.py` | UNVERIFIED | In `client-id` and `bearer` mode, when `llm_proxy_key_header` and `llm_proxy_key` are both set, the SDK sends `{llm_proxy_key_header: llm_proxy_key}` on every LLM-proxy request; `jwt` mode never sends it, because a model wallet holds its own provider keys. There is no fixed header: a route whose API key is set to Dynamic reads the provider key through a DataWeave expression the proxy admin writes, and Anypoint's `#[attributes.headers['X-API-KEY']]` is only an example. The SDK side is unit-tested. **Not verified:** a live capture of a Dynamic API Key route reading the provider key from the header its expression names | — | — |
| Auth: mTLS client certificate at the LLM-proxy ingress (#607) | none today: the SDK builds its own `httpx` client (`core/transport/`) and has no client-cert or `ssl_context` seam | UNVERIFIED | **Docs only, not a live capture** (Omni Gateway 1.15, "Configuring a TLS Context in Connected Mode"). Inbound mTLS exists: the TLS context's inbound settings have a "Validate Client certificate" option, which requires the caller to present a certificate the gateway validates. An inbound TLS context applies at the port level, so it reaches every API instance on that port, and a default inbound context covers every HTTPS instance without its own. Outbound mTLS to upstreams is also documented, and the security best-practices page says the gateway's control-plane link uses mTLS. **Not documented on the pages read, so not verified:** whether a validated client certificate identifies the caller the way `client_id`/`client_secret` does; how it coexists with Client ID Enforcement, JWT and model-wallet ingress; the certificate requirements; and whether the option applies to LLM proxies specifically. A proxy that needs mTLS would need its own port, not a shared one. No SDK code is added by this row; a client-cert seam is a follow-up issue gated on a live capture | 2026-12-01 | Omni Gateway 1.15 docs (`conn-tls-config`, `security-best-practices`); no live capture (#607) |
| Model routing | `llm/client.py`; consumed by `core/lastcall.py` + `core/transport/` (#309) | VERIFIED (LIVE) | `model-based-routing` 1.0.3 reads `model` from body → provider. Response headers `x-llm-proxy-routing-type: ModelBased`, `x-llm-proxy-routing-fallback: false`, `x-llm-proxy-llm-provider: openai`, `x-llm-proxy-llm-model: gpt-5.1`, `x-llm-proxy-model-based-routing-success: Request successfully matched. …`. As of #309 the SDK surfaces these at `donkey.last_call` (`served_provider`/`served_model`/`routing_type`/`fallback`, `substituted` when served≠requested — `x-llm-proxy-llm-model` is the BARE model and the `provider/` routing prefix travels in `x-llm-proxy-llm-provider`, so a requested prefix naming the served provider is ignored; live on OpenAI, Gemini, Azure OpenAI and Bedrock routes 2026-09-24, #586), emits them as `gen_ai.response.model` / `donkey.routing.type` / `donkey.routing.fallback` span attrs, and **does not retry** a `503` a fallback header already marked failed-over (#309, must not fight #183). With **more than one provider** configured, a bare model name (`gpt-5-mini`) the gateway cannot pin to a single provider is rejected `400` before any upstream call; use `provider/model` (`openai/gpt-5-mini`). `classify()` types it `ModelNotRoutable` (§4 item 6, live 2026-10-01, #825). A `provider/` prefix with no route and no fallback is rejected `400` "Unsupported provider '…'. No fallback configuration.", also `ModelNotRoutable` (live 2026-11-14 on impl 1.0.9 and 1.0.10, #1740) | 2026-08-28 | live probe (`responses.success.headers.txt`) |
| Semantic routing (#589, #590) | `llm/client.py`; the four shared routing headers consumed by `core/lastcall.py` + `core/transport/` (#309); the semantic-only `x-llm-proxy-semantic-routing-success` header parsed by `core/lastcall.py` (`_parse_semantic_routing` / `semantic_routing`) into `LastCall.matched_topic` + `LastCall.routing_score`, and emitted on the span as `donkey.routing.matched_topic` / `donkey.routing.score` via `core/telemetry.py` (#590) | VERIFIED (LIVE) | A **semantic-routing** proxy emits the **same four routing headers as model-based** — `x-llm-proxy-routing-type` (value **`Semantic`** vs `ModelBased`), `-routing-fallback`, `-llm-provider`, `-llm-model` — so #309's `LastCall` parsing already works unchanged for the semantic case. Additionally, a **semantic-only** header carries the match detail: **`x-llm-proxy-semantic-routing-success`**, exact format `Request successfully matched '{topic}' topic (Provider: {provider}, Model: {model}). Score: {score}.` (observed: Finance → `openai`/`gpt-5-mini` score `0.62`; Code → `gemini`/`gemini-2.5-flash` score `0.62`). Note the format is `(Provider: …, Model: …)` — **not** a `provider/model` slug — and the score is a bare `0.xx`. Also present alongside: `x-llm-proxy-request-success` (`Request completed successfully. Provider: …, Model: ….`) and, on OpenAI-served routes, cost hints `x-llm-proxy-input-tokens-cost-per-1m` / `-output-tokens-cost-per-1m` (out of scope for #590 — see its Out of scope). **Fallback (`routing-fallback: true`) was NOT reproducible on this SSC** (§0.3 — not fabricated): with a 10-vector `text-embedding-3-small` store, cosine similarity floors ~`0.51`–`0.53` (above the `0.5` threshold, comparison strictly-greater-than) even for gibberish/off-topic prompts, so every request matched a primary topic with `routing-fallback: false`. The fallback-branch header shape therefore remains uncaptured. | 2026-09-24 | live probe against `ddk-semantic-advanced-routing` (instance `90209425`, DDK/Sandbox, private-space) — captured in `python/src/donkey_kit/simulator/_fixtures/anypoint/semantic_routing/` |
| Semantic caching (#588; consumed by #587) | Request steering will inject `x-cache-*` at the `core/transport/` `_inject_headers` seam; response signals will surface on `core/lastcall.py` + span attrs via `core/telemetry.py`; header names are plain constants in `core/_verify.py`, injected by `core/cachecontrol.py` (#587) | VERIFIED (LIVE) | A proxy with the **Semantic Caching policy** (`semantic-caching-policy-openai-azure-ai-search` 1.0.1) honors five **lowercase** `x-cache-*` request steering headers (spec's `X-Cache-*` casing accepted case-insensitively): `x-cache-skip: true` → `x-semantic-cache-status: bypass`; `x-cache-no-store: true` → `x-semantic-cache-status: no-store` + echo `x-semantic-cache-no-store: true`, entry **not written** (proven by a follow-up `miss` on the same prompt); `x-cache-ttl: 60` → echo `x-semantic-cache-ttl: 60` (default `604800`); `x-cache-threshold: 0.5` → echo `x-semantic-cache-threshold: 0.5000` (default `0.7500`); `x-cache-principal-id: <s>` → echo `x-semantic-cache-principal-id: <s>` and **partitions the similarity filter** (a set principal missed a semantically-near cached entry). Response signals: **`x-semantic-cache-status`** takes all four values `miss`/`hit`/`bypass`/`no-store` (all captured); **`x-semantic-cache-score`** (4-dp, e.g. `1.0000`) is present **only on `hit`**; `x-semantic-cache-ttl` / `-threshold` present on miss/hit/no-store but **absent on `bypass`**. **Cost on hit is proven by verbatim replay, NOT a `total_cost` body field** (#587's description assumed one — it does **not** exist): a `hit` returns the **byte-identical** stored completion (same `chatcmpl-…` id + `usage`) at ~3.0s vs ~9.3s, and the upstream `openai-*`/`x-ratelimit-*`/`x-request-id` headers present on miss/bypass/no-store are **absent on hit** → no provider round-trip. So #587 must derive "zero spend on hit" from `x-semantic-cache-status == hit`, not from a body field. The static per-1M rate hints `x-llm-proxy-input-tokens-cost-per-1m` / `-output-tokens-cost-per-1m` appear on every response and are **not** a per-request charge. Layers cleanly over the model-based routing headers (§ above) without altering them. | 2026-09-24 | live probe against `ddk-semantic-cache` (instance `90536459`, DDK/Sandbox, private-space) — captured in `python/tests/fixtures/anypoint/semantic_cache/` |
| Token accounting (cost attribution) | `llm/*`, telemetry | VERIFIED (LIVE) | response `usage: {input_tokens, output_tokens, total_tokens, input_tokens_details, output_tokens_details}` — the detail sub-objects carry `cached_tokens` / `cache_write_tokens` (under `input_tokens_details`) and `reasoning_tokens` (under `output_tokens_details`), surfaced per-call at `donkey.last_call` and on the span (#307, see §3); also upstream `x-ratelimit-*` headers passed through (Go-style **duration-string** resets, e.g. `0s`/`12ms` — distinct from the gateway's own `x-llm-proxy-ratelimit`/`x-token-*` window, see §4) | 2026-08-28 | `responses.success.body.json` |
| Request fields passed through | `llm/client.py` | VERIFIED (LIVE) | OpenAI body passed through verbatim; response returned verbatim (model `gpt-5.1`→`gpt-5.1-2025-11-13`, full Responses object) | 2026-08-28 | live probe |
| Streaming support | `llm/client.py` | VERIFIED (LIVE) | `"stream": true` → `200`, `content-type: text/event-stream`, chunked SSE (`event: response.created` / `response.in_progress` / …); same `x-llm-proxy-*` headers | 2026-08-28 | live probe (`responses.stream.*`) |
| Chat-completions streaming over a Gemini upstream (#830) | `llm/client.py` (`donkey.llm.client()` callers), `integrations/strands.py`; `core/transport/streaming.py` (`_SseUsageScanner`) is unaffected | VERIFIED (LIVE) — **non-conformant** (upstream gap) | An OpenAI-format proxy that routes `chat/completions` with `"stream": true` to a **Gemini** upstream answers `200`, `content-type: text/event-stream`, chunked, but each `data:` event is a whole **`chat.completion`** carrying the next piece of text in `choices[0].message`; there is **no `delta`**. `finish_reason` is `"stop"` on **every** event (a tool call too, not `"tool_calls"`), there is **no `data: [DONE]`**, and `usage` sits on every event and is **cumulative** (`stream_options.include_usage` adds no usage-only chunk). Tool calls arrive whole in `message.tool_calls`. The openai SDK builds `ChatCompletionChunk`s without validating them, so `choices[0].delta` is `None` (openai 2.54.0 and 3.22.1), and `chat.completions.stream(...)` raises `AssertionError`. Strands streams by default and fails on every turn (strands-agents 1.57.1); `stream=False` works. `donkey.strands.model()` therefore builds its `OpenAIModel` with `stream=False` (#852); pass `stream=True` only on a route that sends deltas. The SSE usage scanner keeps the latest counts, so `donkey.last_call` and the span still get the terminal totals. Same on all three Gemini routes probed (`ddk-model-wallet`, `ddk-request-compression`, `ddk-multi-route-fallback`); an OpenAI route on the same host (`ddk-openai-model-routing`) streams conformant `chat.completion.chunk` deltas and `[DONE]`. The native Gemini ingress (row above) streams correctly. **Scope: the v1 transcoder.** On a proxy with the `llm-gw-v2` outbound chain the Gemini chat stream returns 200 with its usage on the last chunk, and `/responses` streams the full named-event lifecycle (live 2026-11-14, #1403, #1409; see the v2 row in the per-upstream matrix). This row and the Strands `stream=False` default remain correct for v1 proxies. | 2026-10-01 | live probe — `python/tests/fixtures/anypoint/openai_gemini_stream/`, pinned by `tests/unit/test_openai_gemini_stream_contract.py` |
| `/models` endpoint | `llm/catalog.py` | VERIFIED (LIVE) | **Does not exist** — `GET /openai-sdk/models` → `404`, `x-llm-proxy-model-based-routing-success: Request passed through without model-based routing`. The proxy only routes requests carrying `model` in the body; no catalog endpoint. `llm/catalog.py` must source models elsewhere | 2026-08-28 | live probe (`models.notfound.headers.txt`) |
| Supported providers | `llm/catalog.py` | VERIFIED (CLI) | openai, azureopenai, gemini, **bedrock**, **anthropic** (each a `*-llm-provider-policy-flex` in org `68ef9520…`). From `model-based-routing` 1.0.5 a routing policy may name a vendor in the qualified `groupId:vendor` form (`mulesoft:openai`); see *Qualified vendor in the provider header (#1405)* | 2026-08-28; qualified form 2026-11-03 | `exchange:asset:list llm`; live probes for the qualified form |

### Per-upstream route matrix (#894) — **LIVE-VERIFIED 2026-10-08**

Each upstream behind an OpenAI-format ingress was called on both routes. Each
route had three shapes: buffered success, `"stream": true`, and a `temperature: 99`
rejection. All captures were made by hand against the DDK Sandbox proxies on the
shared gateway:

- `ddk-openai-model-routing` (90777896)
- `ddk-azure-openai-model-routing` (90111406), which serves both Azure and, through its
  model-based route, `gemini/gemini-3.8-flash`
- `ddk-bedrock-anthropic-model-routing` (90380010)

Every capture's `x-llm-proxy-llm-provider` header names the intended upstream. The
fixtures are in `python/tests/fixtures/anypoint/routes/` (the README there lists the provenance for each one), pinned by `tests/unit/test_route_upstream_contract.py`.

| Item | Where used | Status | Verified value | Date | Source |
|---|---|---|---|---|---|
| `/chat/completions` × OpenAI | `integrations/*` Chat Completions adapters (row above) | VERIFIED (LIVE) | **200**, verbatim `chat.completion` + `usage`. Stream: chunked `chat.completion.chunk` deltas ending `data: [DONE]`. Reject: **400** `{"error":{message,type:"invalid_request_error",param:"temperature",code:"decimal_above_max_value"}}` | 2026-10-08 | live capture — `python/tests/fixtures/anypoint/routes/``openai.chat_completions.*` |
| `/chat/completions` × Azure OpenAI | same | VERIFIED (LIVE) | **200**, `chat.completion` plus per-choice `content_filter_results`. Stream: deltas and `[DONE]`, led by a content-safety chunk (`object: ""`, `choices: []`, `prompt_filter_results`); the usage chunk adds a `latency_checkpoint` object. Reject: **400**, same native OpenAI envelope as OpenAI | 2026-10-08 | live capture — `python/tests/fixtures/anypoint/routes/``azureopenai.chat_completions.*` |
| `/chat/completions` × Bedrock-Anthropic | same | VERIFIED (LIVE) | **200**, gateway-transcoded `chat.completion` (`created: 0`, `model: "claude-sonnet-5"`). Stream: deltas and `[DONE]`. Reject: **400** `{"error":{"message":"temperature: range: 0..1","type":"upstream_error","param":null,"code":"400"}}` | 2026-10-08 | live capture — `python/tests/fixtures/anypoint/routes/``bedrockanthropic.chat_completions.*` |
| `/chat/completions` × Gemini | same | VERIFIED (LIVE) — stream **non-conformant** | **200**, gateway-transcoded `chat.completion`. Stream: whole `chat.completion` objects (`message`, no `delta`, no `[DONE]`), the #830 shape; a one-token reply is a single event. Reject: **400**, Google's JSON error string-wrapped in `message`, with `type: ""` and `code: "400"` | 2026-10-08 | live capture — `python/tests/fixtures/anypoint/routes/``gemini.chat_completions.*` |
| `/responses` × OpenAI | `llm/client.py`, LangGraph (`use_responses_api=True`), `agent_framework.chat_client()` default | VERIFIED (LIVE) | **200**, verbatim Response (`status: "completed"`). Stream: the full named-event sequence (`response.created` → `in_progress` → `output_item.*` / `content_part.*` / `output_text.delta` + `.done` → `response.completed`). Reject: **400**, native OpenAI envelope | 2026-10-08 | live capture — `python/tests/fixtures/anypoint/routes/``openai.responses.*` |
| `/responses` × Azure OpenAI | same | VERIFIED (LIVE) — **not served** | **404** `{"error":{"code":"404","message": "Resource not found"}}` on all three shapes, after the proxy routed the model. The body is never validated, so the `temperature: 99` request 404s too. This confirms the #826 / 2026-10-07 probe | 2026-10-08 | live capture — `python/tests/fixtures/anypoint/routes/``azureopenai.responses.*` |
| `/responses` × Bedrock-Anthropic | same | VERIFIED (LIVE) — stream **partial** | **200**, gateway-transcoded Response (`object: "response"`, per-item `status: "completed"`, top-level `status: null`). Stream: named events `response.created`, `output_item.added`, `content_part.added`, `output_text.delta`, `output_item.done`, `response.completed`. There is **no** `response.in_progress`, `output_text.done` or `content_part.done`; no `output_item.done` carries an `item` and `response.completed` has no `output`, so the `openai` client's `responses.stream()` helper raises `AttributeError` (offline replay, `openai` 3.26.1) while `responses.create(stream=True)` iterates. Reject: **400**, Bedrock envelope as on chat. **Message-typed input re-checked 2026-11-03 (#1409, transcoder impl 1.0.4):** role-only `developer`/`user` messages with string content, a prior assistant output message and list content → **200**. Streamed, it opens with an `output_item.done` for index 0 that no `output_item.added` announced, then streams the text at index 1 | 2026-11-03 | live capture — `python/tests/fixtures/anypoint/routes/``bedrockanthropic.responses.*` (message input: `bedrockanthropic.responses.message_input.*`) |
| `/responses` × Gemini | same | VERIFIED (LIVE) — stream **non-conformant** on the v1 transcoder; conformant on v2 (row below) | **200**, gateway-transcoded Response (top-level `status: null`). Stream: **one** `data:` event holding the whole Response, with **no `event:` lines**, so a Responses-stream client sees no named events. Reject: **400**, Gemini envelope as on chat | 2026-10-08 | live capture — `python/tests/fixtures/anypoint/routes/``gemini.responses.*` |
| `/responses` on the `llm-gw-v2` chain × Anthropic and Gemini (#1409) | `llm/client.py`, the Responses adapters (OpenAI Agents SDK, LangGraph `use_responses_api=True`, `agent_framework` `api="responses"`) | VERIFIED (LIVE) | Through the v2 outbound transcoders (`llm-v2-out-{anthropic,gemini}-to-openai-trans-policy` impl 1.0.1, `llm-v2-out-auth-apikey-policy` 1.0.0, `llm-proxy-core` 1.0.12, `model-based-routing` 1.0.10): **200**, Response with top-level `status: "completed"`. Stream: the full named-event lifecycle on both upstreams (`response.created` → `in_progress` → `output_item.added` / `.done`, reasoning items included for Gemini → `function_call_arguments.delta` / `.done` → `response.completed` with `output` and `usage`), with a contiguous `sequence_number`. The `openai` client's `responses.stream()` helper parses it (offline replay). This closes the v1 Gemini single-event gap (#830) for proxies on the v2 chain. **Tool names round-trip unchanged**: a 147-character name and `mcp.server/get weather!` come back as sent in `output[].name` and in the stream events, both modes. A `get.weather` + `get_weather` pair is accepted (200): the transcoders escape names injectively and hash-truncate only past 128 characters, so the name-collision `400` needs a 64-bit SHA-256 prefix collision and no real request reaches it (#1755). Its body, and the invalid-provider-name `400` (Anthropic), are VERIFIED (POLICY SOURCE) at `microgateway-hybrid-policies` `b3e2ae1f`: Anthropic answers `type: "invalid_request_error"`, Gemini `"unsupported_params_error"`, with `param` `"tools"` (or `"tool_choice"` for Anthropic's invalid name). `classify()` types both as `UpstreamRequestError` with `.param` set, pinned offline. **Gaps (upstream):** a call that exhausts `max_output_tokens` still reports `status: "completed"` with `incomplete_details: null`, and on Gemini `output` can be `[]` when reasoning spent the budget; on `/chat/completions`, `max_tokens` is ignored (`max_completion_tokens` is honoured, `finish_reason: "length"`). Reported upstream as #1754, GUS W-24915236 | 2026-11-14 | live capture from a torn-down probe proxy (instance `90405688`) — `python/tests/fixtures/anypoint/v2_chain/`, pinned by `tests/unit/test_v2_chain_contract.py` |
| Reject → SDK error | `core/errors.py` (`classify()`) | VERIFIED (LIVE) | All seven 400 envelopes and the Azure 404 map to `UpstreamRequestError`, never a gateway `PolicyViolation`. `code` is the native OpenAI code or the stringified HTTP status. `error_type` is the provider `type`, or `None` for Gemini's empty `type` | 2026-10-08 | pinned by `tests/unit/test_route_upstream_contract.py` |

**v2 Responses stream client compatibility (#1764, offline replay 2026-11-15).**
The v2 row's `responses.stream()` claim was re-checked with `openai` **1.66.5**
on Python 3.10.21 and **3.51.0** on Python 3.12: both parse the unchanged
Anthropic and Gemini captures. Versions **1.66.0, 1.66.1, 1.66.2 and 1.66.3**
instead construct the sparse initial `response.created` as a
`ResponseAudioDeltaEvent`, leave its nested `response` as a dict, and raise
`AttributeError` on `response.to_dict()`. The upstream
[discriminated-union fix](https://github.com/openai/openai-python/commit/eb3d7ae36d2686645e15840ab369255157247dd9)
handles Pydantic schemas wrapped in `definitions`. **1.66.5** is the first
published release containing it (1.66.4 has a git tag but is not on PyPI), so
the `[llm]` floor is `openai>=1.66.5`; no transport or fixture workaround is
needed. This is client replay evidence, not a new live gateway capture.

**Decision: MAF/LangGraph default route (#894).** `/chat/completions` is the only
route all four upstreams serve. `/responses` 404s on Azure OpenAI and only
streams in full on OpenAI. The Responses-first defaults therefore fail or degrade
on three of the four upstreams:

- `agent_framework.chat_client()` (`api="responses"`)
- the LangGraph adapter (`use_responses_api=True`)

The decision is to make **Chat Completions the default for both**, matching the
other five adapters (row above), and keep `/responses` as the opt-in
(`api="responses"`, `use_responses_api=True`). Implemented in #1043, together
with the §8 MAF note and the `frameworks/agent-framework.mdx` "Which API"
section.

**Provider SDK retry override (#953, verified from installed SDK source, not a
gateway contract).** `openai` (`openai._base_client.BaseClient._should_retry`;
checked at the `1.66.0` floor, `2.54.0` and `3.24.0`) and `anthropic`
(`anthropic._base_client.BaseClient._should_retry`; checked at the `0.116.0`
floor and `1.11.0`) both check the response header `x-should-retry: false`
before their default `>=500` retry rule. The governed transport stamps this SDK-facing header on a
final 4xx and on a 502/504 model POST when its retry decision is `unsafe`.
It does not claim the gateway emits the header. The transport also reads the header on
a retryable response it receives and does not retry one that carries `x-should-retry:
false` (#2408): the LLM Gateway v2 Prompt Guard answers `503` with it when its
classifier is unreachable (§4, #2383). End-to-end mock-transport tests
with default provider retries are in `test_transport.py` and
`test_anthropic_client_stacks.py`; the shared sync/async policy is covered in
`test_transport_both_clients.py`.

**Note — single-header apikey/bearer convenience (no-op for DDK).** The default
proxy's `dataweave-headers-transformation` policy (the §6 policy-stack row) is a
gateway convenience for thin clients that carry only one auth field: it accepts a
**colon-joined credential in a single header** — `authorization: Bearer
<client_id>:<client_secret>` or `apikey: <client_id>:<client_secret>` — and splits
it back into the `client_id` / `client_secret` pair, but **only** when neither
header is already present. DDK always emits the two-header pair (LIVE-verified
above), so the request lands in the policy's pass-through branch and the
transformation is a **no-op** for DDK traffic — the `Authorization` bearer DDK
sends (an `llm_proxy_key` or the inert sentinel filling the OpenAI SDK's mandatory
`api_key` slot) is never read as a credential. DDK deliberately does **not** add
an apikey/bearer emit mode; the two-header pair is the single auth path in
client-id mode (`client_id` is also the §3 attribution unit).

## 3. Token attribution headers (**highest-priority unknown**, verification discipline)

Without these the core value proposition (per-agent cost attribution) does not work.

BREAKTHROUGH (2026-08-28): the mechanism is identified from a **built** LLM-proxy
`connection.json` (`agent-network project build` of a minimal `kind: llm`
connection). The governed LLM instance carries two inbound telemetry policies:

- `agent-connection-telemetry` `1.0.3` (org `68ef9520…`): config
  `sourceAgentId: #[attributes.headers['x-anypoint-api-instance-id']]` — i.e. the
  **caller's attribution identity is carried in the `x-anypoint-api-instance-id`
  request header**, read at the gateway as the source agent id.
- `tracing` `1.1.1`: labels `mulesoft.api.instance.id` (= this connection's id)
  and `mulesoft.api.type = llm`.

Outbound: `openai-transcoding-policy` `1.0.3` with `{apiKey, timeout}`. Note this
minimal egress LLM connection did **not** get `client-id-enforcement` (unlike the
MCP ingress instances) — so the consumer-auth story for a *directly-called* LLM
proxy still needs the live-deploy capture below to confirm.

RESOLVED (2026-08-28, LIVE): for a **directly-called ingress LLM proxy**, the
attribution unit is the **`client_id` credential** (the calling agent/app is a
registered Anypoint client application, enforced by `client-id-enforcement`) —
NOT a bespoke header the SDK invents. The gateway then emits identity/telemetry
on the **response**: `x-envoy-decorator-operation:
api-instance-<id>.<envId>.svc` (carries the API-instance id + environment id),
`x-correlation-id`, and `x-llm-proxy-*` routing headers. Token usage for cost
attribution comes from the response `usage` block (§2). The
`x-anypoint-api-instance-id` **request** header (below) is the separate
agent→agent egress-telemetry path, not needed for direct LLM proxy calls.

As of #362, `core/lastcall.py` **parses** two of these response headers on the
happy path and surfaces them at `donkey.last_call`: the upstream provider's
request id becomes `LastCall.request_id` (the same value `classify()` surfaces as
`DonkeyError.request_id` on a refusal), and `x-envoy-decorator-operation`
(`api-instance-<instanceId>.<environmentId>.svc`) is split into
`LastCall.api_instance_id` (`90648222`) and `LastCall.environment_id`
(`00000000-…`, a UUID — dashes but no dots, so a three-way split on `.` is
unambiguous). An absent or unrecognised shape leaves both `None` and never
raises (verification discipline). The response `x-correlation-id` is deliberately **not** parsed into the record:
the gateway echoing a client-sent id verbatim is verified (LIVE, 2026-10-08,
#300; see the "Gateway identity on response" and run-correlation-id **request**
header rows in the ledger below), but `LastCall` has no field for it, because a
second correlation field would collide with the run `correlation_id` on
`DonkeyError`. (The `core/lastcall.py` module docstring still calls the echo
unconfirmed; it predates the #300 result.)

As of #542, `request_id` is understood as the **upstream provider's own** id,
passed through by the gateway unchanged — **not** an id the gateway mints. The
gateway never adds one of its own, so the header **name differs by provider** and
there is no single header present on every route (live probe, 2026-09-23,
DDK/Sandbox): `openai-model-routing` returns `x-request-id` (OpenAI's own
`req_…` format); `azure-openai-model-routing` returns `x-request-id` (a UUID)
plus `apim-request-id`; `bedrock-anthropic-model-routing` returns **no
`x-request-id` at all** (0/5 calls) and only `x-amzn-requestid`. The native
`Format=Anthropic` ingress (`ddk-anthropic-inbound`, 2026-09-24 capture) passes
Anthropic's own id through as **`request-id`** (`req_…`), again with no
`x-request-id` (#827). So both
`LastCall.from_response` and `classify()` resolve `request_id` from an ordered
list — `x-request-id`, then `x-amzn-requestid`, then `apim-request-id`, then
`request-id` — via one
shared `core/lastcall.py:request_id` helper, failing open to `None`. This is the
id a provider's support team needs; the gateway-side join key is instead
`x-correlation-id` / `correlation_id`.

As of #307, `core/lastcall.py` also parses the per-call **usage token counts**
from the response *body* (the already-VERIFIED `usage` block, §2) and surfaces
them on the same record: `input_tokens` / `output_tokens` / `total_tokens`, plus
the cost-relevant `cached_tokens` / `cache_write_tokens` (from
`usage.input_tokens_details`) and `reasoning_tokens` (from
`usage.output_tokens_details`). The Responses-API (`input_tokens*`),
Chat-Completions (`prompt_tokens*` / `completion_tokens*`), Gemini
`usageMetadata` and Anthropic Messages shapes are read. Anthropic carries its
cache counts flat on `usage`, as `cache_read_input_tokens` (→ `cached_tokens`)
and `cache_creation_input_tokens` (→ `cache_write_tokens`), and sends no total;
on a stream its `input_tokens` and cache counts arrive only on `message_start`,
nested under `message.usage` (#827, `anthropic_inbound/responses.success.body.json`).
Every count is taken **as the provider reports it**: Anthropic's `input_tokens`
*excludes* both cache counts, while OpenAI's includes `cached_tokens`, so a
cross-provider cost rollup must add Anthropic's cache counts back in. An
absent detail field (or an absent `usage` object entirely) leaves the field
`None`, **never a fabricated `0`** — a real `0` is a distinct, kept observation.
On a streamed response the counts land once the terminal SSE `usage` event has
been consumed, not at first read, and are also emitted as span attributes
(`gen_ai.usage.input_tokens`/`.output_tokens`, and `donkey.usage.cached_tokens`
/ `.cache_write_tokens` / `.reasoning_tokens` — the semconv pins no key for the
detail counts at the pinned version, so they live in the stable `donkey.*`
namespace). This is a *consumption* of the live-verified §2 shape, so it warrants
no `UnverifiedValueWarning`.

**On the `llm-gw-v2` chain (#1409, live 2026-11-14)** the transcoders normalise
Anthropic and Gemini usage to OpenAI semantics before the SDK sees it:
`input_tokens` / `prompt_tokens` include the cache read, `cached_tokens` is the
cache read (Anthropic chat 7309 of 7318 on a warm call; Gemini 4709 of 6753),
and Gemini's thinking shows as `reasoning_tokens`. There is **no cache-write
count**: cache creation is folded into the input total, so `last_call.cache_write_tokens`
stays `None` on these proxies. `last_call` reads the shapes with no code change
(`tests/unit/test_v2_chain_contract.py`, fixtures in
`python/tests/fixtures/anypoint/v2_chain/`). Anthropic `/responses` caches only
with `cache_control` on a system `input_text`; a prefix in `instructions` is not
cached.

| Item | Where used | Status | Verified value | Date | Source |
|---|---|---|---|---|---|
| Per-agent attribution unit (direct proxy) | `core/config.py`, transport | VERIFIED (LIVE) | the `client_id`/`client_secret` credential pair = the agent identity; issued per client application | 2026-08-28 | live probe + `policy:list` |
| Per-agent attribution unit (model-wallet ingress, #372) | `core/config.py`, transport — SDK wiring landed in #509 | VERIFIED (LIVE) | under a **model wallet**, the caller is identified by the JWT `client_id` claim (`ddk-model-wallet-client`) **and** the wallet's `X-Client-Id` request header (`ddk-model-wallet`), matched against the wallet's `predicates` (`group=ddk` AND `client_id=…`) — not the `client_id`/`client_secret` pair. Requires an org IdP. Budget counts against the matched wallet's `modelId` (`openai:gpt-5-mini`); see the §2 "model-wallet ingress" row for the full auth shape. | 2026-09-21 | live probe — `tests/fixtures/anypoint/model_wallet/` (`wallet.definition.json`, `jwt.claims.json`, `responses.success.headers.txt` → `x-model-wallet-selected`) |
| Gateway identity on response | `core/transport/observe.py` (`x-llm-proxy-llm-provider` → `gen_ai.system`, #192); `core/lastcall.py` **parses** `x-envoy-decorator-operation` and the upstream request id (#362) | VERIFIED (LIVE) | `x-envoy-decorator-operation: api-instance-90648222.00000000-…svc`; `x-correlation-id`; `x-llm-proxy-llm-provider/-llm-model/-routing-type`. **`x-correlation-id` echo semantics (#300):** the gateway returns a client-sent `X-Correlation-Id` **verbatim** (any format: `test-12345`, a dashless `uuid4().hex`, a lowercase header name), and **mints** a dashed UUID only when the request carries none — so a dashed UUID in a capture means no id was sent, not that the gateway replaced one. Holds on gateway-generated responses too (401 bad credentials, 400) and with a client `X-Request-Id` alongside; the response `x-request-id` is the upstream's own id (row below), never an echo. See the run-correlation-id request-header row. | 2026-10-08 | `responses.success.headers.txt`; live probes 2026-10-08 (#300) against `ddk-openai-model-routing` (90777896) and `ddk-bedrock-anthropic-model-routing` (90380010) on shared-omni-gateway, `ddk-azure-openai-model-routing` (90111406) on private-space-omni-gateway |
| Qualified vendor in the provider header (#1405) | `core/lastcall.py` (`provider_vendor`, `is_substitution`), `core/transport/observe.py` (`gen_ai.system`) | VERIFIED (LIVE) | `model-based-routing` def 1.0.5 / impl 1.0.9 accepts `supportedVendors[].vendor` as `groupId:vendor`. It routes on the suffix and returns the **complete** value: `x-llm-proxy-llm-provider: mulesoft:openai`, `x-llm-proxy-model-based-routing-success: Request successfully matched. Provider: mulesoft:openai, Model: gpt-5-mini.` The same holds for `mulesoft:gemini` and on the fallback path (`mistral/…` → `x-llm-proxy-routing-fallback: true`, provider `mulesoft:openai`). A bare model with two vendors configured is still `400` (`ModelNotRoutable`). The SDK keeps `last_call.served_provider` verbatim (`mulesoft:openai`), records the vendor suffix as the span's `gen_ai.system` (`openai`, OTel expects a bare system name), and `is_substitution()` matches the request's `provider/` prefix against the suffix, so `openai/gpt-5-mini` served as `gpt-5-mini` by `mulesoft:openai` is not a substitution. | 2026-11-03 | live probes against a qualified-vendor model-based proxy (instance `90644732`, DDK/Sandbox, shared-omni-gateway) — captured in `python/tests/fixtures/anypoint/model_routing_qualified_vendor/` |
| Gateway identity on an `llm-gw-v2` proxy (#1405) | `core/lastcall.py` (`is_substitution`), `core/transport/observe.py`, `core/transport/policy.py` | UNVERIFIED | Expected, not yet captured: on the composable `llm-gw-v2` chain, `x-llm-proxy-routing-type` and `x-llm-proxy-routing-fallback` become internal stream properties (`llm_gw.routing.{type,fallback}`) and are no longer returned. **`x-llm-proxy-llm-provider` is still returned** when `model-based-routing` runs in v2 chain mode (its README "v2 Chain Mode": it returns only `x-llm-proxy-llm-provider` and `x-llm-proxy-model-based-routing-success`); a chain without it emits only `x-llm-proxy-llm-model`. The SDK fails open on any missing header: `served_provider`, `routing_type` and `fallback` stay `None`, the span omits `gen_ai.system` and the routing attributes, and `is_substitution()` compares only the model part of a `provider/model` request when the provider header is absent. **Partial live evidence (2026-11-14, #1409):** a proxy pairing `model-based-routing` impl 1.0.10 with the v2 *outbound* transcoders still returned all four headers (`x-llm-proxy-routing-type: ModelBased`, `x-llm-proxy-routing-fallback: false`, `-llm-provider`, `-llm-model`), and `last_call.routing_type` was `ModelBased` (`python/tests/fixtures/anypoint/v2_chain/`). Since `routing-type` was returned, that policy was not in v2 chain mode, so the capture does not cover the composable router chain this row is about. The row stays `UNVERIFIED` until a live capture from a v2-chain proxy lands in `python/tests/fixtures/anypoint/` (#1405); the upstream ask for a client-visible signal is #1410. | — | read from `microgateway-hybrid-policies` `99b6ccc1` (2026-11-02): `llm-gw/model-based-routing/README.md` "v2 Chain Mode", `llm-gw-v2/llm-v2-model-router-policy`, `llm-gw-v2/llm-v2-out-model-policy`, ADR-0001 (not a live capture) |
| Upstream request id on response (per provider, #542) | `core/lastcall.py:request_id` (shared by `LastCall` + `classify()`) | VERIFIED (LIVE) | provider's own id, passed through — header name varies: OpenAI `x-request-id` (`req_…`); Azure OpenAI `x-request-id` (UUID) + `apim-request-id`; Bedrock **only** `x-amzn-requestid` (no `x-request-id`); native `Format=Anthropic` ingress **only** `request-id` (`req_…`, #827). Resolved in that order, failing open to `None`. | 2026-09-24 | live probe (DDK/Sandbox): `openai-`/`azure-openai-`/`bedrock-anthropic-model-routing`; `anthropic_inbound/responses.success.headers.txt` |
| Agent→agent egress attribution header | documented only: nothing in `python/src` sets `x-anypoint-api-instance-id` (it is injected by the gateway's `header-injection` policy, §12.2) | VERIFIED (build) | `x-anypoint-api-instance-id` → `agent-connection-telemetry` policy `sourceAgentId`; `tracing` labels `mulesoft.api.instance.id`, `mulesoft.api.type=llm` | 2026-08-28 | built `connection.json` (§12.6) |
| Application-name attribution header (`X-Anypoint-Client-Application`) | `core/_verify.py` `ATTRIBUTION_APP_HEADER` (`Unverified`), sent by `core/transport/headers.py` when `application_name` is configured | UNVERIFIED | the name is an SDK placeholder, not read from the gateway; the direct-proxy attribution unit is the `client_id` credential (rows above), so the header carries no confirmed meaning and its guard stays | — | — |
| Business-group attribution header name | `core/_verify.py` → transport | UNVERIFIED | not surfaced as a request header in the direct-proxy path | — | — |
| Run correlation id **request** header (`X-Correlation-Id`, #195, #522) | `core/_verify.py` `CORRELATION_ID_HEADER` → transport | VERIFIED (LIVE) | the gateway **reads** the inbound `X-Correlation-Id` and echoes it **verbatim** on the response `x-correlation-id` — a probe sending `X-Correlation-Id: ddk522-corr` got `ddk522-corr` back on both the 200 and 400 paths. So this IS the client→gateway run/trace join key. Overridable via `correlation_header` / `DONKEY_CORRELATION_HEADER`. | 2026-10-08 | live probe against `ddk-multi-route-fallback` (instance 90960352, DDK/Sandbox) on 2026-09-22; re-confirmed 2026-10-08 (#300) on both gateways and three upstreams (OpenAI, Azure OpenAI, Bedrock-Anthropic), on 200/400/401 paths. No second, multi-hop correlation header is documented on docs.mulesoft.com (Omni Gateway, Agent Fabric, Model Proxy release notes) as of 2026-10-08. **Docs re-read 2026-12-01 (#1039; documentation only, not a live capture):** the Omni Gateway 1.15 pages "Configuring a Correlation ID for Managed Omni Gateway" and "Correlation ID Override Policy" (first available in v1.15.0) say the header name is **operator-configured, not fixed**. It is set per gateway under Runtime Manager > Omni Gateways > Runtime configuration > Tracing, or per API instance by the override policy; Runtime Manager and the override policy both require `header` and `generationExpression`, and the `header` parameter has no default. With it on, the gateway keeps an inbound value, else generates one and adds the header to the request; it also adds a `correlation.id` member to the W3C `baggage` header and a `correlation.id` attribute to traced spans. No second platform header is named. A gateway configured with another header name is covered by the `correlation_header` / `DONKEY_CORRELATION_HEADER` override. **Not verified:** which Omni Gateway version and mode our proxies' gateways run (the pages read are the Managed Omni Gateway ones, and the override policy needs v1.15.0 or later), that a gateway configured with a different header echoes it, and whether the id crosses an agent→MCP or agent→agent hop (see the inbound A2A row below). |
| Per-call id **request** header (`X-Donkey-Request-Id`, #195, #522) | `core/_verify.py` `CALL_ID_HEADER` → transport | VERIFIED (LIVE) | **negative** — the gateway consumes NO inbound per-call-id header (not echoed; absent from all 10 applied system policies). It is a **client-owned** id surfaced on `DonkeyError.call_id`, stable across a request's retries; the gateway need not read it. Name is the SDK's own convention, overridable via `call_id_header` / `DONKEY_CALL_ID_HEADER`. | 2026-09-22 | live probe + `view_api_instance_policies` (instance 90960352) |
| Cost tag: team **request** header (`X-Anypoint-Cost-Team`, #196, #522) | `core/_verify.py` `COST_TEAM_HEADER` → transport | VERIFIED (LIVE) | **negative** — the LLM Gateway has NO inbound cost-tag ingestion: the name is not echoed and appears in none of the 10 applied system policies. Cost/usage is collected by the `llm-proxy-core` policy from token usage and attributed by API instance + consuming client application, never by a client header. The authoritative carrier is the `donkey.cost.team` span attribute (SDK owns the span). The `X-Anypoint-Cost-Team` name is a forward-looking, overridable (`cost_team_header` / `DONKEY_COST_TEAM_HEADER`) convention; the SDK sends the four cost headers only when `send_cost_headers` / `DONKEY_SEND_COST_HEADERS` is enabled (default off). | 2026-09-22 | live probe + `view_api_instance_policies` (instance 90960352) + `ddk-create-llm-proxy-*` system-policy set |
| Cost tag: project **request** header (`X-Anypoint-Cost-Project`, #196, #522) | `core/_verify.py` `COST_PROJECT_HEADER` → transport | VERIFIED (LIVE) | **negative** — same finding as the team row: no gateway ingestion; carrier is the `donkey.cost.project` span attribute. Overridable via `cost_project_header` / `DONKEY_COST_PROJECT_HEADER`. | 2026-09-22 | live probe + `view_api_instance_policies` (instance 90960352) |
| Cost tag: env **request** header (`X-Anypoint-Cost-Env`, #196, #522) | `core/_verify.py` `COST_ENV_HEADER` → transport | VERIFIED (LIVE) | **negative** — same finding: no gateway ingestion; carrier is the `donkey.cost.env` span attribute. Overridable via `cost_env_header` / `DONKEY_COST_ENV_HEADER`. | 2026-09-22 | live probe + `view_api_instance_policies` (instance 90960352) |
| Cost tag: enduser id **request** header (`X-Anypoint-Cost-Enduser-Id`, #196, #522) | `core/_verify.py` `COST_ENDUSER_HEADER` → transport | VERIFIED (LIVE) | **negative** — same finding: no gateway ingestion; carrier is the `donkey.cost.enduser.id` span attribute. Overridable via `cost_enduser_header` / `DONKEY_COST_ENDUSER_HEADER`. | 2026-09-22 | live probe + `view_api_instance_policies` (instance 90960352) |
| Inbound correlation id on a served A2A task (#225) and any served request (#308) | `core/inbound.py` `correlation_id_from_headers` ← `a2a/_server.py`, `Donkey.run_from_headers` | UNVERIFIED | `donkey.run_from_headers()` adopts an inbound `X-Correlation-Id` (or the `correlation_header` name) when it is 1–128 of `[A-Za-z0-9._:-]`, else mints one, and sends it on every downstream call. `donkey.serve()` does the same only with `trust_inbound_correlation` on; by default it mints a fresh id and records a well-formed offer as `donkey.correlation_id.caller` (#1988, ADR 0037). The header name is the verified LLM-proxy join key (row above). **Not verified:** whether an Omni Gateway A2A proxy in front of the agent forwards the caller's `X-Correlation-Id` to the upstream agent, or mints its own. Until a live A2A-proxy probe, adoption is proven only for a caller that sends the header directly. The a2a-sdk exposes inbound headers on `ServerCallContext.state["headers"]` (`DefaultServerCallContextBuilder`, a2a-sdk 1.2.2, read from the installed package). | — | offline: `tests/unit/test_a2a_governed_inbound.py`, `tests/unit/test_inbound_correlation.py` |

The two #195 rows are **request** headers the SDK *sends* (the client→gateway
join keys behind `donkey.run()` and `DonkeyError.correlation_id`/`.call_id`). As
of #522 both are verified against the live gateway: the gateway **reads** the
inbound `X-Correlation-Id` and echoes it verbatim, so the request and response
`x-correlation-id` are the same value and a client-side log line joins to the
gateway's own record; `X-Donkey-Request-Id` is confirmed to be a **client-owned**
per-call id the gateway does not consume (it lives on `DonkeyError.call_id`).
Both names are still overridable via config for a gateway that expects different
ones, but neither is a guess and neither emits a warning.

The four #196 cost-tag rows are verified **negative** as of #522: the LLM Gateway
has no inbound cost-tag ingestion, so the `X-Anypoint-Cost-*` request-header names
are a NON-CONTRACT — the deployed proxy's applied system policies do not read
them, and cost/usage is metered by the `llm-proxy-core` policy from token usage,
attributed by API instance + consuming client application. The fixed dimensions
(`team` / `project` / `env` / `enduser.id`, set once via `Donkey.from_env(team=…)`
/ `[donkey.cost]` / `DONKEY_COST_*`, overridable per run via `donkey.run(team=…)`)
are emitted as `donkey.cost.*` **span** attributes, the authoritative carrier, and
as `X-Anypoint-Cost-*` request headers only when `send_cost_headers` /
`DONKEY_SEND_COST_HEADERS` is enabled (default off; nothing on the gateway reads
them). Because the
SDK controls the span end to end, cost attribution works in tracing regardless of
the header question; a customer whose own gateway *does* read a cost header can
point the SDK at it via the `cost_*_header` overrides.

Custom cost dimensions (#316, declared with `cost_dimensions`) inherit the same
finding without a separate probe: the negative is that the gateway reads **no**
inbound cost-tag header at all, not that it rejects four particular names. So a
custom dimension is span-first too (`donkey.cost.<name>`), and its
`X-Anypoint-Cost-<Name>` header (`cost_center` → `X-Anypoint-Cost-Cost-Center`) is
the same convention, sent only with `send_cost_headers`. "Emit as headers where the
gateway accepts them" therefore means nowhere on the Anypoint LLM Gateway today.

## 4. Policy rejection response shapes (capture as fixtures, BG §1.5)

These rejection shapes are LIVE-VERIFIED: four from the `openai-sdk` proxy
(client-id-enforcement, upstream passthrough, PII, token-rate-limit; 2026-08-28);
**Regex Prompt Guard** and **Azure Content Safety**, both `403` policy blocks
confirmed 2026-09-22 against the deployed provisioning proxies
`ddk-injection-guard` (instance 90499304) and `ddk-azure-content-safety`
(instance 90284142), rows added to the policy table below (#253); the **Bedrock
Guardrails** sibling (2026-09-24, #568); **Injection Protection**, confirmed
2026-09-27 against `ddk-injection-protection` (instance 90240972, #669); the
**Agent Kill Switch**, confirmed 2026-09-29 against `ddk-agent-kill-switch`
(instance 90692555, #694); the **model-not-routable** `400` (2026-10-01, #825);
the **request rate limit** (2026-10-07, #974); the **Google Model Armor**
sibling (2026-10-19, #1178); and the **CIBA** step-up pair (2026-10-28, #1320).
The CrowdStrike AIDR sibling is the exception: it is VERIFIED (POLICY SOURCE),
not captured live (its rows below).
Fixtures in `src/donkey_kit/simulator/_fixtures/anypoint/llm_proxy/reject.*` and
`src/donkey_kit/simulator/_fixtures/rejections/reject.*`. The critical lesson:
**neither the status code nor the mere shape of the `error` value is a
sufficient discriminator** — the same nested-object envelope is emitted by both
the upstream provider AND a gateway policy (PII), and a policy block can be a
403. The authoritative discriminator is the error **`type`** plus specific
headers.

1. **client-id-enforcement (auth)** — `401`, flat `{"error":"Client ID is not
   present"}`, header `www-authenticate: Client-ID-Enforcement`.
2. **Upstream provider error, passed through** — the provider's native envelope
   verbatim. Example (bad model, valid creds): `400`,
   `{"error":{"message":"…does not exist.","type":"invalid_request_error","param":"model","code":"model_not_found"}}`.
   Nested `error` object **with** `x-llm-proxy-*` routing headers present.
   **Gemini** (native ingress, `ddk-gemini-inbound`) wraps the same object in a
   **JSON list** — `[{"error":{"code":400,"message":"…","status":"INVALID_ARGUMENT"}}]` —
   with a numeric `code` and a string `status` (no OpenAI `type`/`param`), and a
   `x-llm-proxy-model-based-routing-success: Request passed through…` header
   confirming the *upstream*, not the gateway, rejected it. `classify()` unwraps
   the first list element, maps `status`→`error_type` and `code`→`code`, and
   types it as `UpstreamRequestError` (VERIFIED LIVE 2026-09-23, #548) — not the
   `PolicyViolation` fall-through it previously landed in.
3. **PII detection** — `403` **but NOT auth**: nested object
   `{"error":{"message":"Request contains PII data: […]","type":"pii_detected"}}`,
   **no** `code`/`param`, and crucially **no** `www-authenticate` header. The
   `message` embeds a JSON list of `{"pii_type","value","start","end"}` entries.
   Re-confirmed 2026-10-07 on `ddk-pii-masking` (instance 90238990) from a full
   raw header dump, which settles the `www-authenticate` absence (#253).
4. **Token rate limit** — `429` with an **empty body** (`content-length: 0`).
   Budget state is header-only: `x-token-limit`, `x-token-remaining`,
   `x-token-reset` (**milliseconds** to reset). There is **NO** `retry-after`.
   Re-confirmed 2026-10-07 on `ddk-token-rate-limit` (instance 90430203, #253).
5. **Agent Kill Switch** — `403` **but NOT auth and NOT upstream**: nested object
   `{"error":{"code":"agent_killed","message":"This agent has been blocked by an active kill switch."}}`,
   **no** `type`, **no** `www-authenticate`, and **no** kill-reason field (#314).
   Returned when the calling agent (the JWT's `act.sub`) is quarantined in
   Governance > Security or listed in the policy's *Killed Agent IDs*; the
   upstream is never called.
6. **Bare model name on a multi-provider proxy** — `400` **but NOT a policy
   refusal and NOT upstream**: flat-string
   `{"error":"Failed to parse model from request: Model 'gpt-5-mini' is not in the known unique model map and multiple providers are configured. Use 'provider/model' format."}`,
   `content-type: application/json`, **no** `x-llm-proxy-*` headers. Model-based
   routing returns it when a bare model name is not known to exactly one of the
   configured providers; the upstream is never called. `classify()` keys on the
   gateway's sentence and returns `ModelNotRoutable` (`.model` parsed from it,
   gateway text kept in the message). VERIFIED (LIVE) 2026-10-01 on
   `ddk-multi-route-fallback` and `ddk-azure-openai-model-routing`, byte-identical
   on both (#825); fixture `reject.model-not-routable.{headers.txt,body.json}`.
   The same envelope with `Missing 'model' field in request` after the colon is
   returned when the router finds no model where the ingress format expects one:
   no `model` body field on OpenAI ingress, or an OpenAI `/chat/completions` body
   sent to a native Gemini ingress (that router reads the model from the URL
   path). `classify()` returns `ModelNotRoutable` with `.model` `None` and a
   missing-model remediation. VERIFIED (LIVE) 2026-11-02 on model-based-routing
   1.0.5 / impl 1.0.9, byte-identical on a native Gemini ingress, a
   single-provider and a multi-provider OpenAI ingress (#1547); fixture
   `reject.model-missing.{headers.txt,body.json}`.
   A third sentence in the same flat envelope, `Provider validation failed:
   Unsupported provider '<provider>'. No fallback configuration.`, rejects a
   `provider/model` whose provider has no route on the proxy when no fallback is
   configured. It comes with no `x-llm-proxy-*` header, and the upstream is not
   called. `classify()` returns `ModelNotRoutable` with `.provider` set to the
   named provider, `.model` `None`, and an unsupported-provider remediation.
   VERIFIED (LIVE) 2026-11-14 on model-based-routing impl 1.0.10, on an OpenAI
   ingress (`mistral/mistral-small`) and a native Anthropic ingress
   (`openai/gpt-5-mini`), and byte-identical on impl 1.0.9 (`ddk-openai-model-routing`,
   `mistral/…` and `anthropic/…`) (#1740); fixtures
   `tests/fixtures/anypoint/model_routing_unsupported_provider/`. With a fallback
   configured, the same request goes to the fallback route instead (#1405).
7. **Request rate limit** — `429` from the stock `rate-limiting` policy (it
   counts requests, not tokens): body `{"error":"Too Many Requests"}`
   (`content-type: application/json; charset=UTF-8`), the unsuffixed
   `x-ratelimit-limit` / `x-ratelimit-remaining: 0` / `x-ratelimit-reset`
   (**milliseconds** to reset), **no** `retry-after`, **no** `x-token-*`; the
   upstream is never called. VERIFIED (LIVE) 2026-10-07 on
   `ddk-request-rate-limit` (instance 90217907, #974); fixture
   `request_rate_limit/reject.request-rate-limit.{headers.txt,body.json}`.
8. **OAuth2 OBO CIBA step-up** — `401` **but NOT auth**, then `403` **but NOT
   auth**: with `cibaEnabled`, the OAuth2 OBO Credential Injection policy asks
   the user to approve the call out of band before it exchanges their token.
   While they have not answered it returns `401` with
   `{"error":"authorization_pending","error_description":"CIBA authorization flow initiated. Downstream user authorization is in progress. Retry after the indicated interval."}`,
   `content-type: application/json`, `retry-after: 5` (the poll interval plus
   the policy's 2s buffer; `8` after Keycloak's `slow_down`), and **no**
   `www-authenticate`. After an approve the same request gets the normal `200`.
   After a deny it returns `403` with
   `{"error":"access_denied","error_description":"The downstream user denied the CIBA authorization request."}`
   (the first retry after the deny can still be one more `401` pending). An
   unanswered request is **never** reported as expired: past `expires_in` the
   policy silently starts a new flow and keeps answering `401` pending. On OBO
   `1.1.3` the decision is cached per user (`login_hint`), not per A2A
   `contextId`, for up to an hour. `classify()` keys on the status plus the
   flat-string body `error` and returns `GatewayApprovalPending` (`.retry_after`)
   or `GatewayApprovalDenied` (`policy="oauth2-obo-ciba"`), both checked
   *before* the 401/403→auth rule (#1320). VERIFIED (LIVE) 2026-10-28 on an A2A
   `message/send` to the Cumulus Bank `trusted-agent-id-core-banking-agent`
   instance (90758734, `agent-network-ingress-gw`, OBO `1.1.3`; provisioning
   #96); fixtures `rejections/reject.ciba-{pending,denied}.{headers.txt,body.json}`.
   The same `401` / `403` shapes, and the `502` `ciba_initiation_failed`, were then
   captured live on an MCP `tools/call` (2026-10-29, provisioning #113, §9).

`core/errors.classify()` implements this (tests: `test_llm_proxy_contract.py`,
`test_rejection_contract.py`, `test_errors.py`): error `type == "pii_detected"` →
`PIIDetected` (checked *before* the 401/403→auth rule; parses `entities` from the
message); a nested error `code == "agent_killed"` → `AgentKilled`
(`policy="agent-kill-switch"`; keyed on the body code, checked *before* the auth
and generic-4xx rules so it is not mis-typed as `UpstreamRequestError`; VERIFIED
LIVE 2026-09-29, #694); a `401` or `403` whose flat-string `error` is
`authorization_pending` or `access_denied` → `GatewayApprovalPending` /
`GatewayApprovalDenied` (the OBO policy's CIBA step-up, checked *before* the
auth rule, VERIFIED LIVE 2026-10-28, #1320); a top-level `matched_patterns` list → `PromptInjectionBlocked`
(`policy="regex-prompt-guard"`); a `403` carrying the LLM Gateway v2 Prompt Guard's fixed
message, with `code == "prompt_blocked"` (OpenAI) or a nested `permission_error` /
`PERMISSION_DENIED` (Anthropic / Gemini) → `PromptInjectionBlocked`
(`policy="llm-v2-prompt-guard"`, `VERIFIED (LIVE)` 2026-12-23, #2383); a vendor `x-llm-proxy-<vendor>-…-action: reject`
header (Azure Content Safety / Amazon Bedrock Guardrails / Google Model Armor, and
CrowdStrike AIDR at `VERIFIED (POLICY SOURCE)`, #1176/#1429) on a
`403` → `ContentSafetyBlocked` (parses `categories` from the sibling `…-reason`
header; the same header on the policies' fail-closed `503` is an outage, typed
`UpstreamModelError`, #1178/#1176) — both of these also
checked *before* the 401/403→auth rule so a `403` moderation block is not
mis-typed as auth; header `x-injection-protection: blocked` (VERIFIED LIVE
2026-09-27 against `ddk-injection-protection`, instance 90240972, #669 — see
the [Injection Protection policy](https://docs.mulesoft.com/gateway/latest/policies-included-injection-protection)) →
`PromptInjectionBlocked` (the header, not the status, is the discriminator, so a
bare `400` is unaffected); a `429` carrying `x-ratelimit-limit` and
`x-ratelimit-remaining` but no `x-token-limit` → `RequestRateLimitExceeded`
(item 7, #974; `retry_after` from `x-ratelimit-reset`, ms→s); any other `429` →
`TokenBudgetExceeded` with `retry_after` derived from `x-token-reset` (ms→s); non-auth 4xx with a nested `error` object —
in either an OpenAI-style object envelope or a Gemini-style **list** envelope
(`[{"error":{…}}]`, #548) — → `UpstreamRequestError` (carries provider
`code`/`type`/`param`, with Gemini's `status` standing in for `type`); a non-auth
4xx whose flat-string `error` says the model "is not in the known unique model
map", "Missing 'model' field in request", or "Unsupported provider '…'. No
fallback configuration", → `ModelNotRoutable` (item 6, #825, #1547, #1740); `5xx` →
`UpstreamModelError`. Auth is then the verified client-id-enforcement shape: a
`401`, **or** a `403` carrying a `www-authenticate` header → `AuthError`. A `403`
**without** `www-authenticate` that matched none of the discriminators above is
therefore *not* coerced to auth — it falls through to a generic `PolicyViolation`
whose message names the observed status and any `x-llm-proxy-*` policy headers and
states the **shape is unconfirmed** (#184), rather than being mis-typed. The full
taxonomy is indexed in `src/donkey_kit/simulator/_fixtures/rejections/README.md`.

The committed rejection fixtures record only the **semantic header subset**
each discriminator needs (plus `content-type` when the body is JSON) — not
the full raw header set a live gateway response returns. A live capture
against `ddk-injection-protection` (#670) returned ~10 response headers for
the Injection Protection shape; the fixture records 2. The rest are
transport/CDN framing headers the simulator's `replay_headers()` allow-list
(`_KEEP_EXACT` / `_KEEP_PREFIX` in `simulator/fixtures.py`) drops on replay by
design, plus, in that capture, a proxy-topology header
(`x-llm-proxy-model-based-routing-success`) specific to the capturing proxy's
own routing configuration rather than to the policy — see
`src/donkey_kit/simulator/_fixtures/rejections/README.md` for the full rationale.

The Regex Prompt Guard and content-safety/guardrail shapes below are now
**VERIFIED (LIVE), 2026-09-22 (#253)** — confirmed against the deployed
provisioning proxies (`ddk-injection-guard`, `ddk-azure-content-safety`), not
only typed from the policy pages; the CrowdStrike AIDR row is the exception, at
`VERIFIED (POLICY SOURCE)`. They have **no `_verify.py` constant** —
`classify()` reads them straight from the response — so the verification record
is these rows, not an `Unverified(...)` flip. The version in parentheses after
each policy link below is the **docs page version** (`docs <version>`), not a
tested one; the version the live capture ran against is recorded in the
**Exchange asset (verified)** column of the table at the end of this section
(see *Tested versions* in the legend). Rows there that predate that rule are
filled in on their next re-verification:

| Shape | HTTP | Discriminator | Maps to | Source |
|---|---|---|---|---|
| Injection Protection | `400` | header `x-injection-protection: blocked` (not the status) | `PromptInjectionBlocked` (`policy="prompt-injection-protection"`) | [Injection Protection policy](https://docs.mulesoft.com/gateway/latest/policies-included-injection-protection) (v1.12.0); VERIFIED (LIVE) 2026-09-27 on `ddk-injection-protection` (instance 90240972, #669) — real 79-byte body |
| Regex Prompt Guard | `403` | top-level `matched_patterns` list (flat-string `error`) | `PromptInjectionBlocked` (`policy="regex-prompt-guard"`) | [Regex Prompt Guard policy](https://docs.mulesoft.com/gateway/latest/policies-included-regex-prompt-guard) (v1.11.4); VERIFIED (LIVE) 2026-09-22 on `ddk-injection-guard` (instance 90499304) |
| Content safety / guardrails | `403` | `x-llm-proxy-azure-content-safety-action` / `x-llm-proxy-bedrock-guardrail-action` / `x-llm-proxy-model-armor-action` == `reject`; reasons in the sibling `…-reason` header. A `503` with the same header is the fail-closed outage (moderation service unreachable), not a block → `UpstreamModelError` | `ContentSafetyBlocked` (parses `categories`) | [Azure Content Safety policy](https://docs.mulesoft.com/gateway/latest/policies-included-azure-content-safety) (v1.13.0); [Amazon Bedrock Guardrails policy](https://docs.mulesoft.com/gateway/latest/policies-included-bedrock-guardrails) (v1.13.0); [Google Model Armor Guardrails policy](https://docs.mulesoft.com/gateway/latest/policies-included-google-model-armor-guardrails) (v1.14.0); VERIFIED (LIVE) 2026-09-22 on `ddk-azure-content-safety` (instance 90284142) + 2026-09-24 on `ddk-bedrock-guardrails` (#568) + 2026-10-19 on `ddk-google-model-armor` (#1178). Only the `403` block is captured live. The fail-closed `503` is described from the policy pages and was not captured; `classify()` needs no captured shape for it, because it types only a `403` with the header and any `5xx` is `UpstreamModelError` by its status |
| CrowdStrike AIDR Guardrails | `403` | `x-llm-proxy-crowdstrike-aidr-action: reject`; reasons (the triggered detectors) in the sibling `…-reason` header. A `503` with the same header is the fail-closed outage → `UpstreamModelError` | `ContentSafetyBlocked` (`provider="crowdstrike-aidr"`, parses `categories`) | [CrowdStrike AIDR Guardrails policy](https://docs.mulesoft.com/gateway/latest/policies-included-crowdstrike-aidr-guardrails) (v1.14.0); VERIFIED (POLICY SOURCE) 2026-10-20 from `crowdstrike-aidr-guardrails-policy` 1.0.0 (#1176), typed under ADR 0016 (#1429). Derived, not captured: the live capture is #1184 |
| LLM Gateway v2 Prompt Guard | `403` | OpenAI: flat-string `error` + `code == "prompt_blocked"`. Anthropic / Gemini: nested `permission_error` / `PERMISSION_DENIED` whose `message` is the policy's fixed sentence "The request was blocked by a content policy." No header, and no rule name in the body. A `503` (`guard_unavailable`) is the fail-closed outage → `UpstreamModelError` | `PromptInjectionBlocked` (`policy="llm-v2-prompt-guard"`) | `llm-v2-in-prompt-guard-policy` `1.0.0` on `ddk-prompt-guard-v2` (instance 90257814); VERIFIED (LIVE) 2026-12-23, #2383 |
| Unrecognised refusal (fall-through) | any non-429 `4xx` | matches **none** of the discriminators above; no nested `error` envelope; no `www-authenticate` (e.g. an unrecognised `403`) | generic `PolicyViolation` (`policy="unknown"`), message says **shape unconfirmed** and names the observed status + `x-llm-proxy-*` headers | UNVERIFIED — no known contract by design (#184); federated-guardrail verdicts tracked in #305 |

The Injection Protection (row 3), Regex Prompt Guard (row 7), and Content
Safety (row 8) shapes are now LIVE-captured — Injection Protection on
2026-09-27 against `ddk-injection-protection` (instance 90240972, #669), Regex
Prompt Guard and Azure Content Safety on 2026-09-22 (#253), and Bedrock
Guardrails on 2026-09-24 (#568), the sibling vendor of the same row-8
`…-action: reject` family. Still **uncaptured**: any **unrecognised
content-moderation / federated-guardrail** shape (row 4 — the fall-through).
Rather than guess a type for it, `classify()` surfaces any such unrecognised
refusal **honestly** — a `PolicyViolation` whose message states the shape is
unconfirmed and whose remediation asks the operator to file the observed
status/headers/body so the shape can be typed (#184). This is the last row
above; it is deliberately **not** an `AuthError`, even for a `403`, once the
verified `www-authenticate` auth shape is excluded. The fall-through is a
standing catch-all, not a pending contract: no capture can verify "any
unrecognised shape", so it closes nothing and blocks nothing. A specific
vendor verdict that turns up is captured and typed on its own issue; the
federated guardrails are tracked in #305.

**Budget window emission — two forms, keyed on outcome not status class
(LIVE-VERIFIED).** The gateway signals its token-rate-limit window in two
distinct shapes depending on the response outcome, **not** on the status class:

| Response | Budget signal | Reset unit | Status |
|---|---|---|---|
| `200` success, policy applied | `x-llm-proxy-ratelimit`, one prose sentence | milliseconds | VERIFIED (LIVE) |
| `403` refusal (e.g. PII) | `x-llm-proxy-ratelimit`, one prose sentence | milliseconds | VERIFIED (LIVE) |
| `429` limit exceeded | `x-token-limit` / `x-token-remaining` / `x-token-reset` (item 4 above) | milliseconds | VERIFIED (LIVE) |

On a `200` and on a `403` (with a `llm-token-rate-limit` policy applied) the
window arrives as a **single prose header**, not the numeric trio:

```
x-llm-proxy-ratelimit: Token rate limit: 10000 tokens remaining of 10000 limit. Reset in 56711ms.
```

The reset is in **milliseconds** (`…ms`). The committed `403` PII capture
(`reject.pii-detected.headers.txt`) carries the same header in the same sentence
shape, and the `openai-sdk` API lists `x-llm-proxy-ratelimit` in its CORS
`exposedHeaders`; the existing `responses.success.headers.txt` capture lacks it
only because it predates the policy being applied.

**Distinct from the gateway window: the upstream provider's quota passthrough.**
The `x-ratelimit-limit-tokens` / `x-ratelimit-remaining-tokens` /
`x-ratelimit-reset-tokens` headers on a `200` (and their `-requests` siblings)
are the **upstream provider's** own quota, passed straight through — not the
gateway's budget. Their reset values are Go-style **duration strings** (`0s`,
`12ms`), **not** integer milliseconds, so they must not be parsed with the
`x-token-*` / `ms` rule. They are also not the gateway's request window below,
which uses the **unsuffixed** names `x-ratelimit-limit` / `-remaining` /
`-reset`. The SDK reads them into their own source, below.

**Upstream provider window (LIVE-VERIFIED 2026-10-08, #1025).** Which upstream
sends the passthrough, and in what shape, from the per-upstream route captures
(`tests/fixtures/anypoint/routes/`, #894) and the request-rate-limit captures
(`tests/fixtures/anypoint/request_rate_limit/`, #974):

| Upstream | `x-ratelimit-{limit,remaining}-{requests,tokens}` | `x-ratelimit-reset-{requests,tokens}` | Read as | Status |
|---|---|---|---|---|
| `openai` | integers (`5000` / `4999`; `2000000` / `1999990`) | Go duration with a unit: `12ms`, `24ms`, `0s`, `2ms`, `6ms` | `reset_at` = `observed_at` + the duration | VERIFIED (LIVE) |
| `azureopenai` | integers (`250` / `249`; `250000` / `249987`) | bare `0`, no unit, sent while `remaining < limit`; plus `x-ratelimit-renewalperiod-*: 60` and `x-ratelimit-key` | counts only; `reset_at` stays `None` | VERIFIED (LIVE) (shape); reset meaning UNVERIFIED |
| `bedrockanthropic`, `gemini` | not sent | not sent | window stays unobserved | VERIFIED (LIVE) (absent) |

`Budget.observe()` fills `donkey.budget.upstream.requests` / `.tokens` (each an
`UpstreamWindow`, with `provider` from `x-llm-proxy-llm-provider`). Each
response replaces the whole window. The source never writes the gateway's
token window or `donkey.budget.requests`, and they never write it.
`tests/unit/test_budget_upstream.py` pins that on a capture carrying both. The
reset parser (`core/_budget_headers.parse_go_duration`) takes Go's
`time.ParseDuration` grammar with a unit required. Only `ms` and `s` appear in
the captures, and the other units come from Go's grammar, not a capture.

`Budget.pace()` **does not** guard on this window. It is the provider key's
quota, shared by every consumer of the proxy, not the caller's allowance. It
also depends on the route: a model-based or semantic route can send the next
call to another upstream, or to one that sends no such header. Azure gives no
reset time it states a unit for. Still **UNVERIFIED**: what Azure's bare `0`
means, whether `x-ratelimit-renewalperiod-*` (not read) is in seconds, and the
shape of an upstream-quota `429` passed through the gateway (not captured, so
`classify()` treats it as any other `429`).

**Request window emission (LIVE-VERIFIED 2026-10-07, #974).** The stock
`rate-limiting` policy counts requests per window. With `exposeHeaders: true`
it sends one numeric trio on **every** response, success and refusal alike:

| Response | Request-window signal | Reset unit | Status |
|---|---|---|---|
| `200` success (streaming too) | `x-ratelimit-limit` / `x-ratelimit-remaining` / `x-ratelimit-reset` | milliseconds | VERIFIED (LIVE) |
| `429` limit exceeded | the same trio, `remaining: 0` (item 7 above) | milliseconds | VERIFIED (LIVE) |

`Budget.observe()` fills `donkey.budget.requests` (a `RequestWindow`) from the
trio, and `Budget.pace()` refuses when either window has reached the reserve.
Probed on `ddk-request-rate-limit` (instance 90217907, 3 requests per
`client_id` per 60000 ms, model-based to `azureopenai`/`gpt-5-mini`): three
`200`s with `remaining` `2`/`1`/`0` and a reset counting down with the wall
clock, then `429`s, then `remaining: 2` after the reset. The window is fixed
and wall-clock aligned: the first request does not start it, and two observed
windows ended on the same second-of-minute. Fixtures in
`src/donkey_kit/simulator/_fixtures/anypoint/request_rate_limit/` (the served
`429`) and `tests/fixtures/anypoint/request_rate_limit/` (the `200`s, the
repeat `429`, the post-reset `200`). The probe was a hand-written `httpx`
script, not `scripts/capture_fixture.py`.

Still **UNVERIFIED**:

- **`exposeHeaders: false`.** The policy then sends no `x-ratelimit-*` header,
  so the `429` has no header to key on. That shape is not captured, and
  `classify()` maps it to `TokenBudgetExceeded`, as for any unmarked `429`.
  The body `{"error":"Too Many Requests"}` was seen only with the headers on,
  so it is not used as a discriminator.
- **Semantic-cache hits.** Whether a cache hit counts against the request
  window is not probed. `Budget.observe()` skips a hit for both windows.
- **Other window units and clustering.** Only one 60 s window on one gateway
  replica was probed.

**Simulator budget window (corrected, #353).** Resolved (#354): a live probe
confirms the production proxy **does** carry its budget window on a `200` success
once a `llm-token-rate-limit` policy is applied — as the prose
`x-llm-proxy-ratelimit` header above, **not** the numeric `x-token-*` trio (that
trio appears only on the `429`). The local gateway simulator (`donkey mock`,
BG §1.4) now renders exactly this prose sentence — `Token rate limit: {remaining}
tokens remaining of {limit} limit. Reset in {ms}ms.` — from a monotonically
decreasing counter on its happy-path `200` (and streaming `200`), so the simulator
matches the observed live contract rather than the earlier assumption. The former
synthesised numeric `x-token-*` overlay is removed (#353); it diverged from the
gateway on the exact header names a consumer parses, and `Budget.observe()` (with
the prose parser from #352) now populates identically from a simulated or a live
`200`. Nothing in `core/`/`llm/` depends on the simulator emitting it; only
`simulator/app.py` (`SimulatorConfig`) renders it.

**Model-wallet budget emission (LIVE-VERIFIED 2026-09-30, #301).** A model
wallet's budget is a **separate mechanism** from the token window above. The
platform auto-attaches two policies to every matching model proxy —
`mw-find-key-policy` (the wallet objects, verbatim) and
`mw-token-rate-limit-policy` — and neither is the `llm-token-rate-limit` policy
that emits the `x-token-*` trio or the prose `x-llm-proxy-ratelimit`. Probed by
driving `ddk-model-wallet` (2000 tokens/day on `openai:gpt-5-mini`) on instance
90442484 to refusal: 45 consecutive `200`s, then `429`s. Fixtures in
`tests/fixtures/anypoint/model_wallet/` (`probe.exhaustion-run.json`,
`responses.exhaustion-run.{first,last}.headers.txt`,
`reject.wallet-exhausted.*`, `mw-policies.json`); pinned by
`test_model_wallet_contract.py`. A Spend (USD) budget was probed on 2026-11-29
(#704) with a temporary wallet holding one `cost` line ($0.001/day on
`openai:gpt-5-mini`), driven to refusal on the same instance and then deleted
(`*.cost*`, `wallet.create.spend-resource.400.json`).

| Item | Where used | Status | Verified value | Date | Source |
|---|---|---|---|---|---|
| Wallet state in-band on a `200` | `core/budget.py` (not consumed — nothing to consume) | VERIFIED (LIVE) | **negative** — the only wallet header is `x-model-wallet-selected: <wallet clientId>`. No limit / remaining / spent value, no currency, and neither the `x-token-*` trio nor `x-llm-proxy-ratelimit`. The header set was identical on all 45 `200`s. So like the token window (upstream gap #248), wallet state is not queryable in-band either; a wallet's first observable signal is its refusal. | 2026-09-30 | `probe.exhaustion-run.json`, `responses.exhaustion-run.{first,last}.headers.txt` |
| Spend denomination | — (#315) | VERIFIED (LIVE) | Chosen **per budget**: `resource: tokens` or **`cost`** in the omni `model-wallet` API (UI "Metric": Tokens / Spend (USD)); the docs name USD as the only currency. `resource: spend` is refused with `400` `invalid_limit: limits[0].resource must be one of cost, tokens` (#704). Both metrics materialise as `tokenRateLimits[] {limit, timeWindow: day\|week\|month, provider, model}` in `mw-find-key-policy`; a `cost` line adds **`costLimit`** (the USD value sent) and sets `limit` to that value at the model's input price (`0.001` USD → `limit: 4000` at `0.25`/1M). There is no separate cost-limit list. A cost budget is **enforced in money**: a $0.001/day line on `openai:gpt-5-mini` refused after 632 tokens (far below its `limit`), at the first call after the answered calls cost more than $0.001 at the listed input and output rates. **Nothing on the wire reports spend** for either metric. The only money signal is the per-model **rate** (`x-llm-proxy-input-tokens-cost-per-1m` / `-output-tokens-cost-per-1m`), which is a price, not a running total. This agrees with the #315 constraint: the SDK must not compute cost locally. The cost refusal is the tokens refusal on the wire, wallet name aside (next rows), so a caller **cannot tell** which kind of budget ran out. | 2026-09-30; cost 2026-11-29 | `mw-policies.json`; `wallet.create.spend-resource.400.json`, `wallet.cost.definition.json`, `mw-find-key-policy.cost.json`, `probe.cost-run.json` (#704) |
| Claim dimensions a wallet keys on | — (#315) | VERIFIED (LIVE) | No fixed dimension set. `predicates[]` are `{type: "jwtClaim", claim: <any claim key>, values: [...]}`, AND-ed, and `jwtClaim` is the only `type` observed. "Employee", "user", "team" and "cost centre" are whatever claims the IdP emits (DDK: `group`, `client_id`). When several wallets match, the highest `priority` wins. | 2026-09-30 | `mw-policies.json`, `wallet.definition.json` |
| Pre-refusal threshold warning | — (#315) | VERIFIED (LIVE) | **negative** — no warning on the wire. The header keys on the last `200` before the refusal match the first `200` exactly, and neither `mw-` policy config has a threshold / alert setting. The roadmap's "Budget Alerts for Model Wallets" is not an in-band signal today. Budgets are approximate: this run was refused only after 3403 response `total_tokens` against the 2000 limit. | 2026-09-30 | `probe.exhaustion-run.json`, `mw-policies.json` |
| Wallet-exhaustion refusal | `core/wallet.py` `WalletExhausted` (a `TokenBudgetExceeded` subtype), matched in `core/errors.classify()` (#315) | VERIFIED (LIVE) | `429`, body `{"error":"token rate limit exceeded"}` served as **`content-type: text/plain`**, **`retry-after: 86400`** (seconds; identical on two refusals 1 s apart, i.e. equal to the `day` window length — whether it counts down to the actual reset is unconfirmed), `x-model-wallet-selected`, and the routing headers. There are **no** `x-token-*` headers. **Distinguishable** from the token-window `429` (item 4 above: empty body, the `x-token-*` trio, no `retry-after`) by `x-model-wallet-selected` plus the missing `x-token-*` headers. `classify()` returns `WalletExhausted(retry_after=86400.0, wallet="ddk-model-wallet")` (#315): a 429 with `x-model-wallet-selected`, no `x-token-limit` and no `x-ratelimit-limit`. It is a `TokenBudgetExceeded`, so existing handlers still catch it, and it makes no claim about the unit. A **cost** budget's refusal (#704) is the same: `429`, the same body bytes, `text/plain`, `retry-after: 86400`, no `x-token-*`, only `x-model-wallet-selected` naming the wallet, so tokens and spend do look the same on the wire, and `classify()` returns the same `WalletExhausted`. `Budget.observe()` makes no change. The upstream is not called. If a fallback route exists, the proxy reroutes instead of refusing (doc). | 2026-09-30; cost 2026-11-29 | `reject.wallet-exhausted.{headers.txt,body.json}` (correlation id `00000000-0000-4000-8000-fec05f757155`); `reject.wallet-cost-exhausted.{headers.txt,body.json}` (#704) |

| Policy | Exchange asset (verified) | Status | Rejection shape | Date | Source |
|---|---|---|---|---|---|
| client-id-enforcement | `client-id-enforcement` `1.3.3` | VERIFIED (LIVE) | `401` + `www-authenticate: Client-ID-Enforcement`, `{"error":"Client ID is not present"}` | 2026-08-28 | live probe |
| model-based-routing / upstream | `model-based-routing` `1.0.3` | VERIFIED (LIVE) | passthrough of provider error (OpenAI `400 model_not_found` object) | 2026-08-28 | live probe |
| model-based-routing, bare model name, more than one provider | applied to `ddk-multi-route-fallback`, `ddk-azure-openai-model-routing` | VERIFIED (LIVE) | gateway's own `400`, flat-string `{"error":"Failed to parse model from request: Model '…' is not in the known unique model map and multiple providers are configured. Use 'provider/model' format."}`, no `x-llm-proxy-*` headers, upstream not called → `ModelNotRoutable` (item 6 above) | 2026-10-01 | live probe (#825) |
| model-based-routing, no model where the ingress expects one | native Gemini ingress sent an OpenAI body; OpenAI ingress (single- and multi-provider) sent no `model` | VERIFIED (LIVE) | gateway's own `400`, flat-string `{"error":"Failed to parse model from request: Missing 'model' field in request"}`, no `x-llm-proxy-*` headers, upstream not called → `ModelNotRoutable` with `.model` `None` (item 6 above) | 2026-11-02 | live probe on model-based-routing 1.0.5 / impl 1.0.9 (#1547) |
| model-based-routing, `provider/` prefix with no route and no fallback | OpenAI ingress sent `mistral/…`; native Anthropic ingress sent `openai/…` | VERIFIED (LIVE) | gateway's own `400`, flat-string `{"error":"Provider validation failed: Unsupported provider '…'. No fallback configuration."}`, no `x-llm-proxy-*` headers, upstream not called → `ModelNotRoutable` with `.provider` (item 6 above) | 2026-11-14 | live probe on model-based-routing impl 1.0.9 and 1.0.10 (#1740) |
| LLM proxy core | `llm-proxy-core` `1.0.5` | applied VERIFIED (LIVE) | on `openai-sdk`; rejection body not yet triggered | 2026-08-28 | `policy:list` |
| Request rate limiting | `rate-limiting` `1.5.1` (impl `rate-limiting-flex` `1.2.2`), `exposeHeaders: true` | VERIFIED (LIVE) | `429`, body `{"error":"Too Many Requests"}`, the unsuffixed `x-ratelimit-limit`/`-remaining`/`-reset`(ms) trio, no `retry-after`, no `x-token-*`; the same trio on every `200` → `RequestRateLimitExceeded` (item 7 above). See "Request window emission" above. | 2026-10-07 | live probe, `ddk-request-rate-limit` instance 90217907 (#974) |
| Token rate limiting | interface `llm-token-rate-limit` `1.0.2` (impl `-policy-flex` `1.0.4`) | VERIFIED (LIVE) | Two emission forms: `429` limit-exceeded → **empty body**, numeric trio `x-token-limit`/`x-token-remaining`/`x-token-reset`(ms), no `retry-after`; `200`/`403` under the same policy → the window as prose in a single `x-llm-proxy-ratelimit` header (ms reset). See "Budget window emission" above. | 2026-08-28; re-confirmed 2026-10-07 | applied + live probe; re-probe on `ddk-token-rate-limit` (instance 90430203, #253) |
| PII detection | interface `llm-pii-detection-policy` `1.0.0` (impl `-flex` `1.0.2`) | VERIFIED (LIVE) | `403`, nested `{"error":{message,type:"pii_detected"}}`, no `www-authenticate` | 2026-08-28; re-confirmed 2026-10-07 | applied + live probe; raw header dump on `ddk-pii-masking` (instance 90238990, #253) |
| Regex Prompt Guard | `regex-prompt-guard-policy` `1.0.0` | VERIFIED (LIVE) | `403`, flat-string `error` + top-level `matched_patterns` list; body matched the committed fixture byte-for-byte | 2026-09-22 | live probe, `ddk-injection-guard` instance 90499304 |
| Azure Content Safety | `azure-content-safety-policy` `1.0.0` | VERIFIED (LIVE) | `403`, `x-llm-proxy-azure-content-safety-action: reject` + `-phase` + `-reason` headers; body `{"error":…,"categories":[…]}` (categories prompt-dependent, e.g. `severity_hate,severity_violence`, `prompt_shield`) | 2026-09-22 | live probe, `ddk-azure-content-safety` instance 90284142 (private-space gateway) |
| Google Model Armor Guardrails | `google-model-armor-guardrails-policy` `1.0.0` (OpenAI ingress, Gemini upstream); `1.1.0` is published (Exchange 2026-12-17, adds `authMode: Metadata Server`) and its `403` contract is unchanged per policy source (`microgateway-hybrid-policies`@`cb56fdbe`), but the evidence below is on `1.0.0` | VERIFIED (LIVE) | `403`, `x-llm-proxy-model-armor-action: reject` + `-phase` (`request`/`response`) + `-reason` headers; body `{"error":"Content blocked by Google Model Armor","categories":[…]}` (the template's matched filters, e.g. `pi_and_jailbreak`, `rai_dangerous`, `malicious_uri`). A response-phase `403` keeps the upstream's headers (`x-gemini-*`). `allow` on every moderated success; `skip_detection` rides on `allow`. Streamed responses through the Gemini transcoder are not scanned (policy gap), so a streamed call sees only the request-phase `403` | 2026-10-19 | live probe, `ddk-google-model-armor` instance 90437387 (shared-omni-gateway) |
| CrowdStrike AIDR Guardrails | `crowdstrike-aidr-guardrails-policy` `1.0.0` (OpenAI Chat Completions traffic only) | VERIFIED (POLICY SOURCE). Typed by `classify()` as `ContentSafetyBlocked(provider="crowdstrike-aidr")` under ADR 0016 (#1429); the live capture is still open (#1184) | `403`, `content-type: application/json` + `x-llm-proxy-crowdstrike-aidr-action: reject` + `-phase` (`request`/`response`) + `-reason` (triggered detectors, comma-joined: `malicious_prompt`, `pii`, `secrets`, `topic`, `language`, `access_rule`, …; omitted when none) headers; body `{"detectors":[…],"error":"Content blocked by CrowdStrike Falcon AIDR","message":"<AIDR summary>"}`. A streamed response is buffered and a block comes back as the same JSON `403`. `allow` / `transform` (redacted content forwarded) on a success. Fail-closed `503` `{"error":"CrowdStrike Falcon AIDR service unavailable"}` with `action: reject` and a cause reason (`auth_failed`, `rate_limited`, `timeout`, `indeterminate`, …) → `UpstreamModelError` | 2026-10-20 | `crowdstrike-aidr-guardrails-policy` 1.0.0 source (headers, body) + the public policy page, v1.14.0 (status codes); fixture `rejections/reject.content-safety-crowdstrike-aidr.*` is derived from that source, not captured. No proxy: it needs a CrowdStrike AIDR for Agents subscription (#1176) |
| LLM Gateway v2 Prompt Guard | `llm-v2-in-prompt-guard-policy` `1.0.0` with `llm-v2-in-model-policy` `1.1.0` (Exchange 2026-12-17; OpenAI, Anthropic and Gemini renderings) | VERIFIED (LIVE). Typed by `classify()` as `PromptInjectionBlocked(policy="llm-v2-prompt-guard")` (#2382, ADR 0016 from policy source; live capture #2383 agreed with it, so `classify()` did not change) | `403`, `content-type: application/json`, `server: Anypoint Flex Gateway`; **no header identifies the policy**, so an Anthropic or Gemini block is told from any other permission error only by the exact fixed message. Regex and classification blocks are byte-identical. OpenAI (80 bytes): `{"code":"prompt_blocked","error":"The request was blocked by a content policy."}`; Anthropic (109): `{"error":{"message":"The request was blocked by a content policy.","type":"permission_error"},"type":"error"}`; Gemini (108): `{"error":{"code":403,"message":"The request was blocked by a content policy.","status":"PERMISSION_DENIED"}}`. Keys arrive alphabetically ordered (the policy-source reading had the OpenAI keys the other way round). The message never names the matched rule, category or pattern. Fail-closed `503`: OpenAI (96) `{"code":"guard_unavailable","error":"The request could not be evaluated by the content policy."}`; Anthropic (115) `api_error`; Gemini (115) `{"error":{"code":503,…,"status":"UNAVAILABLE"}}`. A rule naming a classifier that is not configured answers `503` with **no** `x-should-retry`; a classifier that is configured but unreachable answers `503` with `x-should-retry: false`, in all three formats → `UpstreamModelError`. A `passthrough` match leaves the guard silent: the OpenAI `200` is an ordinary completion with nothing to show the rule matched. Anthropic and Gemini requests clear the guard but 404 with an empty body from the OpenAI upstream (no transcoder on that proxy), so the `200` for those two formats is **not** captured. Classification is model-judged, so whether a given prompt trips it is not deterministic | 2026-12-23 | Live capture, `deployed llm-v2-in-prompt-guard-policy 1.0.0` and `deployed llm-v2-in-model-policy 1.1.0` on `ddk-prompt-guard-v2` (instance 90257814, `shared-omni-gateway`; classifier loopback `ddk-prompt-guard-v2-classifier`, instance 90322957): one regex `block`, one classification `block`, one `passthrough` rule; the recipe is `docs/v2-inbound-chain.md` in `donkey-development-kit-provisioning` (PR #235). Fixture `rejections/reject.llm-v2-prompt-guard.*` is the live OpenAI body. The policy source (`microgateway-hybrid-policies`@`cb56fdbe`) predicted every captured status, body and the `x-should-retry` rule |
| Agent Kill Switch | applied to `ddk-agent-kill-switch` | VERIFIED (LIVE) | `403`, nested `{"error":{code:"agent_killed",message}}` — no `type`, no `www-authenticate`, no reason field (#314). Discriminator: nested `error.code == "agent_killed"` → `AgentKilled` | 2026-09-29 | live probe, `ddk-agent-kill-switch` instance 90692555 (shared-omni-gateway), quarantined agent `act.sub=21206128`, correlation id `00000000-0000-4000-8000-ede8f2783ba7` (#694) |
| OAuth2 OBO Credential Injection, CIBA pending | `credential-injection-oauth2-obo` `1.1.3` (`cibaEnabled: true`), on instance 90758734 | VERIFIED (LIVE) | `401`, flat-string `{"error":"authorization_pending","error_description":…}`, `retry-after: 5` (`8` after `slow_down`), no `www-authenticate`. Discriminator: `401` + body `error == "authorization_pending"` → `GatewayApprovalPending` (#1320). An unanswered request past `expires_in` (about 124s observed) stays `401` pending: the policy starts a new flow and the client never sees an expiry | 2026-10-28 | live probe, A2A `message/send`, `trusted-agent-id-core-banking-agent` (Cumulus Bank, `agent-network-ingress-gw`); provisioning #96 |
| OAuth2 OBO Credential Injection, CIBA denied | same | VERIFIED (LIVE) | `403`, flat-string `{"error":"access_denied","error_description":"The downstream user denied the CIBA authorization request."}`, no `www-authenticate`. Discriminator: `403` + body `error == "access_denied"` → `GatewayApprovalDenied` (#1320). On `1.1.3` the denial is cached per `login_hint` for up to an hour, even across fresh tokens and new `contextId`s | 2026-10-28 | same probe |
| OAuth2 OBO Credential Injection, CIBA initiation failure | `credential-injection-oauth2-obo` `1.1.3`, on the dedicated `ddk-langgraph-mcp-ciba` instance (90256061) with `cibaEndpoint` pointed at a path that does not exist | VERIFIED (LIVE) | `502`, `content-type: application/json`, `{"error":"ciba_initiation_failed","error_description":"Failed to initiate CIBA backchannel authorization."}`, on an MCP `tools/call`. Falls through to `UpstreamModelError` like any `5xx` | 2026-10-29 | live probe, provisioning #113 (PR #115); the endpoint was restored afterwards |
| Model wallet budget | `mw-find-key-policy` `1.0.3` + `mw-token-rate-limit-policy` `1.0.0`, auto-attached, not applied by hand | VERIFIED (LIVE) | `429`, flat-string `{"error":"token rate limit exceeded"}` (`text/plain`), `retry-after: 86400`, `x-model-wallet-selected`; no `x-token-*`. The same for a tokens and a cost budget. See "Model-wallet budget emission" above. | 2026-09-30; cost 2026-11-29 | live probe, `ddk-model-wallet` instance 90442484 (#301); temporary cost wallet on the same instance (#704) |

**Apply note (verified):** these LLM policies apply against the schema-bearing
**interface** asset id/version (`llm-token-rate-limit` `1.0.2`,
`llm-pii-detection-policy` `1.0.0`) — NOT the `-policy-flex` impl asset, which
errors `Policy Template is missing required files: [schema]`. Config property
names (from `api-mgr:policy:describe <interface> --policyVersion <v> -o json`,
`configuration[]`): token-rate-limit = `maximumTokens` (int≥1),
`timePeriodInMilliseconds` (int≥1000), `keySelector` (DW expr, e.g.
`#[attributes.headers['client_id']]`); PII = `entities` (enum: `Email`,
`US SSN`, `Credit Card`, `Phone Number`), `customPatterns` (`{name,pattern}[]`),
`action` (enum: `Reject`, `Log`, `Log and mask`; default `Log` — only `Reject`
blocks). Both were applied to `90648222` for capture, then removed.

### A2A instance policy captures (#1393)

The shared `core/jsonrpc_refusals.jsonrpc_refusal` matcher (#1385, BG §2.2)
types the captured HTTP 403 Azure reject headers as `ContentSafetyBlocked`
(#1394), including its provider and header-derived categories. HTTP `classify`
also types the captured bare 429 as `TokenBudgetExceeded` with a 60-second reset;
captured fail-closed 503 responses remain `UpstreamModelError`, never
`GatewayUnavailable` (which requires no HTTP response). Generic JSON-RPC
codes and ErrorInfo FORBIDDEN / INVALID_PARAMS reasons remain ambiguous; raw
diagnostics are not used to infer PII/schema types. No verification status or
guard is changed by this classification. PII/schema captures remain safe
`ToolInvocationError`s through HTTP `classify` and return `None` from the explicit
RPC helper; structured identity is an upstream gap (#1401). Bedrock content-block
typing remains gated on its missing capture. `A2AFacade.send` / `stream` (#1395)
apply this classification offline; framework `AgentHandle.as_tool()` binding
remains planned. `donkey dev` (#1397, #1601) defaults to protocol `1.0` and
replays selected method-specific v1 Azure block, PII and token-rate refusals.
Protocol `0.3.0` replays existing v0.3 PII/rate `message/send` captures only,
not all rows below. This adds no new captures or live verification. #1398 keeps raw
RPC diagnostics out of rendered exceptions and DDK spans; original responses
remain sensitive. The developer inventory is `governance/gateway-policies/a2a.mdx` (#1400).

The table records response-shape facts, not a claim that every policy is typed
or simulated. Classification contracts are pinned in
`test_a2a_policy_refusals.py`. Captured 2026-11-02 on `ddk-langgraph-agent`, instance
`90518709`, Sandbox, managed `shared-omni-gateway` **1.14.4**. Test-only fixture
pairs, selected quality headers and exact triggers:
`python/tests/fixtures/anypoint/a2a_policies/README.md`.
Each temporary policy was removed and the original policy chain restored;
Quality Evaluation was later intentionally retained on the existing instance.

| Policy | Status | Verified response shape | Date | Source |
|---|---|---|---|---|
| A2A v0.3 PII Detector, `a-two-a-pii-detector` 1.0.2 | VERIFIED (LIVE) | `message/send`, synthetic email, `Reject`: HTTP 403, JSON-RPC `-32602`, `Invalid params`; `error.data` is a string prefixed `Request contains PII data: ` carrying a JSON findings list (`pii_type`, **raw synthetic `value`**, `start`, `end`), not v1 `ErrorInfo`. No `www-authenticate`. Safe generic classification with diagnostics withheld (#1394/#1398), not PII-specific typing | 2026-11-02 | instance 90518709, gateway 1.14.4; `a2a_policies/v03-pii-send.*` |
| A2A v0.3 Schema Validation, `a-two-a-schema-validation` 1.0.2 | VERIFIED (LIVE) | Missing `parts`: HTTP 400 / `-32602`; unknown method: HTTP **400** / `-32601`; malformed JSON: HTTP 400 / `-32700` with response ID **1**. `error.data` is a string describing the schema error, not an `ErrorInfo` list | 2026-11-02 | same instance/gateway; `a2a_policies/v03-schema-{params,method,parse}.*` |
| A2A v0.3 Token Based Rate Limit, `a-two-a-token-rate-limit` 1.0.1 | VERIFIED (LIVE) | Request exceeds a one-token window: bare HTTP 429, empty body, `x-token-limit: 1`, `x-token-remaining: 1`, `x-token-reset: 60000` (ms), no `retry-after`. Positive remaining does not imply the request fits the window | 2026-11-02 | same instance/gateway; `a2a_policies/v03-rate-send.headers.txt` |
| A2A v0.3 accepted-call rate headers, `a-two-a-token-rate-limit` 1.0.1 | VERIFIED (LIVE) | `message/send`, synthetic `Reply with PONG.`: HTTP 200 agent message; selected `x-token-limit: 1000`, `x-token-remaining: 995`, `x-token-reset: 55454` (ms). One observed window, not deterministic accounting, streaming, accepted v1 headers or SDK A2A budget updates. Body and unrelated headers intentionally omitted | 2026-11-04 | LangGraph instance 90518709; temporary policy 9739904, 1000-token/60000ms window; `a2a_policies/v03-rate-accepted-send.headers.txt`. Rate policy removed, original credential/quality policy records compared equal and instance redeployed |
| A2A v1 PII Detector, `a2a-v1-pii-detector` 1.0.0 | VERIFIED (LIVE) | `SendMessage` and `SendStreamingMessage`, synthetic email, `Reject`: HTTP 403 / `-32600`, response ID string `"1393"` for numeric request ID 1393. `error.data` is an `ErrorInfo` list with `domain: a2a-protocol.org`, `reason: FORBIDDEN`. Both `error.message` and `metadata.detail` echo raw synthetic findings; neither is safe to log. No `www-authenticate` | 2026-11-02 | temporary v1 instance 90574533, gateway 1.14.4; `a2a_policies/v1-pii-{send,stream}.*` |
| A2A v1 Schema Validation, `a-two-a-v1-schema-validation` 1.0.1 | VERIFIED (LIVE) | Missing `messageId`: 400 / `-32602` / `INVALID_PARAMS`; unknown method: **404** / `-32601` / `METHOD_NOT_FOUND`; malformed JSON: 400 / `-32700` / `PARSE_ERROR`. All carry `ErrorInfo` (`type.googleapis.com/google.rpc.ErrorInfo`, domain above), diagnostic in `metadata.detail`. IDs are string `"1393"` for params/method, **null** for parse | 2026-11-02 | same temporary instance/gateway; `a2a_policies/v1-schema-{params,method,parse}.*` |
| A2A v1 Token Based Rate Limit, `a-two-a-v1-token-rate-limit` 1.0.1 | VERIFIED (LIVE) | Oversized `SendMessage` and `SendStreamingMessage`: bare 429, empty body, `x-token-limit: 1`, `x-token-remaining: 1`, `x-token-reset: 60000` (ms), no `retry-after`. These are refusals before upstream/SSE, not accepted-call headers | 2026-11-02 | same temporary instance/gateway; `a2a_policies/v1-rate-{send,stream}.headers.txt` |
| A2A v1 accepted-call rate headers, `a-two-a-v1-token-rate-limit` 1.0.1 | VERIFIED (LIVE) | `SendMessage`, synthetic `Reply with PONG.`: HTTP 200 v1 `result.message`, `ROLE_AGENT`, text `PONG`; selected `x-token-limit: 1000`, `x-token-remaining: 995`, `x-token-reset: 56893` (ms). One observed window, not deterministic accounting, streaming, SDK facade success or SDK A2A budget updates. Body and unrelated headers deliberately omitted | 2026-11-05 | Isolated instance 90291213, `ddk-capture1393v1-rate-agent` 1.0.0, shared gateway; rate policy 9746203 (1000-token/60000ms window), outbound credential 9746204; `a2a_policies/v1-rate-accepted-send.headers.txt`. Instance deleted, asset hard-deleted, GETs confirmed 404 and original LangGraph policy records compared equal. Prior attempt 90247315 disconnected before an HTTP response and was fully cleaned up |
| A2A v1 capture registration prerequisite | VERIFIED (LIVE) | Shipping Exchange CLI published a separate `agent` with metadata/property protocol `a2a_v1` and classifier `a2a-v1-card`; API Manager accepted `endpoint.type: a2a_v1`, deployment and all three v1 policies above. The old `a2a` instance rejects v1 attachment with `PolicyValidationError`. New instance deleted and asset version hard-deleted; old instance/policy unchanged. Does not verify SDK publication/expose or dual-card publication | 2026-11-02 | #1393 receipts, temporary `ddk-capture1393v1-agent` 1.0.0; response fixture provenance above |
| A2A v1 Azure Content Guardrails, `a2a-v1-azure-guardrails` 0.1.0 | VERIFIED (LIVE) | Both send methods: request-phase Prompt Shield block 403 / `-32600` / `FORBIDDEN`, detail `prompt_shield`; synthetic invalid key, fail-closed 503 / `-32603` / `UNAVAILABLE`, detail `service_unavailable`. `x-flex-azure-guardrails-{action,phase,reason}`: `reject`, `request`, corresponding reason. `ErrorInfo` domain above, response ID string `"1393"`, not the docs' null. No `www-authenticate`; no successful SSE or response moderation claim | 2026-11-02 | temporary instance 90202984, private-space gateway 1.14.4; `a2a_policies/v1-azure-{block,unavailable}-{send,stream}.*`; instance deleted, asset hard-deleted |
| A2A v1 Bedrock Guardrails fail-closed, `a2a-v1-bedrock-guardrails` 1.0.0 | VERIFIED (LIVE) | Both send methods, deliberately nonexistent guardrail version: 503 / `-32603` / `UNAVAILABLE`, `ErrorInfo` detail `Amazon Bedrock Guardrails service unavailable`. `x-flex-bedrock-guardrails-{action,phase,reason}`: `reject`, `request`, `service_unavailable`; response ID string `"1393"`, no `www-authenticate`. Configured version 1 also failed; direct AWS check reports guardrail ID/version does not exist. This is not a content-block verdict | 2026-11-02 | temporary instance 90020015, shared gateway 1.14.4; `a2a_policies/v1-bedrock-unavailable-{send,stream}.*`; instance deleted, asset hard-deleted |
| A2A v0.3 In-Task Authorization Code challenge, `intask-authorization-code-policy` 1.0.1 | VERIFIED (LIVE) | Missing secondary token, `message/send` and `message/stream`: HTTP 200 JSON task, `status.state: auth-required`, message data `authChallenge` with configured OAuth metadata, scopes list and `audience`. Numeric request ID 1393 becomes string `"1393"`; new task/context UUIDs despite supplied params IDs, internally consistent message references. No `www-authenticate`, no SSE. Synthetic OAuth metadata only; no OAuth completion, token forwarding/removal, caching or 401 claim | 2026-11-02 | isolated v0.3 instance 90644105, outbound policy 9713117, shared gateway 1.14.4; `a2a_policies/v03-auth-challenge-{send,stream}.*`; instance deleted, asset hard-deleted, original chain unchanged |
| A2A Quality Evaluation, `a2a-quality-evaluation-policy` 1.0.0 | VERIFIED (LIVE) | v0.3 `message/send`, synthetic `Reply with PONG.`: HTTP 200 JSON agent reply `PONG`; selected response headers `x-quality-evaluation: yes`, `x-quality-score: 3`, `x-quality-status: completed`, `x-quality-explanation` describing fulfillment of the request. Header-only fixture deliberately omits body/model metadata and signed reporting URLs. One evaluated response, not a score-range, failure, v1 or streaming claim; #1399 records these headers on outbound spans with offline tests, not a live facade round-trip | 2026-11-02 | existing LangGraph instance 90518709, inbound policy 9714700, shared gateway 1.14.4; `a2a_policies/v03-quality-send.headers.txt`; evaluator OpenAI base URL, gpt-4o-mini, 10000ms; outbound credential injection unchanged, quality policy intentionally retained |
| A2A v0.3 Quality Evaluation pending headers, `a2a-quality-evaluation-policy` 1.0.0 | VERIFIED (LIVE) | One `message/send`, numeric request ID 1393, synthetic `Reply with PONG.` under deliberately invalid synthetic evaluator-key configuration: HTTP 200 JSON agent message containing `PONG`, not a completed task. Only `x-quality-status: pending`; no score, evaluation or explanation headers. Selected-header fixture omits body and unrelated headers, including signed reporting URLs. No internal evaluator cause or failure semantics inferred from `pending`; no v1, SSE or live SDK facade success claim | 2026-11-05 | Isolated `a2a` instance 90812567, `ddk-capture1393v03-quality-failure-agent` 1.0.0, shared gateway; quality policy 9748586 (OpenAI base URL, gpt-4o-mini, 10000ms), outbound credential 9748587; `a2a_policies/v03-quality-pending-send.headers.txt`. One attempt, no retries, 90-second propagation wait/deadline. Instance deleted, asset hard-deleted, independent GETs 404; baseline LangGraph 90518709, upstreams and full records 9682382/9714700 unchanged |
| A2A v1 Bedrock content block, `a2a-v1-bedrock-guardrails` 1.0.0 | VERIFIED (LIVE) | 2026-11-06, synthetic investment-advice prompt, guardrail `6q7y92mbhqzj` v1 (us-west-2, dedicated ApplyGuardrail credentials), `moderateRequest: true`, `failOpen: false`. Both `SendMessage` and `SendStreamingMessage`: HTTP 403 / `-32600` / `FORBIDDEN`, `ErrorInfo` detail `Request blocked by Amazon Bedrock Guardrails: content_filter,denied_topic`; `x-flex-bedrock-guardrails-{action,phase,reason}`: `reject`, `request`, `content_filter,denied_topic`; response ID string `"1393"`, no `www-authenticate`. The stream request is refused before any stream starts. `classify`/`jsonrpc_refusal` type it `ContentSafetyBlocked` (`provider="bedrock-guardrails"`, #1630). `moderateResponse` and benign pass-through not exercised | 2026-11-06 | temporary instance 90094131, shared gateway 1.14.4; `a2a_policies/v1-bedrock-block-{send,stream}.*`; instance deleted, asset hard-deleted, original policy chain unchanged | #1393 |
| A2A v0.3 In-Task Authorization Code, authentication failure (`401`) | UNVERIFIED (accepted boundary) | Two bounded 2026-11-06 probes, one `message/send` each, with the same synthetic Okta-example OAuth metadata and a synthetic invalid `parts[].data.auth_credentials.accessToken`. Without upstream credential injection the hosted agent itself returned `401` (`{"detail":"Authentication required"}`, Heroku headers, no `www-authenticate`): not a policy response. With the `X-DDK-Access-Key` injection attached the request reached the agent and returned HTTP 200 with a normal agent message, so no policy-generated `401` or `auth-required` task was observed for an unvalidatable token. The documented `401` is not reproduced; a real issuer is needed and is out of scope. No fixture: the 200 body echoes upstream internals. Instances and assets deleted (independent 404s); LangGraph chain unchanged | — | #1393 |
| A2A v1 to v0.3 Transcoder, unsupported-method codes, `a-two-a-v1-to-v03-transcoder` 1.0.0 | VERIFIED (LIVE) | 2026-11-06, temporary `a2a_v1` instance, one request each: `ListTasks` HTTP `400` / `-32004` / `UNSUPPORTED_OPERATION`; `CreateTaskPushNotificationConfig` HTTP `400` / `-32003` / `PUSH_NOTIFICATION_NOT_SUPPORTED`; both `google.rpc.ErrorInfo`, string ID `"1393"`. Matches the policy source; the docs' `-32601` for `ListTasks` was **not** observed. Supported-method transcoding and SSE not exercised. Instance and asset deleted (independent 404s); LangGraph chain unchanged | `v1-transcoder-{list-tasks,push-config}` | #1393 |
| A2A v1 Prompt Decorator, `a2a-v1-prompt-decorator` 1.0.0 | VERIFIED (LIVE) | 2026-11-06, `SendMessage` (`A2A-Version: 1.0`) with `Reply with PONG.` and one `textDecorators` entry `#['DDK-1393 decorator marker']`: HTTP 200, agent text `PONG`. The user message the upstream LLM received (echoed in the hosted agent's reply metadata) was `DDK-1393 decorator marker\nReply with PONG.`: the decorator text is **prepended** to the original text with a newline. One text decorator, one JSON-RPC `SendMessage`; `fileDecorators`, `condition`, `SendStreamingMessage` and HTTP+JSON/gRPC not exercised. Fixture keeps only the sent request, the response status/text and the observed user message (the raw reply carries gateway headers and upstream internals). Catalog lists 1.0.0 and 0.1.0; the definition in the policy source says 1.0.1, which the API rejected as a non-existent asset | 2026-11-06 | temporary attach on the existing `ddk-adk-agent` (instance 90709221, shared gateway 1.14.4), Message Logging 2.1.0 `#[payload]` attached alongside (accepted on `a2a_v1`; log output not read); `a2a_policies/v1-decorator-send.selected.json`. Both policies removed, instance redeployed, policies and upstreams equal to the pre-run baseline | #1393 |
| Successful live SSE through the gateway (`SendStreamingMessage` / `message/stream`) | UNVERIFIED (accepted boundary) | The hosted LangGraph card advertises `streaming: false`, so an accepted stream cannot be captured against it. Refusals before the stream are captured live (v1 PII, schema, rate, Azure, Bedrock fail-closed); successful streaming is OFFLINE-VERIFIED only (`tests/conformance/test_a2a_outbound.py`). Not worth a streaming agent for this epic | 2026-11-06 | #1383 scope decision |
| Successful governed facade send on the v0.3 transport (`CompatJsonRpcTransport`) | UNVERIFIED (accepted boundary) | The facade picks the first supported JSON-RPC interface from the served card (`a2a/client.py`). Every live card seen lists `1.0` first: the hosted LangGraph card advertised `1.0` then `0.3.0` from 2026-11-05 (provisioning #129) and `1.0` only after a 2026-11-06 hosted-agent redeploy, and the v1 Agent Card policy keeps that order. A live facade send therefore selects the v1 `JsonRpcTransport`; reaching `CompatJsonRpcTransport` would need a v0.3-only card from the hosted agent, not worth it for this epic. The v0.3 transport is OFFLINE-VERIFIED (`tests/conformance/test_a2a_outbound.py`); v0.3 wire shapes are captured live by direct calls (PII, quality, auth challenge) | 2026-11-06 | #1383 scope decision |
| A2A v1 In-Task Authorization Code; v1 Quality Evaluation | UNSUPPORTED (accepted boundary) | Omni Gateway 1.14 docs limit both policies to A2A v0.3.0 ([quality](https://docs.mulesoft.com/gateway/latest/policies-included-a2a-quality-evaluation), [authorization code](https://docs.mulesoft.com/gateway/latest/policies-outbound-a2a-intask-authorization-code)). A v1 `SendMessage` through the Quality policy returned HTTP 200 with no `x-quality-*` headers (2026-11-05); the policy source (`microgateway-hybrid-policies` 30b20d28) imports the v0.3 constants and bypasses methods other than `message/send` / `tasks/get`, which is the likely cause but not a proven live root cause. DDK does not convert a v1 challenge or expect v1 quality headers | 2026-11-05 | probe receipt on #1393; docs; policy source |
| Response-phase guardrails; evaluator failure taxonomy and internal causes; OAuth completion, token forwarding/removal and caching | UNVERIFIED (out of scope) | Excluded from #1383 by maintainer decision (2026-11-05 audit). `x-quality-status: pending` above is the only evaluator-failure observation and implies no cause | — | #1383 audit |

Agent Card rewrite (#1393), **VERIFIED (LIVE), 2026-11-05**: isolated `a2a_v1`
instance `90386415`, shared gateway 1.14.4, definition `a-two-a-v1-agent-card`
1.0.1 / implementation `a-two-a-v1-agent-card-flex` 1.0.2, policy `9756361`.
Explicit `consumerUrl` rewrites both hosted JSONRPC `supportedInterfaces[].url`
values to the public gateway base, preserving versions `1.0` / `0.3.0` and all
non-URL interface fields. Both upstream/gateway card GETs returned 200 JSON.
Default configuration previously rewrote to `https://localhost/<base-path>/`.
Other top-level fields changed; no whole-card preservation, other transport,
extended-card, SSE or metric claim. Definition 1.0.0 attachments were rejected;
target assignment alone is not established as the cause. Selected-field fixture:
`a2a_policies/v1-card-rewrite.selected.json`, pinned by
`test_captured_card_rewrites_urls_and_preserves_interface_fields`.
The shared instance/policies/upstreams baseline stayed unchanged. The isolated
instance and asset version were deleted after the capture was merged (2026-11-06;
independent GETs returned 404).
Source: [live receipt](https://github.com/Donkey-Development-Kit/donkey-development-kit/issues/1393#issuecomment-6670434829).

## 5. MCP Bridge / Agent Network provisioning — **gates whether §5 is viable at all**

FINDING (CLI, 2026-08-28): provisioning is delivered as a **Maven-project + CLI**
flow via the `mulesoft-anypoint-cli-agent-fabric-plugin` (v1.0.11), branded
**"Agent Network"**, NOT a clean REST CRUD. The deploy target is a **Private
Space** running **Flex Gateway** with a paired **ingress + egress** gateway.
This reshaped §5: a declarative `donkey.yaml` plan/apply would have had to wrap
this CLI/Maven toolchain or emit its project layout, not invent a REST
provisioning API. That control plane is refused, and its scaffolding was
deleted in #730 (ADR 0008 in `docs/adr/`); the findings below stay as the record. Exact REST calls behind the CLI are now recorded in §12
(static analysis of plugin v1.0.11 + `anypoint-cli-command` 1.6.8).

| Item | Status | Finding | Date | Source |
|---|---|---|---|---|
| Provisioning surface exists? | VERIFIED (CLI) | Yes — `agent-network setup gateways` + `agent-network project create/build/deploy/publish` | 2026-08-28 | `anypoint-cli-v4 agent-network --help` |
| Deploy topology | VERIFIED (CLI) | ingress-gw (`agent-network-ingress-gw`) + egress-gw + target Private Space (`agent-network-space`) | 2026-08-28 | `agent-network:setup:gateways --help`, `:project:deploy --help` |
| Gateway technology | VERIFIED (CLI) | Flex Gateway (API Type `flexGateway`, gateway v1.13.2) | 2026-08-28 | `api-mgr:api:describe 90687541` |
| Project is Maven-based (JVM needed) | VERIFIED (CLI) | `project build` uses `mvnw`; GAV = group-id/asset-id/asset-version (default 1.0.0) | 2026-08-28 | `agent-network:project:create --help` |
| Runtime property injection | VERIFIED (CLI) | `deploy --property name:value` (example given: `apiKey:sk-xxx`) | 2026-08-28 | `agent-network:project:deploy --help` |
| Exact REST endpoints behind the CLI | VERIFIED (plugin) | gatewaymanager / runtimefabric / apimanager / amc / proxies / exchange paths + bodies | 2026-08-28 | §12.3–§12.5 |
| `mulesoft/anypoint` Terraform provider coverage | UNVERIFIED | not needed if CLI/Maven path adopted | — | — |

## 6. Governance / local-mode (the Verification milestone)

A2A policy-response captures and their bounded SDK classification are recorded
in §4 above; outbound facade verification is in §8.5. `donkey dev` ingress replay
is offline handling evidence, not execution of real gateway policies in Local
Mode. #1399 adds offline-tested quality-header recording on the outbound span:
known evaluation/status values, finite numeric scores, and explanation text only
with content opt-in (4096-character limit). Agent Card GETs and failed HTTP
responses are excluded. This does not establish live facade/streaming evaluation.

`X-AGENT-ID` decision (#1399): do not inject it on MCP/A2A requests without live
evidence of its effect on `mulesoft_agent_connection_count` attribution. Neither
the header-only quality capture nor the outbound W3C span contract establishes
that behavior. No new request header, config setting or platform metric is added;
connection attribution remains UNVERIFIED.

| Item | Gates | Status | Finding | Source |
|---|---|---|---|---|
| Can Local Mode run the LLM Proxy? | the Verification milestone | UNSUPPORTED | No. MuleSoft documents Model Proxy as "supported on Managed Omni Gateway and Self-Managed Omni Gateway running in Connected Mode". This matches the stock Flex Gateway 1.14.0 Local Mode image rejecting `llm-proxy-core`, `model-based-routing`, and `openai-transcoding-policy` as missing extensions (#651, #661, #258) | 2026-10-27: docs.mulesoft.com `general/model-proxy`; 2026-09-27: 1.14.0 image |
| Can Local Mode run MCP Bridge? | the Verification milestone | UNSUPPORTED | No. The Omni Gateway 1.14 docs mark the MCP Support policy, and every other MCP policy, "isn't supported in Local Mode"; the same stock image rejects `mcp-support` as a missing extension (#651, #661, #258) | 2026-10-27: docs.mulesoft.com `gateway/latest/policies-included-mcp-support`; 2026-09-27: 1.14.0 image |
| Can Local Mode run the A2A policies? | `donkey dev` Option A (BG §2.9.3, #227) | UNSUPPORTED | No. The Omni Gateway 1.14 docs mark every A2A policy (Agent Card, PII Detector, Prompt Decorator, Quality Evaluation, Schema Validation, Token Based Rate Limit, their v1 forms, the guardrails, and the v1-to-v0.3 transcoder) "isn't supported in Local Mode". Client ID Enforcement isn't either (#258) | 2026-10-27: docs.mulesoft.com `gateway/llms-full.txt` (1.14) |
| Does Local Mode need a control-plane licence/registration artifact? | OSS/CI viability | UNSUPPORTED | Yes. The docs say a Local Mode gateway "only connects to the control plane for registration and logging usage metrics", so it isn't air-gapped and needs an Anypoint org. The stock image refuses API configuration until it is registered (#651, #661, #258) | 2026-10-27: docs.mulesoft.com `gateway/latest/index`; 2026-09-27: 1.14.0 image |
| Is a self-managed image available for local dev, and on what terms? | `donkey dev` Option A (BG §2.9.3, #227) | UNSUPPORTED | The image is public: `docker.io/mulesoft/flex-gateway`, latest `1.14.4`, published for `linux/amd64` only. The docs require an x86 processor ("M1 and M2 processors are not supported"). Running it needs registration to an Anypoint org (a Trial org is offered). Running the image locally costs nothing per developer (maintainer-confirmed). Option A is still ruled out by the capability rows above (#258) | 2026-10-27: Docker Hub `mulesoft/flex-gateway` tags API; docs.mulesoft.com `gateway/latest/gateway-getting-started`; cost: maintainer, #258 |
| Which policies are Connected-Mode-only? (portability table) | the Verification milestone | UNVERIFIED | — | — |
| Is "deployed to gateway" readable per API instance? | `require_deployed`, `require_gateways` | VERIFIED (LIVE) 2026-10-28 (REST) | Yes. The instance list filtered on the asset version (`GET …/environments/{env}/apis?assetId=&groupId=&assetVersion=`) carries `deployment.expectedStatus: deployed` on a deployed instance and `deployment: null`, `status: unregistered`, on one that is not. `GET …/apis/{id}` carries `deployment.targetName`, the gateway's name, which `require_gateways` matches. `explain()` judges every deployed instance of the version (#1298). First seen through the CLI, 2026-08-28 | 2026-10-28 sandbox, shared-omni-gateway; `tests/fixtures/anypoint/mcp_explain/apis.by-asset.*.json`, `api.describe.governed.json` |
| Are applied policies readable per API instance? | `require_any_policy`, `required_policies`, `forbidden_policies` | VERIFIED (LIVE) 2026-10-28 (REST) | Yes. `GET /apimanager/api/v1/organizations/{org}/environments/{env}/apis/{id}/policies` (API Manager API) → `{policies: [{template: {assetId, assetVersion}, order, type, …}]}`; an instance with none returns `{"policies": []}`. `explain()` matches policies by `template.assetId` (#1298). The CLI's `api-mgr:policy:list <id>` renders the same data as `{ID, Template ID, Asset ID, …}` (2026-08-28) | 2026-10-28 sandbox; `mcp_explain/policies.*.json` |
| Are governance ruleset results exposed via API? | `require_governance_pass` | VERIFIED (LIVE) 2026-10-28 | Yes, through the API Governance Experience API (`api-governance-xapi` 0.1.2, the API the API Governance getting-started guide points to): `GET /governance/xapi/api/v1/stats/organization/targets/{group}/{asset}/{version}?organization={org}` → `{reports: [{ruleset: {id, label}, summaryStatus, created, error, warning, info, target, …}]}`. Without `organization` it looks in the root organization and returns `reports: []`. The target is keyed by the minor version (`urn:ms:{org}:api-project::{asset}/v{minor}`). `Conformant` was observed; `NonConformant`, `Pending` and `Failed` are the other statuses in the spec. An asset no profile governs, or one that does not exist, returns `reports: []`. Evaluation runs on publish: a profile created before the publish reported within about a minute, one created after it never did (10 minutes). `POST /conformance/status` was `500`, `GET /stats/profiles/{id}` `404`. `explain()` reads it fail-open: no report, a status other than the two, or a refused read is UNKNOWN (#1298) | 2026-10-28 sandbox, throwaway profile and asset (deleted); `mcp_explain/governance.reports.*.json` |
| Are an asset version's Exchange tags and lifecycle readable? | `require_tags`, `require_lifecycle` | VERIFIED (LIVE) 2026-10-28 | Yes. `GET /exchange/api/v2/assets/{group}/{asset}/{version}` (Exchange Experience API `getAssetVersion`) → `labels` (the tags, set by the publish form's `tags` field) and `status` (e.g. `published`). The Exchange GraphQL `asset` has no tags field. `explain()` matches tags ignoring case and reads a refused call as UNKNOWN (#1298) | 2026-10-28 sandbox; `mcp_explain/asset.version*.json` |
| Can applied policies be fetched in bulk per environment? (#54) | governed `discover()` performance, `warm()` (#1324) | VERIFIED (LIVE) 2026-10-28 | **No.** `anypoint-cli-api-manager-plugin` 1.4.4 lists applied policies only per instance (`api-mgr policy list <id>` → `GET …/apis/{id}/policies?fullInfo=false`, a bare array; without `fullInfo` the same read is `{policies: [...]}`). `GET …/environments/{env}/policies` returns `404` under both `api/v1` and `xapi/v1`, and the instance list (`GET …/environments/{env}/apis`) carries no policy field on any instance. So the governed join is O(N): one instance list plus one policy read per instance. Measured on 42 instances: the list took 2.3 s; a policy read took 488 ms median (1.9 s max) one at a time; 64 reads took 6.1 s at concurrency 4, **3.1 s at 8** (the `_CONCURRENCY` in `tools/discovery.py`), and 5.2 s and 3.6 s at 16 and 32. No `429` at any concurrency, so no rate limit was observed. About 20 reads a second at 8 puts 200 governed instances at roughly 10 s cold, then cached for `registry_cache_ttl_s`. **Decision (#1961, 2026-12-02):** `ExchangeRegistry.search(governed=, environment=)` and `ExchangeRegistry.warm()` stay refused; `donkey.tools.discover()` / `donkey.tools.warm()` are the supported path. This row stays VERIFIED | 2026-10-28 sandbox (DDK/Sandbox, GETs only); static read of the plugin's `helpers/uris.js` `policiesQuery` |
| MCP-specific + enforcement policies observed | the Verification milestone (portability) | VERIFIED (CLI) | `mcp-support` (`injectMcpNameHeaders`), `client-id-enforcement` (client_id/client_secret headers), `header-injection` (`x-gateway-token`) | 2026-08-28 |
| Governed MCP endpoint URL shape | `McpServerHandle.endpoint_url` | VERIFIED (CLI) | ingress gw: `https://agent-network-ingress-gw-<id>.<region>.cloudhub.io/mcp/<name>/` | 2026-08-28 |
| How does an Exchange MCP asset resolve to its gateway endpoint? (#1297) | `resolve_mcp()` | VERIFIED (LIVE) 2026-10-28 | Three documented reads. (1) The environment id, by name: `GET /accounts/api/organizations/{org}/environments` → `data[{id, name}]` (Access Management API). (2) The asset version's instances: `GET /apimanager/api/v1/organizations/{org}/environments/{env}/apis?assetId=&groupId=&assetVersion=` (API Manager API `listApiInstances`) → `assets[].apis[]`, `total` counting assets, not instances; then `GET …/apis/{id}` for `endpoint.proxyUri` and `deployment.targetId`. (3) The gateway: `GET /gatewaymanager/api/v1/organizations/{org}/environments/{env}/gateways/{targetId}` (Omni Gateway Manager API) → `configuration.ingress.publicUrl`. The endpoint is `publicUrl` + the `proxyUri` path + `/`. The instance's own `endpointUri` stays `null` on a managed-gateway MCP instance, deployed or not, so it is not read | 2026-10-28 sandbox, shared-omni-gateway; `tests/fixtures/anypoint/mcp_resolve/` |
| Are the instance-list filters server-side? (#1297) | `resolve_mcp()` | VERIFIED (LIVE) 2026-10-28 | Yes. `assetId` matches exactly (`ddk-anthropic-inbound` does not return `ddk-anthropic-inbound-bearer`) and `assetVersion` filters (a version with no instance returns `total: 0`). A version can have several instances: one undeployed and one deployed came back together; an undeployed one has `deployment: null` in the list and `status: unregistered`. `resolve_mcp()` takes the one with `deployment.expectedStatus: deployed` and refuses several. A `deployment` sent inline on `POST …/apis` was ignored: the instance stayed unregistered until `POST /proxies/xapi/v1/…/apis/{id}/deployments` | 2026-10-28 sandbox; `mcp_resolve/apis.by-asset*.json` |
| How does the instance list page? (#1884) | `donkey expose` (`find_instance`) | VERIFIED (LIVE) 2026-11-29 | `GET …/environments/{env}/apis` pages **by asset**: `limit` and `offset` count assets, each holding its instances in `assets[].apis[]`, and `total` is the number of assets, not of instances. On 49 assets and 69 instances (13, 7, 3 or 1 per asset), `limit=10` at `offset` 0, 10, 20, 30 and 40 returned 10, 10, 10, 10 and 9 assets (10, 10, 30, 10 and 9 instances); `offset=50` returned none; the pages held every asset and instance once, and `limit` 49 and above returned them all in one read. The page cap is UNVERIFIED here (`limit=1000` returned all 49): a user's 104-asset environment returned 100 rows, so `expose` asks for `limit=100` and walks `offset` by the assets received until `offset` reaches `total`. Comparing `total` with the instance rows (what `find_instance` did before #1884) is a unit mismatch that passes silently when assets hold several instances | 2026-11-29 sandbox (DDK / Sandbox, GETs only, counts only); modelled in `tests/unit/_fake_anypoint.py` |
| Does an A2A agent resolve the same way? (#1354) | `resolve_agent()` | VERIFIED (LIVE) 2026-10-29 | Yes. The agent's instance row has `endpointType: "a2a"` (an MCP server's has `mcp`), and its describe has the same `endpoint.proxyUri` and `deployment.targetId`, so `resolve_agent()` makes `resolve_mcp()`'s three reads and keeps the one deployed `a2a` instance. `ddk-langgraph-agent` `0.1.0` resolves to `<publicUrl>/ddk-langgraph-agent/`. Since #1633 an `a2a_v1` instance (an asset published with Exchange protocol `a2a_v1`, which API Manager will not give an `a2a` instance) resolves the same way, and `a2a_v1` is preferred when a version has both kinds; covered by unit tests on the listing shape, not re-captured live | 2026-10-29 sandbox; `tests/fixtures/anypoint/a2a_card/apis.by-asset.json`, `api.describe.json` |
| Does the gateway route the resolved MCP path? (#1297) | `McpServerHandle.endpoint_url` | VERIFIED (LIVE) 2026-10-28 | Only with a trailing slash. An MCP `initialize` with no credentials to `<publicUrl>/<label>/` got `401 {"error":"Client ID is not present"}`, `WWW-Authenticate: Client-ID-Enforcement` (the instance's policy); `<publicUrl>/<label>` got an empty `404` from `Anypoint Flex Gateway`, the same as an unrouted path, on every one of the alternating calls. No call carried credentials or reached the upstream | 2026-10-28 sandbox; `mcp_resolve/traffic.*.json` |
| Governed **LLM proxy** policy stack (live) | governed-state join, the Verification milestone | VERIFIED (LIVE) | on `openai-sdk`: `cors 1.3.2`, `dataweave-headers-transformation 1.0.0`, `client-id-enforcement 1.3.3`, `llm-proxy-core 1.0.5`, `model-based-routing 1.0.3`, `openai-transcoding-policy 1.0.3` — all Enabled | 2026-08-28 |

**Decision (2026-09-27, #661): Donkey Development Kit does not support Omni/Flex
Gateway Local Mode.** The decision first rested on bounded findings against a
Flex Gateway 1.14.0 stock image. That image rejects the LLM Proxy and MCP
Bridge policies this SDK depends on as missing extensions, and it won't accept
configuration until it is registered to a control plane. The vendor
documentation has since confirmed this independently of image version (#258,
2026-10-27): Model Proxy is Connected Mode only, and every MCP and A2A policy
is unsupported in Local Mode. So the capability rows above are `UNSUPPORTED`,
not open questions. This also rules out `donkey dev` Option A (BG §2.9.3), so
`donkey dev` ships as the simulated-ingress Option B only (#227). The
pure-Python local gateway simulator (`donkey mock` / `simulate()`, BG §1.4,
the `local_gateway` pytest marker) is DDK's supported local dev loop, and
real-gateway behavior is exercised against a hosted (Connected Mode) proxy. See
the site's `reference/unsupported-boundary` page for the consumer-facing
statement of this same decision, and #65 for the verification questions this
decision resolves as out of scope rather than answered.

## 7. Publication / Exchange (BG §2.5)

| Item | Gates | Status | Finding | Source |
|---|---|---|---|---|
| First-class Exchange asset types for MCP servers & AI agents? | BG §2.5 + `asset_types` filter (governed-only discovery) | VERIFIED (LIVE) 2026-10-27 | Yes — Exchange assets named "… MCP Server" and "… Agent Network"/agent, managed as API Manager instances. 2026-10-27 (#53): `type` is a field Exchange filters on, not a naming convention: the Graph API search with `types: ["mcp"]` returns only `mcp` assets and `types: ["mcp", "agent"]` only those two, so `asset_types` is a server-side filter | 2026-08-28: `api-mgr:api:list`; 2026-10-27: `tests/fixtures/anypoint/exchange_search/search.{types-mcp,page1,page2}.json` |
| Exact publication / discovery asset-type tokens (`mcp`, `a2a-agent`, `agent`, `api`, `llm`) | `PublicationAssetType`, `AssetRef.type`, `ExchangeRegistry.search(asset_types=)` | PARTIAL: `mcp` VERIFIED (LIVE) 2026-10-26; `agent` VERIFIED (LIVE) 2026-10-27; `llm` (discovery only) VERIFIED (LIVE) 2026-11-02 | `mcp` is confirmed by a live publish: the asset comes back with `"type":"mcp"` and `donkey publish` publishes MCP servers with it (#218). `agent` is confirmed the same way: a live publish with `type=agent` comes back as `"type":"agent"`, and `donkey publish` publishes each `@donkey.agent` with it (#1260). `a2a-agent` is not an Exchange type: an A2A agent publishes as `agent`, so `search(asset_types=["a2a-agent"])` stays blocked. Re-verified 2026-12-02: a live `types: ["a2a-agent"]` search returned 0 assets while `types: ["agent"]` returned agents. Discovery searches by the same tokens; `api` is `rest-api`, `http-api` and `soap-api`, the types MuleSoft's Graph API page lists (#53). `llm` is confirmed by a live search (#1408): `search(asset_types=["llm"])` sends `types: ["llm"]` and returned the business group's 25 LLM proxies (`ddk-openai-model-routing`, `ddk-anthropic-inbound`, …), each `"type":"llm"`. So `llm` covers LLM proxies as well as custom LLM providers (published with an `llm-metadata` file, [docs](https://docs.mulesoft.com/general/model-proxy-publish-custom-llm-metadata)). The SDK discovers `llm` assets and reads their `llm-metadata` file with `ExchangeRegistry.llm_metadata()` (#1533); it does not publish them | 2026-10-26 and 2026-10-27 sandbox publishes, `tests/fixtures/anypoint/exchange_publish/{publish,agent.publish}.201.json`; Exchange Experience API spec; plugin `asset-facet.js`; `tests/fixtures/anypoint/exchange_search/`; 2026-11-02 live `search(asset_types=["llm"])` (#1408) |
| Exchange asset search endpoint, auth, paging (#53) | `ExchangeRegistry.search()` | VERIFIED (LIVE) 2026-10-27 | `POST /graph/api/v1/graphql` with the control-plane bearer token: `assets(query: $query, latestVersionsOnly: true)`, `$query` a `SearchAsset`. `organizationIds` takes the business group. `searchTerm`, `organizationIds`, `tags` and `latestVersionsOnly` are on MuleSoft's page; `types`, `limit` and `offset` are `SearchAsset` fields it does not list, observed live. Paged by `limit`/`offset` with no total; a short page is the last. Without `latestVersionsOnly` an asset comes back once per version (790 rows for 371 assets across the root organisation); the v2 `assets` query that `anypoint-cli-v4 exchange asset list` sends returns every version too, so the SDK uses v1. The documented REST `GET /exchange/api/v2/assets/search` needs the root organisation's ID and documents no text filter | 2026-10-27 sandbox; [Searching the Graph API](https://docs.mulesoft.com/exchange/to-search-with-graph-api); `tests/fixtures/anypoint/exchange_search/`; plugin `lib/helpers/queries.js` |
| Wildcard/substring `query` server-side? (#53) | `search(query=)` | VERIFIED (LIVE) 2026-10-27 | No. `searchTerm` matches whole words and word prefixes of the asset ID, name and description, ignoring case (`sku`, `SKU`, `lookup`, `ddk-demo` and `keycloak`, a description word, match). It does not match inside words (`ku-loo` matches nothing), and `*` is not a wildcard (`*sku*` matches what `sku` does). So a plain `query` is sent as `searchTerm`, and a `query` with `*`, `?` or `[` is matched by the SDK over the asset ID, name and description, reading 250-asset pages with the other filters applied | 2026-10-27 sandbox probes; `exchange_search/search.term.json`, `search.description-term.json` |
| Which search filters are server-side? (#53) | `search(asset_types=, tags=, domain=)` | VERIFIED (LIVE) 2026-10-27 | `types` and `tags` are. Several types are ORed; several tags are ANDed, ignoring case (`crewai` + `langgraph` matches nothing). A tag filter also matches the keyed tags Exchange derives (`v0.3` matches every agent), so the SDK keeps an asset only when every tag is a keyless one, the kind set in Exchange or at publish. `domain` has no Exchange equivalent and stays blocked. Re-verified 2026-12-02 on the Exchange Graph API (read-only introspection, control-plane token): the v1 `SearchAsset` input has no `domain` field (`limit`, `noTags`, `offset`, `organizationIds`, `public`, `rootOrganizationId`, `runtimeVersion`, `searchTerm`, `tags`, `type`, `types`), and neither the v1 nor the v2 `Asset` type has one. Lifecycle is a v2 `assets(status: [...])` argument (`published`, `deprecated` and, per the page, `development`), not used by search yet | 2026-10-27 sandbox; `exchange_search/search.tags*.json`, `search.page{1,2}.json` |
| Publication mechanism for non-Mule assets (REST / CLI / Maven)? JVM needed? | §7 CI story | VERIFIED (CLI) | Maven + CLI: `agent-network project publish` publishes the built project to Exchange; **JVM required** (`mvnw`) | 2026-08-28: `agent-network:project:publish --help` |
| Publication uses Maven GAV coordinates | BG §2.5 | VERIFIED (CLI) | group-id/asset-id/asset-version; groupId defaults to org id | 2026-08-28: `:project:create --help`, `api-mgr:api:describe` |
| Documentation pages publishable? | BG §2.5 | PARTIAL | `exchange asset page` + `exchange asset resource` topics exist | 2026-08-28: `exchange:asset --help` |
| Can arbitrary metadata/tags be attached (content digest)? | BG §2.5, `donkey publish --if-changed` | VERIFIED (LIVE) 2026-10-26 | Yes, as a `properties.{key}` multipart field. Exchange keeps it only in the version's generated POM `<properties>` (not in GraphQL `attributes`, `labels` or `customFields`), so `donkey publish` sends `properties.ddkDigest` and reads it back from the POM, downloaded without credentials from the pre-signed `externalLink` the GraphQL `asset` query returns. A republish of an existing version is `409` `ASSET_PRE_CONDITIONS_FAILED` and leaves the version as it was, so a digest is never overwritten (#218) | 2026-10-26 sandbox publish; `tests/fixtures/anypoint/exchange_publish/` (`pom.xml`, `publish.409.json`, `graphql.latest.json`) |
| Asset lifecycle states (draft/published/deprecated) via API? | `require_lifecycle`, BG §2.5 | PARTIAL | `Deprecated` + `Public` flags on instances; A2D showed `status: draft\|published`. 2026-10-27 (#53): every asset has a `status`, and the v2 GraphQL `assets` query filters by the `Status` enum (`status: published` and `status: deprecated` were accepted live; the group has no deprecated asset). [Searching the Graph API](https://docs.mulesoft.com/exchange/to-search-with-graph-api) documents `development`, `published` and `deprecated` | 2026-08-28; 2026-10-27 |
| Native descriptor formats (MCP manifest, A2A card) vs file attach? | BG §2.5 output | VERIFIED (plugin) | typed Exchange files w/ fixed classifiers (`agent-metadata`, `mcp-metadata`, `llm-metadata`, `a2a-card`, `schema`, `mule-application`) attached to `agent-network` root asset. VERIFIED (LIVE) 2026-10-27 for a standalone `agent` asset (#1260): `files.agent-metadata.json` (`{protocol, platform, kind, name, description, connections, provenance}`) and, for protocol `a2a_v1`, `files.a2a-v1-card.json` (an A2A 1.0 card) are stored as sent, each under its classifier as `json`, `zip`, `fat-*` and `original-*`. 2026-10-28 (#226): the agent-metadata `protocol` of an `a2a_v1` agent is `a2a`, with the version carried by the `a2a-v1-card` file; Exchange then records `protocol: a2a, protocol-version: v1`. Stored as `protocol: a2a_v1`, the asset publishes, but API Manager refuses it an `a2a` instance (§12.5) | 2026-08-28; 2026-10-27; 2026-10-28 | §12.7; `tests/fixtures/anypoint/exchange_publish/agent.*` |
| Read back a published version's `mcp-metadata` tools (#991) | `ExchangeRegistry.published_tools()`, `Publication.verify()`; `donkey publish`, for the latest version's tools on a new version's "Changes since" section (#1271), and for the version before it when a rerun writes a version's page (#1481) | VERIFIED (LIVE) 2026-10-29 | Yes. The GraphQL `asset(groupId, assetId, version)` query on `/graph/api/v2/graphql` returns the version's `files { classifier packaging externalLink }`; the `mcp-metadata` `json` file's pre-signed https `externalLink` downloads, without credentials, the file as `donkey publish` sent it: `{transport, tools, capabilities, provenance, protocolVersion, provider}`, each tool `{name, description, inputSchema}`. A version Exchange does not have is a `200` whose error carries `extensions.status` `404`, as for the latest-version query. Read-only, with a `client_credentials` app holding `read:exchange`, on the two published MCP assets of the sandbox group. `donkey publish` makes the same two calls before it sends a new version, and before a rerun writes a missing page; those uses were tested offline against these fixtures only, not run live (#1271, #1481) | 2026-10-29 sandbox; `tests/fixtures/anypoint/exchange_publish/graphql.files.json`, `mcp-metadata.stored.json` |
| Read back an `llm` asset's `llm-metadata` file (#1411) | `ExchangeRegistry.llm_metadata()` (#1533) | VERIFIED (LIVE) 2026-11-04 | Yes, by the same `asset(groupId, assetId, version) { files { classifier packaging externalLink } }` query: the `llm-metadata` file with `packaging` `json`, downloaded from its pre-signed `externalLink` without credentials. A custom provider asset, `ddk-custom-llm-provider:1.0.0`, published as `type=llm` with one `files.llm-metadata.json` field setting every field of the agent-fabric `llm_metadata.json` schema (`platform`, `name`, `kind`, `inputFormat`, `authentication`, `models` as a string and as an object, `defaultUrl`, `capabilities`, `policyRef`), comes back byte for byte as sent. Exchange also stores it as `llm-metadata` `zip`, `fat-llm-metadata` and `original-llm-metadata`. A DDK LLM proxy's file holds only `{"platform": …}`, which is all provisioning publishes. Whether Exchange validates the file against the schema on publish was not tested. Routing a proxy to a custom provider needs the `llm-gw-v2` chain and is not verified (#1595) | 2026-11-04 sandbox publish and read-back; `tests/fixtures/anypoint/llm_metadata/` |
| Read back a published version's agent card (#1354) | `ExchangeRegistry.published_card()`, `Publication.verify()` | VERIFIED (LIVE) 2026-10-29 | Yes, by the same `asset(groupId, assetId, version)` files query as the MCP tools above. An A2A agent's version carries its card as a `json` file: `a2a-v1-card` for one `donkey publish` publishes now, `a2a-card` (A2A 0.3) for one published before #1212, as `ddk-langgraph-agent` `0.1.0` is. The pre-signed https link downloads it without credentials, as stored. `published_card()` reads `a2a-v1-card`, else `a2a-card`. Read-only, `read:exchange` | 2026-10-29 sandbox; `tests/fixtures/anypoint/a2a_card/graphql.files.json`, `a2a-card.stored.json` |
| The live card through the agent's gateway instance (#1354) | `Discovery.agent_card()`, `Publication.verify()`, `donkey verify` | VERIFIED (LIVE) 2026-10-29 | `GET <endpoint>.well-known/agent-card.json`, `<endpoint>` from `resolve_agent()`. With no policy the gateway returns the upstream's card unchanged, `url` included. Under Client ID Enforcement 1.3.3: no credentials is `401` `Client ID is not present` (`WWW-Authenticate: Client-ID-Enforcement`), an uncontracted client id `401` `Authentication Attempt Failed`, a contracted app's `client_id`/`client_secret` headers `200`. The SDK reads it with the gateway credential, only once `explain()` finds the instance governed. The live card differs from the published one in fields that describe the deployment, not the agent: `url`, `supportedInterfaces`, `preferredTransport`, `protocolVersion`, `version` (the agent's code: `0.2.0` live against the asset's `0.1.0`) and the upstream's `securitySchemes`/`security`/`securityRequirements`. `card_drift()` ignores those and compares the description, the default input/output modes and the skills by id (each one's description). A throwaway instance, `ddk-verify1354-agent` on the shared gateway, deleted afterwards | 2026-10-29 sandbox, shared-omni-gateway; `tests/fixtures/anypoint/a2a_card/traffic.card.*.json` |

## 8. Framework APIs (BG §1.8) — re-verify every constructor

"Confirmed offline" below means exactly what `verify_frameworks.py` Check A checks
(#681): the adapter's factory constructs the native object without raising, and
that object is an instance of the class the script's `FRAMEWORKS` table records
for the framework — normally the constructor named in this table's Symbol
column. CrewAI is the exception: `crewai.LLM` is a factory that returns a
different class, so the harness checks against the concrete class it returns
(see its row). An `ImportError` during construction counts as a failure
whenever the framework's distribution is installed; only a missing distribution
reads as not installed.
It does **not** mean each named kwarg was validated as a genuine accepted
parameter — a pydantic/LiteLLM-backed constructor (or Strands' opaque
`client_args={...}` dict, forwarded rather than named) can silently absorb an
unknown or renamed kwarg via `**kwargs`/`model_kwargs`/`additional_params`
without raising. Per §0.3, `VERIFIED` on this table is reserved for a
real-sandbox round-trip; every row below that has not had one reads
UNVERIFIED (signature confirmed; pending maintainer `--live` + sign-off),
regardless of which issue/PR produced the offline pass.

| Framework | Symbol / kwarg | Status | Verified value | Date | Source |
|---|---|---|---|---|---|
| LangGraph | `langchain_openai.ChatOpenAI(model, base_url, api_key, default_headers, http_async_client, http_client, max_retries=0, callbacks, use_responses_api=False)` | VERIFIED (LIVE) | **Live round-trip 2026-10-13** (#34) with `langgraph==1.2.15`, `langchain-openai==1.7.1`, `langchain-core==1.6.10`, `openai==3.29.0`, on the published `donkey-kit==0.1.3.dev0` (TestPyPI), Python 3.12: `ChatOpenAI.ainvoke` on the default `use_responses_api=True` (`POST /responses`) against `ddk-openai-model-routing` (`openai/gpt-5-mini`), and, in acceptance group 7, a one-node `StateGraph` turn with `use_responses_api=False` on `/chat/completions` against `ddk-pii-masking`, a single `azureopenai/gpt-5-mini` route. Offline: construction and `isinstance` against the recorded path confirmed offline with `langgraph==1.2.12`, `langchain-openai==1.6.6`, `langchain-core==1.6.5`. Re-checked offline 2026-10-14 (#1128, #1129, #1130) on the PR lock `langgraph==1.2.15`, `langchain-openai==1.7.1`, `langchain-core==1.6.10`, `openai==3.31.0`, `pydantic==2.14.1`, Python 3.12: `verify_frameworks.py --only langgraph` reports the signature ok; the `interrupt()` composition tests behind §8.2 pass; `nox -s langgraph-demo` (3.11) passes with conformance 4/4. langchain-openai 1.7.1 only adds `mid_conversation_*` fields to the resolved model profile (`mid_conversation_tools` is forced off unless the Responses API is used); the adapter reads no profile and passes the same constructor kwargs. The deep adapter (#198) defaults to `use_responses_api=False` (`/chat/completions`) since #1043, the one route every upstream behind an OpenAI-format proxy serves (§2, route matrix #894); `chat_model(..., use_responses_api=True)` opts into the live-verified `/responses` data plane. Also tested offline with `openai==2.54.0`. Re-checked offline 2026-10-16 (#1162) on the PR lock `langgraph==1.2.15`, `langchain-openai==1.7.2`, `langchain-core==1.6.11`, `openai==3.31.0`, `pydantic==2.14.1`, Python 3.12: `verify_frameworks.py --only langgraph` reports the signature ok. The `interrupt()` composition tests and `nox -s langgraph-demo` were not re-run for this bump. Re-checked offline 2026-10-19 (#1166, #1167) on the PR lock `langgraph==1.2.16`, `langchain-openai==1.7.2`, `langchain-core==1.6.12`, `openai==3.35.1`, `pydantic==2.14.1`, Python 3.12: `verify_frameworks.py --only langgraph` reports the signature ok; the whole suite passes (3300 passed, 271 skipped) and `smoke_example.py langgraph` passes the conformance kit; the `interrupt()` composition tests behind §8.2 pass (27 passed, 2 skipped in the langgraph-demo venv on Python 3.11, where the opentelemetry-gated ones run); `nox -s langgraph-demo` (3.11) passes with conformance 4/4. langgraph 1.2.16 leaves `interrupt()`, `Command` and `GraphInterrupt` byte-identical to 1.2.15 (diff of the installed source); its resume fixes (#9322, #9265) touch pending-write bookkeeping and the invalid-resume handling for `response_schema` validation, which `approval_interrupt()` does not pass, so the adapter is unchanged. langchain-core 1.6.12 (content-block-start extras, #41272) is in `language_models/_compat_bridge.py`; the adapter imports only `langchain_core.callbacks.BaseCallbackHandler`. This was not re-checked live; the live round-trip above is unchanged. Re-checked offline 2026-10-25 (#1204, #1211) on the PR lock `langgraph==1.2.17`, `langchain-openai==1.7.2`, `langchain-core==1.7.0`, `openai==3.37.0`, `pydantic==2.14.1`, Python 3.12: `verify_frameworks.py --only langgraph` reports the signature ok; the whole suite passes (3481 passed, 279 skipped) and `smoke_example.py langgraph` passes the conformance kit; the `interrupt()`/`Command(resume=...)` approval tests pass (19 passed, 10 skipped) and `nox -s langgraph-demo` (3.11) passes with conformance 4/4. langchain-core 1.7.0 changes only `language_models/_compat_bridge.py` (per-slice `tool-call-delta` events replace `block-delta` snapshots; diff of the installed source), which the adapter does not use; langgraph 1.2.17 leaves `interrupt()`, `Command` and `GraphInterrupt` byte-identical to 1.2.16. This was not re-checked live; the live round-trip above is unchanged. Re-checked offline 2026-10-28 (#1274, #1275, #1304) on the PR lock (#1305) with `langgraph==1.2.18`, `langchain-openai==1.7.3`, `langchain-core==1.7.0`, `langgraph-checkpoint==4.3.1`, `langgraph-prebuilt==1.1.1`, `langgraph-sdk==0.4.10`, `openai==3.40.0`: `verify_frameworks.py --only langgraph --emit-verified` gives signature ok and expected-class ok (`langchain_openai.chat_models.base.ChatOpenAI`; live not run). This was not re-checked live; the live round-trip above is unchanged. | 2026-10-13 | #34; `python/scripts/verify_frameworks.py --only langgraph` (also `--emit-verified`); `python/scripts/verify_frameworks.py --only langgraph --live`; acceptance group 7 |
| LangGraph (tool approval, #212) | `langgraph.config.get_config()` (`RuntimeError` outside a runnable; `["configurable"]["thread_id"]`); `langgraph.types.interrupt(value)` → `langgraph.errors.GraphInterrupt` on the first pass, the resume value on the next; resume `graph.invoke(Command(resume={"approved", "by"}), config)`; `result["__interrupt__"][0].value`; helpers (#1422): `Interrupt.id` (`interrupt_id` before 0.6), `graph.get_state(config).interrupts`, resume map `Command(resume={interrupt_id: {"approved", "by"}})` | VERIFIED (LIVE) | `integrations.langgraph.approval_interrupt()` pauses a `@donkey.tool(approval="required")` call inside a graph run with a checkpointer thread, using LangGraph's own `interrupt()` (BG §2.3); outside a runnable or without a `thread_id` it declines and the gate raises `ApprovalRequired`. The approval interrupt is recorded only by the LangGraph row's offline re-checks above (the `interrupt()`/`Command(resume=...)` tests); that row's live round-trip covers `ChatOpenAI`, not the pause (the pause is live in this row, #1486). Re-checked offline 2026-10-29 (#1430) in the `adapter-contract(langgraph)` session (`langgraph==1.2.18`, Python 3.12.16): `tests/unit/test_langgraph_approvals.py` and `tests/conformance/test_approval_round_trip.py` give 12 passed, 12 skipped (9 need `opentelemetry`, plus the Strands and ADK legs and the 3.10-only fallback); the whole session passes (4199 passed, 373 skipped) and `smoke_example.py langgraph` passes the conformance kit. In the `langgraph-demo` session (`langgraph==1.2.18`, Python 3.11.16, `opentelemetry` installed) the same two files give 20 passed, 4 skipped (the OpenAI Agents SDK, Strands and ADK legs, and the 3.10-only fallback), and `nox -s langgraph-demo` passes with conformance 4/4. Python 3.11+ under `ainvoke()` (§8.2). The helpers `pending_approvals` / `approve` / `reject` (#1422) were read from the installed source of `langgraph==1.2.18`. `Interrupt` (`langgraph/types.py`) carries `value` and `id`, and its docstring says `interrupt_id` was added as a property in 0.4 and deprecated in favour of `id` in 0.6. The adapter reads `id` first and falls back to `interrupt_id`; that fallback is not tested at the `langgraph>=0.4` floor. `StateSnapshot.interrupts` is a tuple of `Interrupt`. A `Command(resume=dict)` whose every key passes `is_xxh3_128_hexdigest` is taken as a resume map keyed by interrupt id (`langgraph/pregel/_loop.py`). Any other resume value raises `RuntimeError` when more than one interrupt is pending, so `approve()` / `reject()` key the decision by the interrupt's id. Offline: `tests/unit/test_langgraph_approvals.py` drives the helpers through a real graph, including two pauses resumed on one merged `Command`, and the LangGraph leg of `tests/conformance/test_approval_round_trip.py` resumes through `approve()`. In the `langgraph-demo` venv (`langgraph==1.2.18`, Python 3.11.16, `opentelemetry` installed) the two files give 30 passed, 4 skipped (the OpenAI Agents SDK, Strands and ADK legs, and the 3.10-only fallback). Run live 2026-11-29 (#1486): `./run.sh --index pypi --version 0.2.3 --groups frameworks -- -k "approval or approved or gated"` from `donkey-development-kit-acceptance` `develop` @ 9c1c094, `donkey-kit==0.2.3` from PyPI, Python 3.12.16, against the DDK sandbox gateway; none of the tests skipped. `langgraph==1.2.24`, proxy `pii-detection`. `test_an_approved_langgraph_tool_is_still_refused_by_the_pii_policy` passed: the gated tool paused a checkpointed graph with `interrupt()` (`__interrupt__[0].value` `type == "donkey.approval"`, `correlation_id` the run id), `Command(resume={"approved", "by"})` resumed it, and the approved tool's governed call was refused by the gateway's PII policy as `PIIDetected` under the interrupt's run id. Scope: the pause, the resume and the typed refusal are live; an approved call that succeeds is not (the probe is refused), and the #1422 helpers (`pending_approvals` / `approve` / `reject`, the id-keyed resume map) were not driven live. | 2026-11-29 | live: acceptance `test_an_approved_langgraph_tool_is_still_refused_by_the_pii_policy`; offline: `tests/unit/test_langgraph_approvals.py`; `tests/conformance/test_approval_round_trip.py` |
| Google ADK | `google.adk.models.lite_llm.LiteLlm(model="openai/…", api_base, api_key, extra_headers, max_retries=0, client, llm_client)` | VERIFIED (LIVE) | **Live round-trip 2026-10-13** (#34) with `google-adk==2.11.0`, `litellm==1.105.0`, `openai==2.54.0`, on the published `donkey-kit==0.1.3.dev0` (TestPyPI), Python 3.12: an `Agent` on the adapter's `LiteLlm`, one turn through `InMemoryRunner.run_async` (`POST /chat/completions`) against `ddk-openai-model-routing` (`openai/gpt-5-mini`); acceptance group 7 also ran it on `/chat/completions` against `ddk-pii-masking`, a single `azureopenai/gpt-5-mini` route. Offline: construction and `isinstance` against the recorded path confirmed offline with `google-adk==2.10.0`, `litellm==1.102.1`. Re-checked offline 2026-10-14 with `google-adk==2.12.0`, `litellm==1.105.1`, `openai==2.54.0`, `google-genai==2.30.1`, Python 3.12 (#1139, #1140): `verify_frameworks.py --only adk` gives signature ok and expected-class ok; `LiteLlm` still has exactly `model` and `llm_client`, `LiteLLMClient.acompletion(self, model, messages, tools, **kwargs)` is unchanged and still awaited as `llm_client.acompletion(...)` for streamed and non-streamed requests; the adk/litellm tests pass, including the `max_retries=0` request-count and typed-refusal-bridge tests. The 2.12.0 `LiteLlm` fixes (tool-call argument parsing, streamed tool-call thought signatures, tool-call id handling) and litellm 1.105.x's HTTP-pool refactor (BerriAI/litellm#43245, proxy-server side) were read from the release notes only, not exercised live. The pre-built OpenAI `client` sends through the SDK's shared client (#740), so every call carries the run's correlation id and `donkey.last_call` is `OBSERVED` after a call; the live turn above confirms the consumer-auth headers reach the proxy. A refusal surfaces as a LiteLLM error (`litellm.exceptions.APIError` for a PII 403, `InternalServerError` for a transport-raised `ModelSubstituted` or `GatewayUnavailable`) with no gateway headers and no `__cause__`; confirmed offline with `google-adk==2.11.0`, `litellm==1.104.2`, `openai==2.54.0` (#969). `LiteLlm.llm_client` (a pydantic field typed `LiteLLMClient`, present from `google-adk==2.4.0`) is awaited as `llm_client.acompletion(...)` for every model request, streamed or not, so `model()` passes a `LiteLLMClient` subclass that tags LiteLLM's error with the refusal the transport recorded for that call, and the typed-refusal bridge raises it typed (`tests/conformance/test_typed_refusal_bridge.py`). Also tested offline with `openai==2.54.0`. `max_retries=0` goes to LiteLLM, which sets it on `client` per call (default 2); one send per budget 429 confirmed by request count against a loopback proxy with `litellm==1.103.2` (#734, `tests/unit/test_framework_retries.py`). Re-checked offline 2026-10-19 with `google-adk==2.12.0`, `litellm==1.106.0`, `openai==2.54.0`, `google-genai==2.31.0`, Python 3.12, on the PR lock `adapter-contract-adk-py3.12.txt` (#1170): `verify_frameworks.py --only adk` gives signature ok and expected-class ok for `adk` and `adk.gemini` (live not run); the whole suite passes (3286 passed, 228 skipped for extras not installed on this leg), including the adk/litellm tests, the `max_retries=0` request-count tests and the typed-refusal-bridge tests. litellm 1.106.0's attribution-header change (BerriAI/litellm#44291) was read in the installed source: `BaseConfig.get_attribution_headers()` returns an empty mapping by default and only the Novita and Perplexity configs override it, `with_attribution_headers` lets caller headers win on a name clash and never mutates its input, and the adapter's `extra_headers` goes to the request through `optional_params["extra_headers"]`, outside that merge; no wire capture was taken and no live round-trip was run on 1.106.0. Re-checked offline 2026-10-22 with `google-adk==2.12.0`, `litellm==1.106.2`, `openai==2.54.0`, `google-genai==2.32.0`, Python 3.12, on the PR lock `adapter-contract-adk-py3.12.txt` (#1194): `verify_frameworks.py --only adk` gives signature ok and expected-class ok for `adk` and `adk.gemini` (live not run); the whole suite passes (3411 passed, 228 skipped for extras not installed on this leg), including the adk/litellm tests, the `max_retries=0` request-count tests and the typed-refusal-bridge tests. No live round-trip was run on 1.106.2. Re-checked offline 2026-10-24 with `google-adk==2.13.0`, `litellm==1.106.2`, `openai==2.54.0`, `google-genai==2.32.0`, Python 3.12, on the PR lock `adapter-contract-adk-py3.12.txt` with only `google-adk` moved to 2.13.0 (#1207): 2.13.0 iterates the model's response generator in a copy of the flow's context (`google.adk.utils._runner_utils._stream_in_caller_scope`, read in the installed source), so the record the transport sets stayed in that copy and an `after_model_callback` read `UNOBSERVED` (`test_adk_runner_is_unobserved_but_after_model_callback_sees_it` failed). `model()` and `gemini()` now return a subclass (`GovernedLiteLlm`, `GovernedGemini`, from `_last_call_bridged_class`) whose `generate_content_async`, a plain `def`, opens a `LastCallBridge` in the flow's context before ADK copies it, and closes it before the first complete (non-partial) response, because ADK runs that response's function calls (in tasks of their own on 2.13.0) before it resumes the generator. `verify_frameworks.py --only adk --emit-verified` gives signature ok and expected-class ok for `adk` and `adk.gemini` (the class check is `isinstance`; actual class `donkey_kit.integrations.adk.GovernedLiteLlm` / `GovernedGemini`), live not run; the same at the `google-adk==2.4.0` floor. The whole suite passes on 2.13.0 and on the 2.12.0 lock (3468 passed, 228 skipped each), and `scripts/smoke_example.py adk` passes on 2.13.0. A `LiteLlm` built from `connection_kwargs()` is not bridged, so on 2.13.0 its callback reads `UNOBSERVED`; re-checked offline 2026-10-26 with `google-adk==2.13.0` (#1218): `last_call_bridged(LiteLlm)` / `last_call_bridged(Gemini)` return the same `_last_call_bridged_class` subclass (once per class, an already-bridged class returned as is), and a model built from it with `connection_kwargs()` / `gemini_connection_kwargs()` reads `OBSERVED` in its `after_model_callback` under `InMemoryRunner` (`test_adk_hand_built_models_reach_after_model_callback_when_bridged`), while a plain `LiteLlm` from the same kwargs still reads `UNOBSERVED`. No live round-trip was run on 2.13.0. Re-checked offline 2026-10-25 with `google-adk==2.13.0`, `litellm==1.106.4`, `openai==2.54.0`, `google-genai==2.33.0`, Python 3.12, on the PR lock `adapter-contract-adk-py3.12.txt` (#1215, with #1207's 2.13.0 now in the lock): `verify_frameworks.py --only adk` gives signature ok and expected-class ok for `adk` and `adk.gemini` (actual classes `GovernedLiteLlm` / `GovernedGemini`; live not run); the whole suite passes (3475 passed, 228 skipped for extras not installed on this leg), including `test_adapter_async_last_call.py -k adk` (6 passed), and `scripts/smoke_example.py adk` passes. Per the release notes, litellm 1.106.3 changes the image cosign key and drops the eMudhra root CA from its trust bundles, and 1.106.4 fixes a proxy startup `ImportError`; none touches the `LiteLlm` kwargs the adapter sets, and `model()` sends TLS through the pre-built `AsyncOpenAI` client. No live round-trip was run on 1.106.4. Re-checked offline 2026-10-28 (#1302) on the PR lock (#1305) with `google-adk==2.13.0`, `litellm==1.106.5`: `verify_frameworks.py --only adk --emit-verified` gives signature ok and expected-class ok for `adk` (actual class `donkey_kit.integrations.adk.GovernedLiteLlm`; live not run). No live round-trip was run on litellm 1.106.5. Re-checked offline 2026-10-29 (#1367) on the PR lock (#1371) with `google-adk==2.13.0`, `litellm==1.106.6`, `openai==2.54.0`, Python 3.12: `verify_frameworks.py --only adk --emit-verified` gives signature ok and expected-class ok for `adk` and `adk.gemini` (actual classes `GovernedLiteLlm` / `GovernedGemini`; live not run); `nox -s "adapter-contract(adk)"` passes (4203 passed, 297 skipped) and `smoke_example.py adk` passes the conformance kit. No live round-trip was run on litellm 1.106.6. Re-checked offline 2026-11-30 (#1879) on the PR lock with `google-adk==2.15.1`, `litellm==1.111.1` (patch bump from 1.111.0), `openai==3.59.0`, `google-genai==2.34.0`, Python 3.12: `verify_frameworks.py --only adk --emit-verified` gives signature ok and expected-class ok for `adk` and `adk.gemini` (actual classes `GovernedLiteLlm` / `GovernedGemini`; live not run); `nox -s "adapter-contract(adk)"` passes (6226 passed, 678 skipped, 31 deselected) and `smoke_example.py adk` passes the conformance kit. The 1.111.1 release notes were not otherwise inspected. No live round-trip was run on litellm 1.111.1. Re-checked offline 2026-12-02 (#1959, promotion to a deep, conformance-gated adapter): on Python 3.12 with `google-adk==2.15.1`, `litellm==1.112.0`, `openai==3.62.2`, `verify_frameworks.py --only adk --emit-verified` gives signature ok and expected-class ok for `adk` and `adk.gemini` (live not run). In the `adk-demo` session, on the new lock `adk-demo-py3.11.txt` (`google-adk==2.15.1`, `litellm==1.111.0`, `openai==3.59.0`, Python 3.11), `python -m examples.adk.main` passes (five tickets, the fifth refused as `PIIDetected` by the simulator's `pii_block:every=5` replay, at least one span per governed call) and the four public conformance scenarios pass in both `in-process` and `server` modes. The demo relies on the framework's own documented `google.adk.agents.LlmAgent(name, model, instruction, on_model_error_callback)`, `google.adk.runners.InMemoryRunner(agent, app_name)` and `Runner.run_async(user_id, session_id, new_message)`; an ADK error callback that raises replaces the model's own error, and the runner drops the LiteLLM exception's `__cause__` chain, which is why the demo's callback classifies the gateway response itself. The live round-trip was not re-run. | 2026-10-13 | #34; `python/scripts/verify_frameworks.py --only adk` (also `--emit-verified`); `python/scripts/verify_frameworks.py --only adk --live`; acceptance group 7 |
| Google ADK (native Gemini) | `google.adk.models.Gemini(model, base_url, client_kwargs={api_key, http_options={base_url, api_version="", headers, timeout, httpx_async_client}})` | VERIFIED (LIVE) | Round-trip through a `Format=Gemini` proxy with `google-adk==2.10.0`, `google-genai==2.25.0`: `generate_content_async` → 200, SSE streaming, and a tool-calling agent run. ADK builds its genai `Client` from `client_kwargs`, and through google-adk 2.12.0 `client_kwargs['http_options']` **replaces** ADK's default `http_options` wholesale, so the adapter passes the full set (from 2.13.0 ADK merges into it instead; see the 2.13.0 re-check below); an injected `httpx_async_client` disables genai's aiohttp path, so buffered and streamed calls both go through the shared `DonkeyAsyncClient`. `api_key` is required by genai and sent as `x-goog-api-key` (gateway-ignored placeholder). `timeout` is milliseconds (`None` would disable it). genai raises its own `google.genai.errors.APIError` whose `.response` is the httpx response, so `classify(exc.response)` works. `Gemini.client_kwargs` first appears in google-adk **2.4.0** (absent in 2.0.0 and 2.3.0, checked 2026-10-01); ADK's pydantic config ignores unknown fields, so on older versions the governed client is dropped silently. The `adk` extra floors at `google-adk>=2.4`, `gemini()` refuses a `Gemini` lacking either field with `_verify.blocked(...)`, and the round-trip test runs in CI at 2.4.0 and the newest release (#735). ADK caches one genai `Client` per event loop, and the shared `DonkeyAsyncClient` keeps one connection pool per loop, so one Donkey serves repeated `asyncio.run(...)` calls (#807). Signature re-checked offline 2026-10-14 with `google-adk==2.12.0`, `google-genai==2.30.1` (#1139): `Gemini` still has `base_url` and `client_kwargs`, `verify_frameworks.py --only adk` reports `adk.gemini` signature ok, and `test_adapter_contract.py::test_streamed_call[adk.gemini]` passes; no live Gemini round-trip was run on 2.12.0. Re-checked offline 2026-10-24 with `google-adk==2.13.0`, `google-genai==2.32.0`, Python 3.12 (#1207): `Gemini` still has `base_url` and `client_kwargs`, and `verify_frameworks.py --only adk --emit-verified` reports `adk.gemini` signature ok and expected-class ok (`isinstance`; actual class `donkey_kit.integrations.adk.GovernedGemini`), live not run. Two 2.13.0 changes were read in the installed source. (1) `Gemini._with_adk_http_options` no longer lets `client_kwargs['http_options']` replace ADK's options wholesale: it fills only the `api_version`, `base_url` and `retry_options` the caller left unset, so the caller's fields win, and it merges ADK's tracking values into the caller's `headers` (`merge_tracking_headers`, which keeps every other header). The adapter sets `base_url` and `api_version` itself, so neither is filled. 2.12.0 already merged the tracking values per request in `generate_content_async`, so the wire is unchanged: an offline capture through `MockTransport` on 2.12.0 and 2.13.0 shows the same `POST <proxy>/models/gemini-2.5-flash:generateContent` with `client_id`, `client_secret`, `x-goog-api-key` and the `x-goog-api-client`/`user-agent` tracking values, differing only in the `google-adk/<version>` token. (2) `_stream_in_caller_scope` iterates the response generator in a copy of the flow's context, so `gemini()` returns the bridged subclass described in the Google ADK row; `test_adk_runner_is_unobserved_but_after_model_callback_sees_it` and `test_adk_streamed_run_after_model_callback_sees_every_response` fail on 2.13.0 without it and pass with it, as they do on 2.12.0 and 2.4.0. A `Gemini` built from `gemini_connection_kwargs()` is not bridged, so on 2.13.0 its callback reads `UNOBSERVED`, unless its class is `last_call_bridged(Gemini)` (#1218, re-checked offline 2026-10-26 with `google-adk==2.13.0`; see the `LiteLlm` row). Streamed usage re-checked offline 2026-10-26 with `google-adk==2.13.0`, `google-genai==2.33.0` (#1219). An earlier offline check saw `donkey.last_call` usage stay `None` for a streamed call. That was the test double: `httpx.Response(content=...)` reads the body when the response is built, so the transport's stream wrapper never scans the SSE events. Delivered event by event, as from the network, the recorded `responses.stream.*` fixture leaves usage `None` in the partial callbacks, and the complete response's callback reads the last event's counts (`total_tokens == 38`). The same holds for `model()` with a chat-completions stream whose last event carries `usage`. `test_adk_streamed_run_after_model_callback_sees_every_response` and `test_adk_model_streamed_run_usage_lands_on_the_complete_response` pin both, and both fail with a `content=` body. No live streamed round-trip was run. No live Gemini round-trip was run on 2.13.0. Re-checked offline 2026-10-25 with `google-adk==2.13.0`, `google-genai==2.33.0`, Python 3.12 (#1215 lock): `verify_frameworks.py --only adk` reports `adk.gemini` signature ok and expected-class ok (`GovernedGemini`), live not run. No live Gemini round-trip was run on `google-genai` 2.33.0. Re-checked offline 2026-10-28 (#1302) on the PR lock (#1305) with `google-adk==2.13.0`, `google-genai==2.33.0`: `verify_frameworks.py --only adk --emit-verified` reports `adk.gemini` signature ok and expected-class ok (`GovernedGemini`), live not run. | 2026-10-01 | #691, #735; `python/scripts/verify_frameworks.py --only adk.gemini --live` against `ddk-gemini-inbound` |
| MS Agent Framework | `agent_framework.openai.OpenAIChatClient(model, base_url, api_key, default_headers)` — the **Responses API** client (`POST /responses`), built by `chat_client(..., api="responses")`; `agent_framework.openai.OpenAIChatCompletionClient(…)` with the same kwargs — the **Chat Completions** client (`POST /chat/completions`), built by `chat_client()` by default (#1043) | VERIFIED (LIVE) | **Live round-trip 2026-10-13** (#34) with `agent-framework==1.21.0`, `agent-framework-openai==1.16.0`, `openai==3.29.0`, on the published `donkey-kit==0.1.3.dev0` (TestPyPI), Python 3.12: one `Agent.run` turn on each client — the default Chat Completions client (`POST /chat/completions`) and the `api="responses"` client (`POST /responses`) — against `ddk-openai-model-routing` (`openai/gpt-5-mini`); acceptance group 7 also ran it on `/chat/completions` against `ddk-pii-masking`, a single `azureopenai/gpt-5-mini` route (Chat Completions client). Offline: construction and `isinstance` against both recorded paths confirmed offline with `agent-framework==1.19.0` / `agent-framework-openai==1.14.4`, and re-checked at `agent-framework==1.21.0` / `agent-framework-openai==1.16.0` / `openai==3.31.0` (#1126): `verify_frameworks.py --only agent_framework` still resolves `OpenAIChatCompletionClient` and `OpenAIChatClient` with signature ok, both accept `model`, `base_url`, `api_key`, `default_headers`, `async_client` and neither accepts `model_id`. The constructor kwarg is `model=` — `model_id` is **not** accepted. `base_url`/`api_key`/`default_headers`/`async_client` are accepted by both, so `connection_kwargs()` serves either. Both chain the openai error as `__cause__` of `ChatClientException` (`OpenAIContentFilterException` for a content-filter 400), so `policy_middleware()` covers both. The default is `/chat/completions` (#1043), the only route every upstream serves (§2 per-upstream route matrix, #894); `/responses` is the opt-in for OpenAI-routed proxies. The switch traces back to an Azure OpenAI route that answered `/responses` with **404** `Resource not found` and `/chat/completions` with 200 in one live probe of `ddk-azure-openai-model-routing` (2026-09-30, #826); re-captured 2026-10-07 as the §2 fixture `src/donkey_kit/simulator/_fixtures/anypoint/azure_openai_routing/` (#896, moved in #895); the `/chat/completions` route itself is recorded in §2 (Chat Completions row). Also confirmed offline at the `agent-framework==1.13.0` extras floor, where the call reaches the proxy (`test_framework_redirects.py`). 1.12.0 constructs but sends elsewhere (§8.3, #743). (Reclassified from a bare `VERIFIED` per #681 — same offline-only evidence class as its peer rows; §0.3 reserves `VERIFIED` for a real-sandbox round-trip.) Re-checked offline 2026-10-16 at `agent-framework==1.22.0` / `agent-framework-openai==1.17.0` / `openai==3.31.0` (#1156): `verify_frameworks.py --only agent_framework` resolves `agent_framework_openai._chat_completion_client.OpenAIChatCompletionClient` and `agent_framework_openai._chat_client.OpenAIChatClient` with signature ok and expected-class ok; the constructor kwarg set was not re-listed. The live round-trip was not re-run. Re-checked offline 2026-10-25 with `agent-framework==1.23.0`, `agent-framework-core==1.23.0`, `agent-framework-openai==1.17.0`, `openai==3.37.0`, `mcp==2.3.0`, `pydantic==2.14.1`, Python 3.12, on the PR lock `adapter-contract-agent_framework-py3.12.txt` (#1203, which also moved `mcp` 1.30.0 → 2.3.0): `verify_frameworks.py --only agent_framework agent_framework.responses --require-installed` resolves `OpenAIChatCompletionClient` and `OpenAIChatClient` with signature ok and expected-class ok (live not run), and both still accept `model`, `base_url`, `api_key`, `default_headers` and `async_client`; the whole suite passes (3588 passed, 182 skipped) and `smoke_example.py agent_framework` passes the conformance kit. `agent-framework-openai` is unchanged at 1.17.0. The live round-trip was not re-run. Re-checked offline 2026-12-08 (#2135, promotion to the conformance-tested tier) in the `agent-framework-demo` session lock (`agent-framework==1.26.0`, `agent-framework-openai==1.18.2`, `openai==3.61.0`, `httpx==0.28.1`, `mcp==2.3.0`, Python 3.11): `verify_frameworks.py --only agent_framework agent_framework.responses --require-installed` reports the signature ok and the expected class ok for both clients (live not run); `examples/agent_framework/main.py` triages five tickets against the simulator, the fifth is refused as the typed `PIIDetected` through `policy_middleware()`, and the local OTLP collector counts at least one span per governed call; `run_conformance()` passes all four scenarios against its `build()` in both `in-process` and `server` modes. The live round-trip was not re-run. | 2026-10-13 | #34, #520, #826 (`verify_frameworks.py --only agent_framework`); `python/scripts/verify_frameworks.py --only agent_framework --live`; acceptance group 7 |
| MS Agent Framework (middleware) | `agent_framework.chat_middleware` decorator; `ChatContext.stream` / `.result`; `ResponseStream.with_pull_context_manager(cm_factory)`; `agent_framework.exceptions.ChatClientException` chaining the openai error as `__cause__` | UNVERIFIED (signature confirmed; pending maintainer `--live` + sign-off) | Confirmed offline with `agent-framework==1.19.0`: `Agent(middleware=[...])` accepts a `@chat_middleware`-marked function (an undecorated `(context, next)` function whose first parameter is not annotated `ChatContext` raises `MiddlewareException: Cannot determine middleware type`). `OpenAIChatClient._handle_request_error` re-raises every openai error as `ChatClientException` from the original, so `policy_middleware()` runs the call inside the typed-refusal bridge (`core/refusals.py`, #724), whose chain walk reaches the `openai.APIStatusError` and classifies its response in core; the adapter's `refusal_translator` sees through `agent_framework.exceptions.AgentFrameworkException` (the base of `ChatClientException`, confirmed offline with `agent-framework-core==1.20.0`), so an unreachable gateway surfaces as `GatewayUnavailable`. A streamed refusal surfaces on the caller's pull, after the middleware has returned; `with_pull_context_manager` wraps each pull, so the same conversion applies. Pinned by `test_agent_framework_policy_middleware.py` on a real `Agent` (one send, typed `PIIDetected` with the run's correlation id, streaming and non-streaming). Re-checked at `agent-framework==1.21.0` / `agent-framework-core==1.21.0` (#1126): the `agent-framework-middleware` session passes, `ResponseStream.with_pull_context_manager(cm_factory)` and `chat_middleware` are unchanged, `ChatClientException` still subclasses `AgentFrameworkException`, and the two streaming fixes in 1.21.0 (delegated provider streams close on release, microsoft/agent-framework#9100; streamed logprobs kept across empty chunks, #8997) change cleanup ordering and one metadata field, not the pull-context wrapping or the exception chain. No live round-trip. Re-checked at `agent-framework==1.22.0` / `agent-framework-core==1.22.0` (#1156): the `agent-framework-middleware` session's test files pass (96 passed, 55 skipped for other frameworks, 0 failed); the 1.22.0 release notes and API surface were not otherwise inspected. Re-checked offline 2026-10-25 at `agent-framework==1.23.0` / `agent-framework-core==1.23.0` (#1203): `_middleware.py` (`chat_middleware`, `ChatContext`) and `exceptions.py` are byte-identical to 1.22.0 (diff of the two wheels), `ResponseStream.with_pull_context_manager(cm_factory)` keeps its signature, and the middleware and typed-refusal-bridge tests pass on the contract lock (50 passed, 42 skipped for other frameworks, 0 failed); the `agent-framework-middleware` CI session passed on the #1206 lock. The 1.23.0 release notes were not otherwise inspected. | 2026-10-16 | #739, #1126, #1156 |
| OpenAI Agents SDK | `agents.OpenAIChatCompletionsModel(model, openai_client=openai.AsyncOpenAI(base_url, api_key, default_headers, http_client, max_retries=0))` | VERIFIED (LIVE) | **Live round-trip 2026-10-13** (#34) with `openai-agents==0.23.1`, `openai==3.29.0`, on the published `donkey-kit==0.1.3.dev0` (TestPyPI), Python 3.12: an `Agent` on the adapter's model, one turn through `Runner.run` (`POST /chat/completions`) against `ddk-openai-model-routing` (`openai/gpt-5-mini`); acceptance group 7 also ran it on `/chat/completions` against `ddk-pii-masking`, a single `azureopenai/gpt-5-mini` route. Offline: construction and `isinstance` against the recorded path confirmed offline with `openai-agents==0.20.0`. Also tested offline with `openai==2.54.0`. Re-checked offline 2026-10-14 (#1142) at `openai==3.31.0` with `openai-agents==0.23.1` (the PR lock): `verify_frameworks.py --only openai_agents` resolves `agents.models.openai_chatcompletions.OpenAIChatCompletionsModel` with the signature ok; `openai.AsyncOpenAI.__init__` still takes `base_url`, `api_key`, `default_headers`, `http_client` (typed `httpx2.AsyncClient | None`) and `max_retries`; the adapter-contract suite and the strict example smoke pass. openai 3.30.0 drains an async HTTP/1.1 stream for at most 0.1 s after `[DONE]` (openai/openai-python#4041); through the bridge the forwarded stream is already consumed, so the drain hits `httpx.StreamConsumed`, which openai catches, and the response is closed rather than pooled. Streams complete with no added latency or hang, as at 3.24.0. The live round-trip was not re-run. Re-checked offline 2026-10-16 (#223, promotion to a deep, conformance-gated adapter) at `openai-agents==0.24.0` with `openai==3.31.0` (the new `openai-agents-demo` lock): `verify_frameworks.py --only openai_agents` resolves the class with the signature ok; the installed constructor is `OpenAIChatCompletionsModel(model, openai_client, should_replay_reasoning_content=None, strict_feature_validation=False, buffer_streamed_tool_calls=False)`, and the adapter passes only `model` and `openai_client`. The demo additionally relies on the framework's own documented `agents.Agent(name, instructions, model, tools)`, `agents.Runner.run(starting_agent, input, *, run_config=…)`, `agents.RunConfig(tracing_disabled=True)` and `agents.RunResult.final_output`, all confirmed present at 0.24.0; `Agent.instructions` accepts a `(RunContextWrapper, Agent) -> str` callable. The four public conformance scenarios and the Runner-level correlation test (`tests/unit/test_openai_agents_correlation.py`) pass against it. The live round-trip was not re-run. Re-checked offline 2026-10-19 (#1171) at `openai==3.35.1` with `openai-agents==0.24.0` (the PR lock, Python 3.12, installed with the adapter-contract recipe): `verify_frameworks.py --only openai_agents` resolves `agents.models.openai_chatcompletions.OpenAIChatCompletionsModel` with the signature ok; `openai.AsyncOpenAI.__init__` still takes `base_url`, `api_key`, `default_headers`, `http_client` (typed `httpx2.AsyncClient | None`) and `max_retries`, and `openai.DefaultAsyncHttpxClient` is still built on `httpx2.AsyncClient`; the full suite (3266 passed, 273 skipped for other frameworks' extras) and the strict example smoke pass. The live round-trip was not re-run. Re-checked offline 2026-10-25 with `openai-agents==0.24.0`, `openai==3.37.0`, `pydantic==2.14.1`, Python 3.12, on the PR lock `adapter-contract-openai-agents-py3.12.txt` (#1205): `verify_frameworks.py --only openai_agents` gives signature ok and expected-class ok (live not run); the whole suite passes (3447 passed, 281 skipped for other frameworks' extras) and `smoke_example.py openai_agents` passes the conformance kit. openai 3.37.0's breaking change is confined to the Decisions and Live types (release notes), which the adapter does not use. The live round-trip was not re-run. Re-checked offline 2026-10-28 (#1304) on the PR lock (#1305) with `openai-agents==0.24.0`, `openai==3.40.0`: `verify_frameworks.py --only openai_agents --emit-verified` gives signature ok and expected-class ok (`agents.models.openai_chatcompletions.OpenAIChatCompletionsModel`; live not run). No `--live` run was made at openai 3.40.0. Re-checked offline 2026-10-29 (#1368) on the PR lock (#1371) with `openai-agents==0.24.0`, `openai==3.41.0`, Python 3.12: `verify_frameworks.py --only openai_agents --emit-verified` gives signature ok and expected-class ok (`agents.models.openai_chatcompletions.OpenAIChatCompletionsModel`; live not run); `nox -s "adapter-contract(openai-agents)"` passes (4147 passed, 383 skipped) and `smoke_example.py openai_agents` passes the conformance kit. No `--live` run was made at openai 3.41.0. | 2026-10-13 | #34; #223; `python/scripts/verify_frameworks.py --only openai_agents` (also `--emit-verified`); `python/scripts/verify_frameworks.py --only openai_agents --live`; acceptance group 7 |
| OpenAI Agents SDK (tool approval, #213) | `agents.function_tool(func, needs_approval=True, failure_error_function=…)` → `FunctionTool.on_invoke_tool(ctx, arguments)`; `RunContextWrapper.is_tool_approved(tool_name, call_id) -> bool | None`; `ToolContext.tool_name` / `.tool_call_id`; `RunResult.interruptions` / `.to_state()`; `RunState.get_interruptions()`, `.approve(item, always_approve=False)`, `.reject(item, always_reject=False, *, rejection_message=None)`, `.to_string()`, `await RunState.from_string(agent, s)`; `ToolApprovalItem.name` / `.call_id` / `.arguments` (JSON str) / `.agent`; a tool error re-raised by the failure function leaves `Runner.run` as `UserError("Error running tool …")` with it as `__cause__` | VERIFIED (LIVE) | Read from installed source and exercised offline against the mocked transport (`tests/unit/test_openai_agents_approvals.py`, `tests/conformance/test_approval_round_trip.py`) at `openai-agents==0.20.0` (floor) and `0.24.0`. A callable `needs_approval` is not called when the arguments do not parse, and the call is held for approval (`agents/util/_approvals.py` `evaluate_function_tool_approval` at 0.24, `agents/run_internal/tool_execution.py` `function_needs_approval` at 0.20), so the adapter sets `True` and records the pending approval in `pending_approvals()`. The gated tool keeps the SDK invoker inside its own and honours the invoker protocol `FunctionTool.__post_init__` / `__copy__` read with `getattr` (`__agents_bind_function_tool__`, same at both versions), so `copy.copy`, `agents.tool_namespace()` and `dataclasses.replace` rebind the gate to the copy; `FunctionTool.__wrapped__` answers only for the SDK's own invoker class, so the tool is re-classed as a `FunctionTool` subclass (supported by `FunctionTool.__copy__`) that reads `__wrapped__` off the gate. `RunState.get_interruptions()` still lists a decided call and no public accessor says whether it was decided, so `approve`/`reject` track decided ids per `RunState` object; each `RunResult.to_state()` builds a new state (over the shared context at 0.20.0, a copied one at 0.24.0), so a decision on another `to_state()` or a `from_string()` state is not seen. Run live 2026-11-29 (#1486): `./run.sh --index pypi --version 0.2.3 --groups frameworks -- -k "approval or approved or gated"` from `donkey-development-kit-acceptance` `develop` @ 9c1c094, `donkey-kit==0.2.3` from PyPI, Python 3.12.16, against the DDK sandbox gateway; none of the tests skipped. `openai-agents==0.26.0` (the offline reads above are at 0.20.0 and 0.24.0). `test_an_agents_sdk_gated_tool_pauses_and_resumes_on_the_adapters_model` and `test_an_agents_sdk_namespaced_gated_tool_pauses_and_resumes_on_responses`, each `[approve]` and `[reject]` (4 passed), on the `framework-agents` and `responses` proxies: the gated tool pauses the run, and `RunState.approve` / `RunState.reject` resume it. | 2026-11-29 | `agents/tool.py` (`function_tool`, `FunctionTool.__post_init__` / `__copy__` / `__wrapped__`, `_FailureHandlingFunctionToolInvoker.__agents_bind_function_tool__`, `tool_namespace`, `default_tool_error_function`); `agents/result.py` (`RunResult.to_state`); `agents/run_state.py` (`RunState`); `agents/run_context.py` (`RunContextWrapper.is_tool_approved`); `agents/tool_context.py` (`ToolContext`); `agents/items.py` (`ToolApprovalItem`); `agents/run_internal/tool_execution.py` (`UserError` wrap); live: acceptance `test_an_agents_sdk_gated_tool_pauses_and_resumes_on_the_adapters_model`, `test_an_agents_sdk_namespaced_gated_tool_pauses_and_resumes_on_responses` |
| Anthropic SDK | `anthropic.AsyncAnthropic(base_url, api_key, default_headers, http_client, max_retries=0)` | VERIFIED (LIVE) | **Live round-trip 2026-10-13** (#34) with `anthropic==1.13.0`, `httpx2==2.13.1`, on the published `donkey-kit==0.1.3.dev0` (TestPyPI), Python 3.12: `messages.create` (`POST /v1/messages`) against the `Format=Anthropic` proxy `ddk-anthropic-inbound` (`claude-haiku-4-5-20251001`), in the harness and in acceptance group 7. Offline: construction and `isinstance` against the recorded path confirmed offline with `anthropic==0.116.0`, and again with `anthropic==0.125.0` and `anthropic==1.9.0` (`httpx2==2.13.1`) after #701. Re-checked offline on 2026-10-14 against the PR lock at `anthropic==1.13.0` (`httpx2==2.13.1`, `openai==3.31.0`, Python 3.12, #1127): `verify_frameworks.py --only anthropic` reports the signature ok; the constructor still takes `base_url`, `api_key`, `default_headers`, `http_client` and `max_retries`; `DefaultAsyncHttpxClient` is still an `httpx2.AsyncClient`; an `httpx` `http_client` is still rejected with `TypeError`; the default `anthropic-version` is still `2023-06-01` (now `ANTHROPIC_API_VERSION` in `_constants.py`, a rename). 1.13.0 also tracks an explicit timeout in a write-only `_timeout_overridden` flag behind a `timeout` property, which changes nothing for this adapter, as it passes no `timeout`. `http_client` is the shared `DonkeyAsyncClient`'s non-owning view on `anthropic<1` (#733) and a bridged `httpx2.AsyncClient` on `anthropic>=1.0` (§8.1). Model id remains per-call; the separately live-verified Anthropic Messages ingress (§2, #304) requires a `Format=Anthropic` proxy. Also tested offline with `openai==2.54.0` (0.116.0) and `openai==3.22.1` (1.9.0). Re-checked offline 2026-10-16 against the PR lock at `anthropic==1.15.0` (`httpx2==2.13.1`, `openai==3.31.0`, Python 3.12, #1161): `verify_frameworks.py --only anthropic` reports the signature ok; the constructor still takes `base_url`, `api_key`, `default_headers`, `http_client` and `max_retries` (it also accepts `auth_token`, `credentials`, `config`, `profile`, `webhook_key`, `open_telemetry` and `middleware`, none of which the adapter passes); `DefaultAsyncHttpxClient` is still an `httpx2.AsyncClient`; an `httpx` `http_client` is still rejected with `TypeError`; the default `anthropic-version` is still `2023-06-01` (`ANTHROPIC_API_VERSION` in `_constants.py`). The live round-trip was not re-run. Re-checked offline 2026-10-22 against the PR lock at `anthropic==2.1.0` (`httpx2==2.16.0`, `openai==3.36.1`, Python 3.12, #1195): `verify_frameworks.py --only anthropic` reports the signature ok and expected-class ok; the constructor still takes `base_url`, `api_key`, `default_headers`, `http_client` and `max_retries`; `DefaultAsyncHttpxClient` is still an `httpx2.AsyncClient`; an `httpx` `http_client` is still rejected with `TypeError`; the whole suite passes (3318 passed, 299 skipped for extras not installed on this leg). **The default `anthropic-version` changed:** 2.0.0 ("add support for new API version 2026-10-21", marked breaking) sets `ANTHROPIC_API_VERSION` to `2026-10-21`, so the client now sends `anthropic-version: 2026-10-21` unless the caller overrides it in `default_headers`. The live round-trip above, and the §2 native-ingress row, were taken with `2023-06-01`. **Live round-trip 2026-10-22** (#1195) with `anthropic==2.1.0`, `httpx2==2.16.0`, Python 3.12, from source on the PR lock: `verify_frameworks.py --only anthropic --live` sends `messages.create` (`POST /v1/messages`) with the new default `anthropic-version: 2026-10-21` through the `Format=Anthropic` proxy `ddk-anthropic-inbound` (`claude-haiku-4-5-20251001`) and gets a completion back, so the gateway passes the new version through. Acceptance group 7 was not re-run. Re-checked offline 2026-10-25 with `anthropic==2.3.0`, `httpx2==2.16.0`, Python 3.12, on the PR lock `adapter-contract-anthropic-py3.12.txt` (#1209): `verify_frameworks.py --only anthropic` gives signature ok and expected-class ok (live not run); the whole suite passes (3438 passed, 299 skipped) and `smoke_example.py anthropic` passes the conformance kit. Per the 2.2.0/2.3.0 changelog, the request-layer changes are limited to beta routes; nothing touches the `AsyncAnthropic` kwargs, `messages.create` or the error classes the adapter uses. No live round-trip was run on 2.3.0. Re-checked offline 2026-12-08 against the committed `constraints/anthropic-demo-py3.11.txt` lock at `anthropic==2.15.0` (`httpx2==2.17.0`, `openai==3.61.0`, Python 3.11, #2136): `verify_frameworks.py --only anthropic` reports the signature ok; live not run. The Scenario-A demo (`examples/anthropic`, `anthropic-demo` job) and the four-scenario conformance run pass on that lock. | 2026-10-22 | #34, #701, #1127, #1161, #1195; `python/scripts/verify_frameworks.py --only anthropic` (also `--emit-verified`); `python/scripts/verify_frameworks.py --only anthropic --live`; acceptance group 7 |
| CrewAI | `crewai.LLM(model="openai/…", base_url, api_key, extra_headers, max_retries=0, interceptor)` → returns `crewai.BaseLLM` (concretely `OpenAICompletion`) | VERIFIED (LIVE) | **Live round-trip 2026-10-13** (#34) with `crewai==1.15.27`, `openai==2.54.0`, on the published `donkey-kit==0.1.3.dev0` (TestPyPI), Python 3.12: an `Agent` on the adapter's LLM, one `Task` through `Crew.kickoff` (`POST /chat/completions`) against `ddk-openai-model-routing` (`openai/gpt-5-mini`); acceptance group 7 also ran it on `/chat/completions` against `ddk-pii-masking`, a single `azureopenai/gpt-5-mini` route. Offline: construction and `isinstance` confirmed offline with `crewai==1.15.22`, `openai==2.54.0` — against the concrete `OpenAICompletion` class the factory returns, **not** `crewai.LLM`. `crewai.LLM.__new__` is a documented factory: an `openai/`-prefixed model with an explicit `base_url` (which `connection_kwargs()` always supplies) routes to and returns `crewai.llms.providers.openai.completion.OpenAICompletion`, CrewAI's native OpenAI provider and a sibling `crewai.BaseLLM` subclass, not a `crewai.LLM` instance (`isinstance(obj, crewai.LLM)` is false; `isinstance(obj, crewai.BaseLLM)` is true). That provider strips the `openai/` prefix and does not go through LiteLLM, which is only the factory's fallback route. `crewai.BaseLLM` (`crewai.llms.base_llm.BaseLLM`, a public top-level export) is the correct common return type and the adapter's annotation, but every provider is one, so the harness pins the concrete `OpenAICompletion` class: a routing change fails the check instead of passing as another `BaseLLM` (#640). The prior `crewai.LLM` expectation and its `CLASS RENAMED` verdict were an artifact of checking against the wrong class, not a real incompatibility. `extra_headers` is not a named `OpenAICompletion` field: `BaseLLM` collects it into `additional_params`, which `OpenAICompletion` merges into its request parameters, so the proxy auth headers arrive by that passthrough rather than a named parameter — the silently-absorbed-kwarg case above (seen on the wire against a local stub server, sync and streaming; not a sandbox round-trip). `max_retries=0` reaches the provider's OpenAI client (a 503 is sent once); CrewAI's own `BaseLLM` rate-limit retry still sends a budget 429 3 times and has no off switch, an asserted exemption confirmed with `crewai==1.15.23` (#734, `tests/unit/test_framework_retries.py`). Re-confirmed 2026-10-12 with `crewai==1.15.27`, `openai==2.54.0` (#1116): the signature check still resolves to `OpenAICompletion`, and the `adapter-contract(crewai)` suite, retry exemption included, passes. Re-confirmed 2026-10-14 with `crewai==1.15.28`, `openai==2.54.0` (#1141): the signature check still resolves to `OpenAICompletion`, and the crewai conformance, retry-exemption and adapter tests pass. The 1.15.28 change the AI impact review flagged, context-window sizes now read from a bundled LiteLLM catalog (crewAIInc/crewAI#8077), does not touch this row: `crewai/llms/providers/openai/completion.py`, `crewai/llms/base_llm.py`, `crewai/llms/retry.py` and `crewai/llms/hooks/transport.py` are byte-identical to 1.15.27 (diff of the two wheels), the `crewai.LLM.__new__` routing is unchanged (docstring-only edit), and the adapter sets no context-window option. The live round-trip above is still the 1.15.27 one; no `--live` run was made at 1.15.28. Re-checked offline 2026-10-25 with `crewai==1.15.30`, `openai==2.54.0`, `mcp==1.30.0`, Python 3.12, on the PR lock `adapter-contract-crewai-py3.12.txt` (#1210): `verify_frameworks.py --only crewai` gives signature ok and expected-class ok (`OpenAICompletion`; live not run); the whole suite passes (3489 passed, 256 skipped) and `smoke_example.py crewai` passes the conformance kit. 1.15.29's LiteLLM-compatible kwargs enter `crewai.LLM.__new__` only through an active `llm_overlay` (`_overlay_mapped`, read in the installed source); without one, `openai/…` still routes to the native `OpenAICompletion` with the adapter's kwargs. No `--live` run was made at 1.15.30. Re-checked offline 2026-10-28 (#1303) on the PR lock (#1305) with `crewai==1.15.32` (`crewai-cli==1.15.32`, `crewai-core==1.15.32`): `verify_frameworks.py --only crewai --emit-verified` gives signature ok and expected-class ok (`crewai.llms.providers.openai.completion.OpenAICompletion`; live not run). No `--live` run was made at 1.15.32. | 2026-10-13 | #34, #640, #1116, #1141; `python/scripts/verify_frameworks.py --only crewai` (also `--emit-verified`); `python/scripts/verify_frameworks.py --only crewai --live`; acceptance group 7 |
| LlamaIndex | `llama_index.llms.openai_like.OpenAILike(model, api_base, api_key, default_headers, is_chat_model=True, is_function_calling_model=True)` | VERIFIED (LIVE) | **Live round-trip 2026-10-13** (#34) with `llama-index-core==0.14.25`, `llama-index-llms-openai-like==0.8.1`, `llama-index-llms-openai==0.8.3`, `openai==2.54.0`, on the published `donkey-kit==0.1.3.dev0` (TestPyPI), Python 3.12: a `FunctionAgent` on the adapter's LLM, one `run` turn (`POST /chat/completions`) against `ddk-openai-model-routing` (`openai/gpt-5-mini`); acceptance group 7 also ran it on `/chat/completions` against `ddk-pii-masking`, a single `azureopenai/gpt-5-mini` route. Offline: construction and `isinstance` against the recorded path confirmed offline with `llama-index-llms-openai-like==0.8.0`. `verify_frameworks.py --only llamaindex` re-run 2026-10-14 on 0.8.1: signature ok, resolves to `llama_index.llms.openai_like.base.OpenAILike`. Also tested offline with `openai==2.54.0`. `http_client` / `async_http_client` carry the SDK's shared client (#740), so every call carries the run's correlation id and `donkey.last_call` is `OBSERVED` after a call. LlamaIndex raises the openai `APIStatusError` on a refusal; `typed_refusals()` converts it to the SDK's typed error. Caveat (#829): LlamaIndex keys reasoning-model handling (`llama_index.llms.openai.utils.O1_MODELS`) and `context_window` (`openai_modelname_to_contextsize`) on the exact bare OpenAI name, and `OpenAILike` defaults `context_window` to 3,900. `LlamaIndexAdapter.llm()` resolves both from the name after one `<provider>/` prefix. A prefixed reasoning model gets `temperature=1.0`, plus `max_completion_tokens` / `reasoning_effort` via `additional_kwargs`. Re-confirmed offline 2026-10-14 against `llama-index-llms-openai==0.8.3` (with `llama-index-workflows==2.26.0`): `O1_MODELS` still keys on the exact bare name (`gpt-5-mini` is in it, `openai/gpt-5-mini` is not), `openai_modelname_to_contextsize` still raises `ValueError` for a prefixed name, and `OpenAILike` still defaults `context_window` to 3,900 and `is_chat_model` to `False`. A prefixed `openai/gpt-5-mini` still resolves to `context_window=400000`, `temperature=1.0`, and `max_tokens` / `reasoning_effort` in `additional_kwargs`. 0.8.3 adds `gpt-6.1-sol` (1,050,000) to `O1_MODELS`, which the adapter picks up from the table. `connection_kwargs()` carries no model, so it does not apply these. Re-checked offline 2026-12-08 against the committed `constraints/llamaindex-demo-py3.11.txt` lock at `llama-index-llms-openai-like==0.9.0` (`llama-index-llms-openai==0.9.0`, `llama-index-core==0.14.26`, `openai==3.61.0`, Python 3.11, #2137): `verify_frameworks.py --only llamaindex --require-installed` reports the signature ok and expected-class ok; live not run. The Scenario-A demo (`examples/llamaindex`, `llamaindex-demo` job) and the four-scenario conformance run pass on that lock. | 2026-10-13 | #34; #829; `python/scripts/verify_frameworks.py --only llamaindex` (also `--emit-verified`); `python/scripts/verify_frameworks.py --only llamaindex --live`; acceptance group 7 |
| Strands | `strands.models.openai.OpenAIModel(model_id, client_args={base_url, api_key, default_headers, http_client, max_retries=0}, stream=False)` | VERIFIED (LIVE) | **Live round-trip 2026-10-13** (#34) with `strands-agents==1.60.0`, `openai==2.54.0`, on the published `donkey-kit==0.1.3.dev0` (TestPyPI), Python 3.12: an `Agent` on the adapter's model, one turn through `invoke_async` (`POST /chat/completions`) against `ddk-openai-model-routing` (`openai/gpt-5-mini`); acceptance group 7 also ran it on `/chat/completions` against `ddk-pii-masking`, a single `azureopenai/gpt-5-mini` route, two turns followed by a `donkey.llm` call on the same `Donkey` (#852). Offline: construction and `isinstance` against the recorded path confirmed offline with `strands-agents==1.60.0` (`verify_frameworks.py --only strands`: signature ok, `OpenAIModel`, with `openai==2.54.0`, #1132; earlier `1.57.1`). `client_args.max_retries=0` reaches the OpenAI client; one send per budget 429 from the model and from `Agent(retry_strategy=None)` confirmed by request count with `strands-agents==1.57.1`, `openai==3.22.1` (#734, `tests/unit/test_framework_retries.py`); re-run with `strands-agents==1.60.0`, `openai==2.54.0` (`strands-agents[openai]` pins `openai<3`): `test_framework_retries.py` and `test_strands_terminal_refusal.py` pass (the `openai==3.22.1` leg was not re-run). Error wrappers, for the typed-refusal bridge (#724): `strands.types.exceptions.ModelThrottledException`, `ContextWindowOverflowException` and `EventLoopException` are each raised `from` the original error and carry no request or response, so the adapter's `refusal_translator` hands their `__cause__` back to `core.refusals.translate()`; confirmed offline with `strands-agents==1.57.2`, re-checked with `1.60.0` (`tests/unit/test_refusal_bridge.py`, passes). Agent throttle retry (#951), read from the installed source of `strands-agents==1.57.2`, and re-read from `1.60.0`, with `openai==2.54.0` (the `openai` extra pins `openai<3`): `OpenAIModel.stream` (`strands/models/openai.py`) raises `ModelThrottledException(str(error)) from error` for an openai error that `classify_openai_error` calls throttling, a 429 included; `Agent(retry_strategy=...)` defaults to `strands.ModelRetryStrategy` (`strands/event_loop/_retry.py`), whose public `is_retryable()` is `isinstance(exception, ModelThrottledException)` and which sets `AfterModelCallEvent.retry` up to `max_attempts=6`; `_handle_model_execution` (`strands/event_loop/event_loop.py`) re-raises a non-retried exception as it is (`raise e`), still so at 1.60.0, which changed `OpenAIModel.stream` (usage read from the `finish_reason` chunk, strands-agents#4851; the `reasoningContent` warning logged once per request, #5016) but not the throttle path (`classify_openai_error`, then `ModelThrottledException(str(error)) from error`), and `event_loop_cycle` re-raises a model-call error without wrapping it in `EventLoopException`. So `model()` returns an `OpenAIModel` subclass whose `stream` (the public `Model.stream` interface) raises `TokenBudgetExceeded` in place of the throttle a budget 429 becomes: a default `Agent` sends it once, and `invoke_async()` and `__call__` raise that same object; a throttle the transport did not send passes through and is retried 3 times under `ModelRetryStrategy(max_attempts=3)`. Confirmed offline by request count with `simulate()` and a loopback proxy (`tests/unit/test_strands_terminal_refusal.py`, `tests/unit/test_framework_retries.py`). Re-checked offline 2026-10-16 with `strands-agents==1.61.1`, `openai==2.54.0` (#1163): `verify_frameworks.py --only strands` reports the signature ok and resolves `OpenAIModel`. The retry, refusal-bridge and throttle-path checks above were not re-run at 1.61.1. Re-checked offline 2026-11-29 with `strands-agents==1.68.0`, `openai==3.59.0` (#1871): `verify_frameworks.py --only strands` reports the signature ok and resolves `OpenAIModel`, and `adapter-contract(strands)` (the whole suite, which holds the retry, refusal-bridge and approval tests above, plus the strict example smoke) and `agents-strands-last-call` pass. Re-checked offline 2026-12-02 (#1960, promotion to a deep, conformance-gated adapter): on Python 3.11 with `strands-agents==1.68.0`, `openai==3.62.2`, `verify_frameworks.py --only strands` gives signature ok and expected-class ok (live not run). In the `strands-demo` session, on the new lock `strands-demo-py3.11.txt` (`strands-agents==1.67.0`, `openai==3.59.0`, Python 3.11), `python -m examples.strands.main` passes (five tickets, the fifth refused as `PIIDetected` by the simulator's `pii_block:every=5` replay, at least one span per governed call) and the four public conformance scenarios pass in both `in-process` and `server` modes. The demo relies on the framework's own documented `strands.Agent(model, system_prompt, callback_handler)` and `Agent.invoke_async(prompt)`; with `stream=False`, `OpenAIModel.stream` sends one non-streamed request and converts the whole `chat.completion` into Strands stream events (read in the installed source). The demo's `run()` classifies the gateway response found on the raised error's cause chain. The live round-trip was not re-run. | 2026-10-13 | #34; `python/scripts/verify_frameworks.py --only strands` (also `--emit-verified`); `python/scripts/verify_frameworks.py --only strands --live`; acceptance group 7 |
| Strands (HITL, #1234) | `strands.hooks.BeforeToolCallEvent.interrupt(name, reason=…)` → `strands.interrupt.InterruptException`; `BeforeToolCallEvent.cancel_tool`; `HookProvider.register_hooks(registry)`; `AgentResult.interrupts`; resume `Agent.invoke_async([{"interruptResponse": {"interruptId", "response"}}])` | VERIFIED (LIVE) | `integrations.strands.ApprovalHook` pauses a `@donkey.tool(approval="required")` call from `BeforeToolCallEvent` with Strands' own interrupt (BG §2.3). Read from the installed source of `strands-agents==1.62.0` and confirmed to behave the same at the `1.57.1` floor: `_Interruptible.interrupt` (`strands/types/interrupt.py`) stores an `Interrupt` keyed `v1:before_tool_call:{toolUseId}:{uuid5(name)}` on `agent._interrupt_state`, returns the stored response when the agent is resumed on an `interruptResponse`, and otherwise raises `InterruptException` (`strands/interrupt.py`); `HookRegistry.invoke_callbacks_async` (`strands/hooks/registry.py`) runs a sync callback in the caller's context and collects every interrupt the callbacks raise, so the concurrent executor (`strands/tools/executors/concurrent.py`) pauses every gated call in a turn together and the sequential one pauses on each in turn; a string `cancel_tool` becomes an error tool result carrying it (`strands/tools/executors/_executor.py`), which is how a rejection reaches the model; a sync tool runs under `asyncio.to_thread` (`strands/tools/decorator.py`), which copies the context, so the approval set in the hook reaches the gate on the worker thread. Offline: `tests/unit/test_strands_approvals.py` (approve sync and async, reject, both executors, retry, a fresh hook, real span events) and the Strands leg of `tests/conformance/test_approval_round_trip.py` pass on both versions. Run live 2026-11-29 (#1486): `./run.sh --index pypi --version 0.2.3 --groups frameworks -- -k "approval or approved or gated"` from `donkey-development-kit-acceptance` `develop` @ 9c1c094, `donkey-kit==0.2.3` from PyPI, Python 3.12.16, against the DDK sandbox gateway; none of the tests skipped. `strands-agents==1.66.0`, proxies `framework-agents` and `pii-detection`. `test_a_strands_approval_resumes_and_a_refused_tool_call_stops_the_agent` passed: a real model asked for the gated `issue_refund`, `ApprovalHook` paused the agent (`stop_reason == "interrupt"`, `reason["correlation_id"]` the pause's run), the tool had not run, and `approve(...)` resumed it; the approved tool's governed call was refused by the PII policy, raised as `PIIDetected` carrying the pause's run id, with the tool run once and no further model turn. Scope: the pause, the approve-resume and the typed refusal are live; `reject` and an approved call that succeeds are not. | 2026-11-29 | live: acceptance `test_a_strands_approval_resumes_and_a_refused_tool_call_stops_the_agent`; offline: `tests/unit/test_strands_approvals.py`; `tests/conformance/test_approval_round_trip.py` |
| Google ADK (HITL, #1235) | `google.adk.plugins.BasePlugin(name)` with `before_tool_callback(*, tool, tool_args, tool_context)` / `after_tool_callback` / `on_tool_error_callback` / `after_run_callback(*, invocation_context)`; `ToolContext.request_confirmation(*, hint, payload)`, `.tool_confirmation`, `.function_call_id`, `.invocation_id`, `.session.events`, `.actions.skip_summarization`; `FunctionTool._context_param_name`; `Event.author`, `.actions.requested_tool_confirmations`; `ToolConfirmation(hint, confirmed, payload)`; the `adk_request_confirmation` function call (`args.originalFunctionCall`, `args.toolConfirmation`); resume on a user `FunctionResponse(id, name="adk_request_confirmation", response={"confirmed", "payload"})`; `App(plugins=[…])` | VERIFIED (LIVE) | `integrations.adk.approval_plugin()` pauses a `@donkey.tool(approval="required")` call (a plain function, which ADK wraps in a `FunctionTool` whose `func` it is) from the plugin's `before_tool_callback` with ADK's own tool confirmation (BG §2.3). Read from the installed source of `google-adk==2.13.0` and confirmed at the `2.4.0` floor: plugin `before_tool_callback` runs before agent callbacks and before ADK's own confirmation gate (`flows/llm_flows/tools/_caller.py` at 2.13, `flows/llm_flows/functions.py` at 2.4); `request_confirmation` stores a `ToolConfirmation` under `actions.requested_tool_confirmations[function_call_id]` (`agents/context.py`), which the flow turns into a long-running `adk_request_confirmation` call, and `skip_summarization` ends the turn instead of calling the model again; on resume the request processor maps the confirmation back to the original call and runs it again with `tool_context.tool_confirmation` set. From 2.13 it accepts the confirmation only if the call is in session history with the same args and a confirmation was requested for it, and does not run a call already answered (`flows/llm_flows/tools/_confirmation.py`). At 2.4.0 it does neither: a user message can carry a forged `adk_request_confirmation` call and resume on it, and the same answer sent twice runs the call twice. So the plugin accepts a confirmation only when an agent-authored session event holds a DDK request for that function-call id and approval id, takes the trace fields from that stored request, and refuses a call that already has a non-placeholder response in the session. It binds the arguments as `FunctionTool.run_async` does: drops keys the function does not take and passes `_context_param_name` (`tool_context` by default) itself; a missing required argument is left to ADK, which answers with an error and does not run the tool. At 2.4.0 `skip_summarization` also puts the paused call's placeholder result on the pause's last event as text (documented in `website/content/hitl/index.mdx`); ADK keeps confirmation calls and responses out of the model's contents (`contents.py`), so the payload's approver never reaches the model; each function call runs on its own task (`_batch_executor.py:187` at 2.13, `functions.py:443` at 2.4) and a sync tool's thread-pool run copies that task's context, so the approval set in the callback reaches the gate and no other call. `TOOL_CONFIRMATION` is experimental but on by default at both versions. Offline: `tests/unit/test_adk_approvals.py` (reject, forged confirmation, replayed answer, a `ToolContext` parameter, no plugin) and the ADK leg of `tests/conformance/test_approval_round_trip.py` (approve, resumed by a fresh plugin and runner) pass at 2.4.0 and 2.13.0. Run live 2026-11-29 (#1486): `./run.sh --index pypi --version 0.2.3 --groups frameworks -- -k "approval or approved or gated"` from `donkey-development-kit-acceptance` `develop` @ 9c1c094, `donkey-kit==0.2.3` from PyPI, Python 3.12.16, against the DDK sandbox gateway; none of the tests skipped. `google-adk==2.15.0` (the offline reads above are at 2.4.0 and 2.13.0), proxies `framework-agents` and `gemini-ingress`. `test_an_adk_gated_tool_pauses_and_runs_once_when_approved`, `test_an_adk_gated_tool_rejected_is_not_run_and_the_model_is_told` and `test_an_adk_approval_sent_twice_runs_the_tool_once`, each on the `model` and `gemini` routes (6 passed). The 2.4.0 forged-confirmation behaviour was not driven live. | 2026-11-29 | live: acceptance `test_an_adk_gated_tool_pauses_and_runs_once_when_approved`, `test_an_adk_gated_tool_rejected_is_not_run_and_the_model_is_told`, `test_an_adk_approval_sent_twice_runs_the_tool_once`; offline: `tests/unit/test_adk_approvals.py`; `tests/conformance/test_approval_round_trip.py` |

#### OpenAI Agents approval identities (#1238)

This updates the tool-approval row above: `_GatedInvoker` uses
`RunContextWrapper.get_approval_status(tool_name, call_id, *, tool_namespace=...,
tool_lookup_key=..., current_invocation=...)`,
not the bare-name `is_tool_approved` query. Status remains **UNVERIFIED
(signature confirmed; pending maintainer `--live` + sign-off)**.

Installed-source and offline checks on 2026-10-26: `openai-agents==0.20.0`
with `openai==2.54.0`, Python 3.11.16, and `openai-agents==0.24.0` (latest)
with `openai==3.37.0`, Python 3.12.16. Both expose the public
`ToolContext.tool_namespace`, `.tool_call`, `.agent`, `FunctionTool.qualified_name`
and `.defer_loading`, and `ToolApprovalItem.qualified_name`, `.tool_namespace`
and `.tool_lookup_key`. The public `ToolApprovalItem(agent, raw_item,
tool_name=..., tool_namespace=..., tool_lookup_key=...)` carries the current
invocation to the approval query. At 0.24.0, `RunContextWrapper.get_approval_status`
requires the owning agent to resolve an agent-owned execution decision;
namespace alone is insufficient. A deferred top-level invocation uses
`tool_lookup_key=("deferred_top_level", name)` and the synthetic namespace
equal to its routed name; the runner may remove that namespace before invoking
the tool, so the invoker retains the bound native tool's public metadata.

`_gated_spec` compares public qualified names and distinguishes deferred
top-level tools from visible same-name tools using `defer_loading` and the
interruption's namespace. No private `_tool_namespace` or private SDK module
is read by the adapter. Evidence: the `test_responses_*` regressions in
`tests/unit/test_openai_agents_approvals.py` use a fake Responses `Model` through
the real `Runner`, covering approval, rejection, unapproved controls,
same-name namespace/deferred collisions with different specs, and serialized
`RunState` restoration. Chat Completions rejects these tool features before
execution. No live gateway check or verification-status promotion is implied.

#### Strands tool-refusal propagation (#1237)

Offline source check, 2026-10-26, with `strands-agents==1.57.1` (floor) and
`1.62.0`: `strands.hooks.AfterToolCallEvent.exception`
preserves the original tool exception. `DecoratedFunctionTool.stream` in
`strands/tools/decorator.py` attaches it to the error `ToolResultEvent`, and
`ToolExecutor._stream` in `strands/tools/executors/_executor.py` passes it to
the after-hook before checking `retry` or emitting the result. An exception
raised by an after-hook is caught once by the executor and passed to a second
after-hook invocation; raising again escapes the tool loop. The concurrent
executor forwards that exception and cancels its other tasks; the event loop
wraps it in `EventLoopException` with the original on `__cause__`.

`integrations.strands.GovernedToolHook` clears the call's approval context,
recovers only governed errors through `core.refusals.translate`, and re-raises
them at this seam. `ApprovalHook` subclasses it (#1446), so either hook types a
tool refusal. The existing `run()` / `@governed` bridge unwraps the event-loop
exception. Ordinary tool errors and human rejections remain error tool results.
Evidence: `tests/unit/test_strands_approvals.py` (sync/async tools, both
executors, both hooks, refusal identity, retry prevention, cleanup, ordinary
failures and the no-hook control),
`tests/unit/test_strands_approval_bookkeeping.py` (framework-free cleanup), and
the `strands.tool` and `strands.governed_tool` surfaces in
`tests/conformance/test_typed_refusal_bridge.py` (PII refusal, model
substitution and transport failure, both bridge scopes and the bridge-disabled
control). No live gateway check or verification-status
promotion is implied.

#### OpenAI Agents SDK tracing opt-out (#1434)

The adapter, `frameworks/openai.mdx` and `examples/openai_agents` tell callers
to turn off the Agents SDK's own tracing. Read from installed source on
2026-10-29 at `openai-agents==0.20.0` (floor) and `0.24.0`:

- `agents.tracing.processors.BackendSpanExporter` posts to
  `_OPENAI_TRACING_INGEST_ENDPOINT = "https://api.openai.com/v1/traces/ingest"`.
  It uses a key from `set_tracing_export_api_key`, from `set_default_openai_key`
  or `set_default_openai_client` (both default `use_for_tracing=True`), or from
  `OPENAI_API_KEY`. With no key it logs a warning and skips the export.
- `RunConfig.trace_include_sensitive_data` defaults to
  `OPENAI_AGENTS_TRACE_INCLUDE_SENSITIVE_DATA`, which is `"true"` when unset. With
  it on, `OpenAIChatCompletionsModel` records the input messages and the output
  on its generation span.
- There are three opt-outs, all public. `agents.set_tracing_disabled(disabled)`
  (also `agents.tracing.set_tracing_disabled`) works process-wide.
  `agents.RunConfig(tracing_disabled=True)` works per run. The
  `OPENAI_AGENTS_DISABLE_TRACING` env var (`true`/`1`, case-insensitive) is read by
  `DefaultTraceProvider` on its first use, and a `set_tracing_disabled` call
  takes precedence over it.

Neither version has a public getter for the effective state, so the adapter
does not check or log it. It does not change the setting either (ADR 0010).
This is an offline source read; no live export was observed.

#### Anthropic release lock re-check (2026-11-03, #1554)

The Anthropic adapter-contract lock now pins `anthropic==2.4.0` with
`httpx2==2.16.0`, `mcp==2.3.0` and `openai==3.42.1`. On Python 3.12,
`verify_frameworks.py --only anthropic --require-installed --emit-verified`
confirms construction and the expected `anthropic.AsyncAnthropic` class.
`nox -s 'adapter-contract(anthropic)'` passes (4,888 passed, 539 skipped,
27 deselected), including the strict example smoke and conformance kit.
The pinned-version descriptor fixture comparison is skipped because its capture
is from 2.3.0; the descriptor shape tests still run. The release adds analytics,
spend-limit and RBAC methods and fixes parameter validation; the existing adapter
needs no constructor or transport changes. These are offline checks, not a new
live Messages API round-trip or a re-capture of the MCP binding fixture.
The historical live and local-capture evidence above remains unchanged.

#### LangChain Core release lock re-check (2026-11-03, #1555)

Both LangGraph locks now pin `langchain-core==1.7.4`, alongside
`langgraph==1.2.19`, `langchain-openai==1.7.3` and `openai==3.42.1`.
On Python 3.12,
`verify_frameworks.py --only langgraph --require-installed --emit-verified`
confirms construction and the expected `langchain_openai.ChatOpenAI` class.
`nox -s 'adapter-contract(langgraph)'` passes (4,925 passed, 535 skipped,
27 deselected), including the strict example smoke and conformance kit.
The pinned-version descriptor fixture comparison is skipped because no capture
exists at 1.7.4; the descriptor shape tests still run. `nox -s langgraph-demo`
also passes on Python 3.11, with conformance 4/4 in both in-process and server
modes. The release fixes mutation of message content in the Anthropic translator;
it does not require changes to the adapter's constructor kwargs. These are
offline checks, not a new live gateway round-trip or MCP fixture capture.
The historical live and local-capture evidence above remains unchanged.

#### Framework-release lock re-check (2026-11-02, #1523)

The coordinated refresh covers #1517 and #1523-#1526. On Python 3.12,
`verify_frameworks.py --require-installed --emit-verified --only <framework>`
confirmed construction and the expected native class for each of these locked
stacks:

| Framework | Installed packages | Offline evidence |
|---|---|---|
| LangGraph | `langgraph==1.2.19`, `langchain-core==1.7.3`, `langchain-openai==1.7.3`, `openai==3.42.1` | `adapter-contract(langgraph)` and its strict example smoke pass; `langgraph-demo` passes on Python 3.11, including conformance 4/4 in both modes |
| OpenAI Agents SDK | `openai-agents==0.24.0`, `openai==3.42.1` | `adapter-contract(openai-agents)` and its strict example smoke pass; `openai-agents-demo` passes on Python 3.11, including conformance 4/4 in both modes |
| Strands | `strands-agents==1.63.0`, `openai==3.42.1`, `mcp==2.3.0` | `adapter-contract(strands)` and its strict example smoke pass; `agents-strands-last-call` passes |
| MS Agent Framework | `agent-framework==1.24.0`, `agent-framework-core==1.24.0`, `agent-framework-openai==1.18.0`, `openai==3.42.1` | Both Chat Completions and Responses constructors pass the signature check; `adapter-contract(agent_framework)`, its strict example smoke, and `agent-framework-middleware` pass |

Strands now resolves naturally with OpenAI 3.x and exercises the reusable
`httpx2` bridge described in section 8.1; the earlier `openai<3` observations
above describe the older Strands releases, not this lock. The other four
adapter-contract legs (ADK, Anthropic, CrewAI, LlamaIndex) also pass after the
refresh. These are offline checks against the local simulator and mock
transports, not new live captures. The historical live evidence and the
signature-only approval/middleware statuses above are unchanged.

#### CrewAI release re-check (2026-11-04, #1582)

The CrewAI contract lock now selects `crewai==1.15.35` with `crewai-cli`,
`crewai-core`, and `crewai-tools` at the same version. On Python 3.12,
`verify_frameworks.py --only crewai --require-installed --emit-verified`
confirms construction and the expected native `OpenAICompletion` class.
`nox -s 'adapter-contract(crewai)'` passes (5,234 passed, 631 skipped,
28 deselected), including the strict example smoke. The pinned-version
descriptor fixture comparison is skipped because no capture exists at 1.15.35;
the descriptor shape tests still run. These are offline checks, not a new live
gateway round-trip or fixture capture. Historical evidence and verification
statuses remain unchanged.

#### LiteLLM release re-check (2026-11-04, #1581)

The ADK contract lock now selects `litellm==1.108.0`. On Python 3.12,
`verify_frameworks.py --only adk --require-installed --emit-verified` confirms
both the LiteLLM and Gemini constructors and their expected native classes.
`nox -s 'adapter-contract(adk)'` passes (5,299 passed, 546 skipped,
28 deselected), including the strict example smoke. These are offline checks
against the local simulator and mock transports, not a new live gateway
round-trip. Historical live evidence and verification statuses remain unchanged.

#### OpenAI release re-check (2026-11-04, #1583)

The 17 contract and CI locks previously selecting `openai==3.42.1` now select
`openai==3.45.0`; stacks requiring OpenAI 1.x or 2.x remain unchanged. On
Python 3.12, `verify_frameworks.py --only openai_agents --require-installed
--emit-verified` confirms construction and the expected native
`OpenAIChatCompletionsModel` class. `nox -s 'adapter-contract(openai-agents)'`
passes (5,185 passed, 690 skipped, 27 deselected), including the strict example
smoke. `openai-agents-demo` passes on Python 3.11, including conformance 4/4 in
both in-process and server modes. The LangGraph, Strands, MS Agent Framework,
and Anthropic adapter-contract legs and their strict example smokes also pass,
as do `agents-strands-last-call`, `agent-framework-middleware`, and
`langgraph-demo` (conformance 4/4 in both modes). These are offline checks against the local
simulator and mock transports, not a new live gateway round-trip. Historical
live evidence and verification statuses remain unchanged.

#### MS Agent Framework release re-check (2026-11-08, #1659)

The MS Agent Framework contract lock now selects `agent-framework==1.25.0`,
`agent-framework-core==1.25.0` and `agent-framework-openai==1.18.1`, with
`openai==3.46.0` (the lock moved in #1664 together with its co-bumped
`agent-framework-*` packages). On Python 3.12, `verify_frameworks.py --only
agent_framework agent_framework.responses --require-installed --emit-verified`
confirms construction and the expected native class for both
`OpenAIChatCompletionClient` and `OpenAIChatClient`. `nox -s
'adapter-contract(agent_framework)'` passes (5,967 passed, 400 skipped,
28 deselected), including the strict example smoke, and `nox -s
agent-framework-middleware` passes (97 passed, 69 skipped). The 1.25.0 release
notes were not otherwise inspected. These are offline checks against the local
simulator and mock transports, not a new live gateway round-trip. Historical
live evidence and verification statuses remain unchanged.

#### LiteLLM release re-check (2026-11-08, #1658)

The ADK contract lock now selects `litellm==1.108.3` (patch bump from 1.108.2),
with `google-adk==2.14.0` and `openai==3.46.0`. On Python 3.12,
`verify_frameworks.py --only adk --require-installed --emit-verified` confirms
both the LiteLLM and Gemini constructors and their expected native classes
(`GovernedLiteLlm`, `GovernedGemini`). `nox -s 'adapter-contract(adk)'` passes
(5,563 passed, 674 skipped, 28 deselected), including the strict example smoke.
The 1.108.3 release notes were not otherwise inspected. These are offline checks
against the local simulator and mock transports, not a new live gateway
round-trip. Historical live evidence and verification statuses remain unchanged.

#### LangChain Core release re-check (2026-11-12, #1703)

The PR CI lock refresh merged in #1705 (`a74f858a`) selects
`langchain-core==1.8.0`, superseding the `1.7.7` requested by #1703. The
LangGraph adapter-contract lock pairs it with `langgraph==1.2.20`,
`langchain-openai==1.7.4`, `openai==3.49.0` and `pydantic==2.14.3`.
On Python 3.12.16, a fresh `nox -s 'adapter-contract(langgraph)'` run against
that merged lock passes (5,709 passed, 811 skipped, 30 deselected), including
the strict example smoke and conformance kit. In the same environment,
`verify_frameworks.py --only langgraph --require-installed --emit-verified`
confirms construction and the expected `langchain_openai.ChatOpenAI` class
(`langchain_openai.chat_models.base.ChatOpenAI`).

The earlier local review at bot head `91fe2490` also passed the adapter-contract
suite (5,709 passed, 811 skipped, 30 deselected), strict smoke and offline
signature/expected-class checks on this framework stack. That review used
`coverage==7.17.2`; the merged lock and the fresh re-check above use
`coverage==7.17.3`. The earlier run is not evidence for that final coverage pin.

The [1.7.7 release notes](https://github.com/langchain-ai/langchain/releases/tag/langchain-core%3D%3D1.7.7)
record a nesting-depth cap in `load()`. The
[1.8.0 release notes](https://github.com/langchain-ai/langchain/releases/tag/langchain-core%3D%3D1.8.0)
drop Python 3.10 support (Core now requires Python 3.11+) and add decision
models. These release-note changes were not separately exercised here; the
offline checks above do not imply a new adapter impact. DDK retains its Python
3.10 floor and floor-only extras: the
[Python 3.10 fresh-resolve CI leg](https://github.com/Donkey-Development-Kit/donkey-development-kit/actions/runs/43273960018/job/131377304032)
passes with the eligible older `langchain-core==1.7.7`, not Core 1.8.0.
The [merged-head CI run](https://github.com/Donkey-Development-Kit/donkey-development-kit/actions/runs/43273960018)
at `a74f858a` is green.

These are offline checks against the local simulator and mock transports.
**No live re-check was run** and no MCP fixture was re-captured. The historical
LangGraph `VERIFIED (LIVE)` row, its tested versions and all verification
statuses remain unchanged. No public behavior or status changes, so the mapped
LangGraph, configuration and unsupported-boundary website pages need no update.

#### OpenAI release re-check (2026-11-12, #1704)

The lock refresh in #1705 now selects `openai==3.49.0`; the OpenAI Agents
contract lock pairs it with `openai-agents==0.24.0`, `httpx==0.28.1` and
`httpx2==2.16.0`. On Python 3.12.16, the prior bot-head `91fe2490` check
passed `adapter-contract(openai-agents)` (5,708 passed, 814 skipped,
30 deselected), the strict example smoke and the offline signature check for
`OpenAIChatCompletionsModel`.

Re-run locally against the current #1705 lock at `a74f858a` on Python 3.12.16:
`uvx nox --envdir .nox --no-reuse-existing-virtualenvs -s
'adapter-contract(openai-agents)'` passes with the same 5,708 passed,
814 skipped and 30 deselected, including the strict example smoke and
conformance kit. In that session's environment, `verify_frameworks.py --only
openai_agents --require-installed --emit-verified` confirms construction and
the expected `agents.OpenAIChatCompletionsModel` class (actual path:
`agents.models.openai_chatcompletions.OpenAIChatCompletionsModel`); its
offline-only verdict is `UNVERIFIED (signature confirmed)`, with live not run.

The [OpenAI v3.49.0 release notes](https://github.com/openai/openai-python/releases/tag/v3.49.0)
add typed async function tools and fix microphone recordings to encode valid
PCM WAV. Those release-note changes are not runtime claims about DDK's adapter.
The LlamaIndex locks also now select `openai==3.49.0` with
`llama-index-llms-openai==0.8.4`: [upstream PR #24138](https://github.com/run-llama/llama_index/pull/24138)
lifts the `openai<3` ceiling to `<4` and fixes the private schema-helper import
removed in OpenAI 3.40+. [CI run 43244153291](https://github.com/Donkey-Development-Kit/donkey-development-kit/actions/runs/43244153291)
on #1705's pre-merge head `48236233` is green across all gates, including
`llamaindex-transport` and `adapter-contract(llamaindex)`. These are CI results,
not local LlamaIndex test results for this re-check.

All local checks above are offline against the local simulator and mock
transports; no live gateway call or new fixture capture was made. Historical
live evidence and verification statuses remain unchanged.

#### LiteLLM release re-check (2026-11-12, #1706)

The ADK contract lock `python/constraints/adapter-contract-adk-py3.12.txt`,
refreshed in #1705, selects `litellm==1.109.1`, superseding the 1.109.0
release that triggered #1706. The installed stack is `google-adk==2.14.0`,
`google-genai==2.34.0`, `openai==3.49.0`, `httpx==0.28.1` and
`httpx2==2.16.0`, on Python 3.12.16.

The earlier offline run at lock-refresh revision `91fe2490` passed
`adapter-contract(adk)` (5,796 passed, 677 skipped, 31 deselected), its strict
four-scenario example smoke, and the `adk` / `adk.gemini` signature and
expected-class checks. A fresh run against the final #1705 lock gives the same
test counts and passes the strict smoke. In that session's environment,
`verify_frameworks.py --only adk --require-installed --emit-verified` confirms
construction and the expected `google.adk.models.lite_llm.LiteLlm` and
`google.adk.models.Gemini` classes; the returned subclasses are
`GovernedLiteLlm` and `GovernedGemini`. Both runs are offline evidence, not
new live verification. `LITELLM_LOCAL_MODEL_COST_MAP=True` prevents LiteLLM's
remote cost-map fetch during the re-check.

The [1.109.0 release notes](https://github.com/BerriAI/litellm/releases/tag/v1.109.0)
include SDK-relevant OpenAI exception mapping, streaming fixes and cleanup of
evicted aiohttp SDK clients. The
[1.109.1 release](https://github.com/BerriAI/litellm/releases/tag/v1.109.1)
backports [proxy request-body authentication hardening](https://github.com/BerriAI/litellm/pull/51264):
credential fields such as `client_id` and `client_secret` are restricted in
request bodies. That is LiteLLM proxy-server behavior, not a change to the
DDK SDK's consumer-auth request headers sent to an Anypoint proxy. These
release-note changes were read, not individually verified by this re-check;
the passing tests establish the existing adapter contract against the locked
stack, not coverage of every upstream fix.

No adapter, consumer behavior, support depth or verification status changes.
The historical live evidence remains unchanged: no live gateway call, live
re-check or new fixture capture was performed.

#### Anthropic release re-check (2026-11-12, #1707)

The lock refresh in #1705 already selects `anthropic==2.8.0` in
`python/constraints/adapter-contract-anthropic-py3.12.txt`, with
`openai==3.49.0`, `httpx==0.28.1` and `httpx2==2.16.0`. On Python 3.12.16,
the prior check at `91fe2490` passed `adapter-contract(anthropic)` (5,653
passed, 824 skipped, 30 deselected), the strict four-scenario example smoke,
and the `anthropic.AsyncAnthropic` signature check. Re-running the current
lock at `a74f858a` on 2026-11-12 gives the same final counts: 5,653 passed,
824 skipped, 30 deselected. The strict `smoke_example.py anthropic` passes,
and all four offline conformance scenarios pass. The pinned-version descriptor
fixture comparison is skipped because no capture exists at 2.8.0; the
descriptor shape tests still run.

`verify_frameworks.py --only anthropic --require-installed --emit-verified`
confirms construction and the expected `anthropic.AsyncAnthropic` class.
Installed-signature inspection confirms `base_url`, `api_key`,
`default_headers`, `http_client` (typed `httpx2.AsyncClient | None`) and
`max_retries` remain accepted constructor parameters. The adapter needs no
constructor or transport changes. The minimum pre-PR sessions
`typecheck-and-lint`, `test-3.11`, `new-dependencies` and `commit-identities`
also pass.

The upstream [v2.7.0 release notes](https://github.com/anthropics/anthropic-sdk-python/releases/tag/v2.7.0)
describe API-error copying/unpickling fixes and provider-specific fixes for
Bedrock, Vertex and Foundry. The
[v2.8.0 release notes](https://github.com/anthropics/anthropic-sdk-python/releases/tag/v2.8.0)
add administrative Claude Tag analytics/settings APIs and harden Bedrock,
Vertex and Google Cloud path handling. These release-note observations are
not evidence of new runtime validation by DDK, and those provider-specific
and administrative paths were not separately exercised here.

This is a docs-only evidence update: all checks above are offline, against
mock transports and captured fixtures. **No live re-check was performed**:
neither a new Messages API gateway round-trip nor an MCP fixture re-capture
is claimed. The historical `VERIFIED (LIVE)` row, earlier live/local evidence
and verification statuses remain unchanged.

#### CrewAI release re-check (2026-11-13, #1713)

The lock refresh in #1705 (`a74f858a`) already selects `crewai==1.15.40`,
`crewai-cli==1.15.40`, `crewai-core==1.15.40` and `crewai-tools==1.15.40`
in `python/constraints/adapter-contract-crewai-py3.12.txt`. A fresh local
`nox -s 'adapter-contract(crewai)'` run at `be39000e` on Python 3.12.16
passes: 5,730 passed, 763 skipped, 31 deselected. The installed stack includes
`openai==2.54.0`, `httpx==0.28.1`, `httpx2==2.16.0`, `mcpadapt==0.1.20`
and `mcp==1.30.0`. The strict example smoke builds the native object and
passes the conformance kit. In that same environment,
`verify_frameworks.py --only crewai --require-installed --emit-verified`
confirms construction and the expected
`crewai.llms.providers.openai.completion.OpenAICompletion` class; its
offline-only verdict is `UNVERIFIED (signature confirmed)`, with live not run.

The pinned-version descriptor fixture comparison is skipped because no capture
exists at CrewAI 1.15.40; the descriptor shape tests still run. The suite emits
a `PytestUnhandledThreadExceptionWarning` from MCPAdapt's background thread
during `test_cross_origin_redirect_never_forwards_the_credential[crewai]`:
the MCP client raises `HTTPStatusError` for the unfollowed redirect. The test
passes, but this run is not evidence of warning-free background cleanup.

The upstream [1.15.40 release notes](https://github.com/crewAIInc/crewAI/releases/tag/1.15.40)
describe removal of ChromaDB from the embedding-function layer, historical
state lookup by row ID, JSONL RAG discovery, JSON-by-default standalone-agent
scaffolding, and async `after_llm_call` hook and unresolved AMP-app fixes.
These release-note changes were read, not individually exercised by this
re-check. The passing checks establish the existing DDK adapter contract
against the locked stack, not coverage of every upstream change.

All checks above are offline against the local simulator and mock transports.
**No live re-check or new fixture capture was performed.** Historical live
evidence, verification statuses, and CrewAI's `connection_kwargs()` support
depth remain unchanged. No adapter or public behavior changed, so the mapped
CrewAI, configuration and unsupported-boundary website pages need no update.

#### Google ADK release re-check (2026-11-13, #1721)

The lock refresh in #1726 (merged as `c6a2c74b`; tested at its head `f329a679`, same tree) selects `google-adk==2.14.1` in
`python/constraints/adapter-contract-adk-py3.12.txt`, with
`google-genai==2.34.0`, `litellm==1.109.1`, `openai==3.50.0`, `httpx==0.28.1`
and `httpx2==2.16.0`. A fresh local install of that lock (the
`adapter-contract` install command, `.[llm,local,adk]` with the `contract-adk`
group) on Python 3.12.16 passes the whole suite: 5,796 passed, 677 skipped,
31 deselected. `scripts/smoke_example.py adk` builds the native object and
passes the conformance kit. `verify_frameworks.py --only adk --require-installed
--emit-verified` confirms construction and the expected
`google.adk.models.lite_llm.LiteLlm` and `google.adk.models.Gemini` classes;
the returned subclasses are `GovernedLiteLlm` and `GovernedGemini`, and the
offline-only verdict for both `adk` and `adk.gemini` is `UNVERIFIED (signature
confirmed)`, with live not run. `LITELLM_LOCAL_MODEL_COST_MAP=True` prevents
LiteLLM's remote cost-map fetch during the re-check.

The [2.14.1 release notes](https://github.com/google/adk-python/releases/tag/v2.14.1)
list a single bug fix: FastAPI's native tracing is turned off on Agent Engine.
DDK's adapter does not use the ADK FastAPI server or Agent Engine deployment,
so this was read, not exercised by this re-check; the passing tests establish
the existing adapter contract against the locked stack, not coverage of every
upstream change.

#### MS Agent Framework release re-check (2026-11-13, #1722)

The lock refresh in #1726 (merged as `c6a2c74b`; tested at its head `f329a679`, same tree) selects `agent-framework==1.26.0`,
`agent-framework-core==1.26.0` and `agent-framework-openai==1.18.2` in
`python/constraints/adapter-contract-agent_framework-py3.12.txt` and
`agent-framework-middleware-py3.12.txt`, with `openai==3.50.0`, `mcp==2.3.0`,
`httpx==0.28.1` and `httpx2==2.16.0`. A fresh local install on Python 3.12.16
mirroring the `adapter-contract` install command confirms those versions. The
full suite (`pytest -q` with `DONKEY_CONTRACT_EXTRA=agent_framework`) passes:
6,220 passed, 402 skipped, 31 deselected, and the strict example smoke builds
the native object and passes the conformance kit. In that environment,
`verify_frameworks.py --only agent_framework agent_framework.responses
--require-installed --emit-verified` confirms construction and the expected
native class for both `OpenAIChatCompletionClient` (actual path
`agent_framework_openai._chat_completion_client.OpenAIChatCompletionClient`)
and `OpenAIChatClient` (`agent_framework_openai._chat_client.OpenAIChatClient`);
the offline-only verdict for both is `UNVERIFIED (signature confirmed)`, with
live not run. `nox -s agent-framework-middleware` passes (97 passed, 69 skipped).

The pinned-version descriptor fixture comparison is skipped because no capture
exists at agent-framework 1.26.0; the descriptor shape tests still run.

The upstream [python-1.26.0 release notes](https://github.com/microsoft/agent-framework/releases/tag/python-1.26.0)
were read. Items nearest DDK's adapter are Core fixes to Pydantic tool-result
serialization and alias-keyed structured output, run-level tool approval
isolation when an agent is exposed as a tool, and OpenAI-package changes that
bind FIDES policy state to service-history continuations (Core 1.26 floor for
`agent-framework-openai`). The release also deprecates the experimental
`MemoryContextProvider` and `MemoryStore` family, makes GitHub Copilot and
Hyperlight changes marked BREAKING, and widens dependency ranges for
Anthropic 2.x and Google GenAI 3.x. DDK uses none of the deprecated or
breaking packages. These release-note changes were read, not individually
exercised by this re-check; the passing checks establish the existing DDK
adapter contract against the locked stack, not coverage of every upstream
change.

#### OpenAI release re-check (2026-11-13, #1725)

The nightly lock refresh in #1726 (merged as `c6a2c74b`; tested at its head `f329a679`, same tree) moves `openai` from 3.49.0 to
`openai==3.50.0` in `python/constraints/adapter-contract-openai-agents-py3.12.txt`;
the same pin pairs it with `openai-agents==0.24.0`, `httpx==0.28.1` and
`httpx2==2.16.0`. The refresh also moves `pytest-asyncio` to 1.5.0 and `ruff`
to 0.17.5. A fresh install on Python 3.12.16 with that lock (the
`adapter-contract` install command for the `openai-agents` extra) confirms
`openai 3.50.0`. The whole suite passes: 5,708 passed, 814 skipped, 30 deselected.
The strict example smoke builds the native object and passes the conformance
kit. In that same environment,
`verify_frameworks.py --only openai_agents --require-installed --emit-verified`
confirms construction and the expected `agents.OpenAIChatCompletionsModel` class
(actual path: `agents.models.openai_chatcompletions.OpenAIChatCompletionsModel`);
its offline-only verdict is `UNVERIFIED (signature confirmed)`, with live not run.

The [OpenAI v3.50.0 release notes](https://github.com/openai/openai-python/releases/tag/v3.50.0)
list one feature, exposing reasoning input transformations on responses, plus a
CI action bump and a review-handoff documentation change. DDK uses none of
these surfaces, and they were read, not individually exercised by this re-check.
The passing checks establish the existing DDK adapter contract against the
locked stack, not coverage of every upstream change.

All checks above are offline against the local simulator and mock transports.
**No live re-check or new fixture capture was performed.** Historical live
evidence and verification statuses remain unchanged. No adapter or public
behavior changed, so the mapped ADK, configuration and unsupported-boundary
website pages need no update.

#### LangGraph release re-check (2026-11-13, #1724)

The PR CI lock refresh in #1726 (merged as `c6a2c74b`; tested at its head `f329a679`, same tree) selects `langgraph==1.2.21` in
`python/constraints/adapter-contract-langgraph-py3.12.txt`, paired with
`langchain-core==1.8.0`, `langchain-openai==1.7.4`, `openai==3.50.0`,
`httpx==0.28.1`, `httpx2==2.16.0`, `pydantic==2.14.3` and `coverage==7.17.3`.
A fresh Python 3.12.16 venv installed with that constraint file (the
`adapter-contract` install command) reports `langgraph 1.2.21`. Its full
`pytest -q` passes: 5,709 passed, 811 skipped, 30 deselected. The strict
`smoke_example.py langgraph` builds the native object and passes the
conformance kit. In the same environment, `verify_frameworks.py --only
langgraph --require-installed --emit-verified` confirms construction and the
expected `langchain_openai.ChatOpenAI` class
(`langchain_openai.chat_models.base.ChatOpenAI`); its offline-only verdict is
`UNVERIFIED (signature confirmed)`, with live not run.

The [langgraph 1.2.21 release notes](https://github.com/langchain-ai/langgraph/releases/tag/1.2.21)
list `get_subgraphs` whole-namespace-segment matching, reading an undeclared
subgraph namespace with the parent graph, an `UnknownInterruptError` docs
clarification that each `interrupt()` call has its own id, and dependency bumps.
These changes were read, not individually exercised by this re-check. DDK's
LangGraph adapter uses `interrupt()` and `Command(resume=...)` for approvals and
does not call `get_subgraphs`; the passing checks establish the existing adapter
contract against the locked stack, not coverage of every upstream change.
DDK retains its Python 3.10 floor and floor-only extras: the
[`all-extra-resolves (3.10)` CI job](https://github.com/Donkey-Development-Kit/donkey-development-kit/actions/runs/43443601890)
passes at `f329a679`, as does `adapter-contract (langgraph)` in that run.

These are offline checks against the local simulator and mock transports.
**No live re-check was run** and no MCP fixture was re-captured. The historical
LangGraph `VERIFIED (LIVE)` row, its tested versions and all verification
statuses remain unchanged. No public behavior or status changes, so the mapped
LangGraph, configuration and unsupported-boundary website pages need no update.

#### CrewAI release re-check (2026-11-13, #1723)

The lock refresh in #1726 (merged as `c6a2c74b`; tested at its head `f329a679`, same tree) selects `crewai==1.15.41`,
`crewai-cli==1.15.41`, `crewai-core==1.15.41` and `crewai-tools==1.15.41`
in `python/constraints/adapter-contract-crewai-py3.12.txt`. A fresh local
`nox -s 'adapter-contract(crewai)'` run at `f329a679` on Python 3.12.16
passes: 5,730 passed, 763 skipped, 31 deselected. The installed stack includes
`openai==2.54.0`, `httpx==0.28.1`, `httpx2==2.16.0`, `mcpadapt==0.1.20`
and `mcp==1.30.0`. The strict example smoke builds the native object and
passes the conformance kit. In that same environment,
`verify_frameworks.py --only crewai --require-installed --emit-verified`
confirms construction and the expected
`crewai.llms.providers.openai.completion.OpenAICompletion` class; its
offline-only verdict is `UNVERIFIED (signature confirmed)`, with live not run.

The pinned-version descriptor fixture comparison is skipped because no capture
exists at CrewAI 1.15.41; the descriptor shape tests still run. The suite again
emits a `PytestUnhandledThreadExceptionWarning` from MCPAdapt's background
thread during
`test_cross_origin_redirect_never_forwards_the_credential[crewai]`: the MCP
client raises `HTTPStatusError` for the unfollowed redirect. The test passes,
but this run is not evidence of warning-free background cleanup.

The upstream [1.15.41 release notes](https://github.com/crewAIInc/crewAI/releases/tag/1.15.41)
describe approved private URL hosts, a PyMuPDF 2.x dependency fix, preserved
step outputs across a human-feedback resume, stripping of the `cache_breakpoint`
marker on the LiteLLM path, and a URL-read test cleanup. These release-note
changes were read, not individually exercised by this re-check. The passing
checks establish the existing DDK adapter contract against the locked stack,
not coverage of every upstream change.

All checks above are offline against the local simulator and mock transports.
**No live re-check or new fixture capture was performed.** Historical live
evidence, verification statuses, and CrewAI's `connection_kwargs()` support
depth remain unchanged. No adapter or public behavior changed, so the mapped
CrewAI, configuration and unsupported-boundary website pages need no update.

#### CrewAI promotion evaluation (2026-12-08, #2138)

CrewAI was evaluated for promotion to conformance-tested, and not promoted. The
latest PyPI release is `crewai==1.15.50`; the lock stays at 1.15.45 in
`python/constraints/adapter-contract-crewai-py3.12.txt`, and this check did not
bump it. A probe in a scratch venv (`crewai==1.15.50`, `openai==2.54.0`)
built `crewai.LLM(model="openai/…", base_url=…)` on a local stub server, and
counted the requests the stub received and those our httpx transports saw:

- `client_params={"http_client": <httpx.Client>}`: construction raises
  `ImportError: Error importing native provider: Invalid http_client argument`.
  The same dict feeds the sync `OpenAI` and the `AsyncOpenAI`; the async one
  rejects a sync client.
- `client_params={"http_client": <httpx.AsyncClient>}`: the mirror image; the
  sync `OpenAI` rejects it.
- `interceptor=<BaseInterceptor>`: construction and a sync call succeed. The
  stub received the request; our transports saw none. CrewAI replaces
  `http_client` with a client whose transport calls `on_outbound`, sends
  through `httpx.HTTPTransport`'s own handler, then calls `on_inbound`.

The openai SDK also accepts `httpx2` clients (`is_httpx2_sync_client` and
`is_httpx2_async_client` in `openai/_base_client.py`), so the httpx2 bridge does
not change the result: one value still has to pass the sync check and the async
check. This is read from the SDK source, not separately probed with httpx2.

No supported path at 1.15.50 carries our transport for CrewAI's native OpenAI
sends, so the structural cause in the notes above still holds. CrewAI stays at
`connection_kwargs()` and is not conformance-tested; no exemption changes. The
evidence is offline only: the adapter-contract suite was not re-run at 1.15.50,
and no live run was made.

behavior changed, so the mapped MS Agent Framework, configuration and

behavior changed, so the mapped OpenAI Agents, configuration and
unsupported-boundary website pages need no update.

### 8.0 Native calls the `donkey new agent` starters make (#2191)

A starter (`cli/_templates/agent/<extra>/agent.py`) may use only a framework
kwarg this ledger covers. The adapter factory each starter calls has its own row
above (`donkey.langgraph.chat_model`, `donkey.openai_agents.model`,
`donkey.adk.model`, `donkey.strands.model`). These are the framework's own calls the starters add. Each
is constructed and run offline by `scripts/check_starter_templates.py` against the
extra's lock on every relevant PR and at its floors and a fresh resolve nightly
(#2189, #2190), so a rename or removal fails there. That is a signature and
offline-behaviour check, not a real-sandbox round-trip, so every row reads
UNVERIFIED under §0.3.

| Framework | Symbol / kwarg | Status | Verified value | Date | Source |
|---|---|---|---|---|---|
| LangGraph | `langgraph.graph.StateGraph(State)`, `.add_node`, `.set_entry_point`, `.add_edge(…, END)`, `.compile()` → `Runnable.ainvoke({"messages": [HumanMessage(text)]})`; state `Annotated[list[AnyMessage], add_messages]` | UNVERIFIED (exercised offline by the starter gate; pending maintainer `--live` + sign-off) | The compiled graph is typed as `langchain_core.runnables.Runnable[Any, Any]`, because `CompiledStateGraph` is generic only from a later langgraph than the floor (`0.4`, found by the nightly floors leg, #2190). | 2026-12-10 | `cli/_templates/agent/langgraph/agent.py` |
| OpenAI Agents SDK | `agents.Agent(name, instructions=<callable(ctx, agent)>, model)`, `agents.Runner.run(agent, text, run_config=agents.RunConfig(tracing_disabled=True))` | UNVERIFIED (exercised offline by the starter gate; pending maintainer `--live` + sign-off) | Tracing is off because the SDK's own exporter posts to OpenAI, not to the gateway. The starter's tool is called from the instructions callable, so the agent takes no `tools`. | 2026-12-10 | `cli/_templates/agent/openai-agents/agent.py` |
| Google ADK | `google.adk.agents.LlmAgent(name, model, instruction=<callable(ctx)>, on_model_error_callback)`, `google.adk.runners.InMemoryRunner(agent=…, app_name=…)` with `.session_service.create_session(app_name, user_id)` and `.run_async(user_id, session_id, new_message=types.Content(role="user", parts=[types.Part(text=…)]))` | UNVERIFIED (exercised offline by the starter gate; pending maintainer `--live` + sign-off) | The callback `(callback_context, llm_request, error)` raises the typed refusal when `typed_refusals().resolve(error)` finds one and returns `None` otherwise, so a gateway refusal reaches the caller typed. | 2026-12-10 | `cli/_templates/agent/adk/agent.py` |
| Strands Agents | `strands.Agent(model, system_prompt, callback_handler=None)` → `await Agent.invoke_async(text)` | UNVERIFIED (exercised offline by the starter gate; pending maintainer `--live` + sign-off) | `callback_handler=None` turns off the console stream, so the reply is only in the returned result. The starter's tool is called while building the system prompt, so the agent takes no `tools`. The call runs inside `typed_refusals()`, so a gateway refusal the Strands wrappers carry reaches the caller typed (`PIIDetected`). The model is the adapter's non-streamed `OpenAIModel` (§8, #830). Run at the extra's lock on Python 3.12 (`strands-agents==1.69.0`) and at its floor on Python 3.10 (`strands-agents==1.57.1`). | 2026-12-11 | `cli/_templates/agent/strands/agent.py` |
| MS Agent Framework | `agent_framework.Agent(client=donkey.agent_framework.chat_client(model), name, instructions=<str>, middleware=[donkey.agent_framework.policy_middleware()])` → `await agent.run(text)` → `.text` | UNVERIFIED (exercised offline by the starter gate; pending maintainer `--live` + sign-off) | The same call the CI-gated `examples/agent_framework/main.py` makes. Run offline at the lock (`agent-framework==1.26.0`, Python 3.12) and at the floor (`agent-framework==1.13.0`, `agent-framework-openai==1.10.0`, Python 3.10) by `scripts/check_starter_templates.py agent_framework`. `instructions` is a string: the starter's tool is called once in `build()` and its result put in the text. | 2026-12-11 | `cli/_templates/agent/agent_framework/agent.py` |
| LlamaIndex | `OpenAILike.acomplete(prompt)` (awaited inside `typed_refusals()`) → `llama_index.core.base.llms.types.CompletionResponse`, whose `.text` is the reply; the model is typed as `llama_index.core.llms.LLM` | UNVERIFIED (exercised offline by the starter gate; pending maintainer `--live` + sign-off) | The agent is typed `LLM`, not `OpenAILike`: `llama_index.llms.openai_like` ships no `py.typed`, so importing it fails `mypy --strict` in the generated project. The starter's tool is called before the call and its result goes into the prompt, so the agent takes no `tools`. | 2026-12-11 | `cli/_templates/agent/llamaindex/agent.py` |
| Anthropic SDK | `donkey.anthropic.client()` → `anthropic.AsyncAnthropic`, `.messages.create(model, max_tokens, system, messages=[{"role": "user", "content": text}])` → `anthropic.types.Message` (`.content` blocks, each with `.type` and, for `"text"`, `.text`); `anthropic.APIStatusError` (`.response`) | UNVERIFIED (exercised offline by the starter gate; pending maintainer `--live` + sign-off) | The refusal is raised typed with `classify(exc.response)`, as in `examples/anthropic/main.py`, which CI runs. The call needs a `Format=Anthropic` proxy (§2). The starter's tool is called inside `run()` and its result goes in `system`, so the request takes no `tools`. | 2026-12-11 | `cli/_templates/agent/anthropic/agent.py` |

Before adding a starter for another framework (#2195), add its native calls here.

#### Native calls the `donkey new mcp` starter makes (#2194)

The MCP server starter (`cli/_templates/mcp/server.py`, `test_server.py`) runs
on the official MCP SDK's 2.x server class, not on the standalone `fastmcp`
package (ADR 0042), and declares `mcp>=2.0`. These are the SDK calls it adds;
the `MCPServer` and `mcp.Client(server)` introspection rows in §10 cover the
same classes for `derive_descriptor`. Each is run by
`scripts/check_starter_templates.py mcp` against the `mcp-starter-template`
lock on every relevant PR, and at the `mcp` 2.0 floor (Python 3.10) and a fresh
resolve nightly. Checked by hand on 2026-12-11 on mcp 2.0.0 and 2.3.0 (Python
3.12) and 2.0.0 (Python 3.10): the generated tests pass and `mypy --strict`
passes. On mcp 1.30.0 the import fails, which is why the floor is 2.0. That is
an offline check against a local server, so the rows read UNVERIFIED under
§0.3, as §8.0's do.

| Library | Symbol / kwarg | Status | Verified value | Date | Source |
|---|---|---|---|---|---|
| mcp 2.x | `mcp.server.mcpserver.MCPServer(name)`, `@server.tool()` on a typed function | UNVERIFIED (exercised offline by the starter gate; pending maintainer sign-off) | The module and class are 2.x only: mcp 1.x ships `mcp.server.fastmcp.FastMCP`, and 2.x has no `mcp.server.fastmcp`. `@server.tool()` returns the function unchanged and typed, so `mypy --strict` passes. It is stacked over `@Donkey.tool(server="starter-mcp")`, which only records the marker `donkey scan` reads. A `dict[str, str]` return becomes the tool's structured output. | 2026-12-11 | `cli/_templates/mcp/server.py` |
| mcp 2.x | `server.run(transport="streamable-http")` | UNVERIFIED (exercised by hand; pending maintainer sign-off) | Serves at `http://127.0.0.1:8000/mcp` by default (uvicorn). A `mcp.Client("http://127.0.0.1:8000/mcp")` listed `lookup_order` and called it. This call is not run by the gate, because the gate stays offline. | 2026-12-11 | `cli/_templates/mcp/server.py` (`__main__`) |
| mcp 2.x | `async with mcp.Client(server) as client`, `await client.list_tools()` → `.tools[].name`, `await client.call_tool(name, arguments)` → `CallToolResult.is_error`, `.structured_content` | UNVERIFIED (exercised offline by the starter gate; pending maintainer sign-off) | An in-memory connection to the server object, over the MCP protocol with no network. `structured_content` is the tool's dict return (`{"order_id": "A-1001", "status": "shipped"}`). | 2026-12-11 | `cli/_templates/mcp/test_server.py` |

### 8.1 Known upstream incompatibilities (floors, not ceilings)

Per the floors-never-ceilings rule the extras declare **floors and no ceilings**, so a fresh resolve always
takes the newest release. That is deliberate: the nightly framework matrix exists
to find breakage early rather than to pin it away. Recorded here so a red matrix
run is diagnosable instead of surprising.

| Dependency | Breaks at | Symptom | Status | Date |
|---|---|---|---|---|
| `openai` | `>=3.0` | The SDK passes its shared `DonkeyAsyncClient` (an `httpx.AsyncClient` subclass) into `AsyncOpenAI(http_client=…)`. openai 3.x retyped that parameter to `httpx2.AsyncClient`, a distinct class from a separate distribution, so `mypy --strict` flagged `llm/client.py` and `integrations/openai_agents.py`. **Type-annotation-only** — when an `http_client` is injected, openai builds and sends every request *through that client*, so `httpx2` never touches our path. Since #728, where the SDK builds the `OpenAI`/`AsyncOpenAI` itself it no longer relies on openai accepting an `httpx` client: when `openai.DefaultAsyncHttpxClient` is built on `httpx2` (openai 3.x), `donkey.llm.client()` (async and sync) and the adapters that pre-build an `AsyncOpenAI` (`_proxy_openai_client`: OpenAI Agents SDK, MS Agent Framework, ADK `client`) pass the same core `httpx2` bridge the `anthropic` row below uses (`core/transport/httpx2.py`, chosen by `built_on_httpx2()`); openai `<3` keeps the non-owning view. The adapters whose framework builds the OpenAI client from an `http_client` kwarg (LangGraph `http_async_client`/`http_client`, LlamaIndex `async_http_client`/`http_client`, Strands `client_args["http_client"]`) hand it a *reusable* variant of the same bridge on openai 3.x (its close is a no-op, because Strands closes its client after every request), and the view on openai `<3`; one helper (`llm.client.openai_http_client` / `openai_sync_http_client`) makes the choice for all of them, pinned by `test_adapter_openai3_bridge.py` (#728). The LlamaIndex locks now select `openai==3.49.0` with `llama-index-llms-openai==0.8.4` after [upstream PR #24138](https://github.com/run-llama/llama_index/pull/24138) lifted the `openai<3` ceiling and fixed the private schema-helper import (2026-11-12, #1704, above); older `strands-agents[openai]` releases also pinned `openai<3`, but `strands-agents==1.63.0` now resolves naturally with `openai==3.42.1` and exercises the reusable bridge alongside LangGraph (offline re-check 2026-11-02, #1523, above). **Mitigated** with a `cast(Any, …)` on the argument at the three version-conditional `http_client` sites (`llm/client.py` ×2 and `_proxy_openai_client` in `integrations/_base.py`) — `cast(Any, …)` erases the type on both majors, so `mypy --strict` passes under **both** openai `<3` and `>=3` (was a targeted `# type: ignore[arg-type]` / `cast("httpx.Response", …)` that passed only under openai `>=3` and became `unused-ignore` / `redundant-cast` under openai `<3`, #597; original guards #137). The `exc.response` side needs no guard: `classify()` and `DonkeyError.response` take the structural `ResponseLike` Protocol (`core/_response.py`), which `httpx.Response` and `httpx2.Response` both satisfy, so the documented `classify(exc.response)` type-checks on both majors; pinned by `tests/typecheck/classify_response_contract.py` (#933). **Runtime re-verified and test-pinned** against openai 3.x (async + sync): `test_llm_client_openai3_injection.py` drives `donkey.llm.client()` through a mock transport and asserts the `client_id`/`client_secret` pair is injected and the base URL carries no `/v1` (#18). | MITIGATED | 2026-10-07 |
| The framework extras together (`adk`, `agent_framework`, `anthropic`, `crewai`, …) | `anthropic>=1.0`, `google-adk>=2.10`, `agent-framework>=1.19` | On 2026-09-30 the framework extras were not co-installable at their releases of the day. `agent-framework-anthropic` (pulled in by every `agent-framework`) requires `anthropic<1`, while the `anthropic` extra resolves to 1.x; `google-adk>=2.10` requires `opentelemetry-api`/`-sdk<=1.42.1`, while `agent-framework>=1.19` needs OpenTelemetry `>=1.43`. With all of them in one resolve, pip backtracks for minutes and exits `resolution-too-deep`; raising the floors to the §8-verified versions makes the set unsatisfiable, so no floor fixes it. **Mitigated** by scoping `all` to the extras that install together (`llm`, `langgraph`, `otel`, `cli`, `local`, since joined by `a2a` and `mcp`, #1436); each framework extra resolves on its own and alongside `all`, at its newest release. CI dry-runs `.[all]` on every PR and nightly so a new upstream conflict fails there first (#697). Since #769 the nightly `co-installability` job regenerates the pairwise table in [`co-installability.md`](co-installability.md) with uv and fails when it changes. On 2026-10-10 every framework extra resolved on its own, in every pair, and all eight together with `[all]` (uv, and `pip install --dry-run` on Python 3.12). `all` stays scoped: no floor can keep a co-install true. Re-read 2026-10-14 (#1126): `agent-framework-anthropic` 1.0.0b261008 (with `agent-framework` 1.21.0) now requires `anthropic>=1.11.0,<2` (b261002 required `>=0.80.0,<0.117.0`), so the `anthropic<1` half of this conflict no longer applies to `agent_framework`; the `google-adk` / OpenTelemetry half is unchanged and is not re-checked here, and `scripts/coinstall_matrix.py` was not re-run. | MITIGATED | 2026-10-10 |
| `anthropic` | `>=1.0` | `anthropic` 1.0 moved from `httpx` to `httpx2` (Pydantic's continuation of `httpx`: same API, separate distribution and classes) and, unlike openai 3.x above, **rejects** an `httpx` object at runtime: `AsyncAnthropic(http_client=<DonkeyAsyncClient>)` raised `TypeError: Invalid 'http_client' argument; 'httpx.AsyncClient' is from the 'httpx' package, but this SDK uses 'httpx2'`, so `donkey.anthropic.client()` failed on every 1.x release. The old `[all]` hid it, because `agent-framework-anthropic` held `anthropic<1` there. **Mitigated** without a ceiling: on `anthropic>=1.0` the adapter passes an `httpx2.AsyncClient` whose transport forwards each request through the shared `DonkeyAsyncClient` (the core bridge `core/transport/httpx2.py`, #728), so header injection, retries and the 401 refresh, the GenAI span, budget and `donkey.last_call` still run in one HTTP stack; `anthropic<1` gets the shared client's non-owning view (#733). The stack is chosen from `anthropic.DefaultAsyncHttpxClient` (an `httpx.AsyncClient` subclass before 1.0). The transport cannot see `send(stream=…)`, so the bridge streams when the JSON body carries `"stream": true` or the `X-Stainless-Raw-Response: stream` header is set; only these Stainless-style signals are recognised. The bridge has a blocking twin over the shared `DonkeyClient` (#728). The ids the shared client sends are copied back onto the framework's request, so `classify(exc.response)` carries the run's correlation id and the sent call id on both stacks (#738). Pinned by `test_anthropic_httpx2_bridge.py` and `test_anthropic_client_stacks.py` (a real client end to end, run on `anthropic==1.9.0` and `0.125.0`) (#701, #738). | MITIGATED | 2026-10-01 |
| `langgraph` × `langchain-core` | `langgraph==0.5.0` with `langchain-core>=1.0` | `langgraph` 0.5.0 declares `langchain-core>=0.1` but fails at import against langchain-core 1.x (`TypeError: Cannot create a consistent method resolution order (MRO) for bases ABC, Generic`). A single upstream point release: 0.4.0, 0.4.10, 0.5.4 and 0.6.0 all pass the LangGraph tests and the conformance suite against langchain-core 1.x. No resolve picks it unless `langgraph==0.5.0` is pinned (a fresh resolve takes the newest; lowest-direct takes 0.4.0). Recorded, not excluded: excluding it would be a ceiling-style exclusion (#743). | OPEN (upstream) | 2026-10-01 |
| `agent-framework-declarative` (>=1.4.1, latest 1.5.1) × `httpx` | `httpx>=0.29` | `agent-framework-declarative` requires `httpx>=0.27,<0.29` (#1858). Once `httpx` 0.29.0 cleared the 7-day cooldown on 2026-12-03, an uncapped lock resolve took 0.29.0 and backtracked `agent-framework` 1.26.0 → 1.19.0 and 33 other pins. The #1880 downgrade guard refused the refresh and the manual lock-refresh run failed (#2077). **Mitigated** by a compile-only cap, `httpx<0.29`, on the `agent-framework-middleware` and `adapter-contract-agent_framework` combos in `scripts/compile_constraints.py` (ADR 0039, #2080). It is not in `pyproject.toml`. Removed when #1858 closes. | MITIGATED (compile-only cap) | 2026-12-04 |

The CrewAI `crewai.LLM` return-class finding is **not** repeated here — it is a
constructor return-type contract issue, not version-triggered dependency
breakage, so its one row of record is the §8 CrewAI row above (#683).

The `cast(Any, …)` guards keep `mypy --strict` green against the newest `openai` a fresh
resolve pulls (the floors-never-ceilings rule). A full fix — migrating `core/transport/` off `httpx` onto
`httpx2` — would be a core-layer change (the layered architecture) and out of scope for the mitigation;
since #728 every OpenAI client the SDK wires on openai 3.x, including those built from an adapter's
`http_async_client` / `client_args` kwargs, gets the core `httpx2` bridge instead, so none depends on that migration.
The re-verification (#18) confirms it is unnecessary: injection works end to end under openai 3.x, and
`test_llm_client_openai3_injection.py` is the standing gate that would fail loudly if a future openai
release actually broke it — the point of keeping the extras floor-only rather than capping `openai<3`.
`cast(Any, …)` is resolve-independent — the argument is a concrete type on both majors, so the cast is
never `redundant-cast`, and passing `Any` to any parameter type is never an error — so `mypy --strict`
passes under **both** an `openai<3` and an `openai>=3` resolve. This replaced the earlier
`# type: ignore[arg-type]` / `cast("httpx.Response", …)` guards, which passed only under `openai>=3`:
because `--strict` enables `warn_unused_ignores` / `warn_redundant_casts`, a pinned `openai<3` (where the
mismatch does not occur) flagged them as *unused* / *redundant* (#597).

### 8.2 Known upstream runtime limitations

Behaviour of a supported framework that the SDK cannot change, so it is
recorded here rather than worked around.

| Framework | Python | Symptom | Status | Date |
|---|---|---|---|---|
| LangGraph `interrupt()` | `<3.11` | Under `graph.ainvoke()`, `interrupt()` raises `RuntimeError: Called get_config outside of a runnable context`, from an async node and from a sync node alike. `langgraph.config.get_config()` reads the run's config from langchain-core's `var_child_runnable_config` context variable, and asyncio tasks only accept an explicit context from 3.11, so the variable is unset inside the node. `interrupt()` takes no config argument, so there is nothing to pass through explicitly. `graph.invoke()` works on 3.10. Reproduced on Python 3.10 with `langgraph==0.3.0`, `0.4.0` and `1.2.12`. **Documented, 3.11+ required for `interrupt()` under `ainvoke()`**: `test_interrupt_and_typed_refusal_compose` is a strict `xfail` on 3.10 (an asserted exemption, not a skip), and `test_interrupt_and_typed_refusal_compose_sync` proves the composition on every supported Python. The nightly `lowest-direct` langgraph leg runs on Python 3.10, so the strict `xfail` is held there on every run (#769, #865). | DOCUMENTED | 2026-10-01 |
| CrewAI native OpenAI provider (`OpenAICompletion`) | all | The provider cannot be routed through the SDK's shared transport, so its calls carry no per-run correlation id, `donkey.last_call` reads UNAVAILABLE, jwt/bearer auth is refused, and CrewAI's own rate-limit retry stays on. Read from the installed source of `crewai==1.15.23` and `crewai==1.15.3` (the extra's floor), with `openai==2.54.0` (#958), and re-read at `crewai==1.15.27` (#1116), where every claim below still holds. **No supported field takes a client:** `_build_sync_client` and `_build_async_client` both start from the one dict `_get_client_params()` returns, which merges the public `client_params` field in, and pass it to `OpenAI(...)` and `AsyncOpenAI(...)`. The openai SDK type-checks `http_client` in each constructor (`httpx.Client` for the sync one, `httpx.AsyncClient` for the async one), so any single value fails one of them. Passing `client_params={"http_client": ...}` with either client type makes `crewai.LLM(...)` raise `ImportError: Error importing native provider: Invalid http_client argument` (reproduced). **The interceptor cannot reroute the send:** with `interceptor` set, both builders replace `http_client` with a fresh `httpx.Client` / `httpx.AsyncClient` around CrewAI's `crewai.llms.hooks.transport.HTTPTransport` / `AsyncHTTPTransport`. Their `handle_request` / `handle_async_request` call `on_outbound` (or `aon_outbound`), then always send through `httpx.HTTPTransport`'s own `handle_request`, then call `on_inbound`. The `BaseInterceptor` hooks can only edit the request and response objects, so the shared client's retry, `_on_request` and `_on_response` never run. The `crewai.hooks` LLM-call hooks (`LLMCallHookContext`) work on messages and response strings, not HTTP. The remaining routes all need private API: the `_client` / `_async_client` private attributes, overriding the `_build_*_client` methods in a subclass, or a client that is both an `httpx.Client` and an `httpx.AsyncClient`. **The rate-limit retry has no off switch:** `BaseLLM.__init_subclass__` wraps every subclass's `call` / `acall` in `run_with_rate_limit_retry` / `arun_with_rate_limit_retry` (`crewai.llms.retry`, new in 1.15.23, absent at 1.15.3), which makes up to `_LLM_RATE_LIMIT_MAX_ATTEMPTS` (3) attempts on any 429. The only bypass is the private `_active_llm_rate_limit_retry` context variable. **Documented, exemption kept:** `KNOWN_LIMITATIONS["crewai"]` in `tests/conformance/suite.py` (three scenarios), `_CREWAI_RATE_LIMIT_EXEMPTION` in `tests/unit/test_framework_retries.py`, and `CrewAIAdapter.observes_last_call = False`. | DOCUMENTED | 2026-10-12 |

### 8.3 Extras floors (lowest verified versions)

Floors, never ceilings, still means **every allowed version works**. Each floor
in `python/pyproject.toml` is the lowest release where the adapter's kwargs
behave as its §8 row records (#743). Every row below was installed with
`uv pip install --resolution lowest-direct -e ".[dev,<extra>]"` on Python 3.10
(and 3.11 for `langgraph`). That puts httpx 0.27.0, pydantic 2.6.0, pytest
8.0.0, pytest-asyncio 0.23.1 and typer 0.26.0 at their floors where the extra
allows it. Each row then passed `pytest tests/unit` and
`verify_frameworks.py --only <fw>` (offline signature check). Like §8, this is
offline evidence, not a live round-trip. The last three rows (`mcp`, `otel`,
`local`) are the framework-free extras: their floors are copied from
`python/pyproject.toml` with the reason its comments give, and this section
does not record a separate lowest-direct run for them.

| Extra | Floor | Why this floor | §8 row |
|---|---|---|---|
| `llm` | `openai>=1.66.5` | First published release with the discriminated-union fix needed by the captured v2 Responses streams (#1764, upstream openai/openai-python#2206). 1.66.0–1.66.3 crash `responses.stream()` on `response.created`; 1.66.4 is not on PyPI. 1.66.5 passes the unchanged Anthropic and Gemini replays on Python 3.10.21 (2026-11-15). The Responses API itself first appeared in 1.66.0. `chat.completions.parse()` is not at the floor: it moved out of `beta` in 1.92.0, so the two `.parse()` test modules skip below it (#1864). | — (§2) |
| `langgraph` | `langgraph>=0.4`, `langchain-openai>=0.3.9`, `langchain-core>=0.3.45` | langchain-openai 0.3.9 added `use_responses_api`, which the adapter always passes; on 0.3.8 and earlier it lands in the request body instead of switching the route. langgraph 0.3.x does not return `__interrupt__` from `ainvoke` on a pause, so the `interrupt()` composition test fails. langchain-core 0.3.45 is what langchain-openai 0.3.9 requires. The conformance plugin passes 4/4 at these floors. | LangGraph |
| `adk` | `google-adk>=2.4`, `litellm[mcp]>=1.84` | 2.4.0 is the first whose `Gemini` has `client_kwargs`. Below it, ADK's pydantic config drops the kwarg silently and `gemini()` bypasses the gateway (#735). `LiteLlm` and `Gemini` both pass the signature check at 2.4.0. litellm's own `mcp` extra, not a floor: from 1.106.0 a request with `tools` imports `litellm.proxy._experimental.mcp_server.catalog`, which does `from mcp.types import CacheableResult` at module level, and plain `litellm` does not install `mcp`, so a tool-bearing `model()` run fails with "No module named 'mcp'" (#1267, BerriAI/litellm#46045; still present in 1.106.4 and 1.107.0rc2). From litellm 1.103.0 the extra brings `mcp>=2.2,<3` (litellm's range, not ours); `mcp` 1.x has no `CacheableResult`. litellm 1.100.0–1.102.x bring `mcp>=1.28.1,<2.0`, and below 1.100.0 litellm declares no `mcp` extra, so `[mcp]` installs nothing at the `>=1.84` floor. That is harmless, because the module-level import arrived in 1.106.0 (PyPI `provides_extra` and `requires_dist`, checked 2026-10-30). Reproduced offline on `adapter-contract-adk-py3.12.txt` before the fix and passing after it (`test_adk_model_runner_with_a_tool_reaches_the_answer`). | Google ADK; Google ADK (native Gemini) |
| `agent_framework` | `agent-framework>=1.13` | Bisected from the verified 1.19.0. In 1.0.0–1.11.0 `agent_framework.openai.OpenAIChatClient` does not exist, so the adapter raises its `blocked on verification` import error. 1.12.0 builds it and passes the signature check, but `test_framework_redirects.py::test_agent_framework` fails: the call never reaches the proxy. 1.13.0 is the first that passes both. | MS Agent Framework |
| `openai-agents` | `openai-agents>=0.20`, `openai>=2.45` | The verified release. openai-agents 0.20.0 itself requires `openai>=2.45`, so the extra's old `openai>=1.66` (copied from `[llm]`) was a floor no install could reach; the lowest-direct leg found it (#769). | OpenAI Agents SDK |
| `anthropic` | `anthropic>=0.116` | The lowest verified release of the `AsyncAnthropic` row (also run on 0.125.0 and 1.9.0, §8.1). | Anthropic SDK |
| `crewai` | `crewai>=1.15.3` | 1.15.3 added the `openai/` + explicit `base_url` route to the native `OpenAICompletion`. Earlier releases fall back to LiteLLM for any id that does not look like an OpenAI model, returning `crewai.LLM` and LiteLLM exceptions. Signature check against `OpenAICompletion` passes at 1.15.3. | CrewAI |
| `llamaindex` | `llama-index-llms-openai-like>=0.8` | The verified release. | LlamaIndex |
| `strands` | `strands-agents[openai]>=1.57.1` | The verified release, with Strands' own `openai` extra: the bare distribution does not install `openai`, so `model()` raised `ModuleNotFoundError`. `test_strands_real_model_is_built_and_called_through_our_transport` builds and calls the real model with only `[strands]` installed. | Strands |
| `a2a` | `a2a-sdk[http-server]>=1.2.0`, `uvicorn>=0.30` | 1.2.0 is the first a2a-sdk with `DefaultRequestHandler.aclose()`, which `build_app()`'s lifespan calls so a shutdown drains the SDK's per-task asyncio tasks (1.0.3 and 1.1.0 serve tasks but have no `aclose()`; without it, the tasks are still pending when the loop closes). Below 1.0.3, 1.0.1–1.0.2 lack `a2a.helpers.new_text_part` and 1.0.0 fails to import without `grpc`. Lowest-direct on Python 3.10.21 installs a2a-sdk 1.2.0 and uvicorn 0.30.0 and passes `pytest tests/unit`, including `test_a2a_serve.py` (#224). | §8.5 |
| `mcp` | `mcp>=1.24` | 1.24 is the first `mcp` with `streamable_http_client(url, http_client=...)`, the one call that works on 1.x (httpx) and 2.x (httpx2) alike (`pyproject.toml` comment, #221). | Governed MCP tool binding (§9) |
| `otel` | `opentelemetry-api>=1.24`, `opentelemetry-sdk>=1.24`, `opentelemetry-exporter-otlp-proto-http>=1.24` | Floors only, no upper pins. Ships the http/protobuf OTLP exporter, not the `opentelemetry-exporter-otlp` bundle (which would pull in `grpcio`), so zero-config export works with `OTEL_EXPORTER_OTLP_ENDPOINT` set (#194). | — |
| `local` | `starlette>=0.37`, `uvicorn>=0.30` | Pure-Python ASGI served by plain `uvicorn`, not `uvicorn[standard]` (uvloop/httptools are C extensions and would break BG §1.4's pure-Python promise). Floors only. | — |
| `cli` / dev group | `typer>=0.26.0`, `rich>=13.8.0` | Every typer up to 0.25.1 drops a `typer.Argument(help=...)` against click 8.5+, so `donkey scan --help` and the CLI reference lose the `PATH` description (#1196, bisected with `click==8.5.0`: 0.15.4–0.25.1 drop it, 0.26.0–0.27.3 keep it). 0.26.0 vendors click (fastapi/typer#1774). Older floors: below 0.15.4 typer breaks against a fresh click 8.2+ (`make_metavar() missing … 'ctx'`), and below 0.13 it rejects `Path \| None` options. rich 13.8.0 is typer 0.26.0's own floor, so `[cli]`'s old `rich>=13.0` could never be installed. | — |
| `test` / dev group | `pytest>=8.0`, `pytest-asyncio>=0.23.1` | pytest-asyncio 0.23.0 crashes collection (`INTERNALERROR`) on a module-level `importorskip`; 0.23.1 runs the suite. pytest 8.0.0 is fine. | — |

On Python 3.10 the extras pass the full unit suite at their floors. The one
3.10 gap, `interrupt()` under `ainvoke()`, holds at every langgraph version and
is not a floor issue; it is recorded in §8.2.

The nightly `lowest-direct` job keeps these floors honest (#769). It installs
each extra with `uv pip install --resolution lowest-direct` on Python 3.10, runs
the unit and adapter-contract suites, and then `scripts/check_floors.py` fails
the leg if any declared floor is not the installed version. The framework legs
leave `[llm]` out, because a framework that needs a newer `openai` than
`openai>=1.66.5` would otherwise push its own resolve above its floor. The
`openai-1x` PR job holds `[llm]` to the 1.x line (`openai<2`).

### 8.4 Docs status roster

Which §8 row rates each SDK factory. The docs never state a framework's status
by hand: `python/scripts/generate_docs.py` reads this table, the **Status**
column of the §8 table above, and `conformance_tested` on the `ADAPTERS` roster
(`src/donkey_kit/integrations/__init__.py`), and writes every status the docs
show from them: the root `README.md` framework table and summary, the
`ARCHITECTURE.md` summary, the `website/content/frameworks/*.mdx` frontmatter,
status table and cards, and the Quickstart and Feature overview rows. A unit
test (`tests/unit/test_generated_docs.py`) fails on drift (#1081).

To change a framework's status, change its §8 row. The script maps the Status
column as follows and refuses any other value:

| §8 Status | Docs label | Page `status:` |
|---|---|---|
| `VERIFIED (LIVE)`, `VERIFIED (CLI)` | Live-verified | `live` |
| `VERIFIED (POLICY SOURCE)` | Policy-source | `offline-verified` |
| `UNVERIFIED (signature confirmed; …)` | Signature-confirmed | `offline-verified` |

Every factory in `ADAPTERS` needs a row here, and every row needs its §8 row
and its docs page. A page is rated by its adapter's default factory (the first
in its `factories`), and a conformance-tested adapter's card reads
Conformance-tested.

<!-- BEGIN ROSTER: framework-status (parsed by python/scripts/generate_docs.py) -->
| Framework | SDK factory | §8 row | Docs page |
|---|---|---|---|
| LangGraph | `donkey.langgraph.chat_model()` | LangGraph | `/frameworks/langgraph` |
| Google ADK | `donkey.adk.model()` | Google ADK | `/frameworks/adk` |
| Google ADK | `donkey.adk.gemini()` | Google ADK (native Gemini) | `/frameworks/adk` |
| Strands | `donkey.strands.model()` | Strands | `/frameworks/strands` |
| MS Agent Framework | `donkey.agent_framework.chat_client()` | MS Agent Framework | `/frameworks/agent-framework` |
| OpenAI Agents SDK | `donkey.openai_agents.model()` | OpenAI Agents SDK | `/frameworks/openai` |
| Anthropic SDK | `donkey.anthropic.client()` | Anthropic SDK | `/frameworks/anthropic` |
| CrewAI | `donkey.crewai.llm()` | CrewAI | `/frameworks/crewai` |
| LlamaIndex | `donkey.llamaindex.llm()` | LlamaIndex | `/frameworks/llamaindex` |
<!-- END ROSTER: framework-status -->

### 8.5 A2A server and outbound client classes (BG §2.9)

`donkey.serve()` wraps these `a2a-sdk` names and reimplements none of them
(#224). Each name below was read from the installed `a2a-sdk` 1.2.3, and the
whole path was run twice. First, in process over `httpx.ASGITransport`
(`tests/unit/test_a2a_serve.py`, also at the 1.2.0 floor). Second, on a real
port: `donkey.serve()` under uvicorn 0.54.0 on `127.0.0.1:8765`, called with
plain `curl` and no SDK on the caller side, which got back the generated card
and a `TASK_STATE_COMPLETED` task with its text artifact. That round trip is
local; no gateway fronted the agent.

| Symbol | Used for | Status | Source |
|---|---|---|---|
| `a2a.server.agent_execution.AgentExecutor` (`execute`, `cancel`) | The base class of the executor that runs the handler | VERIFIED (local round-trip) | a2a-sdk 1.2.3, 2026-10-24, #224 |
| `a2a.server.agent_execution.RequestContext` (`.message`, `.current_task`, `.task_id`, `.context_id`) | Reading the caller's message and IDs | VERIFIED (local round-trip) | same |
| `a2a.server.events.EventQueue` | Passed to `TaskUpdater`; the executor enqueues a `Task` before any status update, or the SDK rejects the event | VERIFIED (local round-trip) | same |
| `a2a.server.tasks.TaskUpdater` (`start_work`, `add_artifact`, `complete`, `failed`, `cancel`) | The task lifecycle | VERIFIED (local round-trip) | same |
| `a2a.server.tasks.InMemoryTaskStore` | The task store | VERIFIED (local round-trip) | same |
| `InMemoryTaskStore.save(task, context)`, `.delete(task_id, context)`; `a2a.server.context.ServerCallContext`; `a2a.types.TaskState` (`TASK_STATE_COMPLETED`, `_CANCELED`, `_FAILED`, `_REJECTED`) | `build_app()` subclasses the store to keep at most 1000 finished tasks, deleting the oldest through the store's own `delete` (#1443). The four states are the set the a2a-sdk's `DefaultRequestHandler` calls terminal (`TERMINAL_TASK_STATES`) | VERIFIED (local round-trip) | Read from the installed a2a-sdk 1.2.2, 2026-10-29, #1443. In process with `tests/unit/test_a2a_serve.py` (`GetTask` on a dropped task, and on a running one) at 1.2.0 and 1.3.0; on a real port, `donkey.serve()` on `127.0.0.1:8977` with the cap at 1 answered `GetTask` on the older of two completed tasks with `-32001` `TASK_NOT_FOUND` and returned the newer one |
| `InMemoryTaskStore(owner_resolver=)`; `ServerCallContext.user` (`is_authenticated`, `user_name`), set by `DefaultServerCallContextBuilder.build_user` from the ASGI `scope["user"]` (`StarletteUser`) or `UnauthenticatedUser` (`user_name` `""`); `DefaultRequestHandler.on_list_tasks(params, context)`; `a2a.types.ListTasksRequest`, `ListTasksResponse`; `a2a.utils.errors.UnsupportedOperationError` | `build_app()` stores each task under its verified caller (`_task_owner`) and refuses `ListTasks` for an anonymous caller (GHSA-mp47-jqh9-fgxf). The SDK's own `GetTask`, `CancelTask`, `SubscribeToTask` and a `SendMessage` naming a `taskId` all read through the owner-scoped store | VERIFIED (local round-trip) | Read from the a2a-sdk 1.2.0, 1.3.1 and 1.4.0 wheels, 2026-12-03 (the names and signatures match in all three). Run in process with `tests/unit/test_a2a_serve.py` at 1.2.0, 1.3.1 and 1.4.0: behind Starlette's `AuthenticationMiddleware` a second caller gets an empty `ListTasks` and `-32001` `TASK_NOT_FOUND` on `GetTask`, `CancelTask` and a follow-up `SendMessage` for the first caller's task; with no middleware `ListTasks` returns `-32004` `UNSUPPORTED_OPERATION` |
| `a2a.server.request_handlers.DefaultRequestHandler(agent_executor=, task_store=, agent_card=)`, `.aclose()` | The JSON-RPC request handler; `aclose()` (1.2.0+) runs on lifespan shutdown | VERIFIED (local round-trip) | same |
| `a2a.server.routes.create_agent_card_routes(card)`, `create_jsonrpc_routes(handler, "/")` | The card at `/.well-known/agent-card.json` and JSON-RPC at `/` (method `SendMessage`, header `A2A-Version: 1.0`) | VERIFIED (local round-trip) | same |
| `a2a.types.AgentCard` | The card, built from the `@donkey.agent` record | VERIFIED (local round-trip) | same |
| `a2a.helpers` (`new_task_from_user_message`, `new_text_part`, `new_data_part`, `new_text_message`, `get_text_parts`, `get_data_parts`) | Building and reading message parts | VERIFIED (local round-trip) | same |
| JSON-RPC methods `SendMessage` and `SendStreamingMessage` (`JsonRpcDispatcher.METHOD_TO_MODEL`) | The calls `donkey dev`'s simulated ingress runs its `--scenario` rules on; the other methods pass through | VERIFIED (local round-trip) | a2a-sdk 1.3.0, 2026-10-27, #1284: `donkey dev` on `127.0.0.1:8931`, called with plain `curl`, returned the card and a completed `SendMessage` task with `x-donkey-simulator: true`, and a scenario-matched `SendMessage` got the 79-byte injection-protection fixture |

Fronting an agent with an Omni Gateway A2A instance is `donkey expose` (#226);
the control-plane calls it makes are recorded in §12.5 (#254, and #1278 for an
MCP instance). `donkey dev`'s simulated ingress originally used LLM-proxy
fixtures (#1284); #1397 replaced them with selected method-specific A2A v1
captures from §4. #1601 adds explicit local protocol selection and reuses
the existing v0.3 PII/rate send captures. These are offline replay changes,
not proof of a successful SDK gateway send or SSE stream.
`client-id-enforcement`'s rejection with no client id was also seen (`401`
`{"error":"Client ID is not present"}`, #226). V1 policy captures still need a
compatible API Manager asset/instance; the old `a2a` registration rejects the
v1 PII policy before attachment.

#### Local protocol selection and ingress replay (#1601)

**OFFLINE-VERIFIED scope only.** `build_app(..., protocol_version="1.0")`
and `build_ingress(..., protocol_version="1.0")` accept `1.0` (default) or
`0.3.0`. `donkey dev --protocol-version` selects both; `--agent-version`
(default `0.0.0`) remains the independent application version. `Donkey.serve()`
still uses v1 and gains no protocol-selection kwarg. Unknown protocol values
raise `ValueError` in `build_app`, `ScenarioError` in the ingress helpers,
or CLI exit `2` before target loading.

`build_app` uses the official SDK's `create_agent_card_routes` and
`create_jsonrpc_routes(..., enable_v0_3_compat=True, context_builder=...)`
for legacy routing/card conversion, not a DDK protocol implementation. The
legacy card at `/.well-known/agent-card.json` has `protocolVersion: "0.3.0"`,
`url` and a legacy `supportedInterfaces` entry; JSON-RPC remains at `/`.
`message/send` yields a legacy task (`kind: "task"`, state `completed`,
text parts with `kind: "text"`); task reads use `tasks/get`. The context
builder rejects an explicit v1 header rather than opting into another
interface. Both cards advertise `streaming: false`. Local evidence:
`test_legacy_card_and_handler_use_official_sdk_compatibility` in
`tests/unit/test_a2a_serve.py` and the version-specific tests in
`tests/unit/test_simulator_ingress.py` / `test_cli_dev.py`.

| Protocol | Method | Supported replay scenarios | Boundary |
|---|---|---|---|
| `1.0` (default) | `SendMessage`, `SendStreamingMessage` | `injection`, `pii_block`, `request_limit` | Matching v1 send/stream captures |
| `0.3.0` | `message/send` | `pii_block`, `request_limit` | Existing `v03-pii-send.*` / `v03-rate-send.headers.txt` bytes, not converted v1 envelopes |
| `0.3.0` | `message/stream` | None | Any configured scenarios cause local HTTP `400` before dispatch/state advance, even if no rule would reject; no scenarios passes through |

Legacy `injection`, and either version's `budget` / `ciba`, fail at
construction/startup. Known wrong-version call methods or explicit mismatched
`A2A-Version` headers on calls return **local plain-text HTTP 400**, not
fabricated gateway refusals or JSON-RPC schema-policy envelopes, including
when no scenarios are configured. Config values remain exactly `1.0` or
`0.3.0`; explicit headers instead use `a2a.protocol.matches_protocol_version`
to match the SDK's PEP 440 normalization and **major-only** comparison.
For example, header `1.0.0` matches selected `1.0`, and `0.3.1` matches
selected `0.3.0`; other parseable same-major values also match. Malformed
versions and different majors do not. Missing headers preserve replay behavior; the SDK validates
passing calls. Unknown methods, malformed JSON and non-call requests pass
through for SDK handling. All responses carry `x-donkey-simulator: true`.

Captured IDs stay unchanged (v1 string `"1393"`, v0.3 PII numeric `1393`),
and captured PII findings remain sensitive. `request_limit` is a request-count
replay trigger, not token accounting: captured `x-token-*` values are unchanged
and passing calls receive no synthesized rate headers. No new capture,
outbound injection, OAuth simulation, live facade send/SSE verification,
publication/expose verification or accepted-call rate behavior is established.

#### Scoped outbound client (#1395)

**OFFLINE-VERIFIED, 2026-11-03.** These exact symbols and signatures were read
from installed `a2a-sdk` **1.3.0** on Python 3.11.16. The public imports under
`a2a.types` are protobuf classes whose runtime module is `a2a_pb2`, not the
v0.3 pydantic models. `A2AFacade` wraps the official transports; DDK does not
implement the A2A wire protocol. Successful gateway send and SSE are **NOT live
verified by this implementation yet**. §4's refused streaming requests before
SSE and the earlier quality-evaluation response are not evidence that this
facade successfully sends or streams through a gateway.

| Installed SDK symbol / signature | Used for | Status | Local evidence |
|---|---|---|---|
| `a2a.types.SendMessageRequest`, `Message`, `Part`, `Role.ROLE_USER`; `SendMessageResponse`, `StreamResponse` | `await donkey.a2a.send(ref, message, *, auth=None, criteria=None)` returns `SendMessageResponse`; `async with donkey.a2a.stream(...) as events` yields an async iterator of `StreamResponse`. Responses/events must have a protobuf `WhichOneof("payload")` value | OFFLINE-VERIFIED | `tests/conformance/test_a2a_outbound.py`: `test_send_official_response_pinned_gateway`, `test_stream_official_events_early_exit_and_reuse`, `test_empty_payload_is_not_success`, v1 and v0.3 mock HTTP |
| `a2a.client.card_resolver.parse_agent_card(agent_card_data: dict[str, Any]) -> AgentCard`; `a2a.utils.constants.AGENT_CARD_WELL_KNOWN_PATH == "/.well-known/agent-card.json"`, `TransportProtocol.JSONRPC` | Read the card at the pinned gateway URL; select JSON-RPC, never its advertised destination | OFFLINE-VERIFIED | Same send test supplies a hostile card URL; `test_unsupported_transport_has_no_send` rejects `GRPC` and `HTTP+JSON` |
| `a2a.client.transports.jsonrpc.JsonRpcTransport(httpx_client, agent_card, url, is_shared_httpx=False)` | v1 `SendMessage` / `SendStreamingMessage`; `url` is the registry endpoint | OFFLINE-VERIFIED | v1 branches of the official-response/send and stream tests |
| `a2a.compat.v0_3.jsonrpc_transport.CompatJsonRpcTransport(httpx_client, agent_card, url, *, is_shared_httpx=False)`; `a2a.compat.v0_3.versions.is_legacy_version(version: str \| None) -> bool` | v0.3 `message/send` / `message/stream`, converted to the same current SDK response types | OFFLINE-VERIFIED | v0.3 branches of the same tests; `test_captured_auth_required_is_typed_without_oauth_completion` replays both exact challenge captures |
| `TaskState.TASK_STATE_AUTH_REQUIRED`, `Task.status.message.parts`, `Part.WhichOneof("content")`, `Part.data.struct_value` and protobuf `Value.WhichOneof("kind")` | #1396 types the complete captured v0.3 task/challenge as `GatewayAuthRequired` with frozen `GatewayAuthChallenge` and returned task/context IDs; not CIBA polling or a refusal | OFFLINE-VERIFIED | a2a-sdk 1.3.0 source and both exact #1393 send/stream JSON captures, 2026-11-04; `test_captured_auth_required_is_typed_without_oauth_completion`, `test_unrecognized_auth_challenges_remain_sdk_tasks`. Unknown/incomplete layouts and v1 tasks pass through; conversion is not a v1 gateway capture |
| `ClientTransport.send_message(request, *, context=None) -> SendMessageResponse`, `send_message_streaming(request, *, context=None) -> AsyncGenerator[StreamResponse]`, `close()` (async methods, implemented by both transports) | Official send, stream iteration and local transport close | OFFLINE-VERIFIED | `test_stream_cancellation_closes_response_without_remote_cancel`, `test_stream_exhaustion_and_span_lifetime`, `test_sse_protocol_error_is_safe` |
| `a2a.utils.errors.A2AError`; `google.protobuf.json_format.Error`; `pydantic.ValidationError` | Safe conversion of SDK protocol/parser failures to `ToolInvocationError` without rendered diagnostics | OFFLINE-VERIFIED | `test_malformed_protocol_is_safely_rendered`, `test_sse_protocol_error_is_safe` |

`A2AFacade` stamps the selected interface's version on each POST using the
official SDK's `a2a.utils.constants.VERSION_HEADER` (`A2A-Version`, #1611).
This is **OFFLINE-VERIFIED** by v1/v0.3 sends against the official server routes
and send/stream wire assertions in `test_a2a_outbound.py`. Without the header,
the official v1 server interprets the request as v0.3 and returns HTTP 200 with
`-32009`; the versioned local call succeeds. This does not establish the cause
of the earlier live failure or promote live facade/SSE verification.

The local suite also includes `tests/unit/test_a2a_facade.py` (base-only and
curated missing-extra failure), `test_a2a_transport.py` (exact URL confinement,
auth per request, no redirects, retries, refresh or refusal replay, captured
refusals and unread successful streams) and `test_a2a_outbound_spans.py`
(`donkey.a2a.call`, run restoration, W3C propagation without baggage, safe
failure/cancellation and concurrency). These use mock HTTP/in-memory tracing,
not a live gateway. Reproduce from `python/` with the `[a2a,otel]` extras:

```bash
python -m pytest -q tests/unit/test_a2a_facade.py tests/unit/test_a2a_transport.py tests/unit/test_a2a_outbound_spans.py tests/conformance/test_a2a_outbound.py
```

Default `GovernanceCriteria()` or explicit `criteria=` is evaluated before
resolution/card traffic. Per-request `McpAuth` and current-user headers pass
derived-endpoint checks before acquisition. No OAuth completion, automatic
replay/resubscription or remote cancellation is implemented. `AgentHandle`
stays immutable and resolution-only; native-framework `as_tool()` stays
planned. ADR 0022 records the scoped plane and proposed provisional API tier.

## 9. MCP tool binding classes (BG §2.7) — verify each name

### MCP Gateway Policy Captures (#1384)

The consumer-facing inventory is `website/content/governance/gateway-policies/mcp.mdx`
(partial #1392, BG §2.7 / BG §1.2). It separates these live wire captures from
local binding replay and unverified configurations; no evidence status changes.

The shared matcher (#1385) recognizes the existing tool-access denial. For
#1386 it also types MCP PII as `PIIDetected` only with both exact markers
(`policy=mcp-pii-detector`, `reason=policy_pii_detected`) and the capture-backed
phase/code pair (`request` / `-32602`, `response` / `-32603`). Other explicit
structured policy markers remain generic unknown-policy refusals; captures
without explicit markers remain ambiguous. No new framework binding coverage
or verification guard is introduced; the evidence statuses below stand.

Captured 2026-11-02 on `ddk-langgraph-mcp` instance `90446919`, DDK / Sandbox,
Omni Gateway `1.14.4`, MCP Support `1.1.1`, protocol `2025-06-18`.
Source for every live row below: `python/tests/fixtures/anypoint/mcp_policies/`
(its README records the requests, policy configurations and restoration).
These rows verify gateway response shapes only. Local replay tests in
`tests/unit/test_mcp_pii_refusals.py` establish SDK classification of the two PII
JSON refusals, not a new live SDK/framework round trip. Framework surfacing
remains #1388; schema typing remains #1387; website documentation is #1392.

The MCP projection adds `phase` and `findings` to `PIIDetected`. Findings retain
only canonical `pii_type` identifiers and fully star-masked `masked_value`
strings (length capped at 256); custom labels and unknown/malformed findings
are discarded. `entities` derives from that projection, `gateway_message` is
None, and `.response` remains raw/sensitive. The existing LLM contract keeps
its entities/message behavior and gains only defaults `phase=None`, `findings=[]`.
The legacy tool-access built-in and HTTP auth/429/5xx/policy precedence remain;
MCP PII wins over custom registrations. HTTP 403 remains terminal, and HTTP 200
matching requires explicit `classify`/`jsonrpc_refusal`, not transport interception.
`pii-response-sse.json` records an HTTP 403 **JSON** rejection: no PII SSE
error event is captured. SSE errors remain #1384/#1618; the elicitation reply is its own row below.

| Policy / surface | Status | Verified value | Date | Source |
| --- | --- | --- | --- | --- |
| MCP PII Detector `1.0.1`, request Reject | VERIFIED (LIVE) | HTTP 403 JSON, `-32602`, `data.reason=policy_pii_detected`, `data.policy=mcp-pii-detector`, `phase=request`, masked findings | 2026-11-02 | `pii-request.json` |
| MCP PII Detector `1.0.1`, response Reject on SSE upstream | VERIFIED (LIVE) | **HTTP 403 application/json**, `-32603`, `phase=response`, masked findings; not an error event in HTTP 200 | 2026-11-02 | `pii-response-sse.json`; baseline upstream returned HTTP 200 SSE text `42` |
| MCP PII Detector `1.0.1`, Log and mask on SSE | VERIFIED (LIVE) | HTTP 200 SSE, text `42` replaced by `**` using a synthetic custom pattern | 2026-11-02 | `pii-mask-sse.json` |
| MCP PII Detector definition `1.0.1` / implementation `1.0.2`, response Reject on JSON-only upstream | VERIFIED (LIVE) | **HTTP 403 application/json**, JSON-RPC `-32603`, `data.policy=mcp-pii-detector`, `data.reason=policy_pii_detected`, `phase=response`, masked Email finding; `capture_contact(sample="synthetic")` has no PII input | 2026-11-05 | `pii-response-json.json`, `pii-response-json.provenance.json`; Anypoint sandbox, JSON-only Mule app `1.0.2` (runtime `4.13.0`), Omni Gateway `1.14.4`, MCP Support definition `1.1.3` / implementation `1.1.1`; capture-only, no live SDK/framework round-trip |
| MCP PII Detector definition `1.0.1` (implementation version not read), elicitation reply | VERIFIED (LIVE) | With Email Reject, a client `accept` carrying a synthetic email was followed by a tool result `lookup_proxy was not run: the user declined the approval` (`isError: true`); a clean `accept` ran the tool; the same email ran it with no policy. A client `decline` gives the same declined result. Elicitation reached the client (the 1.0.1 and 1.0.2 runs failed before that). The rewrite is inferred from the tool result: **no JSON-RPC error, no policy marker**, nothing for `classify()` to type | 2026-11-30 | `elicitation-decline-{clean-accept,pii-accept,decline,pii-control}.json`, `elicitation-decline.provenance.json`; DDK / Sandbox, `ddk-langgraph-mcp` (`90446919`), `shared-omni-gateway` `1.15.0`, protocol `2025-06-18`, two identical runs; capture-only, no SDK/framework round-trip |
| MCP Schema Validation `1.3.0`, invalid tool arguments | VERIFIED (LIVE) | **HTTP 200**, `-32602`; string `data` names the tool and echoes rejected values, with no structured policy discriminator | 2026-11-02 | `schema-invalid-args.json` |
| MCP Schema Validation `1.3.0`, missing request id | VERIFIED (LIVE) | **HTTP 200**, `-32600`, `Invalid JSON-RPC Request`; response id `1` | 2026-11-02 | `schema-missing-id.json` |
| MCP Schema Validation `1.3.0`, poisoning BlockResponse | VERIFIED (LIVE) | HTTP 200 SSE, `-32603`, `tools/list response blocked by tool poisoning detection`, `data.findings` with four `inputSchema` drift findings | 2026-11-02 | `poisoning-block-list.json`; descriptor drift, not a malicious-server claim |
| MCP Schema Validation `1.3.0`, poisoning RemoveTool | VERIFIED (LIVE) | HTTP 200 SSE, empty `result.tools` after removing the four drifted descriptors | 2026-11-02 | `poisoning-remove-list.json` |
| MCP ABAC `1.0.2`, denied tool call | VERIFIED (LIVE) | **HTTP 200**, `-32008`, `Unable to access`, quoted tool name in string `data`; denied tool omitted from list | 2026-11-02 | `abac-denied.json`; confirms #303, not the docs' 400 token-error description |
| MCP Progressive Disclosure `1.0.1`, default catalog | VERIFIED (LIVE) | HTTP 200 SSE; only `search_tools` and `invoke_tool` | 2026-11-02 | `progressive-list.json` |
| MCP Progressive Disclosure `1.0.1`, invalid invoke parameters | VERIFIED (LIVE) | HTTP 200 JSON, `-32602`, `data.reason=invalid_params`; no `data.policy` | 2026-11-02 | `progressive-invalid-params.json` |
| MCP Tool Mapping `1.0.2` | VERIFIED (LIVE) | SSE catalog renames `calculate` to `arithmetic`; calling `arithmetic` returns text `42` | 2026-11-02 | `mapping-list.json`, `mapping-call.json` |
| MCP Payload Optimization `1.2.1`, HTML / whitespace | VERIFIED (LIVE) | HTTP 200 SSE; HTML echoed by an upstream tool error converted to Markdown, whitespace collapsed; remains `isError: true`, not a refusal | 2026-11-02 | `optimization-html.json` |
| MCP Payload Optimization `1.2.1`, base64 | VERIFIED (LIVE) | HTTP 200 SSE; a `data:image/png;base64,…` string echoed by a tool error became `[base64 data removed]` (control: untouched). A bare base64 string of the same length was **not** stripped. Still `isError: true`, not a refusal | 2026-11-07 | `optimization-base64.json`, `optimization-base64-control.json`, `optimization-base64-bare.json`; DDK / Sandbox, `shared-omni-gateway`, instances `ddk-langgraph-mcp-sanitize-nulls` (`90215425`) and `-sanitize-toon` (`90390213`), deployed `mcp-tool-response-sanitization 1.2.1`, gateway version not recorded; the control is `ddk-langgraph-mcp-global` (`90580028`, no payload policy); capture-only, no live SDK/framework round-trip |
| MCP Payload Optimization `1.2.1`, remove nulls | VERIFIED (LIVE) | HTTP 200 SSE; with `remove_nulls`, null-valued keys were dropped at every depth and the JSON text came back compact (`{"id":1,…}`, no spaces); the control kept the nulls and Python-style spacing. `isError: false` | 2026-11-07 | `optimization-nulls.json`, `optimization-nulls-control.json`; DDK / Sandbox, `shared-omni-gateway`, instances `ddk-langgraph-mcp-sanitize-nulls` (`90215425`) and `-sanitize-toon` (`90390213`), deployed `mcp-tool-response-sanitization 1.2.1`, gateway version not recorded; the control is `ddk-langgraph-mcp-global` (`90580028`, no payload policy); capture-only, no live SDK/framework round-trip; synthetic result of the provisioning-repo `capture_records(sample="nulls")` tool |
| MCP Payload Optimization `1.2.1`, TOON encoding | VERIFIED (LIVE) | HTTP 200 SSE; with `enable_toon_encoding` and `min_response_bytes: 0`, a uniform array of 20 objects arrived as text starting `TOON: [20]{id,name,status,score}:` (shorter than the JSON control; not valid JSON). A JSON object with nulls was not TOON-encoded (returned as the control). Content type unchanged (`text/event-stream`) | 2026-11-07 | `optimization-toon.json`, `optimization-toon-control.json`, `optimization-toon-ineligible.json`; DDK / Sandbox, `shared-omni-gateway`, instances `ddk-langgraph-mcp-sanitize-nulls` (`90215425`) and `-sanitize-toon` (`90390213`), deployed `mcp-tool-response-sanitization 1.2.1`, gateway version not recorded; the control is `ddk-langgraph-mcp-global` (`90580028`, no payload policy); capture-only, no live SDK/framework round-trip; synthetic `capture_records(sample="uniform")` |
| MCP Payload Optimization `1.2.1`, Smart Response Trimming via `expected_info` | VERIFIED (LIVE) | HTTP 200 SSE; with `extractEnabled`, a model proxy (`ddk-openai-model-routing`, `openai/gpt-5-mini`) and `thresholdBytes: 200`, a 1.6 KB JSON result sent with `expected_info` (a sibling of the tool arguments in `tools/call`) came back as `[2,4,6,8,10,12,14,16,18,20]`; the same call without `expected_info`, and the same call on an instance without the policy, returned the result untouched. With an unresolvable model proxy host the call still returned HTTP 200 with the untrimmed result (fail-open). Not explored: results over the default 8000-byte threshold, non-2xx or slow proxies, `tool_overrides` | 2026-11-07 | `optimization-trim.json`, `optimization-trim-control.json`, `optimization-trim-no-policy.json`, `optimization-trim-unreachable.json`; DDK / Sandbox, `shared-omni-gateway`, instances `ddk-langgraph-mcp-sanitize-trim` (`90245241`) and `-sanitize-trim-down` (`90584043`), deployed `mcp-tool-response-sanitization 1.2.1`, gateway version not recorded; capture-only, no live SDK/framework round-trip; the model's output is non-deterministic |

Policies were attached one at a time and the instance redeployed individually;
API Manager attachment alone did not activate the policy. Every temporary
policy was removed and the original chain redeployed. Final discovery returned
four tools and `calculate("6*7")` returned `42`. The 2026-11-05 JSON-only
follow-up used a separate Mule upstream returning a fixed synthetic email;
its selected headers and body are unchanged from the raw wire capture, including
numeric response id `3`. Read-only verification confirmed the exact original
chain restored, no temporary policies, active instance, `APPLIED/RUNNING`
deployment and successful direct/gateway JSON calls. The fixture remains
test-only; packaged MCP captures and all SDK behavior are unchanged.
#1384 remains open for the PII Detector on a live SSE stream (#1618); #1390 tracks detailed optimization. The 2026-11-30 elicitation captures changed no guard and no SDK behavior.
No verification guard is lifted by these rows.

For #1389, `tests/unit/test_gateway_catalogs.py` replays the captured mapped and
progressive catalogs at `tools.session.list_tools`. `ToolSet.describe` preserves
the gateway-visible descriptors; filters and approval rules use those names,
and a rule for a hidden upstream name raises `ConfigError`. Approval invocation
uses a stand-in, not a live policy-and-framework round trip. A gate on
`invoke_tool` covers every invocation of that meta-tool, not one nested tool
name. `describe` reports the presence of `search_tools` / `invoke_tool` at info
level without asserting which policy is installed. Discovery stays
connection-free; the lockfile (#1646) pins the gateway-visible names, below.
`tests/conformance/test_mcp_gateway_catalog_binding.py` declares the same two
captured catalogs through `donkey.simulate_mcp()` and binds them with the real
LangGraph adapter: the bound tools carry exactly the gateway-visible names and
descriptions (`arithmetic`, not `calculate`; `search_tools` and `invoke_tool`
only). That is an offline replay of the captured catalogs, not a live
round trip through a framework.

#### Lockfile contract under Progressive Disclosure and Tool Mapping (#1642, BG §2.7)

Probed live 2026-11-07 on the provisioned `ddk-langgraph-mcp-mapping`
(`90292115`, `mcp-tool-mapping` 1.0.2) and `ddk-langgraph-mcp-progressive`
(`90113253`, `mcp-tools-progressive-disclosure` 1.0.1) instances, DDK / Sandbox,
`shared-omni-gateway`, three fresh sessions each. Read-only: no policy was changed.

| Observation | Status | Value |
| --- | --- | --- |
| `tools/list` key order | VERIFIED (LIVE) | The serialised `inputSchema` property order differs between sessions of the same instance, so a hash of the raw bytes or of an unsorted dump is unstable. A hash of the sorted-key canonical JSON of the tool list was identical across three sessions on both instances |
| Tool Mapping, listed names | VERIFIED (LIVE) | `tools/list` shows `arithmetic` (mapped description `Arithmetic tool.`) and no `calculate` |
| Tool Mapping, upstream name still callable | VERIFIED (LIVE) | `tools/call calculate` returns `42` as well as `tools/call arithmetic`: the mapping renames the listing but does not hide the upstream tool. An unknown name returns an `isError: true` text result `unknown tool 'nope'` |
| Progressive Disclosure, listed names | VERIFIED (LIVE) | `tools/list` is exactly `search_tools` and `invoke_tool`; the catalog is identical in every session |
| Progressive Disclosure, real tools | VERIFIED (LIVE) | Reachable only through `search_tools` (`query` is a case-insensitive regex over name and description; optional `limit` and `cursor`; result `structuredContent.matches[]` of `name`, `description`, `inputSchema`, plus `nextCursor` when `limit` truncates). `invoke_tool` takes `name` and `arguments`; `tool_name` is rejected with `-32602` / `invalid_params`. A direct `tools/call calculate` also succeeds |

**Contract.** The lock pins what `tools/list` returns, keyed by the
gateway-visible name, because that is the only name a caller can rely on under
both policies (the filter and approval rules already use it, #1389). Each entry
records the name and a digest of the canonical (sorted-key) JSON of the whole
descriptor. Drift is a gateway-visible name added, removed or renamed, or a
digest change. Under Progressive Disclosure the lock pins the two meta-tools
only. It does not pin the `search_tools` results: they depend on the query, and
pinning them would be a second discovery protocol, which the client-side tool
search exclusion rules out. A Tool Mapping rename is drift by this rule, and the
upstream name is never recorded, because the gateway does not expose the mapping
table.

**Decision.** The wire contract above is settled, and nothing further needs an
Anypoint sandbox. The SDK side shipped in #1646, which removed the
`blocked_lock()` guard: `donkey.tools.lock()` writes `./donkey.lock` (JSON,
`"version": 1`, `"digest": "sha256"`, servers keyed `group_id/asset_id`, each
tool's digest over its contract fields), and
`discover(locked=True)` raises `ToolLockDrift` on a removed or changed pinned
tool or a missing pinned server, and drops unpinned tools (`reason="unpinned"`).
Its tests replay recorded `tools/list` catalogs; a full live `lock()` then
`discover(locked=True)` round trip is not recorded yet. The raw upstream
name staying callable means a lock is a drift detector, not an access control:
enforcement stays with the gateway's own policies.

Each row marked `VERIFIED (local round-trip)` was produced by a probe in
`python/scripts/mcp_binding/` (harness, reference server and how to run one:
`python/scripts/mcp_binding/README.md`). The probe binds the framework's own MCP
class to a real MCP server on `127.0.0.1` (official `mcp` SDK, streamable HTTP at
`http://127.0.0.1:<port>/mcp/`, tools `add` and `lookup_sku`), sends a
`client_id`/`client_secret` pair, lists the tools, calls `add(2, 3)` through the
framework's own tool object, and reads back from the server's request record the
header values it actually received. What it observed is committed under
`python/tests/fixtures/mcp_binding/<framework>.json` and hashed in
`tests/fixtures/fixtures.lock`. Every probe ran in a throwaway venv with only that
framework's extra, its MCP binding package where that is separate
(`langchain-mcp-adapters`, `llama-index-tools-mcp`) and `mcp`, on Python
3.12.16, on 2026-10-28.

| Framework | Binding class | Status | Source |
|---|---|---|---|
| MCP Python SDK (baseline) | `mcp.ClientSession` over `mcp.client.streamable_http.streamable_http_client(url, http_client=httpx.AsyncClient(headers=...))` (`httpx2.AsyncClient` on `mcp` 2.x) | VERIFIED (local round-trip) | `mcp==1.30.0`, `httpx==0.28.1`: `initialize()` / `list_tools()` returned `add` and `lookup_sku` as `Tool`; `call_tool("add", {"a": 2, "b": 3})` returned text `5`; the server recorded `client_id`/`client_secret`. The plain-client reference every framework row is compared against. Fixture `mcp_binding/mcp_sdk.json`, probe `probe_mcp_sdk.py`. 2026-10-28 |
| LangGraph | `langchain_mcp_adapters.client.MultiServerMCPClient({name: {"transport": "streamable_http", "url": url, "headers": {...}}}).get_tools()` | VERIFIED (local round-trip) | `langchain-mcp-adapters==0.3.2`, `langchain-core==1.7.0`, `langgraph==1.2.18`, `mcp==1.30.0`, `httpx==0.28.1`. **Needs `mcp<2`:** `langchain-mcp-adapters` 0.3.2 requires it, and without the pin the resolver picks 0.3.1, which fails to import on `mcp` 2.3.0 (`ImportError: cannot import name 'RequestContext' from 'mcp.shared.context'`). With it: `get_tools()` returned `langchain_core.tools.structured.StructuredTool` objects (`add`, `lookup_sku`); `add.ainvoke({"a": 2, "b": 3})` returned `[{"type": "text", "text": "5"}]`. The adapter stamps each content block with a random `id` (`lc_<uuid4>`), which the probe strips so the fixture stays deterministic. The server recorded `client_id`/`client_secret` as given in the connection dict; no custom `httpx_client_factory` was needed. Without a `session`, `get_tools()` opens a fresh MCP session per call. Fixture `mcp_binding/langgraph.json`, probe `probe_langgraph.py`. 2026-10-28, #642. Since #1415 the `ToolSet` binding also sets the connection's `httpx_client_factory`, which `langchain-mcp-adapters==0.3.2` calls as `factory(headers=..., timeout=httpx.Timeout(...), auth=...)`; with it the binding passed `bind_toolset.py` and `test_tool_binding.py` on the versions above, 2026-10-29 |
| Google ADK | `google.adk.tools.mcp_tool.McpToolset(*, connection_params=StreamableHTTPConnectionParams(url=..., headers=...), tool_filter=None, tool_name_prefix=None, header_provider=None, ...)` (`StreamableHTTPConnectionParams` from `google.adk.tools.mcp_tool.mcp_session_manager`; the deprecated subclass `MCPToolset`, which warns, is also exported) | VERIFIED (local round-trip) | `google-adk==2.13.0`, `mcp==2.3.0`: `await toolset.get_tools()` returned `google.adk.tools.mcp_tool.mcp_tool.McpTool` for `add` and `lookup_sku`. A scripted `BaseLlm` driven by `Runner` over `LlmAgent(tools=[toolset])` called `add(2, 3)` through `McpTool.run_async` and got `{'content': [{'type': 'text', 'text': '5'}], 'structuredContent': {'result': 5}, 'isError': False}`. The server recorded `client_id`/`client_secret` as sent in the static `headers`. `get_tools()` opens an MCP session, closed with `await toolset.close()`. `header_provider` (per-call headers) is in the signature but was not exercised. Fixture `mcp_binding/adk.json`, probe `probe_adk.py`. 2026-10-28, #636. Since #1415 the `ToolSet` binding also passes `StreamableHTTPConnectionParams(httpx_client_factory=...)`, which ADK 2.13.0 wraps in its debug factory and calls with `headers`, `timeout` and `auth`; with it the binding passed `bind_toolset.py` and `test_tool_binding.py`, 2026-10-29. ADK's mTLS path builds its own client in place of the factory; the binding does not configure mTLS |
| MS Agent Framework | `agent_framework.MCPStreamableHTTPTool(name, url, *, static_headers=..., header_provider=..., http_client=..., ...)` (defined in `agent_framework._mcp`, subclass of `MCPTool`), used as `async with`; **no `headers=` kwarg** | VERIFIED (local round-trip) | `agent-framework==1.23.0`, `agent-framework-core==1.23.0`, `mcp==2.3.0`: with `static_headers={"client_id": ..., "client_secret": ...}` the headers reached the server. After `__aenter__`, `tool.functions` listed `add` and `lookup_sku` as `agent_framework._tools.FunctionTool` (empty until connected); `FunctionTool.invoke(arguments={"a": 2, "b": 3})` returned `{"result": 5}` (JSON text; the default `tool_result_content='structured_first'` prefers structured content). The probe passes `load_prompts=False` because the reference server has no prompts. Fixture `mcp_binding/agent_framework.json`, probe `probe_agent_framework.py`. 2026-10-28, #652 |
| OpenAI Agents SDK | `agents.mcp.MCPServerStreamableHttp(params={"url": url, "headers": {...}})`, entered with `async with ... as server`, bound with `Agent(name=..., mcp_servers=[server])` | VERIFIED (local round-trip) | `openai-agents==0.24.0`, `mcp==2.3.0`: `Agent.get_all_tools(RunContextWrapper(None))` listed `add` and `lookup_sku` as `agents.tool.FunctionTool`. `add(2, 3)` through `FunctionTool.on_invoke_tool(ToolContext, json_args)` with a hand-built `ToolContext` (no `Runner.run` turn, which needs a model) returned `{"type": "text", "text": "5"}`, a dict, not a bare string. The server recorded `client_id`/`client_secret` from `params["headers"]`. The server must be entered (or `connect()`ed) before `get_all_tools`. Fixture `mcp_binding/openai_agents.json`, probe `probe_openai_agents.py`. 2026-10-28, #638. Since #1415 the `ToolSet` binding also sets `params["httpx_client_factory"]`; on `mcp` 2.x it must return an `httpx2.AsyncClient`. With it the binding passed `bind_toolset.py` and `test_tool_binding.py`, 2026-10-29 |
| Anthropic SDK | `anthropic.lib.tools.mcp.async_mcp_tool(tool, session)` → `BetaAsyncFunctionTool` (sync twin `mcp_tool` → `BetaFunctionTool`), a client-side helper over an `mcp.ClientSession`. Not the Messages API `mcp_servers` connector, which is a different, server-side path | VERIFIED (local round-trip) | `anthropic==2.3.0`, `mcp==2.3.0`, `httpx2==2.16.0`: over a `ClientSession` on `streamable_http_client(url, http_client=httpx2.AsyncClient(headers=...))`, the listed tools converted to `anthropic.lib.tools._beta_functions.BetaAsyncFunctionTool` (`add`, `lookup_sku`; `.to_dict()` keys `description`, `input_schema`, `name`). `await tool.call({"a": 2, "b": 3})` returned `[{"type": "text", "text": "5"}]`; the sync twin returned the same from a worker thread. The server recorded `client_id`/`client_secret`. The helper opens no transport, so header delivery is the `mcp` client's, as in the baseline row; what this row adds is the conversion and the `.call()` path that `tool_runner` uses. `tool_runner` / `messages.create` were not run (they need the real API). The `mcp_servers` connector (`BetaRequestMCPServerURLDefinitionParam`) was inspected statically only: its fields are `authorization_token`, `name`, `tool_configuration`, `type`, `url`, with no custom-header field, and Anthropic's servers dial the URL, so it cannot carry the gateway's header pair or reach `127.0.0.1`. Fixture `mcp_binding/anthropic.json`, probe `probe_anthropic.py`. 2026-10-28, #639 |
| CrewAI | `crewai_tools.MCPServerAdapter(serverparams, *tool_names, connect_timeout=30)` with `serverparams={"url": url, "transport": "streamable-http", "headers": {...}}`, used as a context manager (or `.tools` / `.stop()`) | VERIFIED (local round-trip) | `crewai==1.15.32`, `crewai-tools==1.15.32`, `mcpadapt==0.1.20`, `mcp==1.30.0`: the adapter yielded `add` and `lookup_sku` as `CrewAIMCPTool` (a `crewai.tools.BaseTool` built in `crewai_tools.adapters.mcp_adapter`); `add.run(a=2, b=3)` returned `"5"`, with no model turn. Passing `"add"` as `*tool_names` left only `add`. The server recorded `client_id`/`client_secret` from `serverparams["headers"]`. **Needs `mcp<2`:** `mcpadapt` connects with the 1.x `streamablehttp_client`. The adapter connects in its constructor, on its own thread and event loop. Fixture `mcp_binding/crewai.json`, probe `probe_crewai.py`. 2026-10-28, #640. Since #1415 the `ToolSet` binding also sets `serverparams["httpx_client_factory"]`, which `mcpadapt` passes on to `streamablehttp_client(**serverparams)`; with it the binding passed `bind_toolset.py` and `test_tool_binding.py` at `crewai==1.15.33`, `crewai-tools==1.15.33`, 2026-10-29 |
| LlamaIndex | `llama_index.tools.mcp.BasicMCPClient(command_or_url, ..., headers=None, http_client=None, ...)` + `llama_index.tools.mcp.McpToolSpec(client).to_tool_list_async()` (defined in `llama_index.tools.mcp.client` and `.base`) | VERIFIED (local round-trip) | `llama-index-tools-mcp==0.6.0`, `llama-index-core==0.14.25`, `mcp==2.3.0`: `to_tool_list_async()` returned `llama_index.core.tools.function_tool.FunctionTool` (`add`, `lookup_sku`). `add(a=2, b=3)` through `FunctionTool.acall` returned a `ToolOutput` whose `.raw_output` is the MCP `CallToolResult` with text `5`; `.content` is the `str()` of that whole result, not `5`. The server recorded `client_id`/`client_secret`. `headers=` builds the client's own `httpx2.AsyncClient`; a caller-supplied `http_client` ignores `headers`. A URL is streamable HTTP unless it looks like SSE (`/sse`). `BasicMCPClient` opens a new session per call. Fixture `mcp_binding/llamaindex.json`, probe `probe_llamaindex.py`. 2026-10-28, #641. Since #1415 the `ToolSet` binding passes `BasicMCPClient(url, http_client=...)`, a client carrying the headers, and no `headers=`; the server recorded the pair through it in `bind_toolset.py` and `test_tool_binding.py`, 2026-10-29. `BasicMCPClient` does not close a passed client |
| Strands | `strands.tools.mcp.MCPClient(url=..., headers={...})`, used as a context manager. The `MCPClient(lambda: streamablehttp_client(...))` form does not work on `mcp` 2.x, which no longer has `streamablehttp_client` | VERIFIED (local round-trip) | `strands-agents==1.62.0`, `mcp==2.1.1`: `list_tools_sync()` returned `add` and `lookup_sku` as `strands.tools.mcp.mcp_agent_tool.MCPAgentTool` (a `PaginatedList`, in server order). `Agent(tools=tools, callback_handler=None).tool.add(a=2, b=3)` returned `status: success` with content text `"5"`, through the direct tool path with no model turn. The server recorded `client_id`/`client_secret` on every request. The `transport_callable` form is still in the signature but rejects `headers`, `auth` and `auth_provider` (`ValueError`). Fixture `mcp_binding/strands.json`, probe `probe_strands.py`. 2026-10-28, #637. Since #1415 the `ToolSet` binding uses `MCPClient(transport_callable=..., tool_filters=...)` with no `headers`: the callable opens `streamable_http_client(url, http_client=...)` over a client carrying the headers, and Strands enters it as `async with transport_callable() as (read_stream, write_stream, *_)`. The server recorded the pair through it in `bind_toolset.py` and `test_tool_binding.py`, 2026-10-29 |

**`VERIFIED (local round-trip)` is not a gateway result.** These rows say that each
framework's class exists under that name, accepts that construction, can send
the `client_id`/`client_secret` pair, and yields its native tool type against a
local reference server. The gateway bind is the `VERIFIED (LIVE)` paragraph
below.

**The SDK's `ToolSet` bindings: `VERIFIED (local round-trip)`, 2026-10-28, #221.**
`python/scripts/mcp_binding/bind_toolset.py` runs every `ToolSet.<framework>()`
against two copies of the
reference server, with a governed handle and a `ClientIdAuth` pair. For each
framework it checks that `filter(allow=["add"])` binds only `add`, the call
returns 5 (ADK lists only; its call is the `probe_adk.py` row), and the server
recorded the pair. With both servers, LangGraph, LlamaIndex and Anthropic
expose the four `inv-a__*`/`inv-b__*` names, and `require_approval(tools=["add"])`
makes their `add` raise `ApprovalRequired`. ADK, Strands, OpenAI Agents and
Agent Framework (and CrewAI) refuse the clash with `ConfigError`, bind once
`filter(deny=["inv-b__*"])` removes it, and refuse the approval rule with
`_verify.blocked(...)`. CrewAI's `crewai()` is an async context manager, like
`anthropic()`. It passed in three venvs: LangGraph on `mcp==1.30.0`
(`langchain-mcp-adapters` needs `mcp<2`), CrewAI on `mcp==1.30.0` (`mcpadapt`
needs it too), and ADK, Strands, OpenAI Agents,
Anthropic, LlamaIndex and Agent Framework on `mcp` 2.x, at the versions in the
rows above. The SDK's own `tools/list` call (`donkey_kit.tools.mcp.list_tools`,
`mcp.ClientSession` over `streamable_http_client(url, http_client=...)`, as in
the baseline row) was also run against the reference server on `mcp==1.24.0`,
`1.30.0` and `2.1.1`; `mcp==1.23` has no `streamable_http_client`, hence the
`donkey-kit[mcp]` floor `mcp>=1.24`. Two findings from the local runs:

- **Tool results differ per framework.** `add(2, 3)` came back as the string `5`
  (Strands, the MCP baseline), a content-block dict or list (OpenAI Agents,
  Anthropic, LangGraph, ADK), the JSON text `{"result": 5}` (Agent Framework),
  or a `ToolOutput` whose `.content` is the stringified `CallToolResult`
  (LlamaIndex). A binding should not assume a bare string.
- **The URL keeps its trailing slash.** Without it (`/mcp`), the local server
  redirects to `/mcp/`. ADK, Agent Framework, LangGraph, LlamaIndex and Strands
  followed that redirect, and so did the plain `mcp` client the Anthropic probe
  uses (`mcp` 2.3.0, its HTTP client built with headers only). The OpenAI Agents SDK did not: it failed with
  `httpx2.RequestNotRead`, wrapped in an `ExceptionGroup`. This is informational,
  because the governed gateway routes only the trailing-slash form (§6), and every
  probe uses that form. Since #1415 the bindings' clients do not follow
  redirects themselves (the paragraph below). Re-run on 2026-10-29 at the
  versions there, the `/mcp` form still bound for LangGraph, CrewAI (`mcp`
  1.30.0), LlamaIndex, ADK, Anthropic and Agent Framework (`mcp` 2.3.0), whose
  `mcp` follows a same-origin redirect on its own. Strands on `mcp` 2.1.1 no
  longer binds it, and OpenAI Agents still fails as before.

**The `ToolSet` bindings and a cross-origin redirect: `VERIFIED (local
round-trip)`, 2026-10-29, #1415.** Each binding whose framework takes an HTTP
client, a client factory or a transport gets one from
`donkey_kit.tools.mcp.client_factory` (Strands: `open_transport`). Its clients
do not follow redirects, and a request hook strips `CREDENTIAL_HEADERS` and
every header the binding was given (a custom `user_token_header` included)
from any request to another origin than the server's, with the same
`origin_of` and `strip_credential_headers` that `DonkeyAsyncClient` uses
(`core/transport/headers.py`). The hook strips on `httpx2` requests too
(`mcp` 2.x). `bind_toolset.py` and
`tests/conformance/test_tool_binding.py::test_cross_origin_redirect_never_forwards_the_credential`
bind each framework to a local server that answers every request with a `307`
to a second MCP server on another port. For all eight bindings, at the versions
of the rows above (CrewAI at 1.15.33), Python 3.12.16, the first server
received the pair and the second never did. Before the fix, Strands on `mcp`
2.1.1 sent `client_secret` to the second server: `mcp` 2.1.1, like the
releases before 1.30.0 back to the `mcp>=1.24` floor, builds its client with
`follow_redirects=True`, and httpx drops only `Authorization` on a hop to
another origin. `mcp` 1.30.0 and 2.3.0 already follow a redirect only within
the endpoint's origin. Agent Framework keeps `static_headers`, which
`agent-framework` 1.23.0 removes on a redirect to another origin; its only
client hook, `http_client`, is the caller's to close. The Anthropic binding
uses the SDK's own `open_session`, which does not follow redirects.

**The SDK's `ToolSet` bindings through the governed gateway: `VERIFIED (LIVE)`,
2026-10-28, #221.** `python/scripts/mcp_binding/bind_live.py` ran
`donkey.tools.discover(governed=True)` against the DDK Sandbox environment. It
returned the eight `ddk-<key>-mcp` instances, each the `/mcp/<key>/` server of a
framework agent fronted by Omni Gateway with MCP Support, JWT Validation and
Credential Injection, and left out an ungoverned MCP asset with its failed
checks. Each framework was then bound to its own instance with
`filter(servers=["ddk-<key>-mcp"])` and a Keycloak client-credentials token
whose audience is that instance (`BearerAuth`). Every bound tool was the one
`describe()` listed, and `calculate("6*7")` returned `42` through the
framework's own tool object, for LangGraph, LlamaIndex, Anthropic, Strands,
OpenAI Agents, Agent Framework and CrewAI. ADK was listed only, as in the local
run. Another instance's token raised `AuthError` (HTTP 401). The same run against
`ddk-langgraph-mcp-cid`, the LangGraph server behind MCP Support and Client ID
Enforcement instead, with the default `gateway_auth` (`DONKEY_LLM_PROXY_CLIENT_ID`
/ `_CLIENT_SECRET` from a consumer app with an approved contract), passed for all
eight frameworks, and a wrong client secret raised `AuthError` (HTTP 401). The
framework versions were those of the local run. One CrewAI run hit a read timeout
listing the tools and passed on two reruns. Three findings from it:

- **An audience-scoped token is good for one instance.** With more than one
  instance in the set, listing the others fails with 401. `filter(servers=[...])`
  narrows the set before any listing, so those servers never get the token.
- **JWT Validation answers a missing token with 400, a wrong one with 401.**
  The SDK maps 401 and 403 to `AuthError` and other statuses to
  `ToolInvocationError`.
- **`mcp` 2.x drops the HTTP status.** A refused request comes back as
  `MCPError` (`-32603`) without the response. `donkey_kit.tools.mcp.open_session`
  records each status of 400 or above with an `httpx` response hook, and
  `list_tools` reads it from there. On `mcp` 1.x the status is on the
  `httpx.HTTPStatusError` inside the `ExceptionGroup`.

**A Mule-hosted MCP server through the governed gateway: `VERIFIED (LIVE)`,
2026-10-29, #1312.** #221 asks that discovery and binding behave the same for a
Mule-hosted server and a framework-built one. The server here is a Mule 4.13
app (`ddk-mule-mcp` 1.0.1) with MCP Connector 1.7.0: a `streamable-http-server-connection`
at `/mcp` and one `mcp:tool-listener` flow per tool (`current_time`, `calculate`,
`convert_units`, `lookup_proxy`, the same four as the agent MCP servers), deployed
to CloudHub 2.0 (`Cloudhub-US-East-2`, runtime 4.13.0 on the EDGE channel, 0.1 vCore).
It is published as the `mcp` asset `ddk-mulehosted-mcp:1.0.0` (the Exchange
`app` asset `ddk-mule-mcp` holds the code; an asset ID holds one type), with an
instance on `shared-omni-gateway` behind MCP Support 1.1.1 and Client ID
Enforcement 1.3.3, and one consumer app with an approved contract. Run with
`bind_live.py --bind FRAMEWORK=ddk-mulehosted-mcp --call calculate '{"expression": "6*7"}' --want 42`
and the default `gateway_auth`: `discover(governed=True)` found the instance,
`filter(servers=["ddk-mulehosted-mcp"])` listed all four tools, and `calculate`
returned `42` through the framework's own tool object for all eight
frameworks. A wrong client secret raised
`AuthError` (HTTP 401, `{"error":"Authentication Attempt Failed"}`). Frameworks
and `mcp`, in four venvs because their pins conflict: `mcp` 2.1.1 with
`google-adk` 2.13.0, `strands-agents` 1.62.0, `openai-agents` 0.20.0,
`anthropic` 2.3.0 and `llama-index-tools-mcp` 0.6.0; `agent-framework` 1.23.0 on
`mcp` 2.3.0 (strands needs `mcp<2.2`, agent-framework 1.23 needs `>=2.2`);
`langchain-mcp-adapters` 0.3.2 on `mcp` 1.30.0; `crewai` 1.15.33 on `mcp` 1.30.0.
No SDK code changed: nothing on the discovery or binding path reads where a
server comes from. Differences in shape against the framework-built servers, as
findings:

- **A tool's error text carries the Java stack.** `calculate("1/0")` returned
  `isError: true` whose text is DataWeave's "An exception occurred while trying
  to execute function `io.ddk.DdkTools.calculate(java.lang.String)`" plus the
  Java frames. A binding should not parse it.
- **Closing a session answers `202`.** The `mcp` client logs "Session
  termination failed: 202" after every `DELETE` on the way out; the calls
  themselves succeed.
- **Tool schemas are what the flow declares.** `parameters-schema` is a free JSON
  Schema string, so `required` and `default` are as the author wrote them; here
  only `current_time` has an empty `required`.

**The gateway's tool-access denial: `VERIFIED (LIVE)`, 2026-10-29, #303.** MCP
Global Access (`mcp-global-access-policy` 1.0.1) and MCP Attribute-Based Access
Control (`mcp-access-control` 1.0.2) were each attached to two instances and
removed after the capture. One instance fronts the framework-built
`ddk-langgraph-mcp` (MCP Support 1.1.1, JWT Validation, OAuth2 OBO); the other
fronts the Mule-hosted server above (MCP Support 1.1.1, Client ID Enforcement).
Both were on Omni Gateway 1.14.4 and spoke MCP `2025-06-18`. Global Access
blocked `current_time`. ABAC used two Cedar rules, one permitting everything
except `tools/call` on `Tool::"lookup_proxy"`, the other permitting that call
for one caller. It matched on `principal.properties.claims.azp` behind JWT
Validation (`authType: "Other"`) and on `principal.client_name` behind Client
ID Enforcement (`authType: "ClientId"`). Fixtures are in
`python/tests/fixtures/anypoint/mcp_access/`; the raw captures are on #303.

| Question | Answer |
|---|---|
| Is discovery scoped? | Yes, by the server's `tools/list`. Both policies drop the denied tool from an ordinary HTTP 200 `result.tools`. ABAC does it per caller: 4 tools for the permitted caller, 3 for another. Nothing in the registry or Exchange query changes. |
| A denied `tools/call` | **HTTP 200**, `content-type: application/json`, no `WWW-Authenticate`, and a JSON-RPC `error` instead of a `result`: `code` `-32008`, `message` `"Unable to access"`. |
| Does it name the tool or the profile? | The tool, in `data` and nowhere else. Global Access sends `Access denied to: current_time`; ABAC sends `Access denied to: "lookup_proxy".` (quoted, with a period). No profile, rule or policy id appears. |
| Same for both server origins? | Yes, byte-identical. The gateway answers and the server never sees the call. |

The discriminator is `error.code == -32008` with `error.message == "Unable to
access"`. `data` differs by policy and is informational. Three findings:

- **It is not an HTTP error.** A check on the status sees a success, and the
  `open_session` status hook above records nothing. These captures were raw
  HTTP. How the `mcp` client and each framework binding surface the error is
  the next paragraph (#312).
- **The order depends on the instance's auth.** On the framework-built
  instance, JWT Validation runs only when `Authorization` is present, so Global
  Access also denied an unauthenticated call. On the Client ID Enforcement
  instance, a call without credentials gets `401` `{"error":"Client ID is not
  present"}` first.
- **A server's own tool failure looks different.** It comes back as
  `result.isError: true`, never as `error`. The Mule server puts a Java stack
  in the text.

**How each framework surfaces the denial: `VERIFIED (local round-trip)`,
2026-10-29, #312.** `python/scripts/mcp_binding/server.py --deny add` answers a
`tools/call` of `add` with the captured denial above (HTTP 200, `-32008`
"Unable to access", `data` `Access denied to: add`), leaving `add` listed, as a
stale descriptor would. `python/scripts/mcp_binding/probe_denial.py` calls it
through each framework's own tool object. Fixtures
`mcp_binding/denial-<venv>.json`, one per throwaway venv, Python 3.12.16:

| Framework | Surfaces the denial as |
|---|---|
| MCP Python SDK | raises `MCPError` (2.x) / `McpError` (1.x), `error.code == -32008`, inside two nested `ExceptionGroup`s from the client's task group (`mcp` 1.30.0, 2.1.1, 2.3.0) |
| LangGraph | raises `McpError` from `coroutine`, `ainvoke` and the `ToolNode` tool-call path (`langchain-mcp-adapters` 0.3.2, `mcp` 1.30.0) |
| LlamaIndex | raises the `ExceptionGroup` around `MCPError`, from `async_fn` and `acall` (`llama-index-tools-mcp` 0.6.0, `mcp` 2.3.0) |
| Anthropic SDK | raises `MCPError` from `func` and `call` (`anthropic` 2.3.0 and 1.17.0, `mcp` 2.3.0) |
| OpenAI Agents SDK | raises `MCPError` from `server.call_tool` and `MCPUtil.invoke_mcp_tool` (`openai-agents` 0.24.0, `mcp` 2.3.0) |
| MS Agent Framework | raises `ToolExecutionException` with the `MCPError` as its cause (`agent-framework` 1.23.0, `mcp` 2.3.0) |
| CrewAI | raises `McpError` from `run` (`crewai-tools` 1.15.33, `mcp` 1.30.0) |
| Google ADK | **returns** `{'error': 'MCP tool execution failed: Unable to access'}` from `run_async`; the code and `data` are gone (`google-adk` 2.13.0, `mcp` 2.3.0) |
| Strands | **returns** `status: error`, text `Tool execution failed: Unable to access`; the code and `data` are gone (`strands-agents` 1.62.0, `mcp` 2.1.1) |

The `ToolSet` LangGraph, LlamaIndex and Anthropic bindings wrap each tool's call
and raise `ToolNotInProfile` (`donkey_kit`, from 0.2.0) from it, naming the
tool from `data` and the server's coordinates. The whole-server bindings leave
the call to the framework, so they surface what the table says; for the ones
that raise, `tool_access_denial(exc)` converts the error. ADK and Strands keep
only the message text, which is not a discriminator, so the SDK does not
classify it. `tests/conformance/test_tool_binding.py::test_tool_access_denied_typed`
holds each binding to this in the venvs above.

**Binding refusal recovery: `VERIFIED (local capture replay)`, 2026-11-03,
partial #1388.** `test_policy_refusal_typed` replays the captured HTTP 403 JSON
responses `mcp_policies/pii-request.json` and `pii-response-sse.json` through
each locked framework tool object. The latter capture is JSON despite its
filename; no SSE error was captured. `tools/call` IDs are rebound to the local
request; error fields, status and headers are retained. No model API call is made.

| Binding | PII request / response | Access denial |
|---|---|---|
| LangGraph, LlamaIndex, Anthropic | `PIIDetected` from the per-tool wrapper | `ToolNotInProfile`, tool and server known |
| OpenAI Agents | `PIIDetected` through `typed_refusals()` from the structured MCP error | `ToolNotInProfile` through the bridge, server unknown |
| Agent Framework | Same, from the MCP cause retained in `ToolExecutionException` | Same, server unknown |
| ADK, Strands | Asserted exemption: error text returned, policy metadata lost | Asserted exemption: denial text returned |
| CrewAI | Asserted exemption: MCP 1.x background tool future does not settle on HTTP 403; bounded subprocess reproduction | `ToolNotInProfile` through the bridge, server unknown |

`core.refusals.translate` recognizes structured JSON-RPC error ducks and the
verified `agent_framework.exceptions.ToolExecutionException` cause/argument
shape without framework imports; arbitrary user wrappers stop traversal.
Binding HTTP clients mark same-origin requests and read HTTP error bodies for
the bridge, bounded at 64 KiB and a five-second total deadline. Incomplete or
encoded streaming bodies retain the HTTP status without policy inference;
off-origin responses are not read. Malformed or unmarked MCP 403 responses
retain their original HTTP errors; HTTP authentication, rate-limit and server
errors keep precedence. Already-typed exceptions retain their identity,
existing cause and framework metadata. No HTTP 200 response hook intercepts
tool results. The legacy `tool_access_denial` API remains.
Schema/poisoning captures lack policy markers and remain ambiguous (#1401,
#1387); discovery typing is outside this slice. This does not close #1388.

**Agent Framework scoped offline replay: VERIFIED (local round-trip), 2026-11-05,
#1391.** `simulate_mcp` uses the native instance's public `get_mcp_client`
transport context, with one owned HTTP client per connection, on
`agent-framework-core==1.24.0` / `mcp==2.3.0`. Socket-disabled tests in
`tests/conformance/test_mcp_simulation.py` exercise both HTTP403 PII phases,
HTTP200 access denial, ambiguous schema/catalog-poisoning errors, reconnection,
retained-function/suspended-auth expiry, and normal/failed/cancelled-caller cleanup.
Cancellation of `connect()` does not cancel the framework-owned attempt. Once
the offline response completes, the framework cleans up a successful connection
whose caller was cancelled; `tool.close()` can await cleanup deterministically
before exiting the scope. Immediate cleanup is not guaranteed. The
caller-owned baseline is never closed. Only simulation requires stable
`agent-framework-core>=1.24.0` and `mcp>=2.3.0`; older/prerelease stacks fail
before credentials are read. The production `static_headers` path and package
floors are unchanged. Floor probes at core 1.13.0 hang on captured HTTP403 with
MCP1.24.0 and fail initialize (`protocolVersion` missing) with MCP2.3.0; no
compatibility workaround is claimed. Replay adapts RPC IDs, leaves packaged
captures immutable, and establishes no new live gateway evidence.

**OpenAI Agents SDK scoped offline replay: VERIFIED (local round-trip), 2026-11-05,
#1391.** The public `MCPServerStreamableHttp` `httpx_client_factory` parameter
owns and closes each replay client. Native probes on `openai-agents==0.20.0`
and `0.24.0`, both with `mcp==2.3.0`, reproduce all six capture selectors,
existing PII/access typing through `typed_refusals`, ambiguous schema/catalog
errors, subsequent success, reconnect, client closure and expired reconnect.
Floor probes also verify failed initialize and cancelled-connect cleanup.
Socket-disabled `tests/conformance/test_mcp_simulation.py` pins native binding,
scope expiry (active call and suspended auth), cleanup, filtering, unrelated-owner
isolation and whole-server approval/collision guards. Simulation alone requires
stable `openai-agents>=0.20.0` and `mcp>=2.3.0`, before authentication:
the 0.20.0 / MCP1.24.0 probe cancels the parent task on captured HTTP403.
Production package floors, factory, zero retries and refusal classification
remain unchanged. No global patches or new live gateway evidence.

**Strands scoped offline replay: VERIFIED (local round-trip), 2026-11-05,
#1391.** `ToolSet.strands` snapshots its replay owner before authentication and
passes its scoped HTTP factory to `tools.mcp.open_transport` through the native
`MCPClient(transport_callable=..., tool_filters=...)`. Only simulation requires
stable `strands-agents>=1.64.0` and `mcp>=2.3.0`; older and prerelease packages
raise `ConfigError` before auth or discovery. Production dependency floors,
captures, classifier and conformance exemptions are unchanged.

The supplied pre-implementation `strands-locked-evidence.jsonl` probe used
Strands 1.64.0, MCP 2.3.0, OpenAI 3.45.0, httpx 0.28.1, httpx2 2.16.0 and
Python 3.12.16. It ran all six selectors, success/restart, expiry, failed
initialize, cancelled connect and the then-present binding guard in 11 bounded
subprocesses, all exit 0. The supplied `strands-floor-evidence.jsonl` contains
the same 11 cases at Strands **1.57.1**, MCP 2.3.0 and OpenAI 2.54.0, but that
combination is outside Strands 1.57.1's declared `mcp<2.2,>=1.23.0` range and
is **not a supported simulation floor**. Strands 1.64.0 declares
`mcp<2.4,>=1.23.0`; the approved stable simulation floor is 1.64.0 / 2.3.0.

`tests/conformance/test_strands_mcp_simulation.py` exercises the implemented
binding in socket-disabled, 25-second-bounded subprocesses: captured error
payload/status/content-type and request-ID adaptation, cached and uncached
discovery, sync/async success, native restart, retained-tool/session expiry,
suspended auth with and without cached descriptors, owned client closure,
caller-owned baseline reuse, owner isolation and native thread termination.
In-process tests pin version rejection before auth, production version-check
exemption, filtering exclusion and whole-server approval/collision guards.

Native tool calls return generic `status: error` with `Tool execution failed:`
text for HTTP403 PII and HTTP200 access/schema failures. The structured
exception is gone, including under `typed_refusals()`; no text classification
or typed-recovery claim is made. Catalog poisoning raises native `MCPError`
(`-32603`) from `list_tools_sync`, and remains ambiguous. Subsequent success
and in-scope restart work. Expired calls fail without reaching the baseline;
cached descriptors are not revoked. A scope disables traffic, not the native
session's lifecycle: callers still stop it.

**Upstream cleanup warning:** on failed initialize, cancelled connect and
expired-session stop, Strands `MCPClient.stop` can emit
`RuntimeWarning: coroutine 'MCPClient.stop.<locals>._set_close_event' was never awaited`.
The observed HTTP clients close and background threads terminate nonetheless.
No runtime patch or warning suppression is added. This is offline handling
evidence only, not a new live gateway round-trip, capture or policy-enforcement
claim.

**ADK and CrewAI scoped offline replay: UNSUPPORTED (verified negative), 2026-11-07,
#1643 (split from #1391).** Neither `ToolSet.adk()` nor `ToolSet.crewai()` is wired
to `simulate_mcp`; the `ConfigError` guard in `ToolSet._plan` stays. Probes were
local and socket-free (no live requests, global patches or production changes).

*CrewAI.* Every `crewai>=1.15.3` and `crewai-tools[mcp]>=1.15.32` release
(tested up to 1.15.37) pins `mcp<2`, while simulation needs `mcp>=2.3.0` (the
baseline's negotiated protocol and the response-id adaptation). uv reports the
pair unsatisfiable; the only resolution downgrades `crewai` to 1.6.1, below the
package floor. No resolver-compatible stack exists. The earlier HTTP 403 stall
exemption is separate and unchanged.

*ADK.* On `google-adk` 2.9.0 and 2.14.0 with `mcp` 2.3.0, `McpToolset` accepts
`httpx_client_factory=replay.client` and the replay works: native
`initialize` → `tools/list` → `tools/call`, success after the single capture,
reconnect after `close()`, failed initialize raising `ConnectionError`, expiry
sending nothing to the baseline, and every replay client closed. Releases
2.4.0–2.8.0 (including the `[adk]` floor, 2.4.0) fail to import `McpToolset`
against `mcp` 2.3.0 (`mcp.shared.session` is missing); 2.9.0 is the first that
imports. Blocking limitations:

- **Not fail-closed.** `MCPSessionManager._get_mtls_transport` builds Google's
  own mTLS transport when `GOOGLE_API_USE_CLIENT_CERTIFICATE` is not `false`
  and credentials resolve, and uses it *instead of* the supplied
  `httpx_client_factory`. With that transport substituted, the request reached it
  and no replay client was built. Closing this needs a process-environment
  change or an ADK patch, both out of scope.
- **Error identity is lost.** A captured refusal comes back as
  `{'error': 'MCP tool execution failed: …'}`, not an exception, so
  `typed_refusals()` cannot recover it (the existing ADK exemption).
- `retry_on_errors` retries any exception once, and ADK logs
  `Error on session runner task` on failed initialize.

`tests/conformance/test_adk_mcp_simulation.py` pins both facts (replay lifecycle with
mTLS off, and the mTLS bypass as a canary that fails once ADK closes the gap); it
skips unless `google-adk>=2.9` imports on `mcp>=2.3.0`.

Revisit when ADK exposes an injection seam that cannot be bypassed and the
`[adk]` floor reaches a release that imports on `mcp` 2.3.0, or when CrewAI
admits `mcp>=2.3.0`. This establishes no live gateway evidence.

**Reusable offline MCP baseline: VERIFIED (local round-trip), 2026-11-05, #1391.**
`simulator.mcp.mcp_baseline` returns an endpoint-scoped, stateless
`httpx.MockTransport` with supplied descriptors and a synchronous call handler.
Its `server_protocol_version` sets only the initialize response. Socket-disabled
`tests/conformance/test_mcp_simulation.py` proves MCP2.3.0 accepts `2024-11-05`
and `2025-06-18` and rejects an unsupported version; this is native negotiation
evidence, not full-server protocol conformance. Framework-free
`tests/unit/test_mcp_baseline.py` pins endpoint isolation, descriptor snapshots,
request IDs, dispatch and malformed/unknown request errors. No schema/policy
enforcement, SSE, session state, capture translation or live evidence is added.

Collision renaming and the approval gate run in the SDK before any call. They
were not repeated through the gateway.

**The gateway's CIBA step-up on an MCP `tools/call`: `VERIFIED (LIVE)`, 2026-10-29,
provisioning #113 (#1380).** On the dedicated instance `ddk-langgraph-mcp-ciba` (90256061,
`shared-omni-gateway`, OBO `1.1.3` with CIBA; provisioning PR #115) a `tools/call` of
`calculate` answers `401` + `retry-after: 5` + `{"error":"authorization_pending",…}` (no
`www-authenticate`) until the user answers; after an approve the retry gets `200` with the
tool result (a fresh `initialize` is needed first: the first handshake got the pending
`401`, so no session existed); after a deny `403` + `access_denied`, cached per user on
1.1.3; with `cibaEndpoint` broken, `502` + `ciba_initiation_failed`. The user token was
sent directly in `Authorization`, not through the `as_user()` path (#255).

**How each framework surfaces the OBO policy's CIBA step-up on `tools/call`:
`VERIFIED (local round-trip)`, 2026-10-29, #214.** The wire shapes are the live ones above.
Whether an MCP client sees the same answers is a separate
question, because the `401` is an HTTP error, not a JSON-RPC one. `python/scripts/mcp_binding/server.py
--ciba add=pending` (or `denied`) answers a `tools/call` of `add` with the captured shapes:
`401` + `Retry-After` + `authorization_pending`, and `403` + `access_denied`. This is the
live shape replayed locally. `probe_ciba.py` calls it through each
framework's own tool object; fixtures `mcp_binding/ciba-<venv>.json`, Python 3.12.16.
The per-framework results below are local: no framework client was run against the live
instance.

| Framework | Surfaces the `401` / `403` as |
|---|---|
| MCP Python SDK 1.30.0 | raises `httpx.HTTPStatusError` (`401` / `403` on `.response`) inside an `ExceptionGroup`; the response body is **unread**, so `authorization_pending` is not visible |
| MCP Python SDK 2.1.1, 2.3.0 | raises `MCPError` code `-32603` "Server returned an error response", inside nested `ExceptionGroup`s; **no status, no body** |
| LangGraph (`mcp` 1.30.0) | raises the 1.x `HTTPStatusError` from `coroutine`, `ainvoke` and the tool-call path; body unread |
| LlamaIndex, Anthropic SDK, OpenAI Agents SDK (`mcp` 2.3.0) | raise `MCPError` `-32603`; no status, no body |
| MS Agent Framework (`mcp` 2.3.0) | raises `ToolExecutionException` with that `MCPError` |
| Google ADK (`mcp` 2.3.0) | **returns** `{'error': 'MCP tool execution failed: Server returned an error response'}` |
| Strands (`mcp` 2.1.1) | **returns** `status: error`, text `Tool execution failed: Server returned an error response` |
| CrewAI (`mcp` 1.30.0) | **hangs**: the adapter's thread dies on the `401` and the call never returns, so there was no fixture. Its wrapper thread was stopped by hand |

The `CIBA` body (`authorization_pending` / `access_denied`) was not visible in any of them
(`body_visible: false` in every fixture). On `mcp` 1.x the `401` or `403` status survives, but
a plain `401` looks identical, so a framework's `tools/call` error cannot tell a pending user
approval from a bad credential. So:

- **The bindings never retry a `tools/call` step-up, and type it only on `mcp` 1.x.** The
  fixtures above predate the binding's own HTTP client: since #1557 the client
  `tools/mcp.py` `client_factory` builds reads a bounded error body and marks the request
  `donkey_mcp_binding`, so on `mcp` 1.x the `HTTPStatusError` carries the gateway's body.
  `core/refusals.py` `translate()` types such a response with
  `core/jsonrpc_refusals.py` `binding_refusal()`: a 401, a 429, a 5xx or an auth challenge goes
  to `classify()` (so the `401` `authorization_pending` is `GatewayApprovalPending`), a valid
  JSON-RPC envelope goes to `jsonrpc_refusal()`, and any other 4xx body is typed only by a
  built-in discriminator: `403` `access_denied` is `GatewayApprovalDenied`, `403`
  `{"error":{"code":"agent_killed"}}` is `AgentKilled` (#1670). A 4xx body matching none of them
  stays the framework's error, never the generic unconfirmed `PolicyViolation`. The per-tool
  bindings' `tools/session.py` `_refusing` wrapper, `donkey.run()` and `typed_refusals()` all go
  through `translate()`. On `mcp` 2.x the client raises `MCPError` `-32603` with no status and
  no body, so nothing there is typed. Offline only: unit tests
  (`tests/unit/test_refusal_bridge.py`
  `test_mcp_binding_types_the_gateways_own_http_refusals`) replay the captured §4 bodies
  (`simulator/_fixtures/rejections/reject.ciba-*`, `reject.agent-killed`) on a binding-marked
  response; no framework was rerun through the binding client against a step-up server.
- **`tools/list` is typed.** `open_session`'s response hook reads the body, so
  `GatewayApprovalPending` / `GatewayApprovalDenied` arrive there. `ToolSet.wait_for_gateway_approval()`
  waits on that path (#214). Both are offline only: `tests/unit/test_mcp_client.py`
  (`test_list_tools_raises_a_ciba_pending_answer_typed`, `..._denial_typed`) answers with the
  captured shapes, and `tests/unit/test_step_up_wait.py` drives the wait with a fake listing.
  The live capture above sent raw HTTP from `scripts/ciba_capture.py` in the `donkey-development-kit-provisioning` repo (not this one), not
  through `open_session`, and did not list tools, so `website/content/hitl/index.mdx` marks the wait
  Offline-verified (#1430).
- The gateway sends no discriminating header on the live `tools/call` `401` either (§9 above),
  so the live capture does not change this.

Which MCP transports Omni Gateway can front (streamable HTTP, SSE, stdio) is
UNVERIFIED (#1150). §5 verifies only the shape of a gateway MCP endpoint. The
binding guard (ADR 0017, which supersedes ADR 0013) does not depend on the answer: it binds a server only
when its `registry.explain()` verdict is governed, whatever its transport.

## 10. Descriptor-derivation attributes (BG §2.5) — semi-public, put in nightly matrix

Read off one real bound tool per framework, built from the same reference
function by `python/scripts/capture_descriptor_fixtures.py` at the version the
adapter-contract lock pins. Each read is committed under
`python/tests/fixtures/descriptor/`, and `tests/unit/test_descriptor_derivation.py`
holds `registry/introspect.py`'s `derive_descriptor()` to it in every
adapter-contract leg (pinned) and every nightly-matrix leg (latest). 2026-10-26, #1024.

| Framework | Attributes read | Status | Source |
|---|---|---|---|
| MCP Python SDK 1.x (`mcp.server.fastmcp.FastMCP`) | `(await server.list_tools())[i]` → wire `Tool` `.name` `.description` `.inputSchema` | VERIFIED (local capture) | `mcp==1.30.0`, `descriptor/mcp-1.json` |
| MCP Python SDK 2.x (`mcp.server.mcpserver.MCPServer`, FastMCP's 2.x name) | `(await server.list_tools())[i]` → wire `Tool` `.name` `.description` `.input_schema` (alias `inputSchema`) | VERIFIED (local capture) | `mcp==2.3.0`, `descriptor/mcp-2.json` |
| MCP, `auto:live` | initialize + `tools/list` over the SDK's in-memory transport: `mcp.Client(server)` (2.x), `mcp.shared.memory.create_connected_server_and_client_session(server)` (1.x) | VERIFIED (local round-trip) | Equal to the object read above on both majors (`test_live_mcp_tools_list_equals_object_introspection`) |
| MCP, `auto:live` against a URL (streamable HTTP) | initialize + `tools/list` over the network: `streamable_http_client(url, http_client=…)` + `ClientSession` (1.x, `httpx`), `mcp.Client(streamable_http_client(url, http_client=…))` (2.x, `httpx2`). Headers ride on the SDK's HTTP client; a server that demands a bearer token refuses a call without it | VERIFIED (local round-trip) | Tested versions: `mcp==1.30.0` and `mcp==2.3.0`, each against a local streamable-HTTP server on loopback. `tests/conformance/test_descriptor_live_url.py` (`local_gateway`). Verified 2026-12-09, #1251 |
| Standalone `fastmcp` package | — | UNSUPPORTED | `fastmcp==4.1.4` has a different object shape and no adapter-contract leg installs it, so it raises `_verify.blocked(...)`. Added on demand (#1248) |
| LangChain (`langchain_core.tools.StructuredTool`) | `.name` `.description` `.tool_call_schema` (a pydantic class or a dict) | VERIFIED (local capture) | `langchain-core==1.7.0`, `descriptor/langchain.json`. Not `.args_schema`: `tool_call_schema` drops `InjectedToolArg` parameters, which the model never sees |
| Strands (`strands.tools.decorator.DecoratedFunctionTool`) | `.tool_spec['name']` `['description']` `['inputSchema']['json']` | VERIFIED (local capture) | `strands-agents==1.62.0`, `descriptor/strands.json` |
| ADK (`google.adk.tools.FunctionTool`) | `._get_declaration()` → `FunctionDeclaration` `.name` `.description` `.parameters_json_schema` | VERIFIED (local capture) — **private method** | `google-adk==2.13.0`, `descriptor/adk.json`. The only place ADK exposes the schema it sends; a declaration without `parameters_json_schema` stays blocked |
| LlamaIndex (`llama_index.core.tools.FunctionTool`) | `.metadata.name` `.metadata.description` `.metadata.get_parameters_dict()` | VERIFIED (local capture) | `llama-index-core==0.14.25`, `descriptor/llamaindex.json`. The description is prefixed with the function signature, as the model sees it |
| OpenAI Agents SDK (`agents.FunctionTool`) | `.name` `.description` `.params_json_schema` | VERIFIED (local capture) | `openai-agents==0.24.0`, `descriptor/openai_agents.json` (the strict schema) |
| Anthropic SDK (`beta_tool` → `BetaFunctionTool`, or a `ToolParam` dict) | `.to_dict()` (or the dict) `name` / `description` / `input_schema` | VERIFIED (local capture) | `anthropic==2.3.0`, `descriptor/anthropic.json` |
| CrewAI (`crewai.tools.base_tool.Tool`) | `.name` `.description` `.args_schema.model_json_schema()` | VERIFIED (local capture) | `crewai==1.15.30`, `descriptor/crewai.json`. CrewAI post-processes this for the model (`convert_tools_to_openai_schema`: title stripped, strict); the descriptor records the tool's own schema |
| MS Agent Framework (`agent_framework.tool` → `FunctionTool`, not `AIFunction`) | `.name` `.description` `.parameters()` | VERIFIED (local capture) | `agent-framework-core==1.23.0`, `descriptor/agent_framework.json` |
| AST-only derivation (`auto:static`) | — | UNSUPPORTED | Dropped (#1248): an AST pass can name a tool but cannot produce its schema without the type-hint→JSON-Schema converter BG §2.5 forbids. `donkey scan` is the no-execution view of the code; `mode="auto:static"` is rejected as an unknown mode |

The Exchange descriptor read behind `Publication.verify()` is verified (§7,
#991). `donkey verify` (#1352) runs it for each MCP server `donkey publish`
plans; agents are skipped.

**Is derivation verified for `Publication`? No, and none is built (#1963,
2026-12-02).** The reads above are per framework: each applies to a tool object
the caller names. A `Publication` names no entrypoint or tool object, so no path
applies them to one. `Publication.preview()`, `export()` and `publish_if_changed()`
are declined on that basis, not blocked on these reads. Their CI path is
`donkey publish` (§7 publish and digest rows, #218).

## 11. A2D platform MCP tools — shapes captured 2026-08-28 (NOT the direct Anypoint REST API)

Source: the session-connected `mcp-a2d` MCP server (host `www.a2d-ai.com`), an
agent/API **design + mocking + Exchange-publishing** tool. Server specs carry
`"platform": "mulesoft"` and it exposes `list_exchange_organizations` /
`publish_to_exchange_*` tools that take *separate* Anypoint credentials — so it
is Anypoint-adjacent but wraps an **unknown backend REST contract**. These are
therefore recorded as `VERIFIED-SHAPE-ONLY`: good enough to validate the SDK's
value types against real data, **not** a license to point `ExchangeRegistry` at
`www.a2d-ai.com` as if it were Anypoint Exchange (that stays blocked, verification discipline).

| Item | Where used | Status | Verified value |
|---|---|---|---|
| MCP runtime endpoint pattern | `registry/models.py` `McpServerHandle.endpoint_url` | VERIFIED-SHAPE-ONLY | `https://<host>/api/platform/{asset_id}/{mcp\|a2a\|api}` — suffix per asset_type |
| Transport kind | `McpServerHandle.transport` | VERIFIED-SHAPE-ONLY | spec `transport.kind = "streamableHttp"` → normalize to `streamable_http` |
| MCP protocol version | registry | VERIFIED-SHAPE-ONLY | `2025-06-18` |
| Tool-descriptor shape | `tools/filter.py` `ToolDescriptor` | VERIFIED-SHAPE-ONLY | `{name, description, inputSchema (JSON Schema)}` per tool |
| MCP server list record | registry search | VERIFIED-SHAPE-ONLY | `{id (uuid), name, type (openapi\|mock), description, status (published\|draft), enabled, organization_id, protocol_version, created_at, updated_at}` |
| Environment record | environment targeting | VERIFIED-SHAPE-ONLY | `{id, organization_id, asset_type (mcp_server\|agent_card\|rest_api), asset_id, name, base_url, environment_type (mocked\|pre_prod\|prod), auth_type, auth_config, extra_headers, timestamps}` |

### Open design questions surfaced by the probe (need a platform-team decision)

1. **Identity model mismatch.** A2D identifies assets by a bare **UUID**;
   `AssetRef.parse` expects Anypoint **Maven coordinates** (`group/asset/version`).
   The bridge between them is unresolved. Asserted as a finding in
   `test_registry_shapes.py::test_a2d_uuid_identity_is_not_a_maven_ref`.
2. **Integration architecture.** Is the SDK meant to (a) call the Anypoint
   Exchange REST API **directly** (the current design), or (b) be a client of
   this A2D platform? The captures verify shapes for (a)'s value types but do not
   reveal the REST endpoints behind the A2D MCP tools.
3. **Auth for MCP endpoints.** Captured environments report `auth_type: null`
   (mocked/staging/prod), so the auth requirement for a *governed* endpoint is
   still unconfirmed — `McpServerHandle.auth_required` default stays `True`.
4. **Environment→version semantics.** A2D environments are
   `mocked|pre_prod|prod` per asset, orthogonal to Exchange asset versions;
   reconcile with the plan's `environment` targeting.

## 12. Agent-donkey CLI plugin — direct REST contract (static analysis, 2026-08-28)

Source: static analysis of the installed
`mulesoft-anypoint-cli-agent-fabric-plugin` **v1.0.11** (`dist/**`) and its HTTP
transport dependency `anypoint-cli-command` **1.6.8** (`lib/**`), at
`~/.local/share/anypoint-cli-v4-public/node_modules/`. This is the compiled,
official client that issues the real calls against the sandbox — so paths,
header names, and bodies here are **read from the shipping client, not
invented**. Status label **`VERIFIED (plugin)`** = the exact signature is known
from authoritative client code; a live request has not additionally been
replayed. Per the verification discipline, code guards are only removed after the owning row is
confirmed and the maintainer signs off on scope (see "Unblocking" note below).

### 12.1 Auth (transport dependency `anypoint-cli-command/lib/`)

| Item | Status | Verified value | Source |
|---|---|---|---|
| OAuth2 client-credentials token endpoint | VERIFIED (plugin) | `POST /accounts/api/v2/oauth2/token`, body `{client_id, client_secret, grant_type: "client_credentials"}` → `{access_token, expires_in}` | `lib/uris.js:44` (`accountToken`), `lib/login.js` `loginWithClientIdAndSecret` |
| Username/password login | VERIFIED (plugin) | `POST /accounts/login` body `{username, password}` (then `/accounts/api/users/me`; MFA falls back to browser flow) | `lib/uris.js` `accountLogin`/`userMe`, `lib/login.js` |
| Authorization header | VERIFIED (plugin) | `Authorization: Bearer <access_token>` — set for any host matching `/anypoint\.mulesoft|platform\.mulesoft/` | `lib/api-client.js` request interceptor |
| Auth precedence | VERIFIED (plugin) | bearer > username/password > client_id/secret | `lib/login.js` `getAuthenticationMethod` |
| Known hosts | VERIFIED (plugin) | `anypoint.mulesoft.com` (default), `eu1.`, `stgx.`, `qax.`, `devx.` + `*.platform.mulesoft.com` region set | `lib/uris.js:47` `validServers`; `dist/helpers/utils.js` `MULESOFT_ORGS` |
| Host override mechanism | VERIFIED (plugin) | `--host` flag via `CredentialsSingleton`; no `ANYPOINT_HOST` env var read in client code | `lib/api-client.js` baseURL derivation |

### 12.2 Control-plane attribution / correlation headers (CLI request headers)

Set by the shared axios interceptor on **every** Anypoint-domain request
(`lib/api-client.js`), unless noted:

| Header | Meaning |
|---|---|
| `X-ANYPNT-ENV-ID` | environment id |
| `X-ANYPNT-ORG-ID` | organization id |
| `x-organization-id` | org id (duplicate) |
| `x-owner-id` | account/user id |
| `x-request-id` | per-request uuid (axios default) |
| `x-request-d` | deploy-command correlation echo of `x-request-id` (`dist/commands/agent-network/project/deploy.js`) |
| `User-Agent` | `Anypoint-CLI/<version>` |
| `x-sync-publication: true` | Exchange publish POST only (`dist/utils/facets/asset-facet.js`) |
| `x-anypoint-api-instance-id` | **downstream/data-plane**, NOT a CLI header — injected into deployed Flex Gateway traffic by the `header-injection` policy for telemetry attribution between agent-network components (`dist/utils/builders/policies-factory.js`) |

> **Resolved 2026-08-28 (see §2, §3); the caveat below is kept as the
> historical record.** The LLM data plane was captured live (§2,
> LIVE-VERIFIED 2026-08-28) and §3 records the attribution unit as RESOLVED
> (2026-08-28, LIVE): the `client_id` credential, not a bespoke header. The
> `x-anypoint-api-instance-id` conclusion below (telemetry correlation, not a
> cost-attribution key) still stands.
>
> **§3 caveat (was: highest-priority unknown, still open).** These are
> *control-plane* headers for the management API. The **data-plane LLM-proxy
> token/cost-attribution header** the plan §3 needs is still UNVERIFIED: the CLI
> never calls the LLM data plane itself (§12.6). `x-anypoint-api-instance-id` is
> the closest analog (gateway-injected, per-instance) but is telemetry
> correlation, not confirmed to be the per-agent cost-attribution key. Do not
> wire `core/transport/` attribution to it without a data-plane capture.

### 12.3 Exchange publish / read (`dist/utils/exchange.js`, `dist/utils/facets/asset-facet.js`)

| Method | Path | Notes |
|---|---|---|
| GET | `/exchange/api/v2/assets/{groupId}/{assetId}[/{version}]` | read asset |
| GET | `/exchange/api/v2/assets/{groupId}/{assetId}/asset` | asset info |
| PUT | `/api-project/api/v1/registry/{urn}` | **the plugin's publish**: the built project as a zip in multipart field `file`, header `x-sync-publication: true`; `{urn}` is the URL-encoded `urn:ms:{groupId}:api-project::{assetId}/{version}` (`asset-facet.js`) |
| POST | `/exchange/api/v2/organizations/{orgId}/assets/{groupId}/{assetId}/{version}` | Exchange's own multipart publish, **the one `donkey publish` calls** (#218). **Not called by the plugin**: its URI helper (`getPublishAssetUri`) is used only by the plugin's tests. VERIFIED (LIVE) 2026-10-26: fields `name`, `description`, `type`, `properties.{key}` and a `files.{classifier}.{packaging}` file field (`files.mcp-metadata.json`, stored as sent); with `x-sync-publication: true` it is `201` with `{organizationId, groupId, assetId, version, name, type}`; `name` and `description` are taken from an asset's first version only, and a later version shows the asset's existing ones whatever it sends (VERIFIED (LIVE) 2026-10-27, #1281); a version that exists is `409` `ASSET_PRE_CONDITIONS_FAILED`, the version unchanged. Without a file Exchange generates an `mcp-metadata` itself (streamable HTTP at `/mcp`, `platform=other`). The file's `protocolVersion` (enum `2024-11-05`, `2025-03-26`, `2025-06-18`, `2025-11-25`), `provider` `{organization, url}` and boolean `capabilities` `{tools, resources, prompts, logging}` follow agent-fabric-specification's `mcp_metadata.json` and a published Agent Fabric example's file; Agent Fabric showing them is UNVERIFIED until an SDK publish sets them (#1269). For `type=agent` (VERIFIED (LIVE) 2026-10-27, #1260) the same POST takes `properties.{ddkDigest,protocol,platform}` and the `files.agent-metadata.json` and `files.a2a-v1-card.json` file fields; `201`, and the generated POM keeps `<type>`, `<ddkDigest>`, `<protocol>` and `<platform>`; a repeated POST is `409`, and the external instance and page calls behave as for `mcp`. Fixtures: `tests/fixtures/anypoint/exchange_publish/publish.{201,409}.json`, `agent.{publish.201.json,graphql.latest.json,pom.xml}` |
| POST | `/exchange/api/v2/assets/{groupId}/{assetId}/versionGroups/{versionGroup}/instances/external` | create external instance `{name, endpointUri}`. VERIFIED (LIVE) 2026-10-26: `201`; the instance belongs to the version group (`v1.0`), so later patch versions list it too (`instance.201.json`) |
| GET | `/exchange/api/v2/assets/{groupId}/{assetId}/{version}/portal/draft` | open the version's portal draft; the first of the calls `anypoint-cli-v4 exchange asset page upload` makes (`anypoint-cli-exchange-plugin` 1.0.12, `assetPageUpdate`), and the ones `donkey publish` makes for a new version's Home page (#1269). VERIFIED (LIVE) 2026-10-27 with a connected app holding Exchange roles: `200` with the draft (`portal-draft.200.json`): on a version whose Home page is published, `draftStatus: PUBLISHED` and `pages` listing `home`. `donkey publish` also reads it for a version that already has the planned digest, and counts the page as published only in that captured shape; any other draft has the page written again, so the publish finishes (#1426). VERIFIED (LIVE) 2026-11-29 (#1487), on a throwaway version, `200` each time: a version **with no page** answers `draftStatus: PUBLISHED` with a `home` page marked `"synthetic": true` (`portal-draft.no-page.200.json`), so `draftStatus` and a `home` entry alone do not mean a page was written, and `has_page` does not count a synthetic one; a page written with `PUT` but not yet published answers `NOT_PUBLISHED`, with `home` listed and no `synthetic` key (`portal-draft.unpublished-edit.200.json`); a published page edited again and not republished also answers `NOT_PUBLISHED` (`portal-draft.published-then-edited.200.json`). Each of the last two has the page written again |
| POST | `/exchange/api/v2/assets/{groupId}/{assetId}/{version}/portal/draft/pages` | create a draft page, body `{"pagePath": "home"}`. VERIFIED (LIVE) 2026-10-27: `201` `{commitId, path, name}`; `409` `Page home already exists` when it does (`page.{201,409}.json`) |
| PUT | `/exchange/api/v2/assets/{groupId}/{assetId}/{version}/portal/draft/pages/{pagePath}` | the page's Markdown, `Content-Type: text/markdown`. VERIFIED (LIVE) 2026-10-27: `204`. Exchange renders headings one level down and inline code in a table cell with its backticks; the Home page is Agent Fabric's Documentation section, above Details |
| PATCH | `/exchange/api/v2/assets/{groupId}/{assetId}` | **no version**: the Exchange UI's asset edit, JSON `{name?, description?}`; what `donkey publish` calls when a new version declares a name or description that differs from the asset's (#1281), or a rerun finds the version with the planned digest under an asset whose name or description still differs (#1426). VERIFIED (LIVE) 2026-10-27 with a connected app holding Exchange roles: `204`, no body; either field alone or both; it changes every version, and later versions take the new values (`graphql.renamed.json`). The versioned `PATCH /exchange/api/v1/organizations/{orgId}/assets/{groupId}/{assetId}/{version}/metadata` that `anypoint-cli-v4 exchange asset modify --name` sends is also `204` but left the name unchanged on later versions |
| PATCH | `/exchange/api/v1/assets/{groupId}/{assetId}/{version}` | **v1**, no body: publishes the portal draft. VERIFIED (LIVE) 2026-10-27: `204`; `GET …/portal/pages/home` then returns the page rendered as HTML |
| POST | `/graph/api/v2/graphql` | asset metadata GraphQL. VERIFIED (LIVE) 2026-10-26: `asset(groupId, assetId)` without a version is the latest, with `version`, `versionGroup`, `files { classifier packaging externalLink }`, `instances { endpointUri }`, `otherVersions { version }`, and (2026-10-27, #1281) the asset's `name` and `description`; an asset the org does not have is a `200` with `data: null` and an error whose `extensions.status` is `404`. `customFields` is a union and needs inline fragments (`graphql.{latest,version,absent,renamed}.json`) |
| DELETE | `/exchange/api/v2/assets/{groupId}/{assetId}/{version}` | header `x-delete-type: hard-delete`. **Not called by the SDK**: used to remove the throwaway fixture assets. VERIFIED (LIVE) 2026-10-27 (#1260): `204`; the GraphQL `asset` query is then a `404` |
| GET | `/exchange/api/v2/assets/{groupId}/{policyId}/minorVersions/{minorVersion}` | policy metadata (`dist/helpers/policy-helper.js`) |

The plugin's asset builders assemble per-asset fields: `type`
(`agent|mcp|llm|app|policy|agent-network`), `name`, `description`,
`dependencies` (`g:a:v,…`), `tags` (csv), `files.{classifier}` (octet-stream
blobs), `properties.{key}` and `properties.source` (`urn:gav:<g>:<a>:<v>`). Its
publish path sends them inside the project zip, not as the Exchange multipart
POST above. The Exchange Experience API spec lists the same multipart fields
for that POST (plus `keywords`, `fields.*`, `categories.*`, `contactName`,
`contactEmail`), and its type enum includes `mcp` and `agent`. Corrected in
#218: an earlier revision of this section said the plugin publishes through the
POST. The SDK publishes through the POST (`donkey_kit.registry.exchange_publish`);
the PUT is not exercised. The 2026-10-26 captures authenticated with a user
session bearer. With a connected app's `client_credentials` token the same
calls need `manage:exchange` (§1, [`scopes.md`](scopes.md); confirmed live
2026-10-28, #23).

### 12.4 Agent Network gateway setup + Private Space (`dist/utils/uris.js`, `gateway.js`)

| Method | Path |
|---|---|
| GET/POST | `/gatewaymanager/api/v1/organizations/{org}/environments/{env}/gateways` |
| GET | `/gatewaymanager/api/v1/organizations/{org}/environments/{env}/gateways/{gatewayId}` |
| GET | `/gatewaymanager/xapi/v1/organizations/{org}/environments/{env}/gateways/{gatewayId}` (status) |
| GET | `/gatewaymanager/xapi/v1/organizations/{org}/environments/{env}/gateways/targets` (Private Spaces) |
| GET | `/gatewaymanager/xapi/v1/gateway/versions` |
| GET | `/runtimefabric/api/organizations/{org}/targets/{targetId}` |
| GET | `/runtimefabric/api/organizations/{org}/targets/{targetId}/environments/{env}/domains?sendAppUniqueId=true` |

`setup gateways` POST body: `{name, targetId, releaseChannel:"edge", runtimeVersion,
size:"small"|"large", configuration:{ingress:{publicUrl,forwardSslSession:false,
lastMileSecurity:false}, logging, properties, tracing}}`. Constants:
`agent-network-ingress-gw` (small) + `agent-network-egress-gw` (large) →
`agent-network-space`. The **plugin code** contains no "MCP Bridge"/"Omni
Gateway" term (explicit grep, zero hits) — it provisions plain Flex Gateway
ingress/egress + API Manager. HOWEVER the **sandbox itself** has a separate
`omni-gateway-shared-space` Private Space (endpoints
`https://omni-gateway-shared-space-<id>.<region>.cloudhub.io/…`) hosting agent
`connections`, alongside the `agent-network-ingress-gw-<id>.…/mcp/<name>/` space
for MCP servers. So "Omni Gateway" is a real deployment target here (the plan's
Pillar-1 LLM proxy home), just not a plugin-code identifier.

### 12.5 API Manager governance + app deploy (`dist/utils/facets/*`)

Governance (used for ingress `apiInstances` and egress `connections` alike):

| Method | Path |
|---|---|
| GET | `/apimanager/api/v1/organizations/{org}/environments/{env}/apis?assetId={a}&groupId={g}` |
| POST/PATCH | `/apimanager/api/v1/…/apis[/{apiId}]` |
| POST | `/apimanager/api/v1/…/apis/{apiId}/policies` (inbound) |
| POST | `/apimanager/xapi/v1/…/apis/{apiId}/policies/outbound-policies` |
| DELETE | `/apimanager/api/v1/…/apis/{apiId}/policies/{policyId}` |
| POST | `/proxies/xapi/v1/…/apis/{apiId}/deployments` |

Create-API body: `{spec:{groupId,assetId,version}, endpoint:{type,deploymentType:"HY",
uri,proxyUri,isCloudHub:null}, endpointUri:"${ingressUrl}/${path}/",
technology:"flexGateway", instanceLabel, description,
metadata:{connectionId, source:"urn:gav:…", protectionDirection:"ingress"|"egress"}}`
— this confirms the exact shape behind the `api_list.sandbox.json` fixture and
the `McpServerHandle` mapping in `test_governed_state_shapes.py`.

**Live: the A2A instance write path (#254).** On 2026-10-27 one A2A instance
was created, given an outbound policy, deployed and deleted in the sandbox
(DDK/Sandbox, managed shared-space Flex target, listener port 8081), for a
throwaway `agent` asset that was hard-deleted afterwards, first with a
username/password session, then again end to end with a connected app's
`client_credentials` token. The scopes each call needs were isolated later
(§1, [`scopes.md`](scopes.md), #23).
Captures, scrubbed, are in `python/tests/fixtures/anypoint/a2a_instance/`.

| Call | Status | Observed |
|---|---|---|
| `POST /apimanager/api/v1/…/apis` with `endpoint.type: "a2a"` | VERIFIED (LIVE) | `201`, the instance with an `id` and no deployment. Body as above, without `endpointUri`, `description` or `metadata`: `spec`, `endpoint {type, uri, proxyUri: "http://0.0.0.0:8081/<label>", isCloudHub: null, deploymentType: "HY"}`, `instanceLabel`, `technology: "flexGateway"`. The response adds `metadata.assetType: "agent"` from the asset. |
| `POST /apimanager/api/v1/…/apis/{apiId}/policies` with an outbound-only policy (`credential-injection-api-key` 1.0.1) | VERIFIED (LIVE), refused | `400` `PolicyValidationError`, "This policy can not be applied as inbound". |
| `GET /apimanager/api/v1/…/apis/{apiId}/upstreams` | VERIFIED (LIVE) | `200`, `{total, upstreams: [{id, uri, …}]}`: one upstream, made from `endpoint.uri`. |
| `POST /apimanager/xapi/v1/…/apis/{apiId}/policies/outbound-policies` | VERIFIED (LIVE) | `201`, a list with one policy per upstream id sent. Body `{configurationData, groupId, assetId, assetVersion, upstreamIds, apiVersionId}`, as `anypoint-cli-agent-fabric-plugin` 1.0.4 sends it. `GET` on the path is `405`. The policy then shows in `GET …/policies` with `type: "system"` and its secret field left out. |
| `POST /proxies/xapi/v1/…/apis/{apiId}/deployments` | VERIFIED (LIVE) | `201`, `{id, expectedStatus: "deployed", gatewayVersion, …}`. Body `{type: "HY", gatewayVersion, targetId, targetName, environmentId, environmentName}`; the `gatewayVersion` sent (`1.0.0`) is replaced by the target's. |
| `GET /proxies/xapi/v1/…/apis/{apiId}/deployments/{id}/status` | VERIFIED (LIVE) | `200`, `applying`/`unregistered`, then `applied`/`active` within about 10 s. |
| `DELETE /apimanager/api/v1/…/apis/{apiId}` | VERIFIED (LIVE) | `204`; the instance then drops out of the listing. |

Not verified by this run: inbound policies on an A2A instance, and traffic
through the deployed instance (its upstream was not reachable); the `donkey
expose` run below did both. The `mcp` instance is below (#1278).

**Live: the MCP instance write path (#1278).** On 2026-10-27 one MCP instance
was created, given two inbound policies, deployed and deleted in the same
sandbox and target, for a throwaway `mcp` asset published with the #218 path
and hard-deleted afterwards, with a username/password session only. Captures,
scrubbed, are in `python/tests/fixtures/anypoint/mcp_instance/`.

| Call | Status | Observed |
|---|---|---|
| `POST /apimanager/api/v1/…/apis` with `endpoint.type: "mcp"` | VERIFIED (LIVE) | `201`, the instance with an `id` and no deployment. The A2A body with `type: "mcp"`. Unlike A2A, the response's `metadata` is `null`. |
| `GET /apimanager/api/v1/…/apis?limit=500`, rows by `instanceLabel` | VERIFIED (LIVE) | Right after the create, `assets[].apis[]` holds exactly one row with the new label: a list read finds an existing instance before a create. |
| The same `POST …/apis` again (same asset version, same `instanceLabel`) | VERIFIED (LIVE), refused | `409` `ConflictError`, "This API (instance label for that product version in that environment) already exists in your organization."; no second instance. |
| `POST /apimanager/api/v1/…/apis/{apiId}/policies`, inbound `mcp-support` 1.1.1 and `client-id-enforcement` 1.3.3 | VERIFIED (LIVE) | `201` each, body `{groupId, assetId, assetVersion, configurationData, pointcutData: null}`. `GET …/policies` lists both with `type: "system"` and `order` 1, 2 in posting order. No `xapi` call is needed: an MCP instance's policies are inbound. |
| `POST /proxies/xapi/v1/…/apis/{apiId}/deployments`, then `…/status` | VERIFIED (LIVE) | `201`, then `applying`/`unregistered` → `applied`/`active` in about 40 s. Same body and response as A2A. |
| `DELETE /apimanager/api/v1/…/apis/{apiId}` | VERIFIED (LIVE) | `204`; the label then has no row in the listing. |

Not verified by this run: traffic through the deployed instance (its upstream
was not reachable, and no call went through the gateway), how the gateway
answers an MCP call a policy refuses (since verified, §9, #303), and the run with a connected
app's token, which the `donkey expose` run below made. The scopes in §1 were
isolated with an MCP instance (#23).

**Live: `donkey expose` and `donkey preflight` (#226, #1279).** On 2026-10-28
both commands ran from a project declaring one MCP server (inbound
`mcp-support` 1.1.1) and one `a2a_v1` agent (inbound `client-id-enforcement`
1.3.3, outbound `credential-injection-api-key` 1.0.1), against the same
sandbox and managed shared-space target, with a fresh connected app holding
only the seven scopes in [`scopes.md`](scopes.md). Per service: `preflight`
planned every step and sent no write, the first `expose` published,
created, applied the policies and deployed (about 30 s), a second `expose` and
a `--dry-run` found every step present and sent nothing. Both instances, both
assets and the app were deleted afterwards. The gateway was found with:

| Call | Status | Observed |
|---|---|---|
| `GET /gatewaymanager/api/v1/organizations/{org}/environments/{env}/gateways?name={name}` | VERIFIED (LIVE) | `200`, `{content: [{id, name, targetId, status, …}], …}`. `name` matches a case-sensitive substring (`name=shared` answers the same row), so the SDK keeps the exact name only. Capture: `python/tests/fixtures/anypoint/gateway/`. |
| `GET /gatewaymanager/api/v1/…/gateways/{id}` | VERIFIED (LIVE) | `200`, `status: "APPLIED"`, `runtimeVersion` (sent as the deploy's `gatewayVersion`), `portConfiguration.ingress.port` (8081, the `proxyUri` port) and `configuration.ingress.publicUrl` (the URL `expose` reports). |

What the run added to the calls above:

- An inbound policy on an A2A instance: `POST …/apis/{apiId}/policies` with
  `client-id-enforcement` 1.3.3 is `201`, as on an MCP instance. Through the
  deployed gateway, a call with no client id was refused `401`
  `{"error":"Client ID is not present"}`. The MCP instance's call reached the
  gateway and got `503` `no healthy upstream` (its upstream does not exist).
- An `a2a` instance needs the agent's Exchange protocol to be `a2a`. For an
  agent asset whose agent-metadata `protocol` is `a2a_v1`, the create is `400`
  `InvalidOperationError` "a2a endpoint type using agent asset type must have
  an A2A protocol" (`a2a_instance/create.a2a-v1-protocol.400.json`). Published
  with `protocol: a2a` (agent-metadata and `properties.protocol`) and the
  `a2a-v1-card` file, Exchange records `protocol: a2a, protocol-version: v1`
  and the create is `201`, with `metadata {assetKind: agent, assetPlatform:
  other, assetType: agent}`. A metadata `protocol` that differs from
  `properties.protocol` is `400` at publish, and so is `a2a` with an
  `a2a-card` file holding a 1.0 card. So `donkey publish` sends `a2a` for an
  `a2a_v1` agent (§7); a version published before that fails `expose` with a
  remediation to publish a new version.
- The deploy's status poll is the only wait. `expose` polls every 5 s for up
  to 180 s, and a deployment still applying then fails its step rather than
  being reported as done.
- Where each call is documented, checked on the MuleSoft developer portal on
  2026-10-28: the gateway list is Gateway Manager's `listGateways` (with its
  `name` filter); the instance create, policy list and create, and upstreams
  read are in the API Manager public API; the deploy and its status are
  `createProxyDeployment` and `getProxyDeploymentStatus` in the `proxies-xapi`
  reference (an experience API, no SLA). The outbound-policies call is on no
  portal page. All four are on the unsupported boundary page.

App deploy (CloudHub 2.0 / RTF): `/amc/application-manager/api/v2/organizations/{org}/environments/{env}/deployments[/{id}]`;
status poll `/amc/adam/api/organizations/{org}/environments/{env}/deployments/{id}`.

### 12.6 LLM proxy — how governance is actually wired

The CLI **never calls a `/v1/chat/completions` data-plane path.** An LLM
connection is deployed as an **egress Flex Gateway API instance** whose upstream
is the provider URL (template default `https://api.openai.com/v1/`), with model
transcoding applied as **API Manager outbound policies**, fetched by GAV from
Exchange (`dist/utils/constants.js`, `dist/helpers/policy-helper.js`):

- `openai-transcoding-policy` `1.0` → `openai`, `azureopenai`
- `gemini-llm-provider-policy` `1.0` → `gemini`
- auth outbound policies: `credential-injection-api-key` `1.0`,
  `credential-injection-oauth2` `1.2`, `credential-injection-basic-auth` `1.0`,
  `credential-injection-oauth2-obo` `1.1`, `intask-authorization-code-policy` `1.0`.

Provider catalog (from `exchange:asset:list llm`, stock-policy org
`68ef9520-24e9-4cf2-b2f5-620025690913`): `openai`, `azureopenai`, `gemini`,
`bedrock` (`bedrock-llm-provider-policy-flex`), `anthropic`
(`anthropic-llm-provider-policy-flex`). Governance policies present as first-class
Exchange assets: `llm-proxy-core(-flex)`, `llm-token-rate-limit-policy-flex`,
`llm-pii-detection-policy-flex`.

Project descriptor for an LLM proxy (`agent-network.yaml`, from a real
`project create`): a `llmProviders.<name>` block (`metadata.platform`, e.g.
`OpenAI`) + a `connections.<name>` of `kind: llm` with
`spec.url: https://api.openai.com/v1/` and `spec.configuration.apiKey:
${openai.apiKey}` (injected at deploy via `--property openai.apiKey:…`). A broker
that consumes it references `spec.llm.ref.name` + `configuration.model`
(template default model `gpt-5-mini`).

Pre-existing asset: `00000000…/llm-test-proxy/1.0.0` — Exchange type `llm`, tag
`platform: openai`, file classifier `fat-llm-metadata` (zip). **Published but NOT
deployed** to Sandbox or Design (confirmed via `api-mgr:api:list`), so it is not a
live capture surface.

Consequence for plan §1/§2: the "governed model access" **ingress** data-plane
base URL and its request/response shape are still **UNVERIFIED** — they live at
the deployed gateway runtime, which requires a live deploy to observe (§12.8
item 3). The upstream/egress URL and provider model above ARE now known.

### 12.7 Agent Network project format (`dist/commands/agent-network/project/create.js`, `templates/`)

On-disk layout: `exchange.json` (classifier `agent-network`, GAV +
`descriptorVersion:"1.0.0"`) + `agent-network.yaml` (main file: sections
`brokers`, `agents`, `mcpServers`, `llmProviders`, `connections`) + `target/`
(generated Maven broker project + built jar). **No `pom.xml` ships**; the Maven
project is generated at build time by a bundled JVM uber-jar
(`com.mulesoft.agents:agent-fabric-transformation:1.0.0-EAP-SNAPSHOT`) invoked
via `./mvnw clean package`. Per-component Exchange files: `agent-metadata.json`
(`agent-metadata`), `mcp-metadata.json` (`mcp-metadata`), `llm-metadata.json`
(`llm-metadata`), `a2a-card.json` (`a2a-card`), `schema.json` (`schema`),
`mule-application.jar` (`mule-application`/type `app`).

This resolves §7's "native descriptor formats" question: descriptors are
**typed Exchange files with fixed classifiers**, attached to the agent-network
root asset — not a single bespoke manifest.

### 12.8 Unblocking guidance (verification discipline)

These rows are strong enough to *design against* but a live request should
confirm each before its `NotImplementedError("blocked on verification: …")`
guard is removed. Ordered by confidence:

1. **Historical: was "safe to unblock now (behind a live smoke test)"; the
   OAuth2 token path is now `VERIFIED (plugin)` in the §1 ledger (2026-08-28).**
   OAuth2 token path
   (§12.1) — single, unambiguous, matches `core/auth.py`'s intended flow.
2. **Design-ready, unblock after one live GET:** Exchange read (§12.3) and API
   Manager list/describe/policy (§12.5) — these back the governed-state join and
   already have fixture coverage.
3. **Resolved 2026-08-28 (see §2, §3); original text kept.** **Do NOT unblock:** LLM data-plane (§2, §12.6) and §3 token-attribution
   header — the CLI does not exercise them; capturing them needs a deployed
   gateway, not static analysis.

## 13. On-behalf-of user token (BG §2.4)

`donkey.as_user(token=...)` (#215, #1420) stamps the user's access token,
unchanged, on every data-plane request in the block, and on the MCP `ToolSet`
bindings made in it (#1366). The SDK runs no token exchange: the
gateway's OBO policy runs it (#1350, from the evidence below), so there is no
SDK exchange endpoint left to verify. The header is verified live (#255): a
plain constant in `core/_verify.py`, still overridable in config. What it was
verified with, and what `as_user()` still does not cover, is below the table.

| Item | Where used | Status | Verified value | Date | Source |
|---|---|---|---|---|---|
| User-token request header | `core/transport/headers.py` `_apply_user_token`, `core/_verify.py` `USER_TOKEN_HEADER`; override `user_token_header` / `DONKEY_USER_TOKEN_HEADER` | VERIFIED (LIVE) | `Authorization: Bearer <token>`. JWT Validation and OAuth2 OBO Credential Injection on the eight `ddk-<key>-mcp` instances read the user token from it and accepted it (`calculate("6*7")` → `42` on all eight); the gateway's OBO exchange event names the user and the agent. A custom header carries the raw token | 2026-10-29 | raw HTTP, not `as_user()`; provisioning #81, #255 |
| User token on MCP `ToolSet` bindings | `tools/session.py` `ToolSet._headers` (listing and every binding), header from `core.identity.user_token_header` | VERIFIED (LIVE) | Inside `as_user()`, `ToolSet.langgraph()` with no service credential sent the user token as `Authorization: Bearer` to `ddk-langgraph-mcp`: it bound the four tools and `calculate("6*7")` returned `42`. The gateway's OBO exchange event (client `ddk-langgraph-mcp`) names the test user (`userId`) and the agent (`subject_token_client_id` `ddk-langgraph-agent`). The user's raw login token in the same block → `401`, raised as `AuthError` with no retry | 2026-10-29 | `as_user()` + `langchain-mcp-adapters` 0.3.2, `mcp` 1.30.0; #1366 |
| User token on governed model calls | `core/transport/headers.py` `_apply_user_token` through `donkey.llm.client()` | VERIFIED (LIVE) | `ddk-model-wallet` (JWT Validation on `Authorization: Bearer`, audience the proxy, Client ID Enforcement off), `client-id` mode, `gemini/gemini-3.8-flash`. Outside `as_user()` (only the client-id pair, which this proxy ignores) → `401`; inside, with the test user's login token, whose `aud` names the proxy → `200`, completion `PONG`; inside, with `not-a-jwt` → `401`. The raw client raises the OpenAI SDK's `AuthenticationError` for the `401`s (classify it with `classify(e.response)`, as for any raw-client error). The proxy validates the user token itself: no OBO exchange runs on model calls | 2026-10-29 | `donkey.llm.client()` + `as_user()`; #1373 |

**The header capture (LIVE, 2026-10-29, #255, provisioning #81).** The eight
`ddk-<key>-mcp` instances on Omni Gateway run MCP Support, then JWT Validation
only when `Authorization` is present, then OAuth2 OBO Credential Injection. The
client was raw HTTP, not `as_user()`, which only stamps model calls today.

| Request | Gateway answer |
|---|---|
| No `Authorization` | `tools/list` reaches the server; no exchange runs |
| `Authorization: Bearer` with an invalid or expired token | `401` `Invalid token.` |
| `Authorization: Bearer` with the agent's own token | accepted |
| `Authorization: Bearer` with a user token the agent exchanged | accepted; `calculate("6*7")` → `42` on all eight. The policy's exchange event records the user (`userId`) and the agent (`subject_token_client_id`) |

Two findings bound what `as_user()`'s forward-unchanged design covers:

- **The user's login token was not the one accepted.** JWT Validation requires
  `aud` to hold the instance (`ddk-<key>-mcp`). The user's own token names the
  agent clients instead, so the agent first runs an RFC 8693 exchange at the
  IdP realm's token endpoint (`/protocol/openid-connect/token`,
  `subject_token_type=urn:ietf:params:oauth:token-type:access_token`,
  `audience=ddk-<key>-mcp`, the agent's own client credentials). The IdP
  refuses an `id_token` subject, and refuses to exchange a token whose `aud`
  does not name the requesting agent. The exchanged token has `sub` = the
  user, `azp` = the agent and `act.sub` = the agent instance. `as_user()`
  forwards what it is given, so it works only with a token already issued for
  the gateway's audience.
- **`as_user()` reached MCP calls only from #1366.** Before it, the
  `ToolSet` bindings sent their own `McpAuth` headers; the row above is the
  live check of the change. The token passed in was the agent-exchanged one
  (`aud` `ddk-langgraph-mcp`, `azp` the agent, `act.sub` set). On model
  calls the user's login token works as is wherever its `aud` already names
  the proxy (the row above, #1373); no LLM proxy that runs an OBO exchange on
  model calls exists yet.

**Earlier evidence (2026-10-28 and 2026-10-29).**

- **User-token header, partial.** On 2026-10-28 a Keycloak user token sent as
  `Authorization: Bearer` straight to an A2A instance was accepted and
  exchanged by the OAuth2 OBO Credential Injection policy (instance 90758734,
  OBO `1.1.3`; provisioning #96). That supports the placeholder, but the call
  went to an A2A instance and not through `as_user()` or an LLM proxy, so the
  row stays `UNVERIFIED`. Provisioning #81 is the setup for a live
  `as_user()` call through an MCP instance.
- **The control-plane token endpoint refuses the grant (LIVE, 2026-10-29).**
  The SDK's former exchange placeholder: a
  `POST /accounts/api/v2/oauth2/token` on `anypoint.mulesoft.com` with
  `grant_type=urn:ietf:params:oauth:grant-type:token-exchange`,
  `subject_token`, `subject_token_type=urn:ietf:params:oauth:token-type:id_token`
  and the connected-app `client_id` / `client_secret` returns `401`
  `{"error":"invalid_request","error_description":"Invalid grant_type"}`
  (`application/json`, no `www-authenticate`). The subject token was a current
  realm-`ddk` Keycloak `id_token`. The response is the same with valid
  connected-app credentials and with none. The control request
  (`client_credentials`, same app) got `200`, so the credentials were good and
  the grant type itself is refused.
- **Who runs the exchange.** In every live OBO setup the *gateway* runs the
  RFC 8693 exchange, against the IdP realm's token endpoint
  (`/protocol/openid-connect/token`). Together with the refusal above, this
  is why `as_user()` forwards the user token and leaves the exchange to the
  policy (#1350). The former `token_exchange_path` setting was removed before
  it shipped in a release (#1420).
- **Step-up MFA** (`BG §2.3`). The OBO policy's CIBA step-up shapes are
  `VERIFIED (LIVE)` in §4 item 8 and typed as `GatewayApprovalPending` /
  `GatewayApprovalDenied` (#1320). `ToolSet.wait_for_gateway_approval()` waits on
  `tools/list` (#214); how each framework surfaces the same answers on `tools/call` is in §9.
  The `502` `ciba_initiation_failed` shape is `VERIFIED (LIVE)` too (§4 table, 2026-10-29).

## 14. OpenTelemetry log records (BG §1.6, #1945)

With `telemetry_logs` on, the SDK exports its own events (`donkey.call`,
`donkey.call.retry`, `donkey.approval.<outcome>`) as OTLP log records through
the OpenTelemetry Python logs SDK ([ADR 0032](adr/0032-otlp-log-records.md)).
OTLP is a standard protocol, not an Anypoint surface, so there is no
`_verify.blocked` guard. What needed checking is the private logs SDK
(`opentelemetry.sdk._logs`), which changed shape inside the supported range.
Every row is a local round trip: records decoded as `ExportLogsServiceRequest`
at a loopback HTTP receiver. **No backend is verified to ingest them**,
Anypoint Monitoring included.

| Item | Where used | Status | Verified value | Date | Source |
|---|---|---|---|---|---|
| `LoggerProvider`, `BatchLogRecordProcessor`, `OTLPLogExporter` (HTTP) | `core/logship.py` `configure_log_export` | VERIFIED (local round-trip) | `opentelemetry.sdk._logs.LoggerProvider()`, `opentelemetry.sdk._logs.export.BatchLogRecordProcessor`, `opentelemetry.exporter.otlp.proto.http._log_exporter.OTLPLogExporter()` (reads `OTEL_EXPORTER_OTLP_LOGS_ENDPOINT` / `OTEL_EXPORTER_OTLP_ENDPOINT` itself). Global install: `opentelemetry._logs.set_logger_provider`. A host's provider is detected as anything but the API's `ProxyLoggerProvider` | 2026-12-02 | `tests/unit/test_logship.py` |
| `Logger.emit` record form | `core/logship.py` `_send` | VERIFIED (local round-trip) | Up to 1.37: `Logger.emit(LogRecord(timestamp, trace_id, span_id, trace_flags, severity_text, severity_number, body, resource, attributes))` with the SDK `LogRecord`; trace and span ids taken from the call's span context | 2026-12-02 | smoke run at `opentelemetry-sdk` 1.24.0, 1.26.0, 1.28.0, 1.30.0–1.37.0 |
| `Logger.emit` keyword form | `core/logship.py` `_send` | VERIFIED (local round-trip) | From 1.38: `Logger.emit(timestamp=, context=, severity_number=, severity_text=, body=, attributes=)`; the SDK `LogRecord` is gone. The form is chosen by `"body" in inspect.signature(logger.emit).parameters`, once per logger class | 2026-12-02 | smoke run at 1.38.0, 1.39.0, 1.42.0, 1.45.2; `tests/unit/test_logship.py` at the lock |
| Trace and span id join | `core/telemetry.py` `GenAiSpan.as_context()`, `core/logship.py` | VERIFIED (local round-trip) | The record carries the call span's `trace_id` and `span_id` for an async, a sync and a streamed call (the streamed span is never current, so the context is passed explicitly) | 2026-12-02 | `tests/unit/test_logship.py` |
| `LoggerProvider.force_flush` return value | `core/spanflush.py` `flush_owned` | DOCUMENTED (upstream) | At 1.33.0 and 1.33.1 the batch processor's `force_flush` returns `None` and the provider reports `False`, so `Donkey.flush_telemetry()` returns `False` although the records were exported. Every other probed release returns `True`. Recorded, not worked around | 2026-12-02 | smoke run |
| gRPC protocol | `core/logship.py` | UNSUPPORTED | `OTEL_EXPORTER_OTLP_LOGS_PROTOCOL` / `OTEL_EXPORTER_OTLP_PROTOCOL` = `grpc` warns once with `TelemetryExportWarning` and exports nothing; the `[otel]` extra ships only the HTTP exporter | 2026-12-02 | `tests/unit/test_logship.py` |
