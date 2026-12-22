# Nightly batch

Status: Live. Shipped, and verified against a real governed gateway.

50,000 product records, enriched overnight against a governed model, budget
window resetting every hour, no human awake. Without a budget object the script
runs flat out, takes a `429` partway through, crashes, and someone re-runs it
from record zero in the morning — spending the budget twice to do the same work.

The fix is to make the remaining budget a [first-class object](https://docs.donkey-kit.dev/budget.md) and pace
against it: slow down *before* the wall, wait for the window to reset, and carry
on. This page runs that loop end to end against the [local
simulator](https://docs.donkey-kit.dev/simulator.md) in about ninety seconds, instead of "we'll find out
tonight."

## What it demonstrates

- **`pace()` raises before the request that would cross your reserve**, not
  after a `429` comes back — the distinction that is the whole feature.
- **The window actually resets and the job resumes**, driven by the simulator's
  `budget` [scenario](https://docs.donkey-kit.dev/simulator.md#scenario-scripting), which runs a *real*
  wall-clock-windowed token counter and serves the captured `token-rate-limit`
  **429** on exhaustion.
- **The batch finishes unattended** — nobody re-runs anything.

## Run it

### Install the extras

```bash
pip install "donkey-kit[llm,local]"
```

### Boot the simulator with a one-minute budget window

In one terminal, shrink the hour-long window to a minute so the whole
pace-exhaust-reset cycle plays out in seconds:

```bash
donkey mock --port 8080 --scenario budget:limit=20000,window=60s
```

The happy-path `200` carries the live `x-llm-proxy-ratelimit` prose window
(decreasing as you spend); once the window's 20,000 tokens are gone, calls get
the `token-rate-limit` **429** with `x-token-remaining` / `x-token-reset`
recomputed from the real milliseconds left, until the window rolls over.

### Point the SDK at it and run the batch

In a second terminal:

```bash
export DONKEY_LLM_PROXY_URL=http://localhost:8080
export DONKEY_LLM_PROXY_CLIENT_ID=local        # simulator ignores auth
export DONKEY_LLM_PROXY_CLIENT_SECRET=local
python enrich.py
```

## The batch loop

The pacing and resume logic is a handful of lines. `pace()` guards each request,
not each batch, so the request that would cross the reserve is never sent. On
`BudgetReserveReached` you wait for the window and retry the same record when
`.reset_at` is known. If it is unknown, propagate the signal instead of retrying
at zero delay. A batch is checkpointed only once every record in it has succeeded.
This is the code in [`python/examples/tutorials/nightly-batch/enrich.py`](https://github.com/Donkey-Development-Kit/donkey-development-kit/tree/develop/python/examples/tutorials/nightly-batch),
which the scenario runs:

```python
from donkey_kit import BudgetReserveReached, Donkey

async def enrich_all(donkey, client, todo, out):
    waits = 0
    for start in range(0, len(todo), BATCH):
        rows = []
        for record in todo[start : start + BATCH]:
            while True:
                try:
                    rows.append(await enrich_one(donkey, client, record))  # paced per request
                    break
                except BudgetReserveReached as exc:
                    # We're within 5% of the window's limit — don't take the 429.
                    if exc.reset_at is None:
                        raise  # waiting cannot make progress without a reset time
                    waits += 1
                    await donkey.budget.wait_for_reset(window=exc.window)
        checkpoint(out, rows)  # only advance once the batch is complete
    return waits
```

  `pace(reserve=0.05)` raises `BudgetReserveReached` **before** issuing the
  request that would cross the last 5% of the window — so you never spend the
  request that earns the `429`. `wait_for_reset()` sleeps until
  `donkey.budget.reset_at`, computed from the gateway's `x-token-reset` header
  (milliseconds, converted for you). Once that time has elapsed, the old
  observation is stale, so `pace()` no longer refuses. A response carrying a
  budget signal updates the observed fields; a fresh future `reset_at` makes
  the guard active again. A response that does not supply a fresh future
  `reset_at` leaves the stale pass-through open. If a partial observation reaches
  the reserve without a `reset_at`, the loop re-raises after one attempt instead
  of spinning at zero delay. See [Budget & pacing](https://docs.donkey-kit.dev/budget.md).

## The honest limitation

  **Budget is only visible in-band.** The gateway reports it on response
  headers; there is **no endpoint that answers "what is my remaining budget?"**.
  So `donkey.budget.remaining` is only as fresh as your last call, and a
  brand-new process knows nothing until its first request completes — which is
  why `donkey.budget.observed_at` is part of the public surface. A budget-query
  endpoint is filed as an [upstream gap](https://docs.donkey-kit.dev/roadmap.md) against the gateway.

## Verification status

The budget object, `pace()`, and `wait_for_reset()` are **shipped** (Phase 1).
The windowed-counter behaviour you're pacing against here is the
[simulator's](https://docs.donkey-kit.dev/simulator.md) — a faithful replay of the observed live contract
(prose window on the `200`, numeric `x-token-*` trio on the `429`), never a
header shape the gateway does not emit. The end-to-end assertion against the simulator
is exactly what this scenario runs.

## Where to go next

- [Budget & pacing](https://docs.donkey-kit.dev/budget.md) — the full `Budget` object and its two helpers.
- [Local simulator](https://docs.donkey-kit.dev/simulator.md) — the `budget` scenario and how the windowed
  counter is computed.
- [Internal copilot](https://docs.donkey-kit.dev/scenarios/internal-copilot.md) — a content-safety guardrail
  and per-run correlation for an internal assistant.
