"""Render the benchmark result file as a Markdown table (#234).

``tests/benchmark/`` writes ``{"results": [{"name", "value", "unit", "budget"}]}``
to the path in ``DONKEY_BENCHMARK_JSON``. CI prints this table on the job
summary of every run, and a release copies it into its notes under a
``## Performance`` heading (docs/releasing.md), so the overhead the SDK adds to a
governed call is a documented number per release.

    python scripts/render_benchmark_results.py benchmark-result.json

Uses only the standard library.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

# Plain-language label for each recorded name. A name missing here is shown as
# recorded, so a new benchmark appears in the table before anyone labels it.
_LABELS = {
    "transport_overhead_us_per_call": "Transport (per governed call, over a plain httpx client)",
    "classify_us_per_call": "Refusal classification (`classify()`)",
    "budget_parse_us_per_call": "Budget parsing (`Budget.observe()`)",
    "genai_span_overhead_us_per_call": "GenAI span emission",
}


def render(document: dict[str, Any]) -> str:
    """The Markdown table for one result file, in the file's (sorted) order."""
    results = document.get("results")
    if results is None and "name" in document:  # the bare record from before #234
        results = [document]
    if not results:
        raise ValueError("no benchmark records to render")
    lines = [
        "| Path | Measured | Budget |",
        "| --- | ---: | ---: |",
    ]
    for record in results:
        label = _LABELS.get(record["name"], record["name"])
        unit = record["unit"].replace("us/call", "µs/call")
        budget = record.get("budget")
        budget_cell = "n/a" if budget is None else f"{float(budget):.0f} {unit}"
        lines.append(f"| {label} | {float(record['value']):.1f} {unit} | {budget_cell} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: render_benchmark_results.py RESULT.json", file=sys.stderr)
        return 2
    try:
        document = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
        sys.stdout.write(render(document))
    except (OSError, ValueError, KeyError) as exc:
        print(f"render_benchmark_results.py: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
