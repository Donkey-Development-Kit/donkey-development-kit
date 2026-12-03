# Security

This page says what DDK does with the credentials you give it, what you can
check yourself, and what it does not cover. To report a vulnerability, see
[Reporting a vulnerability](#reporting-a-vulnerability).

## Credentials DDK handles

| Credential | Where it comes from | What DDK does with it |
| --- | --- | --- |
| Connected-app client secret | `DonkeyConfig` or the environment | Exchanged for a short-lived access token; the secret is sent to the token endpoint only |
| Connected-app access token | The token endpoint | Held in memory and refreshed on a `401`; sent to the control plane only |
| Gateway client secret and key | `DonkeyConfig` or the environment | Sent to the gateway you configured, as headers |
| User token | `donkey.as_user(token=...)` | Sent to the gateway in place of the service identity for the calls inside the block (see [Identity](https://docs.donkey-kit.dev/identity.md)) |

Credentials are only sent to the origin you configured for them. A request to
another origin is refused before it leaves.

## Where a credential never appears

DDK keeps every credential in the table out of three places, including the
user token, whether it is an access token or an ID token:

- **Log records.** A request is logged by method, scheme, host and path. A
  header value, token, client secret, query string or body is never logged,
  and an auth failure is logged by exception type, not message. See
  [Debug logging](https://docs.donkey-kit.dev/telemetry.md#debug-logging). The opt-in
  [OTLP log records](https://docs.donkey-kit.dev/telemetry.md#opentelemetry-log-records) carry the span's
  attributes, never a header value, and pass every string through the same
  redaction as error text. A test seeds a credential and checks it never
  reaches the collector.
- **Span attributes.** The `donkey.*` and `gen_ai.*` attributes on a span
  describe the call, the policy decision, the budget and the cost tags. None
  carries a credential. See [OpenTelemetry spans](https://docs.donkey-kit.dev/telemetry.md).
- **The text of a typed error.** The message and remediation of an
  [error DDK raises](https://docs.donkey-kit.dev/errors.md) quote the gateway's response through a redaction
  step. It masks bearer and basic tokens, JWTs, `key=value` secrets, common
  vendor API keys and email addresses, and caps the length. The unredacted
  response stays on the exception's `.response`, for you to inspect.

Configuration objects and the header mappings DDK returns render `***` in
place of a credential when printed, so a stray `print` or a traceback with
locals does not show one.

  **What this does not cover.** An exception raised by a framework or provider
  SDK, such as the OpenAI SDK's `PermissionDeniedError`, prints the gateway's
  response body as it received it. If a gateway echoes a token in an error
  body, that SDK's exception shows it. Catch the exception and use the typed
  error DDK builds from `exc.response` when you log or report failures. DDK
  also cannot redact what your own code logs.

### Check it yourself

The claim above is a test, not a promise. One run drives model calls as the
service and as users, with a retried `503`, a `401` that echoes an ID token
back and a policy refusal. It then looks for every credential in every log
record, every finished span and every typed error, and fails if one is there.
The credentials really are on the wire in that run, so an absence means
something. A second pair of tests plants a credential on each surface to show
the check can fail.

The test is `tests/unit/test_credentials_never_observable.py` in the
[repository](https://github.com/Donkey-Development-Kit/donkey-development-kit).

## Local listeners refuse browser requests

`donkey.serve()`, `donkey dev`, `donkey mock` and the conformance `gateway`
fixture each run an HTTP listener that authenticates no caller. A web page open
in your browser can still reach a port on `127.0.0.1`, so each listener checks
every request before it reaches your agent or the simulator:

- **`Host`.** On a request that arrived over loopback, the `Host` header must be
  a loopback name (`localhost`, `127.0.0.0/8`, `::1`), `host.docker.internal`,
  or the host you bound or advertised. Anything else gets a `400`. A page that
  re-points its own domain at `127.0.0.1` (DNS rebinding) sends its domain, so
  it cannot read your agent's responses or tasks.
- **`Origin`.** Over loopback, a `POST` that carries an `Origin` header must
  come from a loopback origin or that same host. Any other origin gets a `403`.
- **`Content-Type`.** The A2A listeners (`donkey.serve()` and `donkey dev`)
  take a JSON-RPC `POST` only as `Content-Type: application/json`, on every
  interface. Anything else gets a `415`, so a cross-site form or a no-CORS
  `fetch` cannot start a task.

A request that arrives on another interface, after you bind a non-loopback
`--host`, skips the `Host` and `Origin` checks: the network can already reach
the port directly, and a gateway in front of it may send any `Host`. These
checks keep a browser out; they do not authenticate anyone.

## What installing DDK runs

Installing `donkey-kit` runs no code of ours. The wheel holds only the
`donkey_kit` package and its metadata: no `.pth` file, which Python would run at
every interpreter start, no install-time script, and no file outside the
package. The source tree has no `setup.py` and no build hook. Every release
build checks the wheel for these before it is uploaded.

## Verify a release

Each release on PyPI carries a [PEP 740](https://peps.python.org/pep-0740/)
attestation. It is signed with the OIDC identity of the publishing workflow
through PyPI Trusted Publishing, so it ties the file to this repository
without a stored publishing secret.

To check a file you downloaded, use `pypi-attestations`:

```bash
pip install pypi-attestations
pypi-attestations verify pypi \
  --repository https://github.com/Donkey-Development-Kit/donkey-development-kit \
  pypi:donkey_kit-0.3.0-py3-none-any.whl
```

It prints `OK: donkey_kit-0.3.0-py3-none-any.whl` when the attestation is
valid and was produced from that repository. Replace the filename with the one
you installed. The same attestation is visible as the file's provenance on its
PyPI page. This was run against the published 0.3.0 wheel.

An attestation shows where a file was built, not that the code is free of
defects.

## Dependencies

A CI check reviews every pull request that changes a dependency and rejects
new ones under a GPL or AGPL licence. New releases of our own dependencies wait
a cooling-off period before we adopt them, because registry attacks are
usually found within days. The package itself declares minimum versions only,
so what you install is resolved by your own tooling and lock file.

## OWASP Top 10 for LLM Applications

Each [typed refusal](https://docs.donkey-kit.dev/errors.md) names the category of the
[OWASP Top 10 for LLM Applications (2025)](https://genai.owasp.org/llm-top-10/)
that its policy addresses. The category is on the exception's `.owasp` and on
the refused call's span as `donkey.policy.owasp` (see
[OpenTelemetry spans](https://docs.donkey-kit.dev/telemetry.md)), so a dashboard can count blocks by risk
category.

Every policy below runs in the gateway, not in DDK. DDK detects nothing itself:
it types the refusal the gateway sends and labels it. A category means the
policy behind the refusal is a control for that risk, not that the risk is
fully covered.

| Category | Typed refusal | Gateway policy |
| --- | --- | --- |
| LLM01 Prompt Injection | `PromptInjectionBlocked` | Injection protection, regex prompt guard |
| LLM02 Sensitive Information Disclosure | `PIIDetected` | PII detection |
| LLM05 Improper Output Handling | `ContentSafetyBlocked` | Content safety: Azure Content Safety, Bedrock Guardrails, Google Model Armor, CrowdStrike AIDR |
| LLM06 Excessive Agency | `AgentKilled`, `GatewayApprovalDenied`, `ToolNotInProfile` | Agent kill switch, CIBA step-up approval, MCP tool access control |
| LLM10 Unbounded Consumption | `TokenBudgetExceeded`, `WalletExhausted`, `RequestRateLimitExceeded` | Token rate limit, model wallet, request rate limit |

Content safety screens prompts and responses for harmful content, which no
single OWASP category names. It sits under LLM05 because it checks model output
before your code receives it. It does not escape output for HTML, SQL or a
shell, which LLM05 also covers; that stays your code's job.

`.owasp` is `None`, and the span attribute is omitted, when no category fits:

- **A refusal DDK does not recognise.** It falls through to a generic
  `PolicyViolation`, and so does the gateway's content-moderation refusal, which
  carries no discriminator.
- **A [custom policy](https://docs.donkey-kit.dev/custom-policies.md).** DDK cannot know what your policy
  enforces. Set `owasp = "LLM02"`, or another category, on your class to label
  it.
- **An error that is not a refusal**, such as an auth failure or an upstream
  error.

The other five categories have no refusal to label:

| Category | Why there is no refusal |
| --- | --- |
| LLM03 Supply Chain | No gateway policy refuses on it. The [tool lockfile](https://docs.donkey-kit.dev/registry/lockfile.md) and the release checks on this page narrow what is installed and bound, but neither is a refusal. |
| LLM04 Data and Model Poisoning | Concerns training and fine-tuning data, which DDK never handles. |
| LLM07 System Prompt Leakage | No gateway policy DDK types detects it. |
| LLM08 Vector and Embedding Weaknesses | DDK has no retrieval or embedding layer. |
| LLM09 Misinformation | No gateway policy DDK types judges accuracy, and DDK ships no evaluation framework. |

## Reporting a vulnerability

Do not open a public issue for a vulnerability. Report it privately through
GitHub's [private vulnerability reporting](https://github.com/Donkey-Development-Kit/donkey-development-kit/security/advisories/new).
The [security policy](https://github.com/Donkey-Development-Kit/donkey-development-kit/blob/main/SECURITY.md)
lists the supported versions, what is in scope, the response targets and the
disclosure process. DDK is community-maintained, so those targets are best
effort (see [Support and maintenance](https://docs.donkey-kit.dev/community/support.md)).

## What has not been done

No independent security review of DDK has been completed yet, and DDK holds no
security certification. The checks on this page are the project's own.
