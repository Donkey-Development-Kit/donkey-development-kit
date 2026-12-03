"""The lock refresh waits for a release to age before it takes it (ADR 0027, #1902).

`compile_constraints.py` passes a rolling 7-day `--exclude-newer` cutoff to
`uv pip compile`, lifts it for a named package with `--allow-newer`, and never
lets the cutoff alone lower a pin the lock already holds (a pin taken before the
rule, or early with `--allow-newer`), because the downgrade guard (#1880) would
refuse that refresh every night until the pin aged. The real flags are exercised
against uv by hand; these checks hold the script's side of the contract with a
stand-in for uv and for PyPI.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

_PYTHON_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_PYTHON_ROOT / "scripts"))
import compile_constraints as cc  # noqa: E402

_NOW = datetime(2026, 12, 8, 3, 0, 30, 123456, tzinfo=timezone.utc)
_CUTOFF = datetime(2026, 12, 1, 3, 0, 30, tzinfo=timezone.utc)
_HEADER = "# GENERATED FILE\n#\n"


def _lock(**pins: str) -> str:
    return _HEADER + "".join(f"{name.replace('_', '-')}=={v}\n" for name, v in pins.items())


def _project(version: str, uploaded: datetime) -> dict[str, Any]:
    stamp = uploaded.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return {"releases": {version: [{"upload_time_iso_8601": stamp}]}}


# --- the cutoff -------------------------------------------------------------------


def test_the_cutoff_is_seven_days_back_to_the_second() -> None:
    assert cc.COOLDOWN_DAYS == 7
    assert cc.cooldown_cutoff(_NOW) == _CUTOFF


def test_a_cutoff_is_rendered_as_rfc3339_utc() -> None:
    assert cc._rfc3339(_CUTOFF) == "2026-12-01T03:00:30Z"
    ahead = datetime(2026, 12, 1, 5, 0, 30, tzinfo=timezone(timedelta(hours=2)))
    assert cc._rfc3339(ahead) == "2026-12-01T03:00:30Z"


def _uv_command(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *args: Any) -> list[str]:
    """The `uv pip compile` command `_compile_one` runs for the `lock` combo."""
    seen: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        Path(cmd[cmd.index("-o") + 1]).write_text("uv==0.13.10\n", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(cc.subprocess, "run", fake_run)
    cc._compile_one(cc._COMBOS[-1], "3.11", tmp_path / "out.txt", *args)
    (cmd,) = seen
    return cmd


def test_compile_passes_the_cutoff_to_uv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cmd = _uv_command(monkeypatch, tmp_path, _CUTOFF)
    assert cmd[cmd.index("--exclude-newer") + 1] == "2026-12-01T03:00:30Z"
    assert "--exclude-newer-package" not in cmd


def test_compile_without_a_cutoff_passes_none(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cmd = _uv_command(monkeypatch, tmp_path)
    assert "--exclude-newer" not in cmd


def test_compile_lifts_the_cutoff_per_package(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    newer = {"httpx": _NOW, "anyio": _NOW - timedelta(hours=1)}
    cmd = _uv_command(monkeypatch, tmp_path, _CUTOFF, newer)
    overrides = [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--exclude-newer-package"]
    assert overrides == ["anyio=2026-12-08T02:00:30Z", "httpx=2026-12-08T03:00:30Z"]


def test_a_stale_output_file_is_not_left_for_uv_to_prefer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    out = tmp_path / "out.txt"
    out.write_text("httpx==0.1\n", encoding="utf-8")  # uv would read this as preferences
    seen_at_run: list[bool] = []

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen_at_run.append(out.exists())
        out.write_text("uv==0.13.10\n", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(cc.subprocess, "run", fake_run)
    cc._compile_one(cc._COMBOS[-1], "3.11", out, _CUTOFF)
    assert seen_at_run == [False]


# --- a pin the cutoff would lower --------------------------------------------------


def test_a_committed_pin_younger_than_the_cutoff_is_held() -> None:
    uploaded = _CUTOFF + timedelta(days=2)
    held = cc.held_back(
        [("httpx", "0.29.0", "0.28.1")],
        _CUTOFF,
        {"httpx": _project("0.29.0", uploaded)}.get,
    )
    assert held == {"httpx": uploaded + timedelta(seconds=1)}


def test_a_committed_pin_older_than_the_cutoff_is_a_real_downgrade() -> None:
    old = _CUTOFF - timedelta(days=30)
    held = cc.held_back(
        [("httpx", "0.29.0", "0.28.1")], _CUTOFF, {"httpx": _project("0.29.0", old)}.get
    )
    assert held == {}  # the resolver backtracked, not the cooldown: still refused


@pytest.mark.parametrize(
    "project",
    [None, {"releases": {}}, {"releases": {"0.29.0": []}}],
    ids=["unknown project", "version not listed", "no files"],
)
def test_a_pin_pypi_cannot_date_is_not_held(project: dict[str, Any] | None) -> None:
    assert cc.held_back([("httpx", "0.29.0", "0.28.1")], _CUTOFF, lambda _n: project) == {}


def test_the_last_upload_dates_a_release() -> None:
    project = {
        "releases": {
            "1.0": [
                {"upload_time_iso_8601": "2026-12-04T10:00:00.000000Z"},
                {"upload_time_iso_8601": "2026-12-03T10:00:00.000000Z"},
            ]
        }
    }
    assert cc._uploaded_at(project, "1.0") == datetime(2026, 12, 4, 10, tzinfo=timezone.utc)


def test_a_release_uploaded_over_seconds_is_held_whole() -> None:
    # Shaped like regex 2026.11.24 (#1928): its files went up over about three
    # minutes. Held at the first upload, uv drops the later files and backtracks
    # to the previous release; held at the last, every file is admitted.
    first = datetime(2026, 12, 2, 3, 25, 23, tzinfo=timezone.utc)
    last = datetime(2026, 12, 2, 3, 28, 0, tzinfo=timezone.utc)
    project = {
        "releases": {
            "0.29.0": [
                {"upload_time_iso_8601": first.strftime("%Y-%m-%dT%H:%M:%S.%fZ")},
                {"upload_time_iso_8601": "2026-12-02T03:25:26.513027Z"},
                {"upload_time_iso_8601": last.strftime("%Y-%m-%dT%H:%M:%S.%fZ")},
            ]
        }
    }
    held = cc.held_back([("httpx", "0.29.0", "0.28.1")], _CUTOFF, {"httpx": project}.get)
    assert held == {"httpx": last + timedelta(seconds=1)}
    assert all(
        datetime.fromisoformat(f["upload_time_iso_8601"].replace("Z", "+00:00")) < held["httpx"]
        for f in project["releases"]["0.29.0"]
    )


# --- main ------------------------------------------------------------------------


def _refresh(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    committed: str,
    compile_one: Any,
    fetch: Any,
    *argv: str,
) -> tuple[int, str]:
    """Run ``main`` over the one-combo ``lock`` lock, with a stand-in for uv."""
    combo = cc._COMBOS[-1]
    (version,) = combo.python_versions
    constraints = tmp_path / "constraints"
    constraints.mkdir()
    target = constraints / combo.file_name(version)
    target.write_text(committed, encoding="utf-8")
    config = tmp_path / ".pre-commit-config.yaml"
    config.write_text("repos: []\n", encoding="utf-8")
    monkeypatch.setattr(cc, "_COMBOS", (combo,))
    monkeypatch.setattr(cc, "_PYTHON_ROOT", tmp_path)
    monkeypatch.setattr(cc, "_CONSTRAINTS_DIR", constraints)
    monkeypatch.setattr(cc, "_PRE_COMMIT", config)
    monkeypatch.setattr(cc, "_compile_one", compile_one)
    monkeypatch.setattr(cc, "sync_pre_commit_pins", lambda config_text, _lint: config_text)
    return cc.main(list(argv), now=_NOW, fetch=fetch), target.read_text(encoding="utf-8")


def test_main_compiles_with_the_cutoff_and_the_allowed_packages(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[tuple[datetime, dict[str, datetime]]] = []

    def compile_one(_combo: Any, _py: str, _out: Path, cutoff: datetime, newer: Any) -> str:
        calls.append((cutoff, dict(newer)))
        return _lock(httpx="0.28.1")

    code, _ = _refresh(
        monkeypatch,
        tmp_path,
        _lock(httpx="0.28.1"),
        compile_one,
        lambda _n: None,
        "--allow-newer",
        "HTTPX",
        "--allow-newer",
        "Typing_Extensions",
    )
    assert code == 0
    assert calls == [(_CUTOFF, {"httpx": _NOW, "typing-extensions": _NOW})]


def test_main_keeps_a_pin_the_cutoff_would_lower(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    uploaded = _CUTOFF + timedelta(days=2)
    calls: list[dict[str, datetime]] = []

    def compile_one(_combo: Any, _py: str, _out: Path, _cutoff: datetime, newer: Any) -> str:
        calls.append(dict(newer))
        # uv takes 0.29.0 only when the package's own cutoff reaches past its upload.
        return _lock(httpx="0.29.0" if "httpx" in newer else "0.28.1", uv="0.14.0")

    committed = _lock(httpx="0.29.0", uv="0.13.10")
    code, after = _refresh(
        monkeypatch,
        tmp_path,
        committed,
        compile_one,
        {"httpx": _project("0.29.0", uploaded)}.get,
    )
    assert code == 0
    assert after == _lock(httpx="0.29.0", uv="0.14.0")  # nothing lowered, and the rest moved
    assert calls == [{}, {"httpx": uploaded + timedelta(seconds=1)}]
    assert "keeping httpx 0.29.0" in capsys.readouterr().out


def test_main_still_refuses_a_downgrade_the_cutoff_did_not_cause(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old = _CUTOFF - timedelta(days=30)
    committed = _lock(httpx="0.29.0")
    code, after = _refresh(
        monkeypatch,
        tmp_path,
        committed,
        lambda *_: _lock(httpx="0.28.1"),
        {"httpx": _project("0.29.0", old)}.get,
    )
    assert (code, after) == (1, committed)
    assert "httpx 0.29.0 -> 0.28.1" in capsys.readouterr().out


def test_allow_newer_does_not_excuse_a_downgrade(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    old = _CUTOFF - timedelta(days=30)
    committed = _lock(httpx="0.29.0")
    code, after = _refresh(
        monkeypatch,
        tmp_path,
        committed,
        lambda *_: _lock(httpx="0.28.1"),
        {"httpx": _project("0.29.0", old)}.get,
        "--allow-newer",
        "httpx",
    )
    assert (code, after) == (1, committed)  # --allow-downgrade is the flag for that
