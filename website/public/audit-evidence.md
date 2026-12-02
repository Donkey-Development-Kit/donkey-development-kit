# Audit evidence

Status: Live. Shipped, and verified against a real governed gateway.

An auditor asks: *show that the answer the HR bot gave user X on date Y went
through content safety.* This page works that request end to end and says
which part of the answer comes from DDK, which from your telemetry backend, and
which from the gateway.

  **DDK supplies evidence. It does not make anyone compliant.** Whether a
  system meets EU AI Act Article 12, ISO/IEC 42001 or any other obligation is a
  decision for your organisation and its counsel. This page maps the records the
  SDK writes to the questions such an obligation tends to ask. It is not legal
  advice and not a certification.

## The join key

One value links every record for a call: the **run id**.

| Where it lives | What it is |
| --- | --- |
| Your application's log line | Whatever you logged. Log the run id with the answer. |
| The `X-Correlation-Id` request header | The run id, sent on every call inside `donkey.run(id=…)`. |
| The gateway's response header `x-correlation-id` | The same value, echoed verbatim. Verified against the live gateway. |
| The span attribute `donkey.correlation_id` | The run id, on every `donkey.llm.chat` span for the call. |
| `DonkeyError.correlation_id` | The run id, on any refusal raised inside the block. |

A per-call id, `DonkeyError.call_id`, separates one call from its retries and
from the other calls in the run. The gateway does not consume it.

Bind the run id to the thing the auditor will ask about. For a Slack reply, use
the Slack message timestamp or the message id:

```python
async with donkey.run(id=f"slack-{event.channel}-{event.ts}", enduser_id=event.user):
    answer = await hr_agent.run(event.text)
    log.info("replied run=%s user=%s ts=%s", current_correlation_id(), event.user, event.ts)
    await slack.reply(event.channel, answer)
```

`current_correlation_id()` is exported from `donkey_kit.core.telemetry`. The
`enduser_id` is the user key on the span (`donkey.cost.enduser.id`), so one
query can list every call a given user made.

## The worked example

The request names a user and a date. The steps run in order.

**1. Find the run id.** Search your application logs for the user and the time
window. The line from the reply carries `run=slack-C0123-1732000000.000100`.

**2. Read the DDK span.** In your telemetry backend, query the spans for that
run:

```
donkey.correlation_id = 'slack-C0123-1732000000.000100'
```

The `donkey.llm.chat` span for the call answers three things:

- **Was the call allowed or refused?** `donkey.policy.decision` is `allow` or
  `refuse`. A refused call is also `otel.status_code=ERROR`.
- **If it was refused, by what?** `donkey.policy.type` names the policy
  (`content_safety`, `pii_detected`, `injection`, and so on).
  `donkey.policy.provider` and `donkey.policy.categories` name the moderation
  provider and the categories it flagged. `donkey.policy.owasp` gives the
  OWASP LLM Top 10 category, where one fits. See [Security](https://docs.donkey-kit.dev/security.md#owasp-top-10-for-llm-applications).
- **Which model and when?** `gen_ai.request.model`, `gen_ai.response.model`, the
  span's start and end times (set by OpenTelemetry, not by DDK), and the token
  counts.

**3. Check what the span cannot show.** An allowed span records that the call
was allowed. It does not name each policy the gateway ran over the response.
Those checks are the gateway's record, and step 4 is where they are read.

**4. Read the gateway's record.** Look up the same run id in your gateway's
logs or analytics. The gateway echoes `X-Correlation-Id`, so the value is
present in the response. **Whether the gateway stores that value in its own
logs, and where to search for it, is not confirmed here.** Check it on your
gateway deployment before you rely on this step. If the gateway does not keep
the id, the join stops at DDK's span, and the page's claim is only that the
call was allowed or refused by the policy the span names.

**5. Assemble the answer.** The auditor's answer is the set of records for the
run: the log line that ties the reply to user X and date Y, the span that shows
the policy decision, and the gateway record for the same run id, if step 4
found it.

## What the span holds, and what it does not

| Held on the span | Not held on the span |
| --- | --- |
| Run id, call decision, policy type, moderation provider and categories, OWASP category | The prompt and the completion. `gen_ai.prompt` and `gen_ai.completion` are dropped unless you set `telemetry_capture_content=True` (`DONKEY_TELEMETRY_CAPTURE_CONTENT`). |
| End user id, team, project and environment cost tags | The user's token. It is sent to the gateway and never recorded. |
| Model requested and served, token counts, routing and cache fields | The names of every policy the gateway ran over an allowed response. |
| Start and end times, from OpenTelemetry | An exception's message. Typed errors keep the message off the span. |

Leave content capture off unless your retention rules allow the prompt and the
answer to be stored in your telemetry backend. With it off, the span proves the
policy decision, not the text of the answer.

## Retention and residency

**The SDK stores nothing durable.** It writes no files and attaches only a
`NullHandler` to its logger. The run ledger and `donkey.last_call` are in
memory, scoped to the process and the run. Everything the audit depends on
lives in two places outside the SDK:

- **Your telemetry backend.** The spans go wherever your OTLP exporter sends
  them. How long they are kept, and where they are stored, is set by that
  backend. DDK does not choose or verify either.
- **Your gateway.** How long the gateway keeps logs and analytics, and in which
  region they are stored, is a property of your gateway deployment. This page
  does not state either, because the SDK does not know them.

Before you give an auditor a retention period or a region, get both from the
owners of your telemetry backend and your gateway. Do not take them from this
page.

What the SDK can show is its own configuration. With a
[residency requirement](https://docs.donkey-kit.dev/reference/configuration/control-plane.md#residency-requirement)
set, it refuses to call a control plane outside that region, or an LLM proxy
you haven't declared to be in it, and each model-call span records the
requirement as `donkey.residency`. That is evidence the configuration was
checked, not of where the gateway or its model provider processed the data.

## What this page does not claim

- It does not say any log, span or gateway record is complete. A span exists
  only for a call DDK made, so a call made outside a DDK client leaves no
  record here.
- It does not say the content of an answer was screened unless the span or the
  gateway record shows the screening decision for that run.
- It does not map DDK's output to a specific article, clause or control. The
  mapping of records to an obligation belongs to your compliance review.

## Next steps

- [Correlation IDs](https://docs.donkey-kit.dev/correlation.md) covers the run id, the per-call id and how a
  served agent joins its caller's run.
- [OpenTelemetry spans](https://docs.donkey-kit.dev/telemetry.md) lists every attribute and the backend recipes.
- [Cost attribution](https://docs.donkey-kit.dev/cost-attribution.md) explains the end user and cost tags.
- [Security](https://docs.donkey-kit.dev/security.md) gives the OWASP mapping and what DDK does with credentials.
