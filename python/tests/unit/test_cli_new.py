"""``donkey new agent`` (#2184), ``donkey new mcp`` (#2194) and their renderer (#2185).

The real starters arrive with their framework issues (#2186-#2188); these tests
render a fixture template tree through the same seams (``_starter.template_root``,
``_starter.mcp_template_root``), so the commands' contract is pinned without any
framework installed.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from click import unstyle
from click.testing import Result
from typer.testing import CliRunner

from donkey_kit import __version__
from donkey_kit.cli import _starter, app

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

runner = CliRunner()

AGENT_PY = '''\
"""A fixture starter: one tool, one agent handler."""

from donkey_kit import Donkey

donkey = Donkey.from_env()


@donkey.tool(server="demo-mcp")
def lookup(sku: str) -> dict:
    """Look up a SKU."""
    return {"sku": sku}


@donkey.agent(name="demo-agent", skills=["demo"])
async def handle(text: str) -> str:
    """Answer the user."""
    return text
'''

FILES = {
    "agent.py": AGENT_PY,
    "pyproject.toml": (
        '[project]\nname = "$project_name"\nversion = "0.1.0"\n'
        'dependencies = ["donkey-kit[$framework,a2a,local,cli]>=$donkey_kit_version"]\n'
    ),
    "README.md": "# $project_name\n\nCosts $$5.\n",
    ".gitignore": "/.donkey-kit.local.toml\n",
    ".donkey-kit.toml": "# connection stub, no secrets\n",
}


@pytest.fixture
def templates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    root = tmp_path / "_templates" / "agent"
    for relative, text in FILES.items():
        path = root / "langgraph" / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(_starter, "template_root", lambda: root)
    yield root


def _new(
    tmp_path: Path, *args: str, name: str = "my-agent", framework: str = "langgraph"
) -> Result:
    command = ["new", "agent", name, "--framework", framework, "--dir", str(tmp_path / "out")]
    return runner.invoke(app, [*command, *args])


def _tree(path: Path) -> dict[str, str]:
    return {
        str(p.relative_to(path)): p.read_text(encoding="utf-8")
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


def test_writes_a_rendered_starter(templates: Path, tmp_path: Path) -> None:
    result = _new(tmp_path)

    assert result.exit_code == 0, result.output
    tree = _tree(tmp_path / "out" / "my-agent")
    assert set(tree) == set(FILES)
    assert 'name = "my-agent"' in tree["pyproject.toml"]
    assert f"donkey-kit[langgraph,a2a,local,cli]>={__version__}" in tree["pyproject.toml"]
    assert "Costs $5." in tree["README.md"]
    assert "next: cd " in result.output
    # pytest lives in the dev group and `donkey` in the cli extra: both must be installed (#2263).
    assert "pip install -e . --group dev && donkey test --agent agent:build" in result.output


def test_declaration_tables_come_from_scaffold(templates: Path, tmp_path: Path) -> None:
    _new(tmp_path)

    toml = (tmp_path / "out" / "my-agent" / ".donkey-kit.toml").read_text(encoding="utf-8")
    assert toml.startswith("# connection stub, no secrets\n")
    assert "demo-agent" in tomllib.loads(toml)["donkey"]["agents"]


def test_output_is_deterministic(templates: Path, tmp_path: Path) -> None:
    first = _new(tmp_path)
    second = runner.invoke(
        app,
        ["new", "agent", "my-agent", "--framework", "langgraph", "--dir", str(tmp_path / "two")],
    )

    assert first.exit_code == second.exit_code == 0
    assert _tree(tmp_path / "out" / "my-agent") == _tree(tmp_path / "two" / "my-agent")
    assert str(tmp_path) not in (tmp_path / "out" / "my-agent" / "pyproject.toml").read_text()


def test_json_document(templates: Path, tmp_path: Path) -> None:
    result = _new(tmp_path, "--json")

    assert result.exit_code == 0, result.output
    document = json.loads(result.stdout)
    assert document["new_format"] == 1
    assert document["framework"] == "langgraph"
    assert document["files"] == sorted(FILES)
    assert document["forced"] is False
    assert document["scaffold"]["written"] is True
    assert "next:" not in result.stdout


def test_global_json_flag_is_honoured(templates: Path, tmp_path: Path) -> None:
    command = ["new", "agent", "my-agent", "--framework", "langgraph"]
    result = runner.invoke(app, ["--json", *command, "--dir", str(tmp_path / "out")])

    assert json.loads(result.stdout)["new_format"] == 1


@pytest.mark.parametrize(
    "name",
    [
        "",
        "My-Agent",
        "my_agent",
        "-agent",
        "agent-",
        "my--agent",
        "a/b",
        "../x",
        "1agent",
        "a" * 51,
        "donkey",
        "donkey-kit",
    ],
)
def test_invalid_names_are_usage_errors(templates: Path, tmp_path: Path, name: str) -> None:
    result = _new(tmp_path, name=name)

    assert result.exit_code == 2
    assert not (tmp_path / "out").exists()


def test_unsupported_framework_lists_the_supported_set(templates: Path, tmp_path: Path) -> None:
    result = _new(tmp_path, framework="crewai")

    assert result.exit_code == 2
    assert "supported: langgraph" in result.output
    assert not (tmp_path / "out").exists()


def test_a_template_directory_outside_the_roster_is_ignored(
    templates: Path, tmp_path: Path
) -> None:
    (templates / "not-an-adapter").mkdir()
    (templates / "not-an-adapter" / "agent.py").write_text("x = 1\n")

    assert _starter.frameworks() == ("langgraph",)


def test_no_templates_yet_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_starter, "template_root", lambda: tmp_path / "missing")

    result = _new(tmp_path)

    assert result.exit_code == 2
    assert "no starter template is available" in result.output


def test_missing_framework_is_a_usage_error(templates: Path) -> None:
    result = runner.invoke(app, ["new", "agent", "my-agent"])

    assert result.exit_code == 2


def test_non_empty_target_is_refused_without_force(templates: Path, tmp_path: Path) -> None:
    target = tmp_path / "out" / "my-agent"
    target.mkdir(parents=True)
    (target / "keep.txt").write_text("mine")

    result = _new(tmp_path)

    assert result.exit_code == 1
    assert "not empty" in result.output
    assert result.stdout == ""
    assert _tree(target) == {"keep.txt": "mine"}


def test_force_replaces_provided_files_and_keeps_the_rest(templates: Path, tmp_path: Path) -> None:
    target = tmp_path / "out" / "my-agent"
    target.mkdir(parents=True)
    (target / "keep.txt").write_text("mine")
    (target / "README.md").write_text("old")

    result = _new(tmp_path, "--force")

    assert result.exit_code == 0, result.output
    tree = _tree(target)
    assert tree["keep.txt"] == "mine"
    assert tree["README.md"].startswith("# my-agent")


def test_force_keeps_the_users_gitignore_rules_and_adds_the_starters(
    templates: Path, tmp_path: Path
) -> None:
    target = tmp_path / "out" / "my-agent"
    target.mkdir(parents=True)
    (target / ".gitignore").write_text(".env\nsecrets/\n*.pem")

    assert _new(tmp_path, "--force").exit_code == 0

    lines = _tree(target)[".gitignore"].splitlines()
    assert lines[:3] == [".env", "secrets/", "*.pem"]
    assert "/.donkey-kit.local.toml" in lines
    assert lines.count(".env") == 1


def test_force_keeps_an_authored_project_file(templates: Path, tmp_path: Path) -> None:
    target = tmp_path / "out" / "my-agent"
    target.mkdir(parents=True)
    (target / ".donkey-kit.toml").write_text('[connection]\nbase_url = "https://mine.example"\n')

    assert _new(tmp_path, "--force").exit_code == 0

    assert 'base_url = "https://mine.example"' in _tree(target)[".donkey-kit.toml"]


def test_second_run_is_refused(templates: Path, tmp_path: Path) -> None:
    assert _new(tmp_path).exit_code == 0

    assert _new(tmp_path).exit_code == 1


def test_target_that_is_a_file_is_refused(templates: Path, tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "my-agent").write_text("a file")

    result = _new(tmp_path, "--force")

    assert result.exit_code == 1
    assert "not a directory" in result.output


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_target_symlink_is_refused_even_with_force(templates: Path, tmp_path: Path) -> None:
    (tmp_path / "out").mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (tmp_path / "out" / "my-agent").symlink_to(elsewhere, target_is_directory=True)

    result = _new(tmp_path, "--force")

    assert result.exit_code == 1
    assert "symlink" in result.output
    assert list(elsewhere.iterdir()) == []


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_file_symlink_inside_the_project_is_refused_before_any_write(
    templates: Path, tmp_path: Path
) -> None:
    target = tmp_path / "out" / "my-agent"
    target.mkdir(parents=True)
    outside = tmp_path / "outside.txt"
    outside.write_text("untouched")
    (target / "README.md").symlink_to(outside)

    result = _new(tmp_path, "--force")

    assert result.exit_code == 1
    assert outside.read_text() == "untouched"
    assert not (target / "agent.py").exists()


def test_secret_holder_in_a_template_is_refused(templates: Path, tmp_path: Path) -> None:
    (templates / "langgraph" / ".env").write_text("TOKEN=x\n")

    result = _new(tmp_path)

    assert result.exit_code == 1
    assert "secrets are kept" in result.output
    assert not (tmp_path / "out" / "my-agent" / "agent.py").exists()


def test_unknown_token_is_a_broken_template(templates: Path, tmp_path: Path) -> None:
    (templates / "langgraph" / "README.md").write_text("$nope\n")

    result = _new(tmp_path)

    assert result.exit_code == 1
    assert "starter is broken" in result.output


def test_a_starter_that_does_not_scan_exits_1(templates: Path, tmp_path: Path) -> None:
    (templates / "langgraph" / "agent.py").write_text(
        "from donkey_kit import Donkey\n\ndonkey = Donkey.from_env()\n\n\n"
        "@donkey.agent\nasync def handle(text: str) -> str:\n    return text\n"
    )

    result = _new(tmp_path)

    assert result.exit_code == 1


@pytest.mark.parametrize("force_color", ["0", "1"])
def test_help_needs_no_extras_or_credentials(
    templates: Path, monkeypatch: pytest.MonkeyPatch, force_color: str
) -> None:
    for var in ("DONKEY_LLM_PROXY_URL", "DONKEY_LLM_PROXY_CLIENT_ID"):
        monkeypatch.delenv(var, raising=False)
    env = {"FORCE_COLOR": force_color}

    group = runner.invoke(app, ["new", "--help"], env=env)
    leaf = runner.invoke(app, ["new", "agent", "--help"], env=env)

    assert group.exit_code == leaf.exit_code == 0
    # Rich styles and wraps the help with borders; normalize both (as test_cli_dev does).
    group_text = " ".join(unstyle(group.output).replace("│", " ").split())
    leaf_text = " ".join(unstyle(leaf.output).replace("│", " ").split())
    assert "local files only" in group_text
    assert "--framework" in leaf_text
    assert "--force" in leaf_text


def test_env_flag_is_rejected(templates: Path) -> None:
    command = ["new", "agent", "x", "--framework", "langgraph"]
    result = runner.invoke(app, ["--env", "Sandbox", *command])

    assert result.exit_code == 2


def test_render_rejects_a_framework_without_a_template(templates: Path) -> None:
    with pytest.raises(_starter.TemplateError):
        _starter.render("adk", "my-agent")


def test_the_wheel_ships_the_template_tree() -> None:
    """``packages = ["src/donkey_kit"]`` takes ``cli/_templates/**`` as package
    data, and no wheel ``exclude`` pattern drops it; the sdist includes ``/src``."""
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    build = tomllib.loads(pyproject.read_text(encoding="utf-8"))["tool"]["hatch"]["build"]
    targets = build["targets"]
    assert targets["wheel"]["packages"] == ["src/donkey_kit"]
    assert not [p for p in targets["wheel"]["exclude"] if "_templates" in p]
    assert "/src" in targets["sdist"]["include"]


# --- donkey new mcp (#2194) -------------------------------------------------------

SERVER_PY = '''\
"""A fixture MCP starter: one tool on one server."""

from donkey_kit import Donkey


@Donkey.tool(server="demo-mcp")
def lookup(sku: str) -> dict:
    """Look up a SKU."""
    return {"sku": sku}
'''

MCP_FILES = {
    "server.py": SERVER_PY,
    "pyproject.toml": (
        '[project]\nname = "$project_name"\nversion = "0.1.0"\n'
        'dependencies = ["donkey-kit>=$donkey_kit_version", "mcp>=2.0"]\n'
    ),
    "README.md": "# $project_name\n\nCosts $$5.\n",
    ".gitignore": "/.donkey-kit.local.toml\n",
    ".donkey-kit.toml": "# connection stub, no secrets\n",
}


@pytest.fixture
def mcp_templates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    root = tmp_path / "_templates" / "mcp"
    for relative, text in MCP_FILES.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(_starter, "mcp_template_root", lambda: root)
    yield root


def _new_mcp(tmp_path: Path, *args: str, name: str = "my-server") -> Result:
    return runner.invoke(app, ["new", "mcp", name, "--dir", str(tmp_path / "out"), *args])


def test_mcp_writes_a_rendered_starter(mcp_templates: Path, tmp_path: Path) -> None:
    result = _new_mcp(tmp_path)

    assert result.exit_code == 0, result.output
    tree = _tree(tmp_path / "out" / "my-server")
    assert set(tree) == set(MCP_FILES)
    assert 'name = "my-server"' in tree["pyproject.toml"]
    assert f"donkey-kit>={__version__}" in tree["pyproject.toml"]
    assert "Costs $5." in tree["README.md"]
    assert "(mcp): 5 files" in result.output
    assert "next: cd " in result.output
    assert "pip install -e . --group dev && pytest" in result.output


def test_mcp_declaration_tables_come_from_scaffold(mcp_templates: Path, tmp_path: Path) -> None:
    _new_mcp(tmp_path)

    toml = (tmp_path / "out" / "my-server" / ".donkey-kit.toml").read_text(encoding="utf-8")
    assert toml.startswith("# connection stub, no secrets\n")
    assert "demo-mcp" in tomllib.loads(toml)["donkey"]["mcp_servers"]


def test_mcp_json_document_has_no_framework_key(mcp_templates: Path, tmp_path: Path) -> None:
    result = _new_mcp(tmp_path, "--json")

    assert result.exit_code == 0, result.output
    document = json.loads(result.stdout)
    assert sorted(document) == ["files", "forced", "new_format", "project", "scaffold"]
    assert document["new_format"] == 1
    assert document["files"] == sorted(MCP_FILES)
    assert document["forced"] is False
    assert document["scaffold"]["written"] is True
    assert "next:" not in result.stdout


def test_the_agent_json_document_keeps_its_keys(templates: Path, tmp_path: Path) -> None:
    # #2194 shares the write-and-report path; `new agent`'s document is unchanged.
    document = json.loads(_new(tmp_path, "--json").stdout)

    assert sorted(document) == ["files", "forced", "framework", "new_format", "project", "scaffold"]


def test_mcp_global_json_flag_is_honoured(mcp_templates: Path, tmp_path: Path) -> None:
    result = runner.invoke(app, ["--json", "new", "mcp", "x", "--dir", str(tmp_path / "out")])

    assert json.loads(result.stdout)["new_format"] == 1


@pytest.mark.parametrize("name", ["", "My-Server", "my_server", "a/b", "../x", "donkey-kit"])
def test_mcp_invalid_names_are_usage_errors(mcp_templates: Path, tmp_path: Path, name: str) -> None:
    result = _new_mcp(tmp_path, name=name)

    assert result.exit_code == 2
    assert not (tmp_path / "out").exists()


def test_mcp_has_no_framework_option(mcp_templates: Path, tmp_path: Path) -> None:
    result = _new_mcp(tmp_path, "--framework", "langgraph")

    assert result.exit_code == 2
    assert not (tmp_path / "out").exists()


def test_mcp_non_empty_target_is_refused_without_force(mcp_templates: Path, tmp_path: Path) -> None:
    target = tmp_path / "out" / "my-server"
    target.mkdir(parents=True)
    (target / "keep.txt").write_text("mine")

    refused = _new_mcp(tmp_path)
    forced = _new_mcp(tmp_path, "--force")

    assert refused.exit_code == 1
    assert "not empty" in refused.output
    assert forced.exit_code == 0, forced.output
    assert _tree(target)["keep.txt"] == "mine"


def test_mcp_a_missing_template_is_a_broken_starter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_starter, "mcp_template_root", lambda: tmp_path / "missing")

    result = _new_mcp(tmp_path)

    assert result.exit_code == 1
    assert "MCP server starter is broken" in result.output
    assert not (tmp_path / "out").exists()


def test_mcp_secret_holder_in_the_template_is_refused(mcp_templates: Path, tmp_path: Path) -> None:
    (mcp_templates / ".env").write_text("TOKEN=x\n")

    result = _new_mcp(tmp_path)

    assert result.exit_code == 1
    assert "secrets are kept" in result.output
    assert not (tmp_path / "out" / "my-server" / "server.py").exists()


def test_mcp_a_starter_that_does_not_scan_exits_1(mcp_templates: Path, tmp_path: Path) -> None:
    (mcp_templates / "server.py").write_text(
        "from donkey_kit import Donkey\n\n\n@Donkey.tool\ndef lookup() -> None:\n    pass\n"
    )

    result = _new_mcp(tmp_path)

    assert result.exit_code == 1


def test_mcp_help_names_its_options(mcp_templates: Path) -> None:
    result = runner.invoke(app, ["new", "mcp", "--help"], env={"FORCE_COLOR": "0"})

    assert result.exit_code == 0
    text = " ".join(unstyle(result.output).replace("│", " ").split())
    assert "MCP SDK" in text
    for option in ("--dir", "--force", "--json"):
        assert option in text
    assert "--framework" not in text
