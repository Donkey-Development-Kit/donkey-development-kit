"""``scripts/check_adr_needed.py``: the ADR reminder from #1950.

A PR that changes an ADR-governed file (``docs/adr/README.md``) must answer the
template's "ADR needed?" question. The script reads the answer and warns; it
never fails a PR.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_adr_needed.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ddk_check_adr_needed", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the script's dataclasses look their module up
    spec.loader.exec_module(module)
    return module


adr = _load()

_ROOT: Path = adr._DEFAULT_ROOT
_needs_tree = pytest.mark.skipif(
    not (_ROOT / ".github" / "workflows").is_dir(), reason="needs the git checkout, not an sdist"
)

_NO_BOX = "- [{}] No: this PR changes none of those.\n"
_YES_BOX = "- [{}] Yes: ADR `docs/adr/NNNN-<slug>.md` is added.\n"
_NO = _NO_BOX.format("x") + _YES_BOX.format(" ")
_YES = _NO_BOX.format(" ") + _YES_BOX.format("X")
_NEITHER = _NO_BOX.format(" ") + _YES_BOX.format(" ")

_CONTRACT = '[tool.importlinter]\nroot_package = "donkey_kit"\n'
_PYPROJECT = '[project]\ndependencies = ["httpx>=0.27"]\n' + _CONTRACT


def test_parse_answer_reads_the_ticked_box() -> None:
    assert adr.parse_answer(_NO) == adr.Answer(no=True, yes=False)
    assert adr.parse_answer(_YES) == adr.Answer(no=False, yes=True)
    assert adr.parse_answer(_NEITHER) == adr.Answer(no=False, yes=False)
    assert adr.parse_answer("") == adr.Answer(no=False, yes=False)


def test_the_unedited_template_ticks_nothing() -> None:
    template = (_ROOT / ".github" / "pull_request_template.md").read_text("utf-8")
    assert adr.parse_answer(template) == adr.Answer(no=False, yes=False)


def test_a_floor_bump_is_not_a_contract_change() -> None:
    bumped = _PYPROJECT.replace("0.27", "0.28")
    assert adr.importlinter_changed(_PYPROJECT, bumped) is False


def test_a_contract_edit_is_a_contract_change() -> None:
    assert adr.importlinter_changed(_PYPROJECT, _PYPROJECT + "ignore = []\n") is True
    assert adr.importlinter_changed(_PYPROJECT, '[project]\nname = "x"\n') is True
    assert adr.importlinter_changed(None, _PYPROJECT) is True
    assert adr.importlinter_changed(None, None) is False


def test_triggers_name_each_governed_file_the_pr_changes() -> None:
    changed = ["ARCHITECTURE.md", "python/src/donkey_kit/donkey.py", ".github/renovate.json5"]
    assert adr.triggers(changed, contracts_changed=False) == [
        "ARCHITECTURE.md",
        ".github/renovate.json5",
    ]
    assert adr.triggers(["README.md"], contracts_changed=False) == []
    assert adr.triggers(["README.md"], contracts_changed=True) == [
        "python/pyproject.toml [tool.importlinter]"
    ]


@pytest.mark.parametrize("body", [_NO, _YES, _NEITHER, ""])
def test_a_pr_with_no_governed_file_is_never_reminded(body: str) -> None:
    assert adr.problem([], ["python/src/donkey_kit/donkey.py"], body) is None


def test_no_ticked_on_a_governed_file_is_reminded() -> None:
    why = adr.problem(["ARCHITECTURE.md"], ["ARCHITECTURE.md"], _NO)
    assert why == "'No' is ticked"


def test_nothing_ticked_on_a_governed_file_is_reminded() -> None:
    assert "neither" in (adr.problem(["ARCHITECTURE.md"], ["ARCHITECTURE.md"], _NEITHER) or "")
    assert "neither" in (adr.problem(["ARCHITECTURE.md"], ["ARCHITECTURE.md"], "") or "")


def test_yes_with_an_adr_in_the_diff_is_fine() -> None:
    changed = ["ARCHITECTURE.md", "docs/adr/0032-new-rule.md"]
    assert adr.problem(["ARCHITECTURE.md"], changed, _YES) is None


@pytest.mark.parametrize("mention", ["See docs/adr/0006-api-tiers-and-deprecation.md", "ADR 0027"])
def test_yes_naming_an_existing_adr_is_fine(mention: str) -> None:
    body = f"{_YES}\n{mention}\n"
    assert adr.problem(["ARCHITECTURE.md"], ["ARCHITECTURE.md"], body) is None


def test_yes_without_any_adr_is_reminded() -> None:
    why = adr.problem(["ARCHITECTURE.md"], ["ARCHITECTURE.md", "docs/adr/README.md"], _YES)
    assert why is not None and "no docs/adr/NNNN" in why


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def _repo(tmp_path: Path, head_pyproject: str, *, extra: str = "") -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "python").mkdir()
    (tmp_path / "python" / "pyproject.toml").write_text(_PYPROJECT)
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "base")
    _git(tmp_path, "checkout", "-qb", "feature")
    (tmp_path / "python" / "pyproject.toml").write_text(head_pyproject)
    if extra:
        (tmp_path / extra).write_text("changed\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "change")
    return tmp_path


def _run(root: Path, body: str, *extra: str) -> int:
    body_file = root / "body.md"
    body_file.write_text(body, encoding="utf-8")
    return int(
        adr.main(["--root", str(root), "--base", "main", "--body-file", str(body_file), *extra])
    )


def test_main_ignores_a_floor_bump(tmp_path: Path) -> None:
    root = _repo(tmp_path, _PYPROJECT.replace("0.27", "0.28"))
    assert _run(root, _NO, "--strict") == 0


def test_main_warns_on_a_contract_change_but_passes_unless_strict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    root = _repo(tmp_path, _PYPROJECT + "ignore = []\n")
    assert _run(root, _NO) == 0
    assert "adr-needed: python/pyproject.toml [tool.importlinter] changed" in (
        capsys.readouterr().err
    )
    assert _run(root, _NO, "--strict") == 1


def test_main_is_satisfied_by_yes_and_an_adr_in_the_diff(tmp_path: Path) -> None:
    root = _repo(tmp_path, _PYPROJECT + "ignore = []\n")
    (root / "docs" / "adr").mkdir(parents=True)
    (root / "docs" / "adr" / "0032-new-rule.md").write_text("# 32\n")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "adr")
    assert _run(root, _YES, "--strict") == 0


def test_main_annotates_and_summarises_under_actions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    repo = tmp_path / "repo"
    repo.mkdir()
    root = _repo(repo, _PYPROJECT, extra="ARCHITECTURE.md")
    assert _run(root, _NEITHER) == 0
    out = capsys.readouterr().out
    assert out.startswith("::warning file=ARCHITECTURE.md,title=adr-needed::")
    assert "`ARCHITECTURE.md`" in summary.read_text(encoding="utf-8")


def test_main_reads_the_body_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PR_BODY", _NO)
    root = _repo(tmp_path, _PYPROJECT + "ignore = []\n")
    assert adr.main(["--root", str(root), "--base", "main", "--strict"]) == 1
    monkeypatch.setenv("PR_BODY", _YES + "\nADR 0006\n")
    assert adr.main(["--root", str(root), "--base", "main", "--strict"]) == 0


def _workflow() -> str:
    return (_ROOT / ".github" / "workflows" / "adr-reminder.yml").read_text("utf-8")


@_needs_tree
def test_workflow_paths_cover_every_governed_file() -> None:
    # A governed file the workflow's `paths:` filter leaves out could never fire.
    text = _workflow()
    uncovered = [p for p in (*adr.POLICY_FILES, "python/pyproject.toml") if f"- {p}\n" not in text]
    assert uncovered == []


@_needs_tree
def test_the_policy_files_exist() -> None:
    assert [p for p in adr.POLICY_FILES if not (_ROOT / p).is_file()] == []


@_needs_tree
def test_workflow_is_advisory_and_passes_the_body_through_the_environment() -> None:
    text = _workflow()
    assert "permissions: {}" in text
    assert "contents: read" in text
    assert "PR_BODY: ${{ github.event.pull_request.body }}" in text
    # The body is attacker-controlled text: it never appears in a `run:` line.
    assert "${{ github.event.pull_request.body }}" not in text.split("run:")[-1]
    assert "pull_request_target" not in yaml.safe_load(text).get(True, {})  # `on:` parses as True
    assert "--strict" not in text
    ci = (_ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    assert "adr-reminder" not in ci  # a reminder, not a gate: not in `ci-ok`
