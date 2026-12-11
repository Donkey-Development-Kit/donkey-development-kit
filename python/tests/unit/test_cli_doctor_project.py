"""``donkey doctor`` on a generated project (#2196, epic #2193).

Offline: every test here sets ``--offline`` or injects no probe, and a socket
guard proves doctor makes no network call while reading the project.
"""

from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest
from typer.testing import CliRunner

from donkey_kit import __version__
from donkey_kit.cli import app
from donkey_kit.cli.doctor import Level, run_diagnostics

runner = CliRunner()


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_a: object, **_k: object) -> None:
        raise AssertionError("doctor opened a socket while reading a project")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    for var in (
        "DONKEY_LLM_PROXY_URL",
        "DONKEY_LLM_PROXY_CLIENT_ID",
        "DONKEY_LLM_PROXY_CLIENT_SECRET",
    ):
        monkeypatch.delenv(var, raising=False)


def _starter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    result = runner.invoke(
        app, ["new", "agent", "my-agent", "--framework", "langgraph", "--dir", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    project = tmp_path / "my-agent"
    monkeypatch.chdir(project)
    return project


def _by_name(checks: list) -> dict:  # type: ignore[type-arg]
    return {c.name: c for c in checks}


def test_fresh_starter_reports_each_project_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _starter(tmp_path, monkeypatch)
    checks = _by_name(run_diagnostics("gpt-4o", offline=True))
    assert checks["project"].level is Level.INFO
    assert "my-agent (langgraph)" in checks["project"].detail
    assert checks["floor"].level is Level.OK
    assert checks["gitignore"].level is Level.OK
    assert checks["scan"].level is Level.OK
    # Not ready to publish is by design on a fresh starter: INFO, never FAIL.
    assert checks["publish"].level is Level.INFO
    assert checks["publish"].detail.startswith("incomplete")


def test_starter_with_gateway_settings_exits_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _starter(tmp_path, monkeypatch)
    monkeypatch.setenv("DONKEY_LLM_PROXY_URL", "https://gw.example.internal")
    monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_ID", "cid")
    monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_SECRET", "secret")
    result = runner.invoke(app, ["doctor", "--offline"])
    assert result.exit_code == 0, result.output
    assert "[ok] floor" in result.output


def test_json_includes_project_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _starter(tmp_path, monkeypatch)
    result = runner.invoke(app, ["doctor", "--offline", "--json"])
    names = [c["name"] for c in json.loads(result.stdout)]
    assert {"project", "floor", "gitignore", "scan", "publish"} <= set(names)


def test_floor_above_installed_fails_with_upgrade_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _starter(tmp_path, monkeypatch)
    pyproject = project / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text().replace(f">={__version__}", ">=99.0.0"), encoding="utf-8"
    )
    floor = _by_name(run_diagnostics("gpt-4o", offline=True))["floor"]
    assert floor.level is Level.FAIL
    assert "99.0.0" in floor.detail
    assert floor.remediation and "pip install -U" in floor.remediation


def test_missing_gitignore_entry_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _starter(tmp_path, monkeypatch)
    (project / ".gitignore").write_text(".venv/\n", encoding="utf-8")
    check = _by_name(run_diagnostics("gpt-4o", offline=True))["gitignore"]
    assert check.level is Level.FAIL
    assert check.remediation and "/.donkey-kit.local.toml" in check.remediation
    assert runner.invoke(app, ["doctor", "--offline"]).exit_code == 1


def test_missing_gitignore_file_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _starter(tmp_path, monkeypatch)
    (project / ".gitignore").unlink()
    assert _by_name(run_diagnostics("gpt-4o", offline=True))["gitignore"].level is Level.FAIL


def test_scan_issue_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _starter(tmp_path, monkeypatch)
    (project / "broken.py").write_text("def broken(:\n", encoding="utf-8")
    check = _by_name(run_diagnostics("gpt-4o", offline=True))["scan"]
    assert check.level is Level.FAIL
    assert "broken.py" in check.detail


def test_no_floor_is_info(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _starter(tmp_path, monkeypatch)
    pyproject = project / "pyproject.toml"
    pyproject.write_text(pyproject.read_text().replace(f">={__version__}", ""), encoding="utf-8")
    assert _by_name(run_diagnostics("gpt-4o", offline=True))["floor"].level is Level.INFO


@pytest.mark.parametrize("missing", ["pyproject.toml", ".donkey-kit.toml"])
def test_not_a_project_adds_no_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    project = _starter(tmp_path, monkeypatch)
    (project / missing).unlink()
    names = {c.name for c in run_diagnostics("gpt-4o", offline=True)}
    assert not names & {"project", "floor", "gitignore", "scan", "publish"}


def test_unreadable_pyproject_is_not_a_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _starter(tmp_path, monkeypatch)
    (project / "pyproject.toml").write_text("not = [toml", encoding="utf-8")
    names = {c.name for c in run_diagnostics("gpt-4o", offline=True)}
    assert "project" not in names


def test_plain_project_without_framework_extra_is_not_detected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "x"\nversion = "1"\ndependencies = ["donkey-kit[llm]>=0.1"]\n',
        encoding="utf-8",
    )
    (tmp_path / ".donkey-kit.toml").write_text("", encoding="utf-8")
    assert "project" not in {c.name for c in run_diagnostics("gpt-4o", offline=True)}


def test_config_flag_reads_project_beside_that_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _starter(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    checks = run_diagnostics("gpt-4o", path=project / ".donkey-kit.toml", offline=True)
    assert "project" in {c.name for c in checks}
