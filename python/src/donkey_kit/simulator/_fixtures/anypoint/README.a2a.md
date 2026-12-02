# Packaged A2A ingress captures (#1397)

`a2a_policies/` contains immutable copies of ten response files and the original
provenance README from `tests/fixtures/anypoint/a2a_policies/` (#1393). Only the
v1 Azure prompt-shield block, PII rejection and token-rate rejection are served,
each with separate `SendMessage` and `SendStreamingMessage` captures. The
original README is byte-identical historical evidence: its "test-only" statement
describes the capture-time state, superseded for this subset by this packaging.
No new policy capture, auth-code simulation or outbound A2A simulation is added.

The existing `fixtures.SHAPES` table resolves these files through `fixture_bytes`;
the served `fixtures.lock` pins their SHA-256 hashes. Tests compare the packaged
files and hashes to the original test-tree files and `tests/fixtures/fixtures.lock`.
Unlike the packaged MCP evidence in #1571, these are served shapes, so they use
the served lock and the existing `python -m donkey_kit.simulator.fixtures --relock`
command rather than a separate capture manifest. The wheel takes nothing from
`tests/`: all runtime resources are under `src/donkey_kit/simulator/_fixtures/`.

## Replay boundaries

- `injection:on-pattern=...` selects the captured Azure `prompt_shield` HTTP 403,
  not the LLM proxy's injection HTTP 400. The shared safe-header filter keeps the
  captured `x-flex-azure-guardrails-{action,phase,reason}` discriminator trio.
  Existing classification returns `ContentSafetyBlocked`.
- `pii_block:every=N` selects the captured v1 PII HTTP 403. Its `ErrorInfo`
  envelope has no unambiguous policy identity, so existing classification remains
  `ToolInvocationError`, not `PIIDetected`. The raw synthetic email findings stay
  in the captured bytes; do not log or render them as exception diagnostics.
- `request_limit` is a request-count trigger for replay, not a reproduction of
  the gateway's token accounting. Its configured limit/window determine *when*
  the bare 429 is replayed, not the captured header values. The rejection keeps
  `x-token-limit: 1`, `x-token-remaining: 1`, `x-token-reset: 60000` and no
   `retry-after`; classification returns `TokenBudgetExceeded`. Passing calls get
   no synthesized rate headers. The test-only accepted v0.3 and v1 send captures
   record individual windows, not a local accounting or passing-call replay contract.
- Streaming refusals are request-phase HTTP JSON or empty responses, not SSE
  error events. Passing responses, including streams, retain the agent's bytes.
- Response JSON-RPC IDs remain the captured string `"1393"`, even for a different
  incoming ID. The loader does not reserialize bodies or invent a gateway ID
  guarantee. This is fault replay, not a request-correlating protocol emulator.
- With the stock v1 `a2a-sdk` JSON-RPC transport, send and stream generate UUID
  request IDs. The tested client (1.2.0 to 1.4.0) raises an error caused by
  `httpx.HTTPStatusError` on these HTTP 403/429 responses before checking
  response IDs: `A2AClientError` through 1.3, and from 1.4 the A2A error that
  the body's JSON-RPC code maps to (`InvalidRequestError` for the 403s; the bare
  429 stays `A2AClientError`). This establishes HTTP refusal
  handling only, not successful ID correlation, typed DDK refusals in a stock
  client, or compatibility with clients that require matching IDs.
- `replay_headers` applies its existing semantic allow-list, dropping transport
  framing and CDN/server metadata. Response framing is generated locally and
  `x-donkey-simulator: true` is added to every response, never to capture files.

For an intentional future re-capture, update and review the original evidence,
copy the exact bytes here and run `--relock`. Other #1393 evidence (schema,
service-unavailable, quality and authorization-code) remains test-only.

## V0.3 Send Subset (#1601)

Three additional immutable files are packaged: `v03-pii-send.headers.txt`,
`v03-pii-send.body.json` and `v03-rate-send.headers.txt`. They are byte-identical
copies of the #1393 test-tree captures, with provenance in the unchanged
`a2a_policies/README.md` (2026-11-02, instance `21206128`, gateway 1.14.4,
PII policy 1.0.2 and token-rate policy 1.0.1). The PII body retains numeric
response ID `1393` and string diagnostics; the rate response has an empty body.
No response is translated between protocol versions. The original README's
v1-only replay inventory describes the pre-#1601 packaging state.

Only `message/send` has these captures. There are no v0.3 PII/rate streaming
or injection counterparts. No accepted rate headers are synthesized, including
for v0.3. The served integrity lock and tests pin both copies to the originals.
