"""``scripts/check_video_sync.py``: code a gallery video shows needs a new video first.

A PR that changes a code surface whose docs page carries a published video
fails until the video's entry in ``website/public/videos.json`` changes too
(what the video-making skill's ``gallery/publish.sh`` writes on a re-publish).
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load() -> ModuleType:
    sys.path.insert(0, str(_SCRIPTS))  # the script imports check_docs_sync beside it
    try:
        spec = importlib.util.spec_from_file_location(
            "ddk_check_video_sync", _SCRIPTS / "check_video_sync.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module  # the script's dataclasses look their module up
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(_SCRIPTS))
    return module


video = _load()

_ROOT = video._DEFAULT_ROOT
_needs_tree = pytest.mark.skipif(
    not (_ROOT / "website" / "data" / "videos.json").is_file(),
    reason="needs the git checkout, not an sdist",
)

_SRC = "python/src/donkey_kit/"
_MAP = {
    "ddk-quickstart": {"title": "Quickstart", "page": "/quickstart"},
    "ddk-native-objects": {"title": "Native objects", "page": "/frameworks/langgraph"},
    "ddk-coming": {"title": "Not recorded yet", "page": "/cli/ship"},
    "ddk-intro": {"title": "Why", "page": "/"},
}
_OLD = {"ddk-quickstart": {"dur": 100.0, "mb": 2.0}, "ddk-native-objects": {"dur": 90.0, "mb": 1.0}}


@pytest.mark.parametrize(
    ("page", "route"),
    [
        ("website/content/quickstart.mdx", "/quickstart"),
        ("frameworks/routing.mdx", "/frameworks/routing"),
        ("reference/configuration/index.mdx", "/reference/configuration"),
        ("index.mdx", "/"),
        ("reindex.mdx", "/reindex"),
    ],
)
def test_route_of_a_content_path(page: str, route: str) -> None:
    assert video.route_of(page) == route


def test_code_change_without_a_new_video_blocks() -> None:
    (stale,) = video.stale_videos([f"{_SRC}llm/client.py"], _MAP, _OLD, _OLD)
    assert stale.video == "ddk-quickstart"
    assert stale.changed == (f"{_SRC}llm/client.py",)


def test_a_changed_manifest_entry_lets_the_code_through() -> None:
    new = {**_OLD, "ddk-quickstart": {"dur": 104.5, "mb": 2.1}}
    assert video.stale_videos([f"{_SRC}llm/client.py"], _MAP, _OLD, new) == []


def test_only_the_videos_on_the_changed_pages_block() -> None:
    found = video.stale_videos([f"{_SRC}integrations/langgraph.py"], _MAP, _OLD, _OLD)
    assert [s.video for s in found] == ["ddk-native-objects"]


def test_one_new_video_does_not_clear_another() -> None:
    changed = [f"{_SRC}llm/client.py", f"{_SRC}integrations/langgraph.py"]
    new = {**_OLD, "ddk-quickstart": {"dur": 104.5, "mb": 2.1}}
    found = video.stale_videos(changed, _MAP, _OLD, new)
    assert [s.video for s in found] == ["ddk-native-objects"]


def test_an_unpublished_video_never_blocks() -> None:
    assert video.stale_videos([f"{_SRC}cli/ship.py"], _MAP, _OLD, _OLD) == []


def test_docs_tests_and_ledger_changes_are_not_code() -> None:
    changed = [
        "website/content/quickstart.mdx",
        "python/tests/unit/test_x.py",
        "docs/verified-apis.md",
        "README.md",
    ]
    assert video.stale_videos(changed, _MAP, _OLD, _OLD) == []


@_needs_tree
@pytest.mark.parametrize(
    ("video_id", "code"),
    [
        ("ddk-quickstart", "llm/client.py"),
        ("ddk-init-doctor", "cli/init.py"),
        ("ddk-native-objects", "integrations/langgraph.py"),
        ("ddk-routing-fallback", "core/lastcall.py"),
        ("ddk-site-tour", "llm/catalog.py"),
    ],
)
def test_the_real_gallery_videos_are_guarded(video_id: str, code: str) -> None:
    real = json.loads((_ROOT / "website" / "data" / "videos.json").read_text("utf-8"))
    published = {video_id: {"dur": 1.0, "mb": 1.0}}
    found = video.stale_videos([f"{_SRC}{code}"], real, published, published)
    assert video_id in [s.video for s in found]


@_needs_tree
@pytest.mark.parametrize(
    "code",
    [
        "cli/new.py",
        "cli/_starter.py",
        "cli/__init__.py",
        "cli/_templates/agent/langgraph/agent.py",
    ],
)
def test_donkey_new_does_not_stale_videos_that_cannot_show_it(code: str) -> None:
    """``donkey new`` (#2184) is not in the init/doctor or scan/scaffold videos."""
    real = json.loads((_ROOT / "website" / "data" / "videos.json").read_text("utf-8"))
    published = {v: {"dur": 1.0, "mb": 1.0} for v in ("ddk-init-doctor", "ddk-scan-scaffold")}
    assert video.stale_videos([f"{_SRC}{code}"], real, published, published) == []


@_needs_tree
@pytest.mark.parametrize(
    "code",
    [
        "cli/_templates/agent/anthropic/agent.py",
        "cli/_templates/agent/adk/README.md",
        "cli/_templates/mcp/server.py",
        "cli/new.py",
        "cli/_starter.py",
        "cli/__init__.py",
    ],
)
def test_another_starter_does_not_stale_the_new_agent_video(code: str) -> None:
    """The published video shows the LangGraph starter only (#2231).

    The shared command and renderer are not listed: a new starter kind (``mcp``)
    adds code paths to them without changing what ``new agent`` writes (#2239).
    """
    real = json.loads((_ROOT / "website" / "data" / "videos.json").read_text("utf-8"))
    published = {"ddk-new-agent": {"dur": 1.0, "mb": 1.0}}
    assert video.stale_videos([f"{_SRC}{code}"], real, published, published) == []


@_needs_tree
@pytest.mark.parametrize(
    "code",
    [
        "cli/_templates/agent/langgraph/agent.py",
        "cli/_templates/agent/langgraph/README.md",
    ],
)
def test_what_the_new_agent_video_shows_still_stales_it(code: str) -> None:
    real = json.loads((_ROOT / "website" / "data" / "videos.json").read_text("utf-8"))
    published = {"ddk-new-agent": {"dur": 1.0, "mb": 1.0}}
    found = video.stale_videos([f"{_SRC}{code}"], real, published, published)
    assert [s.video for s in found] == ["ddk-new-agent"]


@_needs_tree
def test_doctor_project_checks_do_not_stale_the_init_doctor_or_scan_videos() -> None:
    """Waiver for #2196: the checks run only inside a generated project.

    The ``donkey init`` and scan demos never enter one, so their output is
    unchanged. A later change to what ``donkey doctor`` prints for the init demo
    needs a hand-made decision: re-record, or list ``cli/doctor.py`` again.
    """
    real = json.loads((_ROOT / "website" / "data" / "videos.json").read_text("utf-8"))
    published = {v: {"dur": 1.0, "mb": 1.0} for v in ("ddk-init-doctor", "ddk-scan-scaffold")}
    assert video.stale_videos([f"{_SRC}cli/doctor.py"], real, published, published) == []


def test_a_code_list_narrows_a_video_to_the_code_it_shows() -> None:
    narrowed = {"ddk-x": {"title": "X", "page": "/cli/new", "code": ["cli/new.py"]}}
    published = {"ddk-x": {"dur": 1.0, "mb": 1.0}}
    other = f"{_SRC}cli/_templates/agent/adk/agent.py"
    assert video.stale_videos([other], narrowed, published, published) == []
    (stale,) = video.stale_videos([f"{_SRC}cli/new.py", other], narrowed, published, published)
    assert stale.changed == (f"{_SRC}cli/new.py",)


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


def _write(root: Path, path: str, text: str) -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "develop")
    _write(tmp_path, "website/data/videos.json", json.dumps(_MAP))
    _write(tmp_path, "website/public/videos.json", json.dumps({"videos": _OLD}))
    _write(tmp_path, f"{_SRC}llm/client.py", "x = 1\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "checkout", "-q", "-b", "pr")
    _write(tmp_path, f"{_SRC}llm/client.py", "x = 2\n")
    return tmp_path


def test_main_fails_a_pr_with_code_but_no_new_video(
    repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    _git(repo, "commit", "-qam", "code only")
    assert video.main(["--root", str(repo), "--base", "develop"]) == 1
    assert "video-sync: ddk-quickstart (Quickstart)" in capsys.readouterr().err


def test_main_passes_once_the_video_is_republished(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    new = {**_OLD, "ddk-quickstart": {"dur": 104.5, "mb": 2.1}}
    _write(repo, "website/public/videos.json", json.dumps({"videos": new}))
    _git(repo, "commit", "-qam", "code and video")
    assert video.main(["--root", str(repo), "--base", "develop"]) == 0
    assert "no published video is made stale" in capsys.readouterr().out


def test_a_pr_behind_develop_is_judged_against_the_manifest_it_branched_from(
    repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """develop republished the video after the branch point. The PR still has not, so
    it must block: its baseline is the merge base, not develop's tip (#2259)."""
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    _git(repo, "commit", "-qam", "code only")
    _git(repo, "checkout", "-q", "develop")
    new = {**_OLD, "ddk-quickstart": {"dur": 104.5, "mb": 2.1}}
    _write(repo, "website/public/videos.json", json.dumps({"videos": new}))
    _git(repo, "commit", "-qam", "develop republishes")
    _git(repo, "checkout", "-q", "pr")
    assert video.main(["--root", str(repo), "--base", "develop"]) == 1
    assert "video-sync: ddk-quickstart" in capsys.readouterr().err


def test_a_video_dropped_from_develop_after_the_branch_point_still_blocks_the_pr(
    repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The other direction: the video was published when the PR branched, so its code
    change is judged against that, whatever develop's tip holds now (#2259)."""
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    _git(repo, "commit", "-qam", "code only")
    _git(repo, "checkout", "-q", "develop")
    dropped = {k: v for k, v in _OLD.items() if k != "ddk-quickstart"}
    _write(repo, "website/public/videos.json", json.dumps({"videos": dropped}))
    _git(repo, "commit", "-qam", "develop drops the video")
    _git(repo, "checkout", "-q", "pr")
    assert video.main(["--root", str(repo), "--base", "develop"]) == 1
    assert "video-sync: ddk-quickstart" in capsys.readouterr().err


# --- symbols: the names a video shows, not the whole file (#2407) ------------------

_ERRORS = "llm/client.py"  # a file whose surface maps to the quickstart page
_OLD_SRC = (
    "class Shown:\n    remediation = 'a'\n\n"
    "class Other:\n    remediation = 'x'\n\n"
    "LIMIT = 1\n\n"
    "def classify():\n    return Shown()\n"
)


def test_symbols_changed_ignores_a_definition_the_video_does_not_list() -> None:
    new = _OLD_SRC.replace("remediation = 'x'", "remediation = 'y'")
    assert not video.symbols_changed(_OLD_SRC, new, ["Shown", "classify"])


@pytest.mark.parametrize("old", ["remediation = 'a'", "return Shown()", "LIMIT = 1"])
def test_symbols_changed_sees_a_listed_definition_change(old: str) -> None:
    new = _OLD_SRC.replace(
        old, old.replace("'a'", "'b'").replace("Shown()", "Other()").replace("1", "2")
    )
    assert video.symbols_changed(_OLD_SRC, new, ["Shown", "classify", "LIMIT"])


def test_symbols_changed_ignores_comments_and_formatting() -> None:
    new = _OLD_SRC.replace("def classify():", "# a note\ndef classify( ):  # trailing")
    assert not video.symbols_changed(_OLD_SRC, new, ["classify"])


def test_symbols_changed_is_conservative() -> None:
    assert video.symbols_changed(None, _OLD_SRC, ["Shown"])  # a new file
    assert video.symbols_changed(_OLD_SRC, None, ["Shown"])  # a deleted one
    assert video.symbols_changed(_OLD_SRC, "def (:", ["Shown"])  # one that does not parse
    assert video.symbols_changed(_OLD_SRC, _OLD_SRC, ["Typo"])  # a name neither defines
    assert video.symbols_changed(_OLD_SRC, _OLD_SRC + "\nclass Added: ...\n", ["Added"])


def _with_symbols(names: list[str]) -> dict[str, dict[str, object]]:
    return {"ddk-quickstart": {**_MAP["ddk-quickstart"], "symbols": {_ERRORS: names}}}


def test_a_change_outside_the_listed_symbols_lets_the_video_stand() -> None:
    asked: list[tuple[str, list[str]]] = []

    def shows_changed(path: str, names: list[str]) -> bool:
        asked.append((path, names))
        return False

    changed = [f"{_SRC}{_ERRORS}"]
    assert video.stale_videos(changed, _with_symbols(["classify"]), _OLD, _OLD, shows_changed) == []
    assert asked == [(f"{_SRC}{_ERRORS}", ["classify"])]


def test_a_change_in_a_listed_symbol_blocks() -> None:
    changed = [f"{_SRC}{_ERRORS}"]
    found = video.stale_videos(
        changed, _with_symbols(["classify"]), _OLD, _OLD, lambda path, names: True
    )
    assert [s.video for s in found] == ["ddk-quickstart"]


def test_symbols_for_one_file_do_not_exempt_another() -> None:
    other = f"{_SRC}llm/catalog.py"

    def shows_changed(path: str, names: list[str]) -> bool:
        raise AssertionError("no symbols are listed for this file")

    found = video.stale_videos([other], _with_symbols(["classify"]), _OLD, _OLD, shows_changed)
    assert [s.video for s in found] == ["ddk-quickstart"]
