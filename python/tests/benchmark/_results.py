"""Shared helpers for the benchmark tests (#234).

Every benchmark measures one number, asserts it against a fixed budget, and
records it for cross-run trending (#753) and for the release notes. The
recorder merges into one JSON file, so several benchmark tests in one run
produce one artifact::

    {"results": [{"name", "value", "unit", "budget"}, ...]}

``DONKEY_BENCHMARK_JSON`` names the file; with it unset, nothing is written.
``scripts/compare_benchmark_trend.py`` compares each record by name, and
``scripts/render_benchmark_results.py`` renders the table for a release.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Awaitable, Callable
from pathlib import Path


def best_per_call(fn: Callable[[], object], *, iterations: int, repeats: int) -> float:
    """Best-of-``repeats`` seconds per call of ``fn``. A noisy runner only ever
    makes a sample slower, never faster, so the minimum is the least-noisy
    estimator of the true cost."""
    best = float("inf")
    for _ in range(repeats):
        start = time.perf_counter()
        for _ in range(iterations):
            fn()
        best = min(best, time.perf_counter() - start)
    return best / iterations


async def best_per_call_async(
    fn: Callable[[], Awaitable[object]], *, iterations: int, repeats: int
) -> float:
    """:func:`best_per_call` for a coroutine function."""
    best = float("inf")
    for _ in range(repeats):
        start = time.perf_counter()
        for _ in range(iterations):
            await fn()
        best = min(best, time.perf_counter() - start)
    return best / iterations


def record_result(name: str, value_us: float, budget_us: float) -> None:
    """Add (or replace) one microsecond result in ``DONKEY_BENCHMARK_JSON``."""
    path = os.environ.get("DONKEY_BENCHMARK_JSON")
    if not path:
        return
    target = Path(path)
    results: list[dict[str, object]] = []
    if target.exists():
        existing = json.loads(target.read_text(encoding="utf-8"))
        results = [r for r in existing.get("results", []) if r.get("name") != name]
    results.append({"name": name, "value": value_us, "unit": "us/call", "budget": budget_us})
    results.sort(key=lambda r: str(r["name"]))
    target.write_text(json.dumps({"results": results}), encoding="utf-8")
