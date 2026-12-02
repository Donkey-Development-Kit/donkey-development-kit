"""The lock-refresh classifier approves only patch bumps (#1925, ADR 0029).

A bot arms auto-merge on the lock-refresh PR only when
``scripts/classify_lock_refresh.py`` approves its commit. Approving too much
merges a major with nobody reading it, so every way out is tested here.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

_PYTHON_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_PYTHON_ROOT / "scripts"))

import classify_lock_refresh as clr  # noqa: E402

_LOCK = "python/constraints/test-py3.11.txt"
_HEADER = "# GENERATED FILE — do not edit by hand.\n#\n"


def _file(*pins: str) -> str:
    return _HEADER + "".join(f"{pin}\n" for pin in pins)


def _one(old: str, new: str, path: str = _LOCK) -> clr.Verdict:
    return clr.classify([path], {path: _file(old)}, {path: _file(new)})


@pytest.mark.parametrize(
    ("old", "new"),
    [("1.2.3", "1.2.4"), ("1.2.9", "1.2.10"), ("0.13.10", "0.13.12"), ("2.0.0", "2.0.1")],
)
def test_a_patch_bump_is_eligible(old: str, new: str) -> None:
    verdict = _one(f"httpx=={old}", f"httpx=={new}")
    assert verdict.eligible, verdict.reasons
    assert verdict.bumps == [f"httpx {old} → {new} (1 file)"]


@pytest.mark.parametrize(
    ("old", "new", "why"),
    [
        ("1.2.3", "2.0.0", "a major bump"),
        ("1.2.3", "1.3.0", "a minor bump"),
        ("0.13.10", "0.14.0", "a 0.x minor bump"),
        ("0.0.3", "0.0.4", "a 0.0.x release"),
        ("2026.10.5", "2026.10.6", "a calendar version"),
        ("2025.11.20", "2026.1.4", "a calendar version"),
        ("1.2.4", "1.2.3", "a downgrade"),
        ("1.2.3", "1.2.4rc1", "not a plain X.Y.Z release"),
        ("1.2.3", "1.2.3.post1", "not a plain X.Y.Z release"),
        ("1.2", "1.3", "not a plain X.Y.Z release"),
        ("1.2.3", "1.2.4+local", "not a plain X.Y.Z release"),
    ],
)
def test_anything_but_a_patch_bump_is_not_eligible(old: str, new: str, why: str) -> None:
    verdict = _one(f"pkg=={old}", f"pkg=={new}")
    assert not verdict.eligible
    assert len(verdict.reasons) == 1
    assert why in verdict.reasons[0]


def test_one_minor_among_patches_makes_the_whole_refresh_ineligible() -> None:
    old = _file("a==1.0.0", "b==1.0.0", "c==1.0.0")
    new = _file("a==1.0.1", "b==1.1.0", "c==1.0.2")
    verdict = clr.classify([_LOCK], {_LOCK: old}, {_LOCK: new})
    assert not verdict.eligible
    assert verdict.reasons == ["b 1.0.0 → 1.1.0 (1 file): a minor bump"]
    assert len(verdict.bumps) == 3


def test_an_added_or_removed_package_is_not_eligible() -> None:
    verdict = clr.classify(
        [_LOCK], {_LOCK: _file("a==1.0.0", "gone==1.0.0")}, {_LOCK: _file("a==1.0.1", "new==1.0.0")}
    )
    assert not verdict.eligible
    assert verdict.reasons == [
        f"gone was removed from `{_LOCK}`",
        f"new 1.0.0 was added to `{_LOCK}`",
    ]


def test_a_new_or_deleted_constraints_file_is_not_eligible() -> None:
    added = clr.classify([_LOCK], {_LOCK: None}, {_LOCK: _file("a==1.0.0")})
    removed = clr.classify([_LOCK], {_LOCK: _file("a==1.0.0")}, {_LOCK: None})
    assert added.reasons == [f"`{_LOCK}` was added"]
    assert removed.reasons == [f"`{_LOCK}` was removed"]


@pytest.mark.parametrize("path", sorted(clr.RELEASE_TOOLCHAIN))
def test_the_release_toolchain_lock_is_never_eligible(path: str) -> None:
    verdict = _one("uv==0.13.10", "uv==0.13.11", path=path)
    assert not verdict.eligible
    assert "release toolchain" in verdict.reasons[0]


def test_the_toolchain_files_exist_so_the_guard_is_not_stale() -> None:
    for path in clr.RELEASE_TOOLCHAIN:
        assert (_PYTHON_ROOT.parent / path).is_file(), path


@pytest.mark.parametrize(
    "path",
    [
        "python/README.md",
        "README.md",
        "ARCHITECTURE.md",
        ".pre-commit-config.yaml",
        "docs/frameworks/openai.md",
        "website/content/frameworks/openai.mdx",
        "website/public/llms.txt",
    ],
)
def test_the_files_the_workflow_regenerates_ride_along(path: str) -> None:
    verdict = clr.classify([_LOCK, path], {_LOCK: _file("a==1.0.0")}, {_LOCK: _file("a==1.0.1")})
    assert verdict.eligible, verdict.reasons


@pytest.mark.parametrize(
    "path", ["python/pyproject.toml", "python/src/donkey_kit/__init__.py", ".github/x.yml"]
)
def test_a_file_the_workflow_does_not_write_is_not_eligible(path: str) -> None:
    verdict = clr.classify([_LOCK, path], {_LOCK: _file("a==1.0.0")}, {_LOCK: _file("a==1.0.1")})
    assert verdict.reasons == [f"`{path}` is not a file the lock refresh writes"]


def test_the_derived_paths_match_what_the_workflow_adds() -> None:
    # lock-refresh.yml's `git add`, run from python/, is the source of truth.
    workflow = _PYTHON_ROOT.parent / ".github" / "workflows" / "lock-refresh.yml"
    if not workflow.is_file():
        pytest.skip("not a repo checkout")
    add = next(
        line.split("git add", 1)[1].split()
        for line in workflow.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("git add ")
    )
    from_root = {p[3:] if p.startswith("../") else f"python/{p}" for p in add}
    expected = (
        {"python/constraints"} | set(clr.DERIVED_FILES) | {d.rstrip("/") for d in clr.DERIVED_DIRS}
    )
    assert from_root == expected


def test_no_moved_pin_is_not_eligible() -> None:
    header_only = clr.classify(
        [_LOCK], {_LOCK: _file("a==1.0.0")}, {_LOCK: "# x\n" + _file("a==1.0.0")}
    )
    docs_only = clr.classify(["docs/x.md"], {}, {})
    assert header_only.reasons == ["no pin moved"]
    assert docs_only.reasons == ["no pin moved"]


def test_an_unparseable_line_is_not_eligible() -> None:
    verdict = clr.classify([_LOCK], {_LOCK: _file("a==1.0.0")}, {_LOCK: _file("a>=1.0.1")})
    assert not verdict.eligible
    assert "not a `name==version` pin" in verdict.reasons[0]


def test_a_pin_repeated_across_files_is_one_line_with_a_count() -> None:
    other = "python/constraints/test-py3.12.txt"
    verdict = clr.classify(
        [_LOCK, other],
        {_LOCK: _file("a==1.0.0"), other: _file("A==1.0.0")},
        {_LOCK: _file("a==1.1.0"), other: _file("A==1.1.0")},
    )
    assert verdict.reasons == ["a 1.0.0 → 1.1.0 (2 files): a minor bump"]


def test_render_lists_each_reason() -> None:
    text = clr.render(_one("a==1.0.0", "a==2.0.0"))
    assert text.startswith("**Auto-merge: not eligible.**")
    assert "- a 1.0.0 → 2.0.0 (1 file): a major bump" in text
    assert clr.render(_one("a==1.0.0", "a==1.0.1")).startswith("**Auto-merge: eligible.**")


def _commit(repo: Path, files: dict[str, str], message: str) -> None:
    for rel, text in files.items():
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message],
        cwd=repo,
        check=True,
    )


def test_the_cli_reads_the_commit_from_git_and_exits_by_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    _commit(tmp_path, {_LOCK: _file("a==1.0.0"), "docs/x.md": "a\n"}, "base")
    _commit(tmp_path, {_LOCK: _file("a==1.0.1"), "docs/x.md": "b\n"}, "patch")
    # The workflow runs it from python/: paths still resolve from the root.
    monkeypatch.chdir(tmp_path / "python")
    assert clr.main([]) == 0
    assert "eligible" in capsys.readouterr().out

    _commit(tmp_path, {_LOCK: _file("a==2.0.0")}, "major")
    assert clr.main(["--base", "HEAD~1", "--head", "HEAD"]) == 1
    assert "a major bump" in capsys.readouterr().out
    assert clr.main(["--base", "no-such-rev"]) == 2


# --- the auto lane's minor rule (ADR 0031, #1941) ------------------------------------


def _minors(old: str, new: str) -> clr.Verdict:
    return clr.classify([_LOCK], {_LOCK: _file(old)}, {_LOCK: _file(new)}, allow_minor=True)


@pytest.mark.parametrize(
    ("old", "new"), [("1.2.3", "1.3.0"), ("1.2.3", "1.9.7"), ("2.0.0", "2.1.0"), ("1.2.3", "1.2.4")]
)
def test_allow_minor_approves_a_stable_minor_and_a_patch(old: str, new: str) -> None:
    verdict = _minors(f"pkg=={old}", f"pkg=={new}")
    assert verdict.eligible, verdict.reasons


@pytest.mark.parametrize(
    ("old", "new", "why"),
    [
        ("1.2.3", "2.0.0", "a major bump"),
        ("1.2.3", "2.1.0", "a major bump"),
        ("0.13.10", "0.14.0", "a 0.x minor bump"),
        ("0.0.3", "0.1.0", "a 0.0.x release"),
        ("2026.10.5", "2026.11.1", "a calendar version"),
        ("1.3.0", "1.2.9", "a downgrade"),
        ("1.2.3", "1.3.0rc1", "not a plain X.Y.Z release"),
        ("1.2", "1.3", "not a plain X.Y.Z release"),
    ],
)
def test_allow_minor_still_refuses_everything_else(old: str, new: str, why: str) -> None:
    verdict = _minors(f"pkg=={old}", f"pkg=={new}")
    assert not verdict.eligible
    assert why in verdict.reasons[0]


def test_a_minor_is_refused_unless_the_auto_lane_asks_for_it() -> None:
    assert not _one("pkg==1.2.3", "pkg==1.3.0").eligible
    assert _minors("pkg==1.2.3", "pkg==1.3.0").eligible


def test_allow_minor_keeps_the_structural_refusals() -> None:
    added = clr.classify(
        [_LOCK],
        {_LOCK: _file("a==1.0.0")},
        {_LOCK: _file("a==1.1.0", "new==1.0.0")},
        allow_minor=True,
    )
    toolchain = path = "python/constraints/release-py3.11.txt"
    released = clr.classify(
        [path], {path: _file("uv==1.0.0")}, {path: _file("uv==1.1.0")}, allow_minor=True
    )
    assert not added.eligible
    assert not released.eligible and "release toolchain" in released.reasons[0]
    assert toolchain == path


def test_bump_kind_names_what_the_auto_lane_may_take() -> None:
    assert clr.bump_kind("1.2.3", "1.2.4") == "patch"
    assert clr.bump_kind("1.2.3", "1.3.0") == "minor"
    assert clr.bump_kind("0.1.3", "0.2.0") is None
    assert clr.bump_kind("1.2.3", "2.0.0") is None
    assert clr.bump_kind("1.2.3", "1.2.3") is None


def test_the_verdict_text_names_the_lane_s_rule() -> None:
    patch_only = clr.render(_one("a==1.0.0", "a==1.0.1"))
    with_minor = clr.render(_minors("a==1.0.0", "a==1.1.0"), allow_minor=True)
    assert "a patch bump" in patch_only
    assert "a patch or a minor bump" in with_minor
