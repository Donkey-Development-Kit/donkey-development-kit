"""``donkey doctor`` on a generated project (#2196, epic #2193).

Offline: every test here sets ``--offline`` or injects no probe, and a socket
guard proves doctor makes no network call while reading the project.
"""

from __future__ import annotations

import json
import socket
from importlib import metadata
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


# --- donkey new mcp projects (#2245) ---------------------------------------------


def _mcp_starter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    result = runner.invoke(app, ["new", "mcp", "my-server", "--dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    project = tmp_path / "my-server"
    monkeypatch.chdir(project)
    return project


def test_mcp_starter_reports_each_project_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mcp_starter(tmp_path, monkeypatch)
    monkeypatch.setattr("donkey_kit.cli.doctor.metadata.version", lambda _name: "2.1.0")
    checks = _by_name(run_diagnostics("gpt-4o", offline=True))
    assert checks["project"].level is Level.INFO
    assert "my-server (MCP server)" in checks["project"].detail
    assert checks["floor"].level is Level.OK
    assert checks["mcp floor"].level is Level.OK
    assert "meets >=2.0" in checks["mcp floor"].detail
    assert checks["gitignore"].level is Level.OK
    assert checks["scan"].level is Level.OK
    assert checks["publish"].level is Level.INFO


def test_mcp_floor_above_installed_fails_with_the_fix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mcp_starter(tmp_path, monkeypatch)
    monkeypatch.setattr("donkey_kit.cli.doctor.metadata.version", lambda _name: "1.9.4")
    check = _by_name(run_diagnostics("gpt-4o", offline=True))["mcp floor"]
    assert check.level is Level.FAIL
    assert "1.9.4" in check.detail
    assert 'pip install -U "mcp>=2.0"' in (check.remediation or "")


def test_mcp_not_installed_is_information_not_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mcp_starter(tmp_path, monkeypatch)

    def missing(_name: str) -> str:
        raise metadata.PackageNotFoundError

    monkeypatch.setattr("donkey_kit.cli.doctor.metadata.version", missing)
    check = _by_name(run_diagnostics("gpt-4o", offline=True))["mcp floor"]
    assert check.level is Level.INFO
    assert "not installed" in check.detail


def test_mcp_starter_donkey_kit_floor_above_installed_hints_without_an_extra(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _mcp_starter(tmp_path, monkeypatch)
    text = (project / "pyproject.toml").read_text(encoding="utf-8")
    (project / "pyproject.toml").write_text(
        text.replace(f"donkey-kit>={__version__}", "donkey-kit>=999.0"), encoding="utf-8"
    )
    check = _by_name(run_diagnostics("gpt-4o", offline=True))["floor"]
    assert check.level is Level.FAIL
    assert (
        check.remediation is not None and 'pip install -U "donkey-kit>=999.0"' in check.remediation
    )


def test_mcp_starter_without_the_gitignore_entry_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _mcp_starter(tmp_path, monkeypatch)
    (project / ".gitignore").unlink()
    assert _by_name(run_diagnostics("gpt-4o", offline=True))["gitignore"].level is Level.FAIL


@pytest.mark.parametrize(
    "dependencies",
    [
        '["donkey-kit>=0.5"]',  # no framework extra and no mcp
        '["mcp>=2.0"]',  # mcp without donkey-kit
        '["donkey-kit-extras>=1", "mcp>=2.0"]',  # a different distribution
        '["donkey-kit[cli]>=0.5"]',  # a donkey-kit extra that is not a framework
    ],
)
def test_other_projects_are_not_detected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dependencies: str
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "x"\nversion = "0.1.0"\ndependencies = {dependencies}\n',
        encoding="utf-8",
    )
    (tmp_path / ".donkey-kit.toml").write_text("", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert "project" not in _by_name(run_diagnostics("gpt-4o", offline=True))


def _git_init(root: Path) -> None:
    import subprocess

    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)


def test_a_rule_in_the_repository_root_ignores_a_project_in_a_subdirectory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Git decides, so a parent ``.gitignore`` counts and the project's own is not needed
    (#2264)."""
    _git_init(tmp_path)
    (tmp_path / ".gitignore").write_text("*.local.toml\n", encoding="utf-8")
    project = _starter(tmp_path, monkeypatch)
    (project / ".gitignore").unlink()
    assert _by_name(run_diagnostics("gpt-4o", offline=True))["gitignore"].level is Level.OK


def test_a_negation_that_unignores_the_overlay_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The literal line is there, but a later negation puts the file back in git."""
    _git_init(tmp_path)
    project = _starter(tmp_path, monkeypatch)
    (project / ".gitignore").write_text(
        "/.donkey-kit.local.toml\n!.donkey-kit.local.toml\n", encoding="utf-8"
    )
    assert _by_name(run_diagnostics("gpt-4o", offline=True))["gitignore"].level is Level.FAIL


def test_a_repository_without_any_rule_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _git_init(tmp_path)
    project = _starter(tmp_path, monkeypatch)
    (project / ".gitignore").unlink()
    assert _by_name(run_diagnostics("gpt-4o", offline=True))["gitignore"].level is Level.FAIL


@pytest.mark.parametrize(
    ("installed", "floor", "older"),
    [
        ("0.6.0rc1", "0.6.0", True),  # a pre-release does not satisfy >=0.6.0 (#2282)
        ("0.6.0.dev3", "0.6.0", True),
        ("0.6.0a2", "0.6.0", True),
        ("0.6.0", "0.6.0", False),
        ("0.6.0.post1", "0.6.0", False),
        ("0.6.1rc1", "0.6.0", False),  # a later release's pre-release is past the floor
        ("0.6.0", "0.6.0rc1", False),
        ("0.6.0rc2", "0.6.0rc1", False),  # both pre-releases: the release segment decides
        ("0.5.9", "0.6.0", True),
        ("1", "1.0.0", False),
    ],
)
def test_a_prerelease_of_the_floor_is_older_than_the_floor(
    installed: str, floor: str, older: bool
) -> None:
    from donkey_kit.cli.doctor import _older

    assert _older(installed, floor) is older
