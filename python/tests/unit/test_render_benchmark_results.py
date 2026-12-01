"""``scripts/render_benchmark_results.py``, the release-notes table from #234."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "render_benchmark_results.py"
_spec = importlib.util.spec_from_file_location("ddk_render_benchmark_results", _SCRIPT)
assert _spec is not None and _spec.loader is not None
render_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render_module)


def _record(name: str, value: float, budget: float | None = 100.0) -> dict[str, object]:
    record: dict[str, object] = {"name": name, "value": value, "unit": "us/call"}
    if budget is not None:
        record["budget"] = budget
    return record


def test_render_labels_each_record_and_shows_the_budget() -> None:
    table = render_module.render(
        {"results": [_record("classify_us_per_call", 9.84), _record("new_thing", 3.0, None)]}
    )
    assert table.splitlines() == [
        "| Path | Measured | Budget |",
        "| --- | ---: | ---: |",
        "| Refusal classification (`classify()`) | 9.8 µs/call | 100 µs/call |",
        "| new_thing | 3.0 µs/call | n/a |",
    ]


def test_render_accepts_the_bare_record_from_before_234() -> None:
    table = render_module.render(_record("genai_span_overhead_us_per_call", 18.2, None))
    assert "| GenAI span emission | 18.2 µs/call | n/a |" in table


def test_render_rejects_a_file_with_no_records() -> None:
    with pytest.raises(ValueError, match="no benchmark records"):
        render_module.render({"results": []})


def test_main_prints_the_table_and_reports_a_bad_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = tmp_path / "result.json"
    good.write_text(json.dumps({"results": [_record("classify_us_per_call", 9.0)]}))
    assert render_module.main([str(good)]) == 0
    assert "Refusal classification" in capsys.readouterr().out

    assert render_module.main([str(tmp_path / "missing.json")]) == 1
    assert render_module.main([]) == 2
