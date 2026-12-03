"""``donkey dev`` (BG §2.9.3, #1284): target loading, flag wiring, and the usage
and install errors. ``uvicorn.run`` is monkeypatched, so nothing binds a port."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from click import unstyle
from typer.testing import CliRunner

from donkey_kit.cli import app

runner = CliRunner()

_AGENT = '''
from donkey_kit import A2ATask, Donkey

@Donkey.agent(name="echo")
async def handle(task: A2ATask) -> str:
    """Echoes."""
    return task.input

def plain(task):
    return task.input
'''


def _combined(result: object) -> str:
    text = getattr(result, "stdout", "") or ""
    try:
        text += result.stderr  # type: ignore[attr-defined]
    except (ValueError, AttributeError):
        pass
    return text


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    pytest.importorskip("a2a", reason="needs the [a2a] extra")
    pytest.importorskip("uvicorn", reason="needs the [local] extra")
    (tmp_path / "dev_agent_1284.py").write_text(_AGENT, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.delitem(sys.modules, "dev_agent_1284", raising=False)
    captured: dict[str, Any] = {}

    def _run(app_: Any, **kwargs: Any) -> None:
        captured["app"] = app_
        captured.update(kwargs)

    monkeypatch.setattr("uvicorn.run", _run)
    return captured


def test_dev_serves_the_target_behind_the_ingress(project: dict[str, Any]) -> None:
    result = runner.invoke(app, ["dev", "dev_agent_1284:handle", "--port", "9123"])
    assert result.exit_code == 0, _combined(result)
    assert project["host"] == "127.0.0.1"
    assert project["port"] == 9123
    assert "SIMULATED gateway ingress" in result.stdout
    assert "x-donkey-simulator: true" in result.stdout
    assert "captured A2A v1" in result.stdout
    assert "request_limit is a replay trigger" in result.stdout
    assert "captured response IDs" in result.stdout
    assert "LLM-proxy fixtures" not in result.stdout


@pytest.mark.parametrize("force_color", ["0", "1"])
def test_dev_help_describes_captured_a2a_replay_boundaries(force_color: str) -> None:
    result = runner.invoke(app, ["dev", "--help"], env={"FORCE_COLOR": force_color})
    assert result.exit_code == 0, _combined(result)
    # Rich wraps the help with borders; normalize those independently of terminal width.
    text = " ".join(unstyle(result.stdout).replace("│", " ").split())
    assert "captured A2A v1" in text
    assert "request_limit is a replay trigger" in text
    assert "captured response IDs" in text
    assert "no policy" in text
    assert "LLM-proxy ones" not in text
    assert "No A2A agent instance" not in text


@pytest.mark.parametrize(
    ("argv", "expected"), [([], "0.0.0"), (["--agent-version", "1.4.0"], "1.4.0")]
)
def test_agent_version_sets_the_cards_version(
    project: dict[str, Any], monkeypatch: pytest.MonkeyPatch, argv: list[str], expected: str
) -> None:
    import donkey_kit.a2a

    seen: dict[str, Any] = {}
    build_app = donkey_kit.a2a.build_app

    def _build_app(handler: Any, **kwargs: Any) -> Any:
        seen.update(kwargs)
        return build_app(handler, **kwargs)

    monkeypatch.setattr("donkey_kit.a2a.build_app", _build_app)
    result = runner.invoke(app, ["dev", "dev_agent_1284:handle", *argv])

    assert result.exit_code == 0, _combined(result)
    assert seen["version"] == expected


@pytest.mark.parametrize(("env", "expected"), [(None, False), ("true", True)])
def test_dev_passes_trust_inbound_correlation_from_config(
    project: dict[str, Any], monkeypatch: pytest.MonkeyPatch, env: str | None, expected: bool
) -> None:
    """#1988: ``donkey dev`` serves with the configured trust, off by default."""
    import donkey_kit.a2a

    if env is None:
        monkeypatch.delenv("DONKEY_TRUST_INBOUND_CORRELATION", raising=False)
    else:
        monkeypatch.setenv("DONKEY_TRUST_INBOUND_CORRELATION", env)
    seen: dict[str, Any] = {}
    build_app = donkey_kit.a2a.build_app

    def _build_app(handler: Any, **kwargs: Any) -> Any:
        seen.update(kwargs)
        return build_app(handler, **kwargs)

    monkeypatch.setattr("donkey_kit.a2a.build_app", _build_app)
    result = runner.invoke(app, ["dev", "dev_agent_1284:handle"])

    assert result.exit_code == 0, _combined(result)
    assert seen["trust_inbound_correlation"] is expected


def test_dev_version_is_no_longer_an_option(project: dict[str, Any]) -> None:
    """#1428: the card's version is ``--agent-version``; ``--version`` has no alias."""
    result = runner.invoke(app, ["dev", "dev_agent_1284:handle", "--version", "1.4.0"])

    assert result.exit_code == 2
    assert "No such option" in _combined(result)
    assert "app" not in project


def test_a_loopback_bind_prints_no_warning(project: dict[str, Any]) -> None:
    result = runner.invoke(app, ["dev", "dev_agent_1284:handle"])
    assert result.exit_code == 0, _combined(result)
    assert "Warning" not in _combined(result)


def test_a_non_loopback_bind_warns_and_still_serves(project: dict[str, Any]) -> None:
    result = runner.invoke(app, ["dev", "dev_agent_1284:handle", "--host", "0.0.0.0"])
    assert result.exit_code == 0, _combined(result)
    assert project["host"] == "0.0.0.0"
    assert "Warning: binding 0.0.0.0" in result.stderr
    assert "authenticates no caller" in result.stderr


def test_an_unmarked_handler_is_a_usage_error(project: dict[str, Any]) -> None:
    result = runner.invoke(app, ["dev", "dev_agent_1284:plain"])
    assert result.exit_code == 2
    assert "@donkey.agent" in _combined(result)
    assert "app" not in project


@pytest.mark.parametrize(
    "target", ["dev_agent_1284", "no_such_module_1284:x", "dev_agent_1284:nope"]
)
def test_an_unloadable_target_is_a_usage_error(project: dict[str, Any], target: str) -> None:
    result = runner.invoke(app, ["dev", target])
    assert result.exit_code == 2
    assert "Cannot load" in _combined(result)


def test_budget_is_refused_before_loading(project: dict[str, Any]) -> None:
    result = runner.invoke(
        app, ["dev", "dev_agent_1284:handle", "--scenario", "budget:limit=10,window=60s"]
    )
    assert result.exit_code == 2
    assert "model tokens" in _combined(result)


def test_a_missing_extra_is_an_install_prompt(
    project: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def _missing(*_: object, **__: object) -> None:
        raise ImportError("donkey.serve() needs the 'a2a' extra")

    monkeypatch.setattr("donkey_kit.a2a.build_app", _missing)
    result = runner.invoke(app, ["dev", "dev_agent_1284:handle"])
    assert result.exit_code == 1
    assert 'pip install "donkey-kit[a2a,local]"' in _combined(result)


@pytest.mark.parametrize(
    "argv,expected",
    [
        (["--protocol-version", "2.0"], "Invalid --protocol-version"),
        (["--protocol-version", "0.3"], "Invalid --protocol-version"),
        (
            ["--protocol-version", "0.3.0", "--scenario", "injection:on-pattern=block"],
            "no matching captured A2A v03",
        ),
    ],
)
def test_protocol_validation_precedes_target_import(
    monkeypatch: pytest.MonkeyPatch, argv: list[str], expected: str
) -> None:
    def unexpected_import(*args: object) -> None:
        pytest.fail("invalid protocol/scenario must not import the target")

    monkeypatch.setattr("donkey_kit.cli.dev._load", unexpected_import)
    result = runner.invoke(app, ["dev", "unimportable:handler", *argv])
    assert result.exit_code == 2
    assert expected in _combined(result)


@pytest.mark.parametrize("protocol", ["0.3.0", "1.0"])
def test_protocol_is_wired_to_server_and_ingress(
    project: dict[str, Any], monkeypatch: pytest.MonkeyPatch, protocol: str
) -> None:
    import donkey_kit.a2a
    import donkey_kit.simulator.ingress

    seen: list[str] = []
    build = donkey_kit.a2a.build_app
    wrap = donkey_kit.simulator.ingress.build_ingress

    def build_agent(handler: Any, **kwargs: Any) -> Any:
        seen.append(kwargs["protocol_version"])
        return build(handler, **kwargs)

    def wrap_agent(agent: Any, scenarios: Any, **kwargs: Any) -> Any:
        seen.append(kwargs["protocol_version"])
        return wrap(agent, scenarios, **kwargs)

    monkeypatch.setattr("donkey_kit.a2a.build_app", build_agent)
    monkeypatch.setattr("donkey_kit.simulator.ingress.build_ingress", wrap_agent)
    result = runner.invoke(app, ["dev", "dev_agent_1284:handle", "--protocol-version", protocol])
    assert result.exit_code == 0, _combined(result)
    assert seen == [protocol, protocol]
    assert f"protocol {protocol}" in result.stdout


async def test_dev_answers_a_body_one_byte_over_the_cap_with_a_413(
    project: dict[str, Any],
) -> None:
    """#1984: the app ``donkey dev`` runs refuses cap+1 bytes, at the cap
    ``donkey.serve()`` shares, before the agent sees them."""
    import httpx

    from donkey_kit.a2a.limits import MAX_BODY_BYTES
    from donkey_kit.simulator.ingress import MAX_BODY_BYTES as INGRESS_MAX

    assert INGRESS_MAX == MAX_BODY_BYTES == 4 * 1024 * 1024
    result = runner.invoke(app, ["dev", "dev_agent_1284:handle"])
    assert result.exit_code == 0, _combined(result)
    transport = httpx.ASGITransport(app=project["app"])
    async with httpx.AsyncClient(transport=transport, base_url="http://agent") as c:
        response = await c.post(
            "/",
            content=b"x" * (MAX_BODY_BYTES + 1),
            headers={"A2A-Version": "1.0", "content-type": "application/json"},
        )
    assert response.status_code == 413
    assert response.headers["x-donkey-simulator"] == "true"
