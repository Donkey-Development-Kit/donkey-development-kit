# Start a new project

Status: Live. Shipped, and verified against a real governed gateway.

Video: [Start a new agent](https://donkey-development-kit.github.io/donkey-development-kit-videos/v/ddk-new-agent.mp4) (2:39)

`donkey new agent` writes a small agent project into a new folder, so you can go
from nothing to a governed agent that runs, tests and serves locally. It writes
local files only: it never contacts a gateway and needs no credentials.

```bash
pip install "donkey-kit[cli]"
donkey new agent my-agent --framework langgraph
```

`--framework` is `langgraph`, `openai-agents` or `adk`. Other frameworks follow
one at a time, once their adapter passes conformance; asking for one without a
starter exits with code `2` and lists the supported set.

```text
created my-agent (langgraph): 6 files
  .donkey-kit.toml
  .gitignore
  README.md
  agent.py
  pyproject.toml
  test_agent.py
added to my-agent/.donkey-kit.toml: 5 tables, 6 placeholders to fill in
readiness, offline from the committed file (live credentials and reachability not checked: donkey doctor, donkey preflight)
  scan: valid
  publish: incomplete
      missing  [donkey.publication] version: a semantic version, such as 1.0.0
  ...
next: cd my-agent && pip install -e . && donkey test --agent agent:build
```

The summary and the next step go to stderr, so `--json` leaves stdout as one
document.

## What you get

| File | What it is |
|---|---|
| `agent.py` | One `Donkey` instance, one `@donkey.tool`, one `@donkey.agent` handler and `build(donkey)`, which returns an object with an awaitable `run(text)`. The model comes from the framework's own adapter. |
| `test_agent.py` | An offline test that runs the agent against the [local simulator](https://docs.donkey-kit.dev/simulator.md). |
| `pyproject.toml` | Depends on `donkey-kit[<framework>,a2a,local]` at the version you generated with, and a `pytest` dev group. |
| `.donkey-kit.toml` | The connection stub and the agent and tool declarations that [`donkey scaffold`](https://docs.donkey-kit.dev/cli.md#command-reference) already filled in. |
| `.gitignore`, `README.md` | Keeps `.donkey-kit.local.toml` out of git, and the next steps. |

The starter is deliberately minimal: one tool and one model call. The
[demos](https://github.com/Donkey-Development-Kit/donkey-development-kit-demos)
are where depth belongs.

## Run it

```bash
cd my-agent
pip install -e . --group dev
pytest                            # the starter's own offline test
donkey test --agent agent:build   # the conformance scenarios, offline
donkey scan                       # finds one agent and one tool
donkey dev agent:handle           # serve it over A2A behind a simulated gateway
```

No step needs a credential or a network beyond the loopback simulator. Publishing
and exposing the agent against a real gateway is the next step, once you fill in
the placeholders: see [Ship](https://docs.donkey-kit.dev/cli/ship.md).

## Options and refusals

| Option | Meaning |
|---|---|
| `NAME` | Lowercase letters, digits and single hyphens, starting with a letter. It is data, never code: it reaches only `pyproject.toml`, the README and the application name. |
| `--dir PATH` | Write the project to `PATH/NAME` instead of `./NAME`. |
| `--force` | Write into a `NAME` folder that already has files, replacing the files the starter provides. Without it the command refuses and writes nothing. |
| `--json` | Print one machine-readable document on stdout. |

An invalid name or an unsupported framework exits with code `2`. A folder that
isn't empty, or a destination that is a symlink or a file, exits with code `1`
and writes nothing. The command never deletes a file, and never replaces one
without `--force`.

`donkey new` is a provisional command: its flags and the generated files can
change in a minor release.
