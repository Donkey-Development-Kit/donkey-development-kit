# A governed CI pipeline

Status: Offline-verified. Shipped and verified offline; no live gateway round-trip yet.

The support-triage agent from the [support triage tutorial](https://docs.donkey-kit.dev/scenarios/support-triage.md)
is the job again, now with a pipeline around it. Two workflows, and the only
gate between them is a process exit code:

- **On every pull request**, `donkey test` runs the conformance suite and
  `donkey publish --dry-run --json` prints the plan of what a merge would
  publish. Nothing is sent and no secret is read, so it also runs on pull
  requests from forks.
- **On merge to `main`**, the same conformance gate runs, then `donkey publish`
  registers what changed in Exchange (through the
  [scan-and-publish action](https://docs.donkey-kit.dev/registry/publish/ci.md#from-github-actions)) and
  `donkey verify` checks the published version against its live side.

Video: [A governed CI pipeline](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-tutorial-governed-ci.mp4) (1:38)

The finished project is `python/examples/tutorials/governed-ci/` in the SDK
repository: the agent (`triage.py`), its `.donkey-kit.toml`, the two workflow
files in `workflows/`, and one pytest, `test_pipeline.py`. The workflow files
live under `workflows/` so they do not run in the SDK repository; you copy them
to `.github/workflows/` in yours.

  **What is verified where.** The pull-request side is **Offline-verified**:
  the project's pytest runs `donkey test` and `donkey publish --dry-run --json`
  for real, with no credentials and no network, and the SDK's CI runs it on every
  change. The merge side (`donkey publish`, `donkey verify`, and the action's
  publish) needs an Anypoint organization and a gateway. It has **not** been run
  against a live gateway for this page. The pytest checks only what is checkable
  offline about it: the workflow's order and gating, that the action step uses
  inputs the action really has, and that both commands exit `2` without
  credentials.

## The agent and its declarations

`triage.py` is the small support-triage agent: one tool, `lookup_customer`
(`@Donkey.tool(server="support-tools")`), one model call through
`donkey.langgraph`, a `build(donkey)` factory, and an A2A entry point
`@Donkey.agent(name="support-triage")`. `donkey scan` finds both without
importing the file:

```
$ donkey scan .
  agent  support-triage  (triage.py:62)
  mcp    support-tools  (1 tool: lookup_customer)  transport undeclared ...
```

`.donkey-kit.toml` states what the code can't: the protocol and endpoint of the
agent, the transport and endpoint of the tool server, and the Exchange
coordinates. It holds no secret. `group_id` is set so the dry run does not need
`ANYPOINT_ORG_ID`, which a fork's pull request doesn't get. The hosts and the
group id in the project are placeholders (`example.com`, an all-zero id); put
your own in yours.

```toml
[donkey.publication]
version = "1.0.0"
group_id = "00000000-0000-4000-8000-000000000000"
```

## Exit codes are the gate

Every `donkey` command exits non-zero on failure (see
[exit codes](https://docs.donkey-kit.dev/cli.md#exit-codes)), and a GitHub Actions `run:` step fails the job
on a non-zero exit. The pipeline therefore needs no scripting around the
commands, and the workflows never use `continue-on-error` or `|| true`. The
codes the pipeline relies on:

| Command | `0` | `1` | `2` |
| --- | --- | --- | --- |
| `donkey test` | every conformance scenario passed | a scenario failed (pytest's own exit code) | |
| `donkey publish --dry-run` | the plan is clean | the plan has an issue (still prints the document) | missing path or invalid config |
| `donkey publish` | every asset `published` or `unchanged` | an issue, or an asset `failed` or `incomplete` | missing credentials |
| `donkey verify` | every verified asset matches | drift, a failed read, or nothing verified | missing credentials |

## On every pull request

`workflows/pr.yml` has one job, with `contents: read` and no secrets:

```yaml
      - name: Conformance (donkey test)
        run: donkey test --agent triage:build
      - name: Publish plan (donkey publish --dry-run)
        run: donkey publish . --dry-run --json > donkey-plan.json
```

Run them yourself from `python/examples/tutorials/governed-ci/`:

```bash
pip install -e ".[llm,cli,langgraph,local,otel]" --group dev   # from python/
donkey test --agent triage:build
donkey publish . --dry-run --json
```

`donkey test` prints the four conformance scenarios and exits `0`:

```
PASS  Retries a budget refusal        — issued one call and did not retry the budget refusal
PASS  Swallows PII as a generic error — surfaced the refusal as a typed PIIDetected
PASS  Propagates the correlation id   — emitted the run's correlation id in its own logs
PASS  Works without budget headers    — completed a run when the gateway returned no budget headers

Donkey conformance: 4 passed, 0 failed
```

The dry run prints the plan document (`plan_format: 1`, see
[JSON output](https://docs.donkey-kit.dev/cli.md#json-output)): the assets a publish would register, each with
its `asset_id`, `type`, `version`, `group_id`, `endpoint`, `tools` and a content
`digest`, and an `issues` list that is empty when the plan is clean. The job
keeps it as an artifact. The digest is deterministic, so on merge an unchanged
asset is reported `unchanged` and nothing new is published.

The gate really gates. The pytest copies the agent, removes the
`typed_refusals()` context so a PII refusal surfaces as a generic error, and runs
`donkey test` on the copy: the `Swallows PII as a generic error` scenario fails
and the command exits non-zero, which would fail the job. Likewise it removes
`version` from `.donkey-kit.toml` and checks that the dry run still prints the
document, lists a `missing-version` issue, and exits `1`.

## On merge to main

`workflows/release.yml` runs on a push to `main`, in a GitHub environment named
`production` that holds the credentials, so no other job can read them. It
repeats the conformance gate, then publishes with the action and verifies:

```yaml
      - name: Publish (the scan-and-publish action)
        uses: Donkey-Development-Kit/donkey-development-kit/action@<commit SHA>  # a release tag's commit
        with:
          dry-run: "false"
          client-id: ${{ secrets.ANYPOINT_CLIENT_ID }}
          client-secret: ${{ secrets.ANYPOINT_CLIENT_SECRET }}
          org-id: ${{ secrets.ANYPOINT_ORG_ID }}
      - name: Verify (donkey verify)
        run: donkey verify .
```

The action's name and inputs are the ones in the SDK repository's
`action/action.yml` and [CI pipelines](https://docs.donkey-kit.dev/registry/publish/ci.md#from-github-actions);
the pytest fails if the workflow passes an input the action doesn't have. The
action runs `donkey publish`, writes the assets to the job summary, and fails the
step with `donkey`'s exit code when Exchange refuses an asset. Re-running the job
finishes a partial publish. `donkey verify` then needs the gateway credential
too (`DONKEY_LLM_PROXY_CLIENT_ID` and `_CLIENT_SECRET`, with
`DONKEY_LLM_PROXY_AUTH=client-id`) and exits `1` on drift.

Not run for this page: a publish and a verify against a real organization. To
try it, use a sandbox organization you can discard, with a connected app that may
publish to Exchange. A rerun with nothing changed should report `unchanged`.

  Pass `client-secret` from a `secrets.*` value only, as the
  [CI pipelines](https://docs.donkey-kit.dev/registry/publish/ci.md#from-github-actions) page explains, and
  pin the action to a commit SHA.

## The workflow files are linted

`actionlint` and `zizmor` accept both files. The SDK's own `workflow-lint`
session scans only `.github/`, so it does not see the copies under
`workflows/`; run the same two tools on them yourself:

```bash
actionlint workflows/pr.yml workflows/release.yml
zizmor --offline workflows/pr.yml workflows/release.yml
```

The pytest runs `actionlint` too when it is installed.

## Run the tests

```bash
cd python
pytest -q examples/tutorials/governed-ci/test_pipeline.py
```

The pytest checks, with no network:

- both workflows' triggers, permissions, step order and exit-code gating, and
  that the action step uses an input `action/action.yml` really has;
- the agent against `donkey mock`: one reply drafted, the next refused as
  `PIIDetected` and handled;
- `donkey test` passes, and fails on a regressed copy;
- `donkey publish --dry-run --json` prints the plan the page describes;
- `donkey publish` and `donkey verify` exit `2` without credentials.

## Next steps

- [CI pipelines](https://docs.donkey-kit.dev/registry/publish/ci.md): the same publish step on GitLab CI and Bitbucket Pipelines.
- [Scan & publish](https://docs.donkey-kit.dev/registry/publish.md): what the plan, publish and verify do.
- [Testing & conformance](https://docs.donkey-kit.dev/testing.md): what `donkey test` checks.
