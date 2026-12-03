"""The lock-refresh publish job applies only a lock-shaped patch (#1979).

``lock-refresh.yml`` resolves and runs the new lock in a job with no secret,
and hands the result to the job that holds the write token as a patch.
``scripts/apply_lock_refresh.py`` is the only reader of that patch there, so
every way a patch could reach beyond the constraints files and the pages
regenerated from them is refused here, before anything is applied.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_PYTHON_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_PYTHON_ROOT / "scripts"))

import apply_lock_refresh as alr  # noqa: E402

_LOCK = "python/constraints/test-py3.11.txt"
_PAGE = "docs/framework-support.md"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    for rel, text in {
        _LOCK: "# GENERATED\na==1.0.0\n",
        _PAGE: "| a | 1.0.0 |\n",
        "python/src/pkg.py": "x = 1\n",
        ".pre-commit-config.yaml": "repos: []\n",
    }.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    return root


def _patch(repo: Path, tmp_path: Path, edit: dict[str, str | None]) -> Path:
    """The staged diff of ``edit`` (None deletes), written outside the repo; the repo is reset."""
    for rel, text in edit.items():
        target = repo / rel
        if text is None:
            target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    patch = tmp_path / "lock-refresh.patch"
    patch.write_text(_git(repo, "diff", "--cached", "--binary", "--no-renames"), encoding="utf-8")
    _git(repo, "reset", "-q", "--hard")
    _git(repo, "clean", "-qfd")
    return patch


def _run(repo: Path, patch: Path, monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.chdir(repo / "python")
    return alr.main([str(patch)])


def test_a_lock_and_page_patch_is_applied_and_staged(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch = _patch(repo, tmp_path, {_LOCK: "# GENERATED\na==1.0.1\n", _PAGE: "| a | 1.0.1 |\n"})
    assert _run(repo, patch, monkeypatch) == 0
    assert (repo / _LOCK).read_text(encoding="utf-8").endswith("a==1.0.1\n")
    staged = _git(repo, "diff", "--cached", "--name-only").split()
    assert sorted(staged) == sorted([_LOCK, _PAGE])


def test_an_empty_patch_applies_nothing(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch = tmp_path / "empty.patch"
    patch.write_text("", encoding="utf-8")
    assert _run(repo, patch, monkeypatch) == 0
    assert _git(repo, "status", "--porcelain") == ""


@pytest.mark.parametrize(
    "path",
    [
        "python/src/pkg.py",
        "python/pyproject.toml",
        ".github/workflows/ci.yml",
        "python/constraints/nested/x.txt",
        "python/constraints/x.sh",
        "website/public/index.html",
        "website/content/_meta.js",
        "website/public/CNAME",
    ],
)
def test_a_patch_outside_the_lock_and_its_pages_is_refused_unapplied(
    path: str,
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    patch = _patch(repo, tmp_path, {_LOCK: "# GENERATED\na==1.0.1\n", path: "y = 2\n"})
    assert _run(repo, patch, monkeypatch) == 1
    assert f"`{path}`" in capsys.readouterr().out
    assert _git(repo, "status", "--porcelain") == "", "nothing may be applied on a refusal"


def test_an_executable_or_symlinked_file_is_refused(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / _PAGE).chmod(0o755)
    _git(repo, "add", "-A")
    patch = tmp_path / "mode.patch"
    patch.write_text(_git(repo, "diff", "--cached"), encoding="utf-8")
    _git(repo, "reset", "-q", "--hard")
    assert _run(repo, patch, monkeypatch) == 1
    assert "other than text edits" in capsys.readouterr().out

    (repo / "docs" / "link.md").symlink_to("/etc/passwd")
    _git(repo, "add", "-A")
    patch.write_text(_git(repo, "diff", "--cached"), encoding="utf-8")
    _git(repo, "reset", "-q", "--hard")
    assert _run(repo, patch, monkeypatch) == 1
    assert "other than text edits" in capsys.readouterr().out


def test_a_binary_change_is_refused(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    patch = _patch(repo, tmp_path, {"docs/blob.txt": "\x00\x01binary"})
    assert _run(repo, patch, monkeypatch) == 1
    assert "binary change" in capsys.readouterr().out


def test_a_lock_that_no_longer_parses_is_refused(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    hostile = "# GENERATED\na==1.0.1\n--index-url https://example.test/simple\n"
    patch = _patch(repo, tmp_path, {_LOCK: hostile})
    assert _run(repo, patch, monkeypatch) == 1
    assert "not a `name==version` pin" in capsys.readouterr().out


def test_an_oversized_patch_is_refused_before_git_reads_it(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch = tmp_path / "big.patch"
    patch.write_bytes(b"x" * (alr.MAX_PATCH_BYTES + 1))
    assert _run(repo, patch, monkeypatch) == 1


def test_a_malformed_patch_is_a_git_error(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch = tmp_path / "bad.patch"
    patch.write_text("diff --git a/x b/x\n@@ nonsense\n", encoding="utf-8")
    assert _run(repo, patch, monkeypatch) == 2


@pytest.mark.parametrize(
    ("path", "ok"),
    [
        ("python/constraints/test-py3.11.txt", True),
        (".pre-commit-config.yaml", True),
        ("README.md", True),
        ("python/README.md", True),
        ("website/public/llms-full.txt", True),
        ("website/content/frameworks/openai.mdx", True),
        ("docs/../python/src/pkg.py", False),
        ("/etc/passwd", False),
        ("docs\\x.md", False),
        ("docs/x.png", False),
    ],
)
def test_path_problem_admits_only_the_refresh_s_own_files(path: str, ok: bool) -> None:
    assert (alr.path_problem(path) is None) is ok
