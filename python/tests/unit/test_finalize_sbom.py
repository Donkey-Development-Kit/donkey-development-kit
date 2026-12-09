"""``scripts/finalize_sbom.py`` stamps a release's version on its SBOM and checks it (#2092).

``cyclonedx-py`` leaves the root component without a version because ``pyproject.toml``
declares it dynamic. The script reads the version from the built wheel's own metadata,
and refuses an SBOM that describes the wrong project, no dependencies, no author or no
lifecycle phase (#2167). The schema
check runs in the release workflows, where ``cyclonedx-bom`` is installed from the
release lock; here only the logic that needs no third-party package is exercised.

Framework-free: it builds a tiny wheel in ``tmp_path``.
"""

from __future__ import annotations

import importlib.util
import sys
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "finalize_sbom.py"


def _load() -> ModuleType:
    name = "ddk_finalize_sbom"
    spec = importlib.util.spec_from_file_location(name, _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sbom = _load()

_AUTHORS = [{"name": "Donkey Development Kit maintainers"}]


def _wheel(tmp_path: Path, version: str = "1.2.3") -> Path:
    path = tmp_path / f"donkey_kit-{version}-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            f"donkey_kit-{version}.dist-info/METADATA",
            f"Metadata-Version: 2.4\nName: donkey-kit\nVersion: {version}\n",
        )
    return path


def _bom(**overrides: Any) -> dict[str, Any]:
    bom: dict[str, Any] = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "metadata": {"component": {"name": "donkey-kit", "type": "library"}},
        "components": [{"name": "httpx", "type": "library", "version": "0.28.1"}],
    }
    bom.update(overrides)
    return bom


def test_the_version_comes_from_the_wheels_metadata_not_its_filename(tmp_path: Path) -> None:
    wheel = _wheel(tmp_path, "1.2.3")
    renamed = wheel.rename(tmp_path / "donkey_kit-9.9.9-py3-none-any.whl")

    assert sbom.wheel_version(renamed) == "1.2.3"


def test_a_wheel_without_one_metadata_file_is_refused(tmp_path: Path) -> None:
    empty = tmp_path / "x.whl"
    with zipfile.ZipFile(empty, "w") as archive:
        archive.writestr("x.py", "")

    with pytest.raises(ValueError, match="expected one"):
        sbom.wheel_version(empty)


def test_stamp_sets_the_version_and_a_pypi_purl_on_the_root_component() -> None:
    bom = _bom()

    sbom.stamp(bom, "1.2.3", _AUTHORS)

    root = bom["metadata"]["component"]
    assert root["version"] == "1.2.3"
    assert root["purl"] == "pkg:pypi/donkey-kit@1.2.3"
    assert sbom.problems(bom, "1.2.3") == []


def test_an_unstamped_sbom_is_a_problem() -> None:
    assert any("version is None" in p for p in sbom.problems(_bom(), "1.2.3"))


def test_an_sbom_of_another_project_is_a_problem() -> None:
    bom = _bom(metadata={"component": {"name": "other", "version": "1.2.3"}})

    assert any("'other'" in p for p in sbom.problems(bom, "1.2.3"))


def test_an_sbom_without_dependency_components_is_a_problem() -> None:
    bom = _bom(components=[])
    sbom.stamp(bom, "1.2.3", _AUTHORS)

    assert any("no dependency components" in p for p in sbom.problems(bom, "1.2.3"))


def test_the_project_listed_as_its_own_dependency_is_a_problem() -> None:
    bom = _bom(components=[{"name": "donkey-kit", "type": "library", "version": "1.2.3"}])
    sbom.stamp(bom, "1.2.3", _AUTHORS)

    assert any("its own dependency" in p for p in sbom.problems(bom, "1.2.3"))


def test_stamp_names_the_authors_and_the_build_lifecycle() -> None:
    bom = _bom()

    sbom.stamp(bom, "1.2.3", _AUTHORS)

    assert bom["metadata"]["authors"] == _AUTHORS
    assert bom["metadata"]["lifecycles"] == [{"phase": "build"}]


@pytest.mark.parametrize("authors", [None, [], [{}], [{"email": "a@example.com"}]])
def test_an_sbom_without_an_author_is_a_problem(authors: Any) -> None:
    bom = _bom()
    sbom.stamp(bom, "1.2.3", _AUTHORS)
    bom["metadata"]["authors"] = authors

    assert any("metadata.authors" in p for p in sbom.problems(bom, "1.2.3"))


@pytest.mark.parametrize("lifecycles", [None, []])
def test_an_sbom_without_a_lifecycle_is_a_problem(lifecycles: Any) -> None:
    bom = _bom()
    sbom.stamp(bom, "1.2.3", _AUTHORS)
    bom["metadata"]["lifecycles"] = lifecycles

    assert any("metadata.lifecycles" in p for p in sbom.problems(bom, "1.2.3"))


def test_the_authors_come_from_pyproject(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        '[project]\nauthors = [{ name = "Ada", email = "ada@example.com" }, { name = "Org" }]\n',
        encoding="utf-8",
    )

    assert sbom.project_authors(pyproject) == [
        {"name": "Ada", "email": "ada@example.com"},
        {"name": "Org"},
    ]
    assert sbom.project_authors(sbom.PYPROJECT) == _AUTHORS


def test_a_pyproject_without_authors_is_refused(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text("[project]\nname = 'x'\n", encoding="utf-8")

    with pytest.raises(ValueError, match="names no one"):
        sbom.project_authors(pyproject)
