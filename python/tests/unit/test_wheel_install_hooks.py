"""A wheel runs nothing of ours at install time (#233).

``scripts/check_wheel_install_hooks.py`` runs on the built wheel in the publish
workflows and in the ``base-only`` session. These tests pin what it rejects,
and that this project has no build hook for an sdist build to run.
"""

from __future__ import annotations

import importlib.util
import sys
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

_PYTHON_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _PYTHON_ROOT / "scripts" / "check_wheel_install_hooks.py"


def _load() -> ModuleType:
    name = "ddk_check_wheel_install_hooks"
    spec = importlib.util.spec_from_file_location(name, _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


hooks = _load()

_CLEAN = [
    "donkey_kit/__init__.py",
    "donkey_kit/simulator/_fixtures/anypoint/capture.json",
    "donkey_kit-0.4.0.dist-info/METADATA",
    "donkey_kit-0.4.0.dist-info/entry_points.txt",
    "donkey_kit-0.4.0.dist-info/RECORD",
]


def _wheel(tmp_path: Path, *members: str) -> Path:
    wheel = tmp_path / "donkey_kit-0.4.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for member in members:
            archive.writestr(member, "")
    return wheel


def test_a_wheel_of_the_package_and_its_metadata_is_clean(tmp_path: Path) -> None:
    assert hooks.wheel_findings(_wheel(tmp_path, *_CLEAN)) == []


@pytest.mark.parametrize(
    "member",
    [
        "donkey_kit_init.pth",
        "donkey_kit/sitecustomize.pth",
        "donkey_kit-0.4.0.data/scripts/post-install",
        "donkey_kit-0.4.0.data/data/etc/donkey.conf",
        "setup.py",
        "other_package/__init__.py",
    ],
)
def test_a_hook_or_a_file_outside_the_package_is_named(tmp_path: Path, member: str) -> None:
    findings = hooks.wheel_findings(_wheel(tmp_path, *_CLEAN, member))
    assert [f.split(":")[0] for f in findings] == [member]


def test_the_cli_exits_non_zero_on_a_finding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert hooks.main([str(_wheel(tmp_path, *_CLEAN))]) == 0
    assert hooks.main([str(_wheel(tmp_path, *_CLEAN, "x.pth"))]) == 1
    assert "x.pth" in capsys.readouterr().err


def test_this_project_has_no_build_hook() -> None:
    assert hooks.project_findings(_PYTHON_ROOT) == []


def test_a_project_with_a_build_hook_is_named(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.hatch.build.hooks.custom]\npath = "hatch_build.py"\n', encoding="utf-8"
    )
    (tmp_path / "setup.py").write_text("", encoding="utf-8")
    findings = hooks.project_findings(tmp_path)
    assert len(findings) == 2
    assert any("setup.py" in f for f in findings) and any("hooks" in f for f in findings)
