# From an A2D design to a governed A2A agent

The project behind the [design-first tutorial](https://docs.donkey-kit.dev/scenarios/design-first-agent).

## Files

- `order-support-agent-ddk/`: what the A2D extension (version 0.5.6) scaffolds from
  an A2A design called Order Support Agent, kept as generated. One file changed:
  `implementation.py` answers from a small table of fake orders instead of the
  A2D mock scenarios. `README.md` and `resources/` are the extension's own.
  (The `.vscode/` folder it also writes is not committed: the repository
  ignores it.)
- `second-agent/concierge.py`: a second agent. It calls the first with
  `donkey.a2a.send()` and handles the gateway's refusal.
- `test_design_first_agent.py`: offline tests. They serve the agent with
  `donkey dev` behind the simulated ingress, call it from the second agent, and
  trigger the `pii_block` and `request_limit` refusals. They also run
  `donkey scan` and `donkey publish --dry-run` on the scaffold.

## Run it

```bash
pip install "donkey-kit[a2a,cli,local]"
cd order-support-agent-ddk
donkey dev agent:handle --port 8083
```

Then, from this folder, `python -m pytest -q test_design_first_agent.py`.

Publishing, verifying and exposing the agent need an Anypoint organization and a
running Omni Gateway. They are not run here.
