"""The shipped LangGraph starter (#2186, epic #2183), rendered for real.

``test_cli_new.py`` pins the command against a fixture tree. This file pins the
template that ships: it renders through the command with no seam and checks
what the rest of the CLI needs from it. It imports no framework, since ``donkey
new`` and ``donkey scan`` read the template as text. Running the generated
project's own tests needs the ``langgraph`` extra, and is the job of the
template gate (#2189).
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

from typer.testing import CliRunner

from donkey_kit import __version__
from donkey_kit.cli import _starter, app

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

runner = CliRunner()

EXPECTED_FILES = {
    ".donkey-kit.toml",
    ".gitignore",
    "README.md",
    "agent.py",
    "pyproject.toml",
    "test_agent.py",
}


def _render(tmp_path: Path) -> tuple[Path, dict[str, object]]:
    result = runner.invoke(
        app,
        ["new", "agent", "my-agent", "-f", "langgraph", "--dir", str(tmp_path), "--json"],
    )
    assert result.exit_code == 0, result.output
    return tmp_path / "my-agent", json.loads(result.stdout)


def test_langgraph_is_a_supported_starter() -> None:
    assert "langgraph" in _starter.frameworks()


def test_renders_the_expected_files(tmp_path: Path) -> None:
    project, document = _render(tmp_path)

    assert set(document["files"]) == EXPECTED_FILES  # type: ignore[call-overload]
    assert {p.name for p in project.iterdir()} == EXPECTED_FILES


def test_the_scan_finds_exactly_one_agent_and_one_tool(tmp_path: Path) -> None:
    _, document = _render(tmp_path)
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


def test_the_project_file_pins_the_extras_and_the_installed_floor(tmp_path: Path) -> None:
    project, _ = _render(tmp_path)

    metadata = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    assert metadata["project"]["name"] == "my-agent"
    assert metadata["project"]["dependencies"] == [
        f"donkey-kit[langgraph,a2a,local]>={__version__}"
    ]
    assert any(d.startswith("pytest") for d in metadata["dependency-groups"]["dev"])


def test_no_token_survives_and_no_secret_is_written(tmp_path: Path) -> None:
    project, _ = _render(tmp_path)

    for path in project.iterdir():
        text = path.read_text(encoding="utf-8")
        assert "$project_name" not in text, path.name
        assert "$donkey_kit_version" not in text, path.name
        assert "$framework" not in text, path.name
    assert "/.donkey-kit.local.toml" in (project / ".gitignore").read_text(encoding="utf-8")


def test_the_python_files_parse_and_the_agent_has_the_documented_surface(tmp_path: Path) -> None:
    project, _ = _render(tmp_path)

    for name in ("agent.py", "test_agent.py"):
        ast.parse((project / name).read_text(encoding="utf-8"), filename=name)
    names = {
        node.name
        for node in ast.parse((project / "agent.py").read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    }
    # `donkey test --agent agent:build` and `donkey dev agent:handle` import these.
    assert {"build", "handle", "lookup_order"} <= names
