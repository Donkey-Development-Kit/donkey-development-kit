"""``scripts/compare_benchmark_trend.py``, the benchmark trend alert from #753.

These tests never touch the network: the earlier-run lookup is injected, and
the one HTTP test captures the request ``urlopen`` would have sent.
"""

from __future__ import annotations

import importlib.util
import io
import json
import urllib.request
from email.message import Message
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "compare_benchmark_trend.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ddk_compare_benchmark_trend", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


trend = _load()

_NAME = "genai_span_overhead_us_per_call"


def _record(value: float, name: str = _NAME, unit: str = "us/call") -> dict[str, Any]:
    return {"name": name, "value": value, "unit": unit}


@pytest.mark.parametrize(
    ("previous", "current", "code", "level"),
    [
        (None, 18.0, 0, "::notice::"),
        (_record(18.0), 20.0, 0, "::notice::"),
        (_record(18.0), 36.0, 1, "::error::"),
        (_record(18.0), 180.0, 1, "::error::"),
        (_record(18.0), 9.0, 0, "::notice::"),
        (_record(0.0), 18.0, 0, "::warning::"),
        (_record(18.0, name="renamed"), 180.0, 0, "::notice::"),
        (_record(18.0, unit="ns/call"), 180.0, 0, "::notice::"),
    ],
)
def test_compare(previous: dict[str, Any] | None, current: float, code: int, level: str) -> None:
    got_code, annotation = trend.compare(_record(current), previous, 2.0)
    assert (got_code, annotation.split("::")[1]) == (code, level.strip(":"))


def _run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fetch: Any,
    *,
    token: str | None = "t",
    value: float = 40.0,
) -> int:
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    if token is not None:
        monkeypatch.setenv("GH_TOKEN", token)
    current = tmp_path / "current.json"
    current.write_text(json.dumps(_record(value)))
    argv = ["--current", str(current), "--repo", "o/r", "--workflow", "ci.yml", "--run-id", "7"]
    code: int = trend.main(argv, fetch_previous=fetch)
    return code


def test_main_fails_on_regression_and_excludes_the_current_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[tuple[Any, ...]] = []

    def fetch(*args: Any) -> list[dict[str, Any]]:
        calls.append(args)
        return [_record(10.0)]

    assert _run(tmp_path, monkeypatch, fetch) == 1
    assert calls == [("o/r", "ci.yml", "7", "benchmark-result", "t", 5)]
    assert "::error::" in capsys.readouterr().out


def test_main_skips_when_the_api_is_unreachable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fetch(*_: Any) -> list[dict[str, Any]]:
        raise OSError("connection refused")

    assert _run(tmp_path, monkeypatch, fetch) == 0
    assert "::warning::" in capsys.readouterr().out


def test_main_skips_without_a_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fetch(*_: Any) -> list[dict[str, Any]]:
        raise AssertionError("must not query the API without a token")

    assert _run(tmp_path, monkeypatch, fetch, token=None) == 0
    assert "::warning::" in capsys.readouterr().out


def test_token_is_not_forwarded_on_the_artifact_redirect(monkeypatch: pytest.MonkeyPatch) -> None:
    """The artifact download answers 302 to a signed blob-storage URL on another
    host; the GitHub token must not ride along on the redirected request."""
    sent: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float) -> io.BytesIO:
        sent.append(request)
        return io.BytesIO(b"{}")

    monkeypatch.setattr(trend.urllib.request, "urlopen", fake_urlopen)
    trend._open("https://api.github.com/repos/o/r/actions/artifacts/1/zip", "secret-token")

    (request,) = sent
    assert request.get_header("Authorization") == "Bearer secret-token"
    redirected = urllib.request.HTTPRedirectHandler().redirect_request(
        request, io.BytesIO(), 302, "Found", Message(), "https://blob.example/signed?sig=x"
    )
    assert redirected is not None
    assert redirected.get_header("Authorization") is None


def _doc(**values: float) -> dict[str, Any]:
    return {"results": [_record(value, name=name) for name, value in values.items()]}


def test_compare_all_fails_when_any_record_regresses() -> None:
    previous = _doc(span=18.0, classify=10.0, transport=90.0)
    current = _doc(span=19.0, classify=25.0, transport=95.0)
    code, annotations = trend.compare_all(current, previous, 2.0)
    assert code == 1
    assert [a.split("::")[1] for a in annotations] == ["notice", "error", "notice"]


def test_compare_all_treats_a_new_record_as_a_baseline() -> None:
    code, annotations = trend.compare_all(_doc(span=18.0, transport=90.0), _doc(span=18.0), 2.0)
    assert code == 0
    assert "baseline transport=90.00" in annotations[1]


def test_compare_all_reads_a_pre_234_single_record_file() -> None:
    previous = _record(18.0, name="span")  # the bare shape older main runs uploaded
    code, annotations = trend.compare_all(_doc(span=60.0, classify=10.0), previous, 2.0)
    assert code == 1
    assert annotations[0].startswith("::error::")
    assert annotations[1].startswith("::notice::no earlier main result; baseline classify")


def test_compare_all_with_no_earlier_run_and_with_no_records() -> None:
    assert trend.compare_all(_doc(span=18.0), None, 2.0)[0] == 0
    code, annotations = trend.compare_all({"results": []}, _doc(span=18.0), 2.0)
    assert code == 0 and annotations[0].startswith("::warning::")


def test_baseline_is_the_per_record_median() -> None:
    history = [_doc(span=18.0, c=10.0), _doc(span=20.0), _doc(span=100.0, c=12.0)]
    baseline = trend.baseline_of(history)
    assert {r["name"]: r["value"] for r in baseline["results"]} == {"span": 20.0, "c": 11.0}
    assert trend.baseline_of([]) is None
    assert trend.baseline_of([{}]) is None


def test_baseline_ignores_a_run_with_a_different_unit() -> None:
    old = {"results": [_record(500.0, name="span", unit="ns/call")]}
    baseline = trend.baseline_of([_doc(span=18.0), old, _doc(span=20.0)])
    assert baseline["results"][0]["value"] == 19.0


def _main_with_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, history: list[dict[str, Any]], current: float
) -> int:
    return _run(tmp_path, monkeypatch, lambda *_: history, value=current)


def test_a_single_fast_outlier_in_the_history_does_not_fail_main(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#2168: the latest run was one fast outlier (15.8 us); the code is at the
    historical level (~34 us). Against that run alone this is 2.15x."""
    history = [_record(15.8), _record(33.0), _record(35.0), _record(34.0), _record(36.0)]
    assert _main_with_history(tmp_path, monkeypatch, history, 34.0) == 0


def test_a_sustained_regression_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    history = [_record(20.0)] * 5
    assert _main_with_history(tmp_path, monkeypatch, history, 40.0) == 1


def test_a_regression_that_has_filled_the_window_becomes_the_baseline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Three of the last five runs are already at the new level: it is sustained
    and accepted, not an alert against one stale run."""
    history = [_record(40.0)] * 3 + [_record(20.0)] * 2
    assert _main_with_history(tmp_path, monkeypatch, history, 41.0) == 0
