"""The starter-template gate's own logic (#2189, epic #2183).

``scripts/check_starter_templates.py`` runs a rendered starter against its real
framework, which needs that framework installed: the ``starter-templates`` CI
job does that. This file pins what the gate decides without a framework, so a
change that made it pass vacuously fails in the base-only unit job.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from donkey_kit.cli import _starter

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_starter_templates.py"


@pytest.fixture(scope="module")
def gate() -> ModuleType:
    if not _SCRIPT.is_file():
        pytest.skip(f"not a repo checkout (no {_SCRIPT.name})")
    spec = importlib.util.spec_from_file_location("ddk_check_starter_templates", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write(project: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (project / name).parent.mkdir(parents=True, exist_ok=True)
        (project / name).write_text(text, encoding="utf-8")


@pytest.mark.parametrize("framework", _starter.frameworks())
def test_the_gates_tree_is_what_the_command_renders(gate: ModuleType, framework: str) -> None:
    # The gate reads the template files itself, so a renderer bug (a token not
    # filled, a file dropped) shows as a difference between the two.
    assert gate.expected_tree(framework, "my-agent") == _starter.render(framework, "my-agent")


@pytest.mark.parametrize("framework", _starter.frameworks())
def test_a_faithful_project_has_no_differences(
    gate: ModuleType, framework: str, tmp_path: Path
) -> None:
    expected = gate.expected_tree(framework)
    # What `donkey scaffold` does to the stub: append its tables.
    written = {**expected, ".donkey-kit.toml": expected[".donkey-kit.toml"] + "\n[donkey.agent]\n"}
    _write(tmp_path, written)

    assert gate.tree_differences(expected, tmp_path) == []


def test_an_edited_file_a_missing_file_and_a_stray_file_are_each_named(
    gate: ModuleType, tmp_path: Path
) -> None:
    expected = {"agent.py": "x = 1\n", "README.md": "# hi\n", ".donkey-kit.toml": "a = 1\n"}
    _write(tmp_path, {"agent.py": "x = 2\n", "stray.py": "", ".donkey-kit.toml": "a = 1\n"})

    assert gate.tree_differences(expected, tmp_path) == [
        "not written: README.md",
        "not in the template: stray.py",
        "agent.py differs from the template",
    ]


def test_a_rewritten_stub_is_a_difference(gate: ModuleType, tmp_path: Path) -> None:
    _write(tmp_path, {".donkey-kit.toml": "[other]\n"})

    assert gate.tree_differences({".donkey-kit.toml": "[application]\n"}, tmp_path) == [
        ".donkey-kit.toml no longer starts with the template's stub"
    ]


@pytest.mark.parametrize(
    ("document", "counts"),
    [
        ({"agents": [{}], "tools": [{}]}, (1, 1)),
        ({"agents": [], "tools": [{}, {}]}, (0, 2)),
        ({"tools": []}, (-1, 0)),  # a scan model without the key never counts as 1
    ],
)
def test_the_scan_counts(
    gate: ModuleType, document: dict[str, object], counts: tuple[int, int]
) -> None:
    assert gate._scan_counts(document) == counts


def test_an_unshipped_framework_fails_without_running_anything(
    gate: ModuleType, tmp_path: Path
) -> None:
    problems = gate.check("crewai", tmp_path)

    assert len(problems) == 1
    assert "no starter template" in problems[0]
    assert "mcp" in problems[0]
    assert list(tmp_path.iterdir()) == []


def test_credentials_never_reach_the_starter(
    gate: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("DONKEY_LLM_PROXY_URL", "ANYPOINT_PASSWORD", "OPENAI_API_KEY", "PATH"):
        monkeypatch.setenv(name, "x")

    env = gate._offline_env()

    assert "PATH" in env
    assert not [key for key in env if key.startswith(("DONKEY_", "ANYPOINT_", "OPENAI_"))]


# --- the `donkey new mcp` server starter (#2194) ---------------------------------


def test_the_gates_mcp_tree_is_what_the_command_renders(gate: ModuleType) -> None:
    assert gate.expected_tree("mcp", "my-server") == _starter.render_mcp("my-server")


def test_a_faithful_mcp_project_has_no_differences(gate: ModuleType, tmp_path: Path) -> None:
    expected = gate.expected_tree("mcp")
    stub = expected[".donkey-kit.toml"] + "\n[donkey.mcp_servers.starter-mcp]\n"
    _write(tmp_path, {**expected, ".donkey-kit.toml": stub})

    assert gate.tree_differences(expected, tmp_path) == []


def test_placeholders_are_filled_line_by_line(gate: ModuleType) -> None:
    stub = '[t]\n# transport = "<stdio or sse>"\n# endpoint = "<url>"\nname = "x"\n'

    filled = gate.fill_placeholders(stub, {"transport": "streamable-http", "endpoint": "https://e"})

    assert filled == '[t]\ntransport = "streamable-http"\nendpoint = "https://e"\nname = "x"\n'


def test_a_missing_placeholder_is_named(gate: ModuleType) -> None:
    with pytest.raises(ValueError, match="'version'"):
        gate.fill_placeholders("[t]\n", {"version": "0.1.0"})


@pytest.mark.parametrize(
    ("document", "problems"),
    [
        ({"agents": [], "tools": [{}], "mcp_servers": [{"id": "starter-mcp"}]}, 0),
        ({"agents": [{}], "tools": [{}], "mcp_servers": [{"id": "starter-mcp"}]}, 1),
        ({"agents": [], "tools": [{}], "mcp_servers": []}, 1),
        ({"agents": [], "tools": [{}]}, 1),  # no MCP server key never passes
        ({"agents": [], "tools": [], "mcp_servers": [{"id": "other"}]}, 2),
    ],
)
def test_the_mcp_scan_needs_one_tool_on_the_one_server(
    gate: ModuleType, document: dict[str, object], problems: int
) -> None:
    assert len(gate._mcp_scan_problems(document)) == problems


@pytest.mark.parametrize(
    ("exposure", "ok"),
    [
        ([{"service": "starter-mcp", "status": "ready"}], True),
        ([{"service": "starter-mcp", "status": "incomplete"}], False),
        ([], False),
    ],
)
def test_the_expose_plan_must_be_ready(
    gate: ModuleType, exposure: list[dict[str, str]], ok: bool
) -> None:
    problems = gate._expose_readiness_problems({"readiness": {"exposure": exposure}})

    assert (problems == []) is ok


def test_floors_must_be_installed_exactly(gate: ModuleType) -> None:
    declared = ["donkey-kit>=0.1", "mcp>=2.0", "rich>=13", "httpx", "pydantic>=2,<3"]
    installed = {"mcp": "2.0.0", "rich": "13.9.0", "httpx": "0.28.0", "pydantic": "2.0"}

    assert gate.floor_problems(declared, installed) == [
        "rich 13.9.0 is installed, not its floor 13",
        "'httpx' is not a single >= floor",
        "'pydantic>=2,<3' is not a single >= floor",
    ]


def test_an_uninstalled_floor_is_named(gate: ModuleType) -> None:
    assert gate.floor_problems(["mcp>=2.0"], {"mcp": None}) == ["mcp is not installed (floor 2.0)"]


def test_the_mcp_starters_own_floors_are_single_floors(gate: ModuleType, tmp_path: Path) -> None:
    _write(tmp_path, {"pyproject.toml": gate.expected_tree("mcp")["pyproject.toml"]})
    declared = gate._project_dependencies(tmp_path / "pyproject.toml")

    assert [p for p in gate.floor_problems(declared, {}) if "not a single" in p] == []


def test_floors_is_refused_for_a_framework_starter(gate: ModuleType, tmp_path: Path) -> None:
    problems = gate.check(_starter.frameworks()[0], tmp_path, floors=True)

    assert len(problems) == 1
    assert "mcp starter only" in problems[0]
    assert list(tmp_path.iterdir()) == []
