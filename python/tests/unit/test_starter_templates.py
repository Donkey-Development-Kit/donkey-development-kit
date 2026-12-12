"""The shipped starter templates (#2186, #2187; epic #2183), rendered for real.

``test_cli_new.py`` pins the command against a fixture tree. This file pins the
templates that ship: each renders through the command with no seam and gives
the rest of the CLI what it needs. It imports no framework, since ``donkey
new`` and ``donkey scan`` read a template as text. Running a generated
project's own tests needs its framework extra, and is the job of the template
gate (#2189).

Add a framework to ``FRAMEWORKS`` when its starter ships. The ``donkey new mcp``
server starter (#2194) is pinned at the end of the file.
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
FRAMEWORKS = [
    "adk",
    "agent_framework",
    "anthropic",
    "langgraph",
    "llamaindex",
    "openai-agents",
    "strands",
]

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
        f"donkey-kit[{framework},a2a,local,cli]>={__version__}"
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


# --- the `donkey new mcp` server starter (#2194) ---------------------------------

MCP_FILES = {
    ".donkey-kit.toml",
    ".gitignore",
    "README.md",
    "pyproject.toml",
    "server.py",
    "test_server.py",
}


def _render_mcp(tmp_path: Path) -> tuple[Path, dict[str, object]]:
    result = runner.invoke(app, ["new", "mcp", "my-server", "--dir", str(tmp_path), "--json"])
    assert result.exit_code == 0, result.output
    return tmp_path / "my-server", json.loads(result.stdout)


def test_the_mcp_starter_renders_the_expected_files(tmp_path: Path) -> None:
    project, document = _render_mcp(tmp_path)

    assert set(document["files"]) == MCP_FILES  # type: ignore[call-overload]
    assert {p.name for p in project.iterdir()} == MCP_FILES


def test_the_scan_finds_the_mcp_server_and_no_agent(tmp_path: Path) -> None:
    _, document = _render_mcp(tmp_path)
    scaffold = document["scaffold"]

    assert isinstance(scaffold, dict)
    assert scaffold["issues"] == []
    assert scaffold["unattributed"] == []
    found = {
        (c["kind"], c["service_id"])
        for c in scaffold["candidates"]
        if c["kind"] in ("agent", "mcp_server")
    }
    assert found == {("mcp_server", "starter-mcp")}
    (server,) = (c for c in scaffold["candidates"] if c["kind"] == "mcp_server")
    assert server["notes"] == ["MCP server with tools: lookup_order"]


def test_the_mcp_project_file_floors_the_sdk_and_mcp_2(tmp_path: Path) -> None:
    project, _ = _render_mcp(tmp_path)

    metadata = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    assert metadata["project"]["name"] == "my-server"
    # Floors, never ceilings: mcp 2.0 is the first release with MCPServer (ADR 0042).
    assert metadata["project"]["dependencies"] == [f"donkey-kit>={__version__}", "mcp>=2.0"]
    assert any(d.startswith("pytest") for d in metadata["dependency-groups"]["dev"])


def test_no_token_survives_in_the_mcp_starter(tmp_path: Path) -> None:
    project, _ = _render_mcp(tmp_path)

    for path in project.iterdir():
        text = path.read_text(encoding="utf-8")
        assert "$project_name" not in text, path.name
        assert "$donkey_kit_version" not in text, path.name
        assert "$framework" not in text, path.name
    assert "/.donkey-kit.local.toml" in (project / ".gitignore").read_text(encoding="utf-8")


def test_the_mcp_server_has_the_documented_surface(tmp_path: Path) -> None:
    project, _ = _render_mcp(tmp_path)

    for name in ("server.py", "test_server.py"):
        ast.parse((project / name).read_text(encoding="utf-8"), filename=name)
    tree = ast.parse((project / "server.py").read_text(encoding="utf-8"))
    functions = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    assigned = {
        target.id
        for node in tree.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    # The gate's `derive_descriptor("server:server")` and the tests import these.
    assert "lookup_order" in functions
    assert "server" in assigned
    imports = {
        node.module for node in tree.body if isinstance(node, ast.ImportFrom) and node.module
    }
    # The official SDK's 2.x server, no Donkey-owned server API (ADR 0042).
    assert "mcp.server.mcpserver" in imports
    assert "fastmcp" not in imports
