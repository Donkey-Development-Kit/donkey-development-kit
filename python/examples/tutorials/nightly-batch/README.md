# Nightly batch: Path 1, Local

The project behind the [Nightly batch](https://docs.donkey-kit.dev/scenarios/nightly-batch)
scenario. `enrich.py` enriches records against a windowed token budget. It paces each
request before the window is spent, waits for the reset, and resumes from its checkpoint.

The project runs against the local simulator only: no credentials, no gateway.

## Run it

```bash
pip install "donkey-kit[llm,local]"

# terminal 1: a token window that resets every minute
donkey mock --port 8080 --scenario budget:limit=20000,window=60s

# terminal 2
export DONKEY_LLM_PROXY_URL=http://localhost:8080
export DONKEY_LLM_PROXY_CLIENT_ID=local
export DONKEY_LLM_PROXY_CLIENT_SECRET=local
python enrich.py                       # 600 records span two windows, so it waits twice
python enrich.py                       # a rerun finds every record checkpointed and does nothing
```

`enrich.py --count N --out FILE` changes the record count and the checkpoint file.

## What the test checks

`test_nightly_batch.py` starts `donkey mock` with a two-second window and a 200-token
limit, enriches 40 records, and asserts that:

- every record is enriched and checkpointed in order, with no 429 raised,
- the loop waited for the window at least once,
- a rerun resumes from the checkpoint and repeats nothing.

It runs in CI as the `nightly-batch-tutorial` job (`nox -s nightly-batch-tutorial`).

## Path 2 (Governed)

Not shown yet. It needs the gateway's budget headers verified for a batch run. Until then
the video card reads "coming soon".
