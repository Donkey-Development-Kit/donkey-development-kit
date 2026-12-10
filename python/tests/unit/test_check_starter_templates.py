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
    assert list(tmp_path.iterdir()) == []


def test_credentials_never_reach_the_starter(
    gate: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("DONKEY_LLM_PROXY_URL", "ANYPOINT_PASSWORD", "OPENAI_API_KEY", "PATH"):
        monkeypatch.setenv(name, "x")

    env = gate._offline_env()

    assert "PATH" in env
    assert not [key for key in env if key.startswith(("DONKEY_", "ANYPOINT_", "OPENAI_"))]
