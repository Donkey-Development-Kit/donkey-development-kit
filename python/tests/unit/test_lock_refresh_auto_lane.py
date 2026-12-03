"""The auto lane writes only the lock moves that are safe to merge unread (ADR 0031, #1941).

`compile_constraints.py --auto-lane` compiles like a full refresh, then holds back every
pin that is not a patch aged 7 days or a stable minor aged 14 days, and recompiles until
nothing it moves needs holding. These checks hold the script's side of that contract with
a stand-in for uv (it takes the newest release each package's cutoff allows, as uv does)
and for PyPI.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

_PYTHON_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_PYTHON_ROOT / "scripts"))
import check_framework_releases as cfr  # noqa: E402
import compile_constraints as cc  # noqa: E402

_NOW = datetime(2026, 12, 20, 3, 0, 30, tzinfo=timezone.utc)
_HEADER = "# GENERATED FILE\n#\n"
_COMBO = cc._COMBOS[0]  # base-only
_Registry = dict[str, dict[str, int]]  # package -> version -> days old at _NOW


def _lock(**pins: str) -> str:
    return _HEADER + "".join(f"{name.replace('_', '-')}=={v}\n" for name, v in sorted(pins.items()))


def _uploaded(days_old: int) -> datetime:
    return _NOW - timedelta(days=days_old)


def _project(versions: Mapping[str, int]) -> dict[str, Any]:
    return {
        "releases": {
            version: [{"upload_time_iso_8601": _uploaded(days).strftime("%Y-%m-%dT%H:%M:%SZ")}]
            for version, days in versions.items()
        }
    }


def _vkey(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


class _Uv:
    """A stand-in for `uv pip compile`: each package takes the newest release its cutoff allows."""

    def __init__(self, registry: _Registry, extra: Mapping[str, str] | None = None) -> None:
        self.registry = registry
        self.extra = dict(extra or {})  # pins uv adds that no package of the registry owns
        self.calls: list[dict[str, datetime]] = []

    def __call__(
        self,
        combo: cc.Combo,
        python_version: str,
        out_file: Path,
        cutoff: datetime | None = None,
        newer: Mapping[str, datetime] | None = None,
    ) -> str:
        assert cutoff is not None
        self.calls.append(dict(newer or {}))
        pins = {}
        for name, versions in self.registry.items():
            until = (newer or {}).get(name, cutoff)
            allowed = [v for v, days in versions.items() if _uploaded(days) <= until]
            pins[name] = max(allowed, key=_vkey)
        return _lock(**pins, **self.extra)

    def fetch(self, name: str) -> dict[str, Any] | None:
        versions = self.registry.get(name)
        return _project(versions) if versions is not None else None


def _auto(
    monkeypatch: pytest.MonkeyPatch, uv: _Uv, committed: str
) -> tuple[str | None, str, dict[tuple[str, str], datetime | None]]:
    monkeypatch.setattr(cc, "_compile_one", uv)
    uploads: dict[tuple[str, str], datetime | None] = {}
    content, why = cc.auto_lane_content(
        _COMBO, "3.11", Path("scratch.txt"), committed, _NOW, uv.fetch, uploads
    )
    return content, why, uploads


# --- what moves -----------------------------------------------------------------------


def test_a_patch_that_has_aged_seven_days_moves(monkeypatch: pytest.MonkeyPatch) -> None:
    uv = _Uv({"httpx": {"0.28.0": 90, "0.28.1": 8}})
    content, why, _ = _auto(monkeypatch, uv, _lock(httpx="0.28.0"))
    assert content == _lock(httpx="0.28.1")
    assert why == ""


def test_a_patch_under_seven_days_old_is_not_taken(monkeypatch: pytest.MonkeyPatch) -> None:
    uv = _Uv({"httpx": {"0.28.0": 90, "0.28.1": 3}})
    content, _, _ = _auto(monkeypatch, uv, _lock(httpx="0.28.0"))
    assert content == _lock(httpx="0.28.0")


def test_a_minor_that_has_aged_fourteen_days_moves(monkeypatch: pytest.MonkeyPatch) -> None:
    uv = _Uv({"litellm": {"1.111.1": 60, "1.112.0": 15}})
    content, _, _ = _auto(monkeypatch, uv, _lock(litellm="1.111.1"))
    assert content == _lock(litellm="1.112.0")


def test_a_minor_between_seven_and_fourteen_days_old_waits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The full refresh would take 1.112.0 (8 days old). The auto lane holds the package at
    # the 14-day mark, so it still takes the patch that has aged.
    uv = _Uv({"litellm": {"1.111.1": 60, "1.111.2": 30, "1.112.0": 8}})
    content, _, _ = _auto(monkeypatch, uv, _lock(litellm="1.111.1"))
    assert content == _lock(litellm="1.111.2")
    assert uv.calls[0] == {}  # the first compile is the full refresh
    assert "litellm" in uv.calls[-1]


def test_a_major_is_held_at_the_committed_pin(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1.5.1 has aged, but holding the package at 1.5.0 is how a major stays out.
    uv = _Uv(
        {"pydantic": {"1.5.0": 90, "1.5.1": 10, "2.0.0": 20}, "httpx": {"0.28.0": 90, "0.28.1": 9}}
    )
    content, _, _ = _auto(monkeypatch, uv, _lock(httpx="0.28.0", pydantic="1.5.0"))
    assert content == _lock(httpx="0.28.1", pydantic="1.5.0")


@pytest.mark.parametrize(
    ("old", "new"), [("0.13.10", "0.14.0"), ("0.0.3", "0.0.4"), ("2026.10.5", "2026.11.1")]
)
def test_a_zero_x_minor_and_a_calendar_version_are_held(
    monkeypatch: pytest.MonkeyPatch, old: str, new: str
) -> None:
    uv = _Uv({"pkg": {old: 90, new: 20}})
    content, _, _ = _auto(monkeypatch, uv, _lock(pkg=old))
    assert content == _lock(pkg=old)


def test_a_pin_with_no_known_upload_time_cannot_be_held(monkeypatch: pytest.MonkeyPatch) -> None:
    # PyPI lists no upload for the committed 1.0.0, so a hold at it cannot be dated.
    monkeypatch.setattr(cc, "_compile_one", _Uv({"pkg": {"2.0.0": 20}}))
    content, why = cc.auto_lane_content(
        _COMBO, "3.11", Path("s.txt"), _lock(pkg="1.0.0"), _NOW, lambda _n: _project({}), {}
    )
    assert content is None
    assert "upload" in why


# --- what keeps a file as committed --------------------------------------------------


def test_a_package_added_to_the_file_keeps_it_as_committed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    uv = _Uv({"httpx": {"0.28.0": 90, "0.28.1": 9}}, extra={"new-dep": "1.0.0"})
    content, why, _ = _auto(monkeypatch, uv, _lock(httpx="0.28.0"))
    assert content is None
    assert "new-dep 1.0.0 was added" in why


def test_a_package_removed_from_the_file_keeps_it_as_committed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    uv = _Uv({"httpx": {"0.28.0": 90, "0.28.1": 9}})
    content, why, _ = _auto(monkeypatch, uv, _lock(httpx="0.28.0", gone="1.0.0"))
    assert content is None
    assert "gone was removed" in why


def test_a_file_that_does_not_resolve_keeps_it_as_committed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_args: Any, **_kwargs: Any) -> str:
        raise subprocess.CalledProcessError(1, "uv", stderr="No solution found")

    monkeypatch.setattr(cc, "_compile_one", broken)
    monkeypatch.setattr(cc.sys, "stderr", sys.stderr)
    content, why = cc.auto_lane_content(
        _COMBO, "3.11", Path("s.txt"), _lock(httpx="0.28.0"), _NOW, lambda _n: None, {}
    )
    assert (content, why) == (None, "does not resolve with its holds")


def test_a_file_that_does_not_settle_keeps_it_as_committed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Stubborn(_Uv):
        """uv keeps a major however it is held, as when another package needs it."""

        def __call__(self, combo: cc.Combo, python_version: str, out_file: Path, *args: Any) -> str:
            super().__call__(combo, python_version, out_file, *args)
            return _lock(pkg="2.0.0")

    uv = Stubborn({"pkg": {"1.0.0": 90, "2.0.0": 20}})
    content, why, _ = _auto(monkeypatch, uv, _lock(pkg="1.0.0"))
    assert content is None
    assert why.startswith("does not settle")


def test_each_release_is_looked_up_once_across_files(monkeypatch: pytest.MonkeyPatch) -> None:
    uv = _Uv({"httpx": {"0.28.0": 90, "0.28.1": 9}})
    asked: list[str] = []

    def fetch(name: str) -> dict[str, Any] | None:
        asked.append(name)
        return uv.fetch(name)

    monkeypatch.setattr(cc, "_compile_one", uv)
    uploads: dict[tuple[str, str], datetime | None] = {}
    for _ in range(3):
        cc.auto_lane_content(
            _COMBO, "3.11", Path("s.txt"), _lock(httpx="0.28.0"), _NOW, fetch, uploads
        )
    assert asked == ["httpx"]


# --- the command ---------------------------------------------------------------------


def _run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, uv: _Uv, files: Mapping[str, str], *argv: str
) -> tuple[int, dict[str, str]]:
    """Run ``main`` over the ``base-only`` and ``lock`` locks, as written in ``files``."""
    constraints = tmp_path / "constraints"
    constraints.mkdir()
    combos = (cc._COMBOS[0], cc._COMBOS[-1])
    for combo in combos:
        (version,) = combo.python_versions
        name = combo.file_name(version)
        if name in files:
            (constraints / name).write_text(files[name], encoding="utf-8")
    config = tmp_path / ".pre-commit-config.yaml"
    config.write_text("repos: []\n", encoding="utf-8")
    monkeypatch.setattr(cc, "_COMBOS", combos)
    monkeypatch.setattr(cc, "_PYTHON_ROOT", tmp_path)
    monkeypatch.setattr(cc, "_CONSTRAINTS_DIR", constraints)
    monkeypatch.setattr(cc, "_PRE_COMMIT", config)
    monkeypatch.setattr(cc, "_compile_one", uv)
    monkeypatch.setattr(cc, "sync_pre_commit_pins", lambda config_text, _lint: config_text)
    code = cc.main([*argv], now=_NOW, fetch=uv.fetch)
    return code, {p.name: p.read_text(encoding="utf-8") for p in constraints.iterdir()}


def test_the_command_writes_the_auto_moves_and_leaves_the_toolchain_lock(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    uv = _Uv({"httpx": {"0.28.0": 90, "0.28.1": 9}})
    base = cc._COMBOS[0].file_name("3.11")
    lock = cc._COMBOS[-1].file_name("3.11")
    files = {base: _lock(httpx="0.28.0"), lock: _lock(httpx="0.28.0")}
    code, after = _run(monkeypatch, tmp_path, uv, files, "--auto-lane")
    assert code == 0
    assert after[base] == _lock(httpx="0.28.1")
    assert after[lock] == files[lock]  # ADR 0011 rule 3: never moved by the auto lane


def test_a_zero_x_minor_stays_out_of_the_command_output(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    uv = _Uv({"httpx": {"0.28.0": 90, "0.28.1": 9}, "uv": {"0.13.10": 90, "0.14.0": 9}})
    base = cc._COMBOS[0].file_name("3.11")
    files = {base: _lock(httpx="0.28.0", uv="0.13.10")}
    _, after = _run(monkeypatch, tmp_path, uv, files, "--auto-lane")
    assert after[base] == _lock(httpx="0.28.1", uv="0.13.10")


def test_a_lock_file_that_does_not_exist_is_left_for_the_manual_lane(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    uv = _Uv({"httpx": {"0.28.0": 90, "0.28.1": 9}})
    code, after = _run(monkeypatch, tmp_path, uv, {}, "--auto-lane")
    assert (code, after) == (0, {})


@pytest.mark.parametrize(
    "flag", [["--check"], ["--allow-newer", "httpx"], ["--allow-downgrade", "httpx"]]
)
def test_the_auto_lane_refuses_flags_that_override_its_rules(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: list[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        _run(monkeypatch, tmp_path, _Uv({}), {}, "--auto-lane", *flag)
    assert exit_info.value.code == 2


def test_the_toolchain_files_are_the_classifier_s(monkeypatch: pytest.MonkeyPatch) -> None:
    # The auto lane skips exactly the files the classifier refuses to approve.
    import classify_lock_refresh as clr

    tool_only = {
        f"python/constraints/{c.file_name(v)}"
        for c in cc._COMBOS
        if not c.project
        for v in c.python_versions
    }
    assert tool_only == set(clr.RELEASE_TOOLCHAIN)


# --- the watch's dates ---------------------------------------------------------------


def test_the_auto_lane_ages_agree_with_the_watch() -> None:
    assert cc.AUTO_PATCH_DAYS == cc.COOLDOWN_DAYS == cfr.COOLDOWN_DAYS == 7
    assert cc.AUTO_MINOR_DAYS == cfr.AUTO_MINOR_DAYS == 14
