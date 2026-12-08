"""``scripts/release_scope.py``: is a develop -> main promotion docs-only? (#2128).

A promotion whose whole diff is docs or video changes nothing a consumer
installs, so it skips the TestPyPI publish and the acceptance run. Anything
else, and any doubt, is ``full``.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "release_scope.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ddk_release_scope", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


scope = _load()


@pytest.mark.parametrize(
    "path",
    [
        "website/content/quickstart.mdx",
        "website/public/videos.json",
        "website/package.json",
        "docs/releasing.md",
        "docs/adr/0001-frozen-dataclasses.md",
        "README.md",
        "CONTRIBUTING.md",
    ],
)
def test_docs_and_video_paths_are_docs_only(path: str) -> None:
    assert scope.classify([path]) == "docs-only"


@pytest.mark.parametrize(
    "path",
    [
        "python/src/donkey_kit/core/errors.py",
        "python/README.md",
        ".github/workflows/ci.yml",
        "LICENSE",
        "pyproject.toml",
    ],
)
def test_anything_else_is_full(path: str) -> None:
    assert scope.classify([path]) == "full"


def test_one_code_path_makes_a_mixed_diff_full() -> None:
    paths = ["website/content/a.mdx", "python/src/donkey_kit/a.py", "docs/releasing.md"]
    assert scope.classify(paths) == "full"


def test_an_empty_diff_is_full() -> None:
    assert scope.classify([]) == "full"


@pytest.mark.parametrize("path", ["docs-old/x.md", "websites/a.mdx", "website.md/x", "docs"])
def test_lookalike_prefixes_are_full(path: str) -> None:
    assert scope.classify([path]) == "full"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _repo_with_branches(tmp_path: Path) -> Path:
    """A repo whose ``main`` holds a Python module and a doc, with ``develop`` on top."""
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "python").mkdir()
    (tmp_path / "python" / "mod.py").write_text("x = 1\n" * 20)
    (tmp_path / "website").mkdir()
    (tmp_path / "website" / "page.mdx").write_text("hello\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "checkout", "-q", "-b", "develop")
    return tmp_path


def test_main_prints_docs_only_for_a_website_commit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo_with_branches(tmp_path)
    (repo / "website" / "page.mdx").write_text("hello again\n")
    _git(repo, "commit", "-q", "-am", "docs")
    assert scope.main(["--base", "main", "--head", "develop", "--repo", str(repo)]) == 0
    assert capsys.readouterr().out == "docs-only\n"


def test_main_prints_full_when_a_python_file_moves_into_website(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo_with_branches(tmp_path)
    _git(repo, "mv", "python/mod.py", "website/mod.py")
    _git(repo, "commit", "-q", "-m", "move")
    assert scope.main(["--base", "main", "--head", "develop", "--repo", str(repo)]) == 0
    assert capsys.readouterr().out == "full\n"


def test_main_prints_full_and_warns_on_an_unknown_ref(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _repo_with_branches(tmp_path)
    assert scope.main(["--base", "main", "--head", "no-such-ref", "--repo", str(repo)]) == 0
    captured = capsys.readouterr()
    assert captured.out == "full\n"
    assert captured.err.strip()


def test_main_warns_on_an_empty_diff(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _repo_with_branches(tmp_path)  # develop has no commit beyond main
    assert scope.main(["--base", "main", "--head", "develop", "--repo", str(repo)]) == 0
    captured = capsys.readouterr()
    assert captured.out == "full\n"
    assert "empty" in captured.err


def test_main_prints_full_when_git_output_is_not_utf8(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def undecodable(base: str, head: str, repo: str) -> list[str]:
        raise UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "invalid continuation byte")

    monkeypatch.setattr(scope, "changed_paths", undecodable)
    assert scope.main(["--base", "main", "--head", "develop"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "full\n"
    assert captured.err.strip()
