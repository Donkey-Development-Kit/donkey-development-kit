# Rejection contracts — the ten documented shapes (#181, #289, #694, #974, docs/verified-apis.md §4)

The canonical index of the gateway rejection shapes `core/errors.classify()`
discriminates, one row per shape. These fixtures are **shared with the local
gateway simulator** (`donkey mock`, #187): the simulator replays the semantic
header subset from these files (see "Which headers each `.headers.txt`
records" below) and serves bodies byte-faithfully, so contract drift fails
`classify()` and the simulator at once. Keep bodies byte-faithful and headers
parser-compatible (see `../anypoint/llm_proxy/README.md` for the
`.headers.txt` / `.body.json` / `.body.empty` convention).

## Provenance & verification status (verification discipline)

These contracts are now **public in the Omni Gateway policy reference**, so each
row below cites its documented source (docs URL + the product line that
introduced the policy) — no longer left open as "no URL recorded" (#253):

| Policy (LLM lane) | Docs page | Introduced |
|---|---|---|
| Injection Protection (row 3) | https://docs.mulesoft.com/gateway/latest/policies-included-injection-protection | v1.12.0 |
| Regex Prompt Guard (row 7) | https://docs.mulesoft.com/gateway/latest/policies-included-regex-prompt-guard | v1.11.4 |
| LLM Gateway v2 Prompt Guard (row 7, sibling; live capture, see below) | `llm-v2-in-prompt-guard-policy` 1.0.0, Exchange 2026-12-17 (no public docs page yet) | n/a |
| LLM PII Detection (row 2) | https://docs.mulesoft.com/gateway/latest/policies-included-llm-pii-detection | v1.13.0 |
| LLM Token Rate Limit (row 1) | https://docs.mulesoft.com/gateway/latest/policies-included-llm-token-rate-limit | v1.11.0 |
| Azure Content Safety (row 8) | https://docs.mulesoft.com/gateway/latest/policies-included-azure-content-safety | v1.13.0 |
| Amazon Bedrock Guardrails (row 8, sibling) | https://docs.mulesoft.com/gateway/latest/policies-included-bedrock-guardrails | v1.13.0 |
| Google Model Armor Guardrails (row 8, sibling) | https://docs.mulesoft.com/gateway/latest/policies-included-google-model-armor-guardrails | v1.14.0 |
| CrowdStrike AIDR Guardrails (row 8, sibling; derived from the policy source, see below) | https://docs.mulesoft.com/gateway/latest/policies-included-crowdstrike-aidr-guardrails | v1.14.0 |

**Live-capture status (#253, 2026-09-22):** rows 7 and 8 were re-confirmed
against the deployed provisioning proxies — `ddk-injection-guard` (Regex Prompt
Guard, instance 90499304, shared-omni-gateway) and `ddk-azure-content-safety`
(Azure Content Safety, instance 90284142, private-space-omni-gateway). Rows
1/2/5 remain LIVE from the original 2026-08-28 captures.

**Injection Protection capture (#669, 2026-09-27):** row 3 (Injection
Protection, `x-injection-protection: blocked`) is now also LIVE, captured
against `ddk-injection-protection` (native Gemini ingress, instance 90240972,
shared-omni-gateway) — a `400` carrying a real **79-byte** body,
`{"message":"Injection attack detected - Rule: 'SQL Injection', Location: Body"}`,
replacing the honest empty placeholder. Row 4 (the content-moderation
fall-through) stays documented-only: no policy proxy produces an
"unrecognised refusal" on demand, so its bytes remain an honest placeholder.
It has no known contract by design (#184), and #253 closed without it.

**Bedrock Guardrails sibling (#568, 2026-09-24):** row 8's second vendor was
live-captured against `ddk-bedrock-guardrails` — a `403` carrying
`x-llm-proxy-bedrock-guardrail-action: reject` /
`x-llm-proxy-bedrock-guardrail-reason: content_filter` and a
`{"error":…,"categories":["content_filter"]}` body. Its bytes live beside the
Azure capture as `reject.content-safety-bedrock.{headers.txt,body.json}` and are
asserted by `test_row8_bedrock_guardrails_variant_is_content_safety_blocked`.
This sibling is a **classify()-contract fixture only** — it is *not* wired into
`simulator.fixtures.SHAPES` (row 8 stays one canonical shape, keyed on the
vendor `…-action: reject` header family), so, unlike every served fixture, it is
deliberately **absent from `fixtures.lock`**; the contract test's assertions
guard its bytes instead.

**Google Model Armor sibling (#1178, 2026-10-19):** row 8's third vendor was
live-captured against `ddk-google-model-armor` (OpenAI ingress, Gemini upstream,
instance 90437387, shared-omni-gateway) — a request-phase `403` carrying
`x-llm-proxy-model-armor-action: reject` / `-phase: request` /
`-reason: rai_harassment,rai_dangerous,pi_and_jailbreak` and a byte-faithful
116-byte `{"error":"Content blocked by Google Model Armor","categories":[…]}`
body. It lives as `reject.content-safety-model-armor.{headers.txt,body.json}`,
asserted by `test_row8_google_model_armor_variant_is_content_safety_blocked`, and
like the Bedrock sibling is a classify()-contract fixture only, absent from
`fixtures.lock`. The policy's fail-closed `503` (Model Armor or the OAuth token
call failed) sends the same `action: reject` header; it is typed from the policy
source as the retryable 5xx (row 6), not row 8, and is not captured.

**CrowdStrike AIDR sibling — VERIFIED (POLICY SOURCE) (#1176, #1429, ADR 0016):**
row 8's fourth vendor is **derived from the policy source, not captured**. No
DDK proxy runs the CrowdStrike AIDR Guardrails policy, because it needs a
CrowdStrike AIDR for Agents subscription; the live capture stays open as #1184.
The source is `crowdstrike-aidr-guardrails-policy` 1.0.0, read 2026-10-20, for
the header names and the body; the public policy page (v1.14.0) documents the
`403` reject and the fail-closed `503`. A block is a `403` carrying
`x-llm-proxy-crowdstrike-aidr-action: reject` / `-phase: request|response` /
`-reason: <detectors, comma-joined>` and a
`{"detectors":[…],"error":"Content blocked by CrowdStrike Falcon AIDR","message":…}`
body (keys in the policy's serialisation order; `message` is AIDR's summary, empty
when AIDR gives none, as in the fixture). These bytes were written from that
source, not recorded off a gateway. They live as
`reject.content-safety-crowdstrike-aidr.{headers.txt,body.json}`, asserted by
`test_row8_crowdstrike_aidr_variant_is_content_safety_blocked`. Like the
Bedrock and Model Armor siblings, this is a classify()-contract fixture only:
the simulator does not serve it, so it is absent from `fixtures.lock`, which
covers served files. #1184 replaces it with a capture. Its fail-closed `503`
also sends `action: reject` (reason `auth_failed`, `timeout`, `indeterminate`,
…) and is typed as row 6.

**LLM Gateway v2 Prompt Guard — VERIFIED (LIVE) (#2383, 2026-12-23):** a row 7
sibling, captured against `ddk-prompt-guard-v2` (DDK / Sandbox, API instance
90257814, `shared-omni-gateway`; `llm-v2-in-model-policy` 1.1.0 plus
`llm-v2-in-prompt-guard-policy` 1.0.0, one regex `block` rule, one classification
`block` rule and one `passthrough` rule). It first landed in #2382 from the policy
source (`microgateway-hybrid-policies`@`cb56fdbe`), and the capture agreed with that
reading on every status, body and the `x-should-retry` rule. A block is a `403` with
`content-type: application/json`, `server: Anypoint Flex Gateway` and **no header that
identifies the policy**. The OpenAI body is the 80 bytes
`{"code":"prompt_blocked","error":"The request was blocked by a content policy."}`
(compact, no trailing newline, keys in alphabetical order, which the policy-source
reading had the other way round). A regex match and a classification match answer with
identical bytes, and the message never names the matched rule. The fixture is
`reject.llm-v2-prompt-guard.{headers.txt,body.json}`, asserted by
`test_row7_llm_v2_prompt_guard_sibling_is_prompt_injection_live`, and the simulator
serves it as `donkey-sim/llm-v2-prompt-guard`, so it is in `fixtures.lock`. The
headers file keeps only the status line and `content-type`, like every other row; the
rest of the captured header set is in `docs/verified-apis.md` §4. The Anthropic (109
bytes) and Gemini (108 bytes) 403 renderings were captured too and are asserted in
`tests/unit/test_errors.py`; they are not fixtures. The fail-closed `503`
(`guard_unavailable`, 96/115/115 bytes) is typed as row 6 and is not served. It carries
`x-should-retry: false` when a classifier is configured but unreachable, and no such
header when a rule names a classifier that is not configured.

**Agent Kill Switch capture (#694, 2026-09-29):** row 9 was live-captured
against `ddk-agent-kill-switch` (DDK / Sandbox, API instance 90692555,
shared-omni-gateway), called with a Keycloak JWT whose `act.sub` is a
quarantined agent (`ddk-langgraph-agent`, `act.sub=21206128`; correlation id
`00000000-0000-4000-8000-ede8f2783ba7`). The gateway answered `403` with a
nested `{"error":{"code":"agent_killed","message":…}}` body — no `type`, no
`www-authenticate`, and no kill-reason field (#314). The body is the only
discriminator, so `.headers.txt` records just the status line and
`content-type`; the body is byte-faithful. No token or credential survived the
capture (the JWT was a request header, never written to disk).

## The ten rows

| # | Shape | Fixture | classify() → | Discriminator | Provenance |
|---|-------|---------|--------------|---------------|------------|
| 1 | Token rate limit | `../anypoint/llm_proxy/reject.token-rate-limit.{headers.txt,body.empty}` | `TokenBudgetExceeded` | 429 + `x-token-limit`/`-remaining`/`-reset`, empty body | LIVE, 2026-08-28 (`llm-token-rate-limit` 1.0.2) |
| 2 | PII detection | `../anypoint/llm_proxy/reject.pii-detected.{headers.txt,body.json}` | `PIIDetected` | nested `error.type == "pii_detected"`, no `www-authenticate` | LIVE, 2026-08-28 (`llm-pii-detection-policy` 1.0.0) |
| 3 | Injection protection | `reject.injection-protection.{headers.txt,body.json}` | `PromptInjectionBlocked` | header `x-injection-protection: blocked` (not status) | **VERIFIED (LIVE), 2026-09-27 (#669)** — real 79-byte body captured against `ddk-injection-protection` (instance 90240972). [Injection Protection policy](https://docs.mulesoft.com/gateway/latest/policies-included-injection-protection) (v1.12.0). |
| 4 | Content moderation / federated guardrails | `reject.content-moderation.{headers.txt,body.empty}` | generic `PolicyViolation` | falls through (no nested error, no injection/guard/safety discriminator) | **UNDER-DOCUMENTED** — minimal 4xx proving the fall-through stays generic. No known contract by design (#184); federated-guardrail verdicts are tracked in #305. |
| 5 | Upstream provider 4xx | `../anypoint/llm_proxy/reject.model-not-found.body.json` | `UpstreamRequestError` | non-429 4xx, nested `error` with `code`/`type`/`param` | LIVE, 2026-08-28 (OpenAI passthrough) |
| 6 | Upstream 5xx | `reject.upstream-5xx.{headers.txt,body.empty}` | `UpstreamModelError` (retryable) | 5xx status range (no competing discriminator) | **SYNTHETIC** — status-range classification only; no live capture, no invented body. |
| 7 | Regex Prompt Guard | `reject.regex-prompt-guard.{headers.txt,body.json}` | `PromptInjectionBlocked` (`policy="regex-prompt-guard"`) | 403 + top-level `matched_patterns` list (flat-string `error`) | **VERIFIED (LIVE), 2026-09-22 (#253)** — body matches the live capture byte-for-byte against `ddk-injection-guard` (instance 90499304). [Regex Prompt Guard policy](https://docs.mulesoft.com/gateway/latest/policies-included-regex-prompt-guard) (v1.11.4). |
| 8 | Content safety / guardrails | `reject.content-safety.{headers.txt,body.json}` (Azure); `reject.content-safety-bedrock.{headers.txt,body.json}` (Bedrock sibling); `reject.content-safety-model-armor.{headers.txt,body.json}` (Model Armor sibling); `reject.content-safety-crowdstrike-aidr.{headers.txt,body.json}` (CrowdStrike AIDR sibling, derived, not captured) | `ContentSafetyBlocked` (parses `categories`) | 403 + `x-llm-proxy-<vendor>-…-action: reject` (Azure Content Safety / Bedrock Guardrails / Google Model Armor / CrowdStrike AIDR) | **VERIFIED (LIVE)** for Azure, Bedrock and Model Armor; CrowdStrike AIDR is **VERIFIED (POLICY SOURCE)**, from `crowdstrike-aidr-guardrails-policy` 1.0.0 (see above; capture #1184) — Azure 2026-09-22 (#253): discriminator headers + body shape confirmed against `ddk-azure-content-safety` (instance 90284142), `.body.json`/`-reason` hold a live-captured set (`severity_hate,severity_violence`; categories are prompt-dependent). Bedrock Guardrails 2026-09-24 (#568): same `…-action: reject` family confirmed against `ddk-bedrock-guardrails` (`content_filter`). Google Model Armor 2026-10-19 (#1178): same family confirmed against `ddk-google-model-armor` (`rai_harassment,rai_dangerous,pi_and_jailbreak`). [Azure Content Safety policy](https://docs.mulesoft.com/gateway/latest/policies-included-azure-content-safety) (v1.13.0); [Amazon Bedrock Guardrails policy](https://docs.mulesoft.com/gateway/latest/policies-included-bedrock-guardrails) (v1.13.0); [Google Model Armor Guardrails policy](https://docs.mulesoft.com/gateway/latest/policies-included-google-model-armor-guardrails) (v1.14.0); [CrowdStrike AIDR Guardrails policy](https://docs.mulesoft.com/gateway/latest/policies-included-crowdstrike-aidr-guardrails) (v1.14.0). |
| 9 | Agent Kill Switch | `reject.agent-killed.{headers.txt,body.json}` | `AgentKilled` (`policy="agent-kill-switch"`) | nested `error.code == "agent_killed"` (no `type`, no `www-authenticate`) | **VERIFIED (LIVE), 2026-09-29 (#694)** — captured against `ddk-agent-kill-switch` (instance 90692555) with a quarantined agent's JWT. |
| 10 | Request rate limit | `../anypoint/request_rate_limit/reject.request-rate-limit.{headers.txt,body.json}` | `RequestRateLimitExceeded` (`policy="request-rate-limit"`) | 429 + unsuffixed `x-ratelimit-limit`/`-remaining`, no `x-token-limit` (body `{"error":"Too Many Requests"}`) | **VERIFIED (LIVE), 2026-10-07 (#974)** — captured against `ddk-request-rate-limit` (instance 90217907, stock `rate-limiting` 1.5.1, `exposeHeaders: true`). With `exposeHeaders: false` the headers are absent; that shape is not captured and classifies as row 1. |

Rows 1, 2, 5 **alias** the existing live captures in `../anypoint/llm_proxy/`
(referenced, not copied — moving them would break that directory's contract-test
helpers and provenance chain). Row 4 (and only row 4) lives here because it is
not (yet) live-captured; its body is a zero-byte `.body.empty` placeholder —
the honest "shape unknown" marker, never a guessed body. Row 6 (upstream 5xx)
is synthetic by design (status-range classification only), not pending capture.

Rows 3, 7, and 8 (#289, #669) also live here and are now **VERIFIED (LIVE)**
(row 8's CrowdStrike AIDR sibling excepted: it is derived from the policy
source, above):
their discriminators (the `x-injection-protection: blocked` header, the
`matched_patterns` list, the vendor `…-action: reject` header) were confirmed
against the deployed provisioning proxies — Injection Protection on 2026-09-27
(#669), Regex Prompt Guard and Azure Content Safety on 2026-09-22 (#253),
Bedrock Guardrails on 2026-09-24 (#568) — not just pinned from the policy pages.
The regex-prompt-guard body matched the committed bytes exactly; the
content-safety fixtures carry a live-captured category set for each vendor; the
injection-protection body is the real 79-byte capture. These shapes have **no
`_verify.py` constant** to flip — `classify()` reads them straight from the
response, so the verification record is the docs/verified-apis.md §4 rows plus
this table, not an `Unverified(...)` guard. Row 7's discriminator is a body
field (`matched_patterns`), so it needs a non-empty body to exercise the path;
row 3's discriminator is the header alone, so its body is carried on
`err.response` without classify() reading it.

Client-ID enforcement (401 + `www-authenticate` → `AuthError`) is a separate
**consumer-auth** case, deliberately **not** one of the ten policy-rejection
rows.

The OAuth2 OBO Credential Injection policy's two **CIBA step-up answers**
(#1320) live here too, also outside the ten rows: `reject.ciba-pending.*` (`401`,
`retry-after: 5`, flat-string `error: "authorization_pending"`, no
`www-authenticate` → `GatewayApprovalPending`) and `reject.ciba-denied.*`
(`403`, flat-string `error: "access_denied"` → `GatewayApprovalDenied`). Both are
**VERIFIED (LIVE), 2026-10-28**: captured on an A2A `message/send` to the
Cumulus Bank `trusted-agent-id-core-banking-agent` instance (90758734, OBO
`1.1.3`, provisioning #96), bodies byte-faithful, no token written to disk. The
`retry-after` value is the capture's (the policy's 3s poll interval plus its 2s
buffer), which is why `replay_headers()` keeps that header.

A spent **model wallet** (#301, #315) is outside the ten rows as well:
`reject.wallet-exhausted.{headers.txt,body.json}` (`429`, `retry-after: 86400`,
`x-model-wallet-selected`, `text/plain` body `{"error":"token rate limit exceeded"}`,
no `x-token-*` → `WalletExhausted`, a `TokenBudgetExceeded` subtype). **VERIFIED
(LIVE), 2026-09-30**: the bytes are the #301 capture against `ddk-model-wallet`
(instance 90442484), the same files as
`tests/fixtures/anypoint/model_wallet/reject.wallet-exhausted.*`. The wire cannot say
whether tokens or dollars ran out, so neither does the type.

## Which headers each `.headers.txt` records (#670)

A live gateway response carries far more headers than any fixture here
records — a live capture against `ddk-injection-protection` (#670) returned
**~10** response headers for row 3, while
`reject.injection-protection.headers.txt` records **2**. That gap is
deliberate, not a missed capture: every `.headers.txt` file in this directory
records the **semantic subset** — the status line, the discriminator
header(s) `classify()` reads, and `content-type` when the body is JSON —
i.e. exactly what `classify()` and an SDK consumer actually consume. None of
them records transport/CDN framing headers (`server`, `date`,
`strict-transport-security`, `connection`) or the body-derived
`content-length`.

The reason lives in `simulator/fixtures.py`'s `replay_headers()`: it is an
**allow-list**, not a deny-list (`_KEEP_EXACT` / `_KEEP_PREFIX`), and its
comment names exactly those framing headers as dropped on replay — carrying
them would misrepresent a fixture as a live gateway response and undercut the
`x-donkey-simulator` honesty guarantee. So even if a `.headers.txt` recorded
`server` or `Strict-Transport-Security`, the simulator would never emit them;
recording them here would be dead weight, not a fuller fixture.

One header from the row-3 live capture is deliberately excluded for a
different reason: `x-llm-proxy-model-based-routing-success` matches the
`x-llm-proxy-` allow-list prefix, so it *would* be replayed if recorded — but
it is a **proxy-topology artifact** (present because `ddk-injection-protection`
happens to sit on a model-based-routing proxy), not a property an injection
rejection intrinsically has. Baking a proxy-specific header into the canonical
fixture would misrepresent it as universal — §0.3 territory. `content-type`,
by contrast, *is* semantic here and was added in #669/#673.

When capturing a new rejection, or comparing a live capture against a
committed fixture, use this rule rather than transcribing the full raw header
block: keep the discriminator(s) plus `content-type` (when the body is JSON),
drop framing headers, and question any header that looks specific to the
capturing proxy's own configuration rather than to the policy itself.
