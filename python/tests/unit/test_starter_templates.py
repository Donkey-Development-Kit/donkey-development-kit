"""The shipped starter templates (#2186, #2187; epic #2183), rendered for real.

``test_cli_new.py`` pins the command against a fixture tree. This file pins the
templates that ship: each renders through the command with no seam and gives
the rest of the CLI what it needs. It imports no framework, since ``donkey
new`` and ``donkey scan`` read a template as text. Running a generated
project's own tests needs its framework extra, and is the job of the template
gate (#2189).

Add a framework to ``FRAMEWORKS`` when its starter ships.
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from donkey_kit import __version__
from donkey_kit.cli import _starter, app

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

runner = CliRunner()

# The starters that ship. Each name is the pyproject extra the template installs.
FRAMEWORKS = ["adk", "langgraph", "openai-agents"]

EXPECTED_FILES = {
    ".donkey-kit.toml",
    ".gitignore",
    "README.md",
    "agent.py",
    "pyproject.toml",
    "test_agent.py",
}


def _render(tmp_path: Path, framework: str) -> tuple[Path, dict[str, object]]:
    result = runner.invoke(
        app,
        ["new", "agent", "my-agent", "-f", framework, "--dir", str(tmp_path), "--json"],
    )
    assert result.exit_code == 0, result.output
    return tmp_path / "my-agent", json.loads(result.stdout)


def test_every_listed_framework_is_a_supported_starter() -> None:
    assert set(FRAMEWORKS) <= set(_starter.frameworks())


def test_no_shipped_starter_is_missing_from_this_file() -> None:
    assert set(_starter.frameworks()) == set(FRAMEWORKS)


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_renders_the_expected_files(tmp_path: Path, framework: str) -> None:
    project, document = _render(tmp_path, framework)

    assert set(document["files"]) == EXPECTED_FILES  # type: ignore[call-overload]
    assert {p.name for p in project.iterdir()} == EXPECTED_FILES


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_the_scan_finds_exactly_one_agent_and_one_tool(tmp_path: Path, framework: str) -> None:
    _, document = _render(tmp_path, framework)
    scaffold = document["scaffold"]

    assert isinstance(scaffold, dict)
    assert scaffold["issues"] == []
    assert scaffold["unattributed"] == []
    found = {
        (c["kind"], c["service_id"])
        for c in scaffold["candidates"]
        if c["kind"] in ("agent", "mcp_server")
    }
    assert found == {("agent", "starter-agent"), ("mcp_server", "starter-mcp")}


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_the_project_file_pins_the_extras_and_the_installed_floor(
    tmp_path: Path, framework: str
) -> None:
    project, _ = _render(tmp_path, framework)

    metadata = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    assert metadata["project"]["name"] == "my-agent"
    assert metadata["project"]["dependencies"] == [
        f"donkey-kit[{framework},a2a,local]>={__version__}"
    ]
    assert any(d.startswith("pytest") for d in metadata["dependency-groups"]["dev"])


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_no_token_survives_and_no_secret_is_written(tmp_path: Path, framework: str) -> None:
    project, _ = _render(tmp_path, framework)

    for path in project.iterdir():
        text = path.read_text(encoding="utf-8")
        assert "$project_name" not in text, path.name
        assert "$donkey_kit_version" not in text, path.name
        assert "$framework" not in text, path.name
    assert "/.donkey-kit.local.toml" in (project / ".gitignore").read_text(encoding="utf-8")


@pytest.mark.parametrize("framework", FRAMEWORKS)
def test_the_python_files_parse_and_the_agent_has_the_documented_surface(
    tmp_path: Path, framework: str
) -> None:
    project, _ = _render(tmp_path, framework)

    for name in ("agent.py", "test_agent.py"):
        ast.parse((project / name).read_text(encoding="utf-8"), filename=name)
    names = {
        node.name
        for node in ast.parse((project / "agent.py").read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    }
    # `donkey test --agent agent:build` and `donkey dev agent:handle` import these.
    assert {"build", "handle", "lookup_order"} <= names
