# $project_name

A governed $framework agent: one tool, one model call, built on the Donkey Development Kit. It runs offline against the local simulator, with no gateway and no credentials.

## Try it

```bash
pip install -e . --group dev
pytest                      # offline checks
donkey test --agent agent:build
donkey scan                 # finds one agent and one tool
donkey dev agent:handle     # serves the agent over A2A behind a simulated gateway
```

`donkey dev` serves the agent, but a real model call needs a gateway. Set `DONKEY_LLM_PROXY_URL`, `DONKEY_LLM_PROXY_CLIENT_ID` and `DONKEY_LLM_PROXY_CLIENT_SECRET`, or run `donkey mock` and point the URL at it. Set `AGENT_MODEL` to change the model id (default `claude-haiku-4-5-20251001`). The client calls the native Messages route, so the URL must be a proxy created with the Anthropic ingress format.

## Files

- `agent.py`: the tool, the agent factory `build(donkey)` and the A2A handler `handle`.
- `test_agent.py`: offline tests, including the conformance scenarios.
- `.donkey-kit.toml`: connection settings. No secrets; use `.donkey-kit.local.toml` or the environment.

## Next

`lookup_order` is a stand-in. Replace it with your own tool, then declare it with `donkey scaffold` and publish it with `donkey publish` / `donkey expose` against a real gateway.
