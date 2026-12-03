"""``donkey init`` / ``donkey scaffold`` keep ``.donkey-kit.local.toml`` out of git (#1990).

The generated project file tells users to keep secrets in the gitignored local
overlay, so the commands that write it also make sure git ignores it: an entry
is appended to the ``.gitignore`` beside the file, idempotently and without
touching existing lines. Needs only the ``dev`` group and a ``git`` binary.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from donkey_kit.cli import _files, app

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs the git binary")

runner = CliRunner()
ENTRY = "/.donkey-kit.local.toml"


@pytest.fixture
def project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _git_init(path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(path)], check=True, capture_output=True)


def _ignored(path: Path) -> bool:
    argv = ["git", "-C", str(path), "check-ignore", "-q", "--", ".donkey-kit.local.toml"]
    return subprocess.run(argv, check=False, capture_output=True).returncode == 0


def test_init_in_a_repo_creates_the_gitignore_entry(project: Path) -> None:
    _git_init(project)

    result = runner.invoke(app, ["init"])

    assert result.exit_code == 0, result.output
    assert (project / ".gitignore").read_text() == f"{ENTRY}\n"
    assert _ignored(project)
    assert ".gitignore" in result.output


def test_init_appends_without_clobbering_an_existing_gitignore(project: Path) -> None:
    _git_init(project)
    (project / ".gitignore").write_text("node_modules/\n*.pyc")  # no trailing newline

    assert runner.invoke(app, ["init"]).exit_code == 0

    assert (project / ".gitignore").read_text() == f"node_modules/\n*.pyc\n{ENTRY}\n"


def test_init_force_rerun_does_not_duplicate_the_entry(project: Path) -> None:
    _git_init(project)

    assert runner.invoke(app, ["init"]).exit_code == 0
    assert runner.invoke(app, ["init", "--force"]).exit_code == 0

    assert (project / ".gitignore").read_text().count(".donkey-kit.local.toml") == 1


def test_init_leaves_a_rule_that_already_ignores_it_alone(project: Path) -> None:
    _git_init(project)
    (project / ".gitignore").write_text("*.local.toml\n")

    result = runner.invoke(app, ["init"])

    assert result.exit_code == 0, result.output
    assert (project / ".gitignore").read_text() == "*.local.toml\n"


def test_init_outside_a_repository_writes_no_gitignore(project: Path) -> None:
    result = runner.invoke(app, ["init"])

    assert result.exit_code == 0, result.output
    assert not (project / ".gitignore").exists()


def test_init_json_stdout_stays_one_document(project: Path) -> None:
    import json

    _git_init(project)

    result = runner.invoke(app, ["--json", "init"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["written"] is True
    assert (project / ".gitignore").exists()


def test_init_never_writes_secret_content_to_the_gitignore(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _git_init(project)
    monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_SECRET", "proxy-super-secret")

    assert runner.invoke(app, ["init"]).exit_code == 0

    assert "proxy-super-secret" not in (project / ".gitignore").read_text()


def test_a_symlinked_gitignore_is_warned_about_not_written_through(project: Path) -> None:
    _git_init(project)
    elsewhere = project / "elsewhere"
    elsewhere.write_text("keep\n")
    (project / ".gitignore").symlink_to(elsewhere)

    result = runner.invoke(app, ["init"])

    assert result.exit_code == 0, result.output  # the project file is still written
    assert elsewhere.read_text() == "keep\n"
    assert "warning" in result.output and ENTRY in result.output


def test_helper_is_quiet_when_git_is_missing(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "")

    assert _files.ensure_local_overlay_ignored(project / ".donkey-kit.toml") is None
    assert not (project / ".gitignore").exists()


def test_scaffold_in_a_repo_also_ignores_the_overlay(project: Path) -> None:
    _git_init(project)
    (project / "gov.py").write_text(
        "from donkey_kit import Donkey\n\ndonkey = Donkey.from_env()\n", encoding="utf-8"
    )
    (project / "main.py").write_text(
        "from gov import donkey\n\n\n"
        '@donkey.tool(server="sku-manager")\n'
        "def lookup_sku(sku: str) -> dict:\n"
        '    """Look up a SKU price and stock level by its code."""\n',
        encoding="utf-8",
    )

    result = runner.invoke(app, ["scaffold", str(project)])

    assert (project / ".donkey-kit.toml").exists(), result.output
    assert _ignored(project), result.output
