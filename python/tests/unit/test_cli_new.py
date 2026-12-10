"""``donkey new agent`` (#2184) and its starter renderer (#2185).

The real starters arrive with their framework issues (#2186-#2188); these tests
render a fixture template tree through the same seam (``_starter.template_root``),
so the command's contract is pinned without any framework installed.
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
        'dependencies = ["donkey-kit[$framework,a2a,local]>=$donkey_kit_version"]\n'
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
    assert f"donkey-kit[langgraph,a2a,local]>={__version__}" in tree["pyproject.toml"]
    assert "Costs $5." in tree["README.md"]
    assert "next: cd " in result.output
    assert "donkey test --agent agent:build" in result.output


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
