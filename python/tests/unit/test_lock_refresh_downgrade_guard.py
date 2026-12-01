"""The lock refresh refuses a resolution that moves a pin backwards (#1880).

`uv pip compile` backtracks to older releases when a new one cannot resolve, so
an upstream cap (`agent-framework-declarative` capping httpx, #1858) would
otherwise reach `develop` as a "refresh" PR that downgrades packages. These
checks hold `compile_constraints.py` to writing nothing, naming the packages
and exiting non-zero, and to leaving a refresh that only moves forward alone.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_PYTHON_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_PYTHON_ROOT / "scripts"))
import compile_constraints as cc  # noqa: E402

_HEADER = "# GENERATED FILE\n#\n"


def _lock(**pins: str) -> str:
    return _HEADER + "".join(f"{name.replace('_', '-')}=={v}\n" for name, v in pins.items())


@pytest.mark.parametrize(
    ("committed", "compiled"),
    [
        ("1.67.0", "1.68.0"),
        ("0.28.1", "0.29.0"),
        ("1.9.0", "1.10.0"),  # numeric, not lexical
        ("1.0.0b260101", "1.0.0b260102"),
        ("1.0.0rc1", "1.0.0"),
        ("1.0", "1.0.1"),
        ("1.0.0.dev3", "1.0.0a1"),
        ("1.0.0", "1.0.0.post1"),
    ],
)
def test_a_forward_move_is_not_a_downgrade(committed: str, compiled: str) -> None:
    assert cc.find_downgrades(_lock(pkg=committed), _lock(pkg=compiled)) == []


@pytest.mark.parametrize(
    ("committed", "compiled"),
    [
        ("0.29.0", "0.28.1"),
        ("1.10.0", "1.9.0"),
        ("1.0.0b260102", "1.0.0b260101"),
        ("1.0.0", "1.0.0rc2"),
        ("2.0.0", "1.99.0"),
    ],
)
def test_a_backward_move_is_a_downgrade(committed: str, compiled: str) -> None:
    assert cc.find_downgrades(_lock(pkg=committed), _lock(pkg=compiled)) == [
        ("pkg", committed, compiled)
    ]


def test_an_unchanged_lock_has_no_downgrades() -> None:
    text = _lock(httpx="0.28.1", openai="3.59.0")
    assert cc.find_downgrades(text, text) == []


def test_added_and_removed_pins_are_not_downgrades() -> None:
    assert cc.find_downgrades(_lock(old="1.0.0"), _lock(new="0.1.0")) == []


def test_names_match_across_dash_and_underscore_spellings() -> None:
    old = _HEADER + "typing_extensions==4.12.0\n"
    new = _HEADER + "typing-extensions==4.11.0\n"
    assert cc.find_downgrades(old, new) == [("typing-extensions", "4.12.0", "4.11.0")]


def test_an_unparseable_version_is_left_alone() -> None:
    assert cc.find_downgrades(_lock(pkg="2024.x"), _lock(pkg="1.0.0")) == []


def _run_refresh(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, committed: str, compiled: str, *argv: str
) -> tuple[int, str]:
    """Run ``main`` over the one-combo ``lock`` lock, with ``compiled`` as uv's output."""
    combo = cc._COMBOS[-1]
    (version,) = combo.python_versions
    constraints = tmp_path / "constraints"
    constraints.mkdir()
    target = constraints / combo.file_name(version)
    target.write_text(committed, encoding="utf-8")
    config = tmp_path / ".pre-commit-config.yaml"
    config.write_text("repos: []\n", encoding="utf-8")
    monkeypatch.setattr(cc, "_COMBOS", (combo,))
    monkeypatch.setattr(cc, "_PYTHON_ROOT", tmp_path)  # the "wrote ..." line is relative to it
    monkeypatch.setattr(cc, "_CONSTRAINTS_DIR", constraints)
    monkeypatch.setattr(cc, "_PRE_COMMIT", config)
    monkeypatch.setattr(cc, "_compile_one", lambda *_: compiled)
    monkeypatch.setattr(cc, "fetch_project", lambda _name: None)  # no PyPI: nothing is held
    monkeypatch.setattr(cc, "sync_pre_commit_pins", lambda config_text, _lint: config_text)
    return cc.main(list(argv)), target.read_text(encoding="utf-8")


def test_a_downgrading_refresh_writes_nothing_and_names_the_package(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    committed = _lock(httpx="0.29.0", uv="0.13.10")
    code, after = _run_refresh(monkeypatch, tmp_path, committed, _lock(httpx="0.28.1", uv="0.14.0"))
    assert code == 1
    assert after == committed  # the uv bump rides on nothing: the whole refresh is refused
    out = capsys.readouterr().out
    assert "httpx 0.29.0 -> 0.28.1" in out
    assert "would downgrade 1 pin(s)" in out
    assert "uv 0.13.10" not in out  # only the downgraded package is named


def test_a_forward_only_refresh_still_writes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    compiled = _lock(httpx="0.29.0", uv="0.14.0")
    code, after = _run_refresh(monkeypatch, tmp_path, _lock(httpx="0.28.1", uv="0.13.10"), compiled)
    assert code == 0
    assert after == compiled


def test_an_unchanged_refresh_writes_and_exits_zero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    text = _lock(httpx="0.28.1")
    code, after = _run_refresh(monkeypatch, tmp_path, text, text)
    assert (code, after) == (0, text)


def test_allow_downgrade_lets_the_named_package_through(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    compiled = _lock(httpx="0.28.1")
    code, after = _run_refresh(
        monkeypatch, tmp_path, _lock(httpx="0.29.0"), compiled, "--allow-downgrade", "HTTPX"
    )
    assert (code, after) == (0, compiled)


def test_allow_downgrade_for_another_package_does_not_help(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    committed = _lock(httpx="0.29.0")
    code, after = _run_refresh(
        monkeypatch, tmp_path, committed, _lock(httpx="0.28.1"), "--allow-downgrade", "openai"
    )
    assert (code, after) == (1, committed)


def test_check_mode_reports_a_downgrade_as_stale_without_the_refusal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    committed = _lock(httpx="0.29.0")
    code, after = _run_refresh(monkeypatch, tmp_path, committed, _lock(httpx="0.28.1"), "--check")
    assert (code, after) == (1, committed)
    assert "stale lock files" in capsys.readouterr().out


def test_a_long_refusal_is_summarised_per_lock() -> None:
    downgrades = [(f"pkg{i}", "2.0.0", "1.0.0") for i in range(20)]
    message = cc._refusal_message({"a.txt": downgrades, "b.txt": downgrades[:1]})
    assert "a.txt would downgrade 20 pin(s)" in message
    assert "and 14 more" in message
    assert "pkg19" not in message
    assert "b.txt would downgrade 1 pin(s): pkg0 2.0.0 -> 1.0.0" in message
