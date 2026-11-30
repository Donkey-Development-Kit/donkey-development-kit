# Model-wallet JWT ingress — LIVE capture (docs/verified-apis.md §2/§3, #372)

Captured **2026-09-21** from a real deployed, **wallet-enabled** Agent Network
LLM proxy in the DDK sandbox org `00000000-0000-4000-8000-4256cc8e6f68`, env
**Sandbox** (`00000000-0000-4000-8000-5c4fd1a49fc3`). Proxy asset
`ddk-model-wallet` v1.0, API Manager instance **`21186246`**, deployed to the
`shared-omni-gateway` Flex Gateway (v1.13.5), upstream `https://api.openai.com/v1/`,
routing to `openai:gpt-5-mini`.

This is the **parallel ingress model** to the `client_id`/`client_secret` pair
captured in `../llm_proxy/` — a wallet-backed proxy identifies the caller from an
**IdP-issued JWT + a client ID**, with **no `client_secret`**. It is the first
live confirmation of the model-wallet rows in `docs/verified-apis.md` §2/§3
(previously UNVERIFIED, doc-read only). See issue #372.

## How the caller authenticates (verified live)

- **JWT rides as `Authorization: Bearer <JWT>`.** This was an *assumption* in the
  source doc read (`Authorization: Bearer` is nowhere quoted on
  `docs.mulesoft.com/general/exp-model-wallets-manage`); it is now **verified** —
  the JWT Validation policy's `jwtOrigin` is `httpBearerAuthenticationHeader`, and
  a request with no `Authorization` header is rejected with
  `{"error":"JWT Token is required."}` (see `reject.jwt-missing.*`).
- **`X-Client-Id: ddk-model-wallet`** selects the wallet. The value is the
  wallet's system-generated `clientId` (read from the omni API response — see
  `wallet.definition.json`; here it mirrors the wallet name, but always read it
  from the response, do not assume the format). The gateway echoes the match back
  as the response header **`x-model-wallet-selected: ddk-model-wallet`**.
- **No `client_id`/`client_secret` request headers are sent** and the call still
  succeeds — confirming the default **Client ID Enforcement** and **DataWeave
  Headers Transformation** policies are disabled on a wallet proxy, and the caller
  is identified purely from the JWT + `X-Client-Id`.
- **Claim path.** The LLM Proxy Core Policy's Client ID reads
  `#[authentication.properties.claims.client_id]` — the `client_id` claim the JWT
  Validation policy publishes after validating the token. The wallet's
  `predicates` (`group=ddk` AND `client_id=ddk-model-wallet-client`) are matched
  against the token's claims; both are present in `jwt.claims.json`.

## Files

- `request.success.http` — the exact request line + headers (JWT redacted) + body.
  Note `Authorization: Bearer …` + `X-Client-Id: ddk-model-wallet`, and **no**
  `client_id`/`client_secret` header.
- `jwt.claims.json` — decoded payload of the RS256 token from the DDK Keycloak IdP
  (realm `master`). The raw JWT is **never stored**; opaque `jti`/`sub`/`sid`
  redacted, `exp`/`iat` shown as placeholders. Load-bearing claims: `client_id`,
  `group` (wallet predicates) and `aud` (JWT Validation audience boundary).
- `wallet.definition.json` — the wallet object from the omni apim-proxy API
  (`GET …/model-wallet`), UUIDs redacted. Shows `clientId`, `predicates`, and the
  routed `modelId` the budget counts against.
- `responses.success.body.json` — HTTP **200** body from
  `POST /ddk-model-wallet/chat/completions`. OpenAI **Chat Completions** object,
  returned verbatim, incl. the `usage` token block used for cost/budget attribution.
- `responses.success.headers.txt` — 200 response headers (`set-cookie` stripped).
  Note `server: Anypoint Flex Gateway`, **`x-model-wallet-selected`**, the
  `x-llm-proxy-*` governance headers (routing-type/provider/model + the
  `…-cost-per-1m` pair + `…-request-success`), `x-envoy-decorator-operation`
  (`api-instance-21186246.<envId>.svc`), `x-correlation-id`, and passed-through
  OpenAI `x-ratelimit-*` / `x-request-id`.
- `reject.jwt-missing.{body.json,headers.txt}` — HTTP **400** when no
  `Authorization: Bearer` header is present. Anypoint policy envelope
  `{"error":"JWT Token is required."}` + `www-authenticate: Bearer`. **No**
  `x-llm-proxy-*` routing headers (rejected before routing).
- `reject.jwt-invalid.{body.json,headers.txt}` — HTTP **401** for a malformed /
  unverifiable / expired Bearer token. Envelope `{"error":"Invalid token."}` +
  `www-authenticate: Bearer`. Discriminator vs. the missing-token 400 is the
  status code + body string; both carry `www-authenticate: Bearer` (distinct from
  the CIE path's `www-authenticate: Client-ID-Enforcement` in `../llm_proxy/`).

## Enforcement matrix (verified 2026-09-21)

| Case | Sent | Status | Body |
|---|---|---|---|
| success | valid JWT (`aud` incl. `ddk-model-wallet`) + `X-Client-Id` | **200** | OpenAI completion + `usage` |
| missing JWT | `X-Client-Id`, no `Authorization` | **400** | `{"error":"JWT Token is required."}` |
| invalid JWT | garbage/expired Bearer + `X-Client-Id` | **401** | `{"error":"Invalid token."}` |

(A validly-signed token whose `aud` does **not** include the wallet name is also a
`401` audience rejection — see the `ddk-configure-llm-proxy-model-wallet` skill's
matrix; not re-captured here.)

## Wallet spend state and exhaustion — LIVE capture 2026-09-30 (#301)

Captured from the **recreated** proxy (same base path, API Manager instance
**`21189395`**, now two routes: `openai:gpt-5-mini` + `gemini:gemini-2.5-flash`)
with the wallet at 2000 tokens/day on `openai:gpt-5-mini`. The same caller
(`ddk-model-wallet-client` / `ddk-test-user`, realm `ddk`) sent consecutive
`openai/gpt-5-mini` completions, each with a freshly minted JWT, until the wallet
refused. See the "Model-wallet budget emission" rows in `docs/verified-apis.md` §4.

- `probe.exhaustion-run.json` — per call: status, `usage.total_tokens`, running
  sum, and the response header **keys**. There were 45 `200`s (3403 tokens, against a
  2000 limit, because budgets are approximate), then two `429`s. Every `200`
  has the same header keys, so **no threshold warning** appears as the budget runs down.
- `responses.exhaustion-run.first.headers.txt` / `.last.headers.txt` — the first
  and the last `200` of the run. The only wallet header is
  `x-model-wallet-selected`. There is **no** wallet limit/remaining/spent value,
  and neither `x-token-*` nor `x-llm-proxy-ratelimit`.
- `reject.wallet-exhausted.{headers.txt,body.json}` — the wallet refusal: `429`,
  `{"error":"token rate limit exceeded"}` served as `content-type: text/plain`,
  `retry-after: 86400`, `x-model-wallet-selected`, and the routing headers. It has
  **no** `x-token-*` headers, which is what separates it from the token-window
  `429` in `../llm_proxy/reject.token-rate-limit.headers.txt`.
- `mw-policies.json` — the two auto-attached wallet policies from API Manager.
  `mw-find-key-policy` carries the wallet objects (`jwtClaim` predicates +
  `tokenRateLimits`) and `mw-token-rate-limit-policy` enforces them. Neither has
  a threshold/alert setting.

Running this probe **spends the shared wallet's daily openai budget**, so the
`ddk-model-wallet` openai route stays refused until the window resets. The gemini
route is unaffected.

## A Spend (USD) budget — LIVE capture 2026-11-29 (#704)

The omni API has no verified update verb, so the shared `ddk-model-wallet` was
not changed. A temporary wallet, `ddk-verify-704-spend`, was created with the
same predicates (`group=ddk`, `client_id=ddk-model-wallet-client`) and one
budget line, `{resource: cost, provider: openai, modelId: openai:gpt-5-mini,
value: 0.001, timeWindow: day}`. The same caller sent the #301 request with
`X-Client-Id: ddk-verify-704-spend` until the wallet refused, on instance
`21189395`, and the wallet was deleted right after (`DELETE …/model-wallet/<id>`).

- `wallet.create.spend-resource.400.json` — the first attempt, with
  `resource: spend`: a `400` naming `cost` and `tokens` as the accepted values.
  The UI says "Spend (USD)", but the API says `cost`.
- `wallet.cost.definition.json` — the wallet as the API returned it. The `cost`
  line is stored as a `tokenRateLimits` entry with `costLimit: 0.001` (the value
  sent) and `limit: 4000` (that value at the `0.25`/1M input price).
- `mw-find-key-policy.cost.json` — the wallet as the gateway policy carries it:
  the same `costLimit` and `limit`. `clientKeys` is trimmed to this wallet.
- `probe.cost-run.json` — per call: status, `x-model-wallet-selected`, prompt and
  completion tokens, and the header keys. Calls 1–23 were answered by
  `ddk-model-wallet`: the gateway had not yet applied the new wallet, though the
  policy listing already showed it. The temporary wallet then answered 8 `200`s
  (632 tokens, far below its `limit`) and refused the 9th. At the listed rates
  (`0.25` in, `2` out per 1M) those 8 calls cost $0.001096, and the first 7 cost
  $0.000943, so the budget is counted in money, output tokens at the output
  price included. The gateway reports no spend itself;
  `cumulative_usd_at_listed_rates` is computed here.
- `responses.cost-run.last.headers.txt` — the last `200`. The only wallet header
  is `x-model-wallet-selected`, as for a tokens budget.
- `reject.wallet-cost-exhausted.{headers.txt,body.json}` — the refusal: `429`,
  `{"error":"token rate limit exceeded"}` as `text/plain`, `retry-after: 86400`,
  no `x-token-*`. It matches `reject.wallet-exhausted.*` byte for byte in the
  body and in every policy header, so a caller cannot tell a spent money budget
  from a spent token budget. Only the wallet name differs.

Calls 1–23 count against `ddk-model-wallet`'s daily `openai` token budget.

## Auth / secrets

The JWT is minted per-call from the DDK reference Keycloak IdP and is **never
written to disk** — only its decoded, redacted claims are stored. No Anypoint
credential, provider API key, or Bearer token appears in any file here;
`set-cookie` was stripped on capture. The wallet caps spend but does **not** grant
or deny proxy access — access is gated by JWT validity + audience.
