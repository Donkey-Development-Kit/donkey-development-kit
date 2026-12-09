"""Alert on a relative regression in the latency benchmarks (#753, #234).

``tests/benchmark/`` enforces a fixed budget per path (BG §1.6, #194). The span
budget is 1 ms against ~18 us/call measured, ~55x headroom, so a 10x regression
would still pass, and nothing compared one run with the next.

This script compares the current run's result with a stable baseline: the median,
per record, of the results recorded by the last ``--baseline-runs`` (default 5)
earlier successful ``main`` runs of the same workflow (#2168). One outlier run in
that history (a fast or a slow runner) cannot move the median, so it neither
fails the next push nor hides a real regression; a sustained one moves the median
within a few runs and fails. The benchmark tests
write their results (``{"results": [{"name", "value", "unit", "budget"}, ...]}``,
or a single bare record from before #234) to the path in ``DONKEY_BENCHMARK_JSON``;
CI uploads it as the ``--artifact-name`` artifact on ``main`` pushes, and this
script downloads earlier runs' copies through the GitHub REST API, which needs
the ``actions: read`` permission. It needs no gh-pages branch and no
third-party action.

    python scripts/compare_benchmark_trend.py --current CURRENT.json \\
        --repo OWNER/REPO --workflow ci.yml --run-id RUN_ID \\
        [--artifact-name benchmark-result] [--alert-threshold 2.0] \\
        [--baseline-runs 5] [--token TOKEN]

Each record is compared by name. Exits 1 with a ``::error::`` annotation when
``current / baseline`` is at or above ``--alert-threshold`` (default 2.0) for any
of them; a record with no earlier counterpart is a new baseline. Exits 0 with a
``::notice::`` when the ratio is below it, or when there is no comparable
earlier result yet (the first recorded ``main`` run is the baseline). A failure
to reach the API exits 0 with a ``::warning::``, so a GitHub outage does not turn
``main`` red. Uses only the standard library, so CI can run it without installing
the package.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import statistics
import sys
import urllib.request
import zipfile
from collections.abc import Callable, Mapping, Sequence
from typing import Any

_API = "https://api.github.com"

#: ``(repo, workflow, exclude_run_id, artifact_name, token, limit)`` -> the result
#: documents of up to ``limit`` earlier runs, newest first.
PreviousFetcher = Callable[[str, str, str, str, str, int], "list[dict[str, Any]]"]

DEFAULT_BASELINE_RUNS = 5
#: How many recent ``main`` runs to scan for artifacts; runs without one (a job
#: that failed before the upload, an expired artifact) are skipped.
_RUN_SCAN = 20


def _open(url: str, token: str) -> bytes:
    """GET ``url`` with the token, which is NOT forwarded on a redirect.

    The artifact download endpoint answers with a redirect to a signed
    blob-storage URL. ``urllib`` copies ordinary headers onto the redirected
    request, which would send the GitHub token to that third-party host (and
    a signed URL rejects a second credential), so the token goes in an
    unredirected header.
    """
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "donkey-kit-benchmark-trend",
        },
    )
    request.add_unredirected_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=30) as response:
        content: bytes = response.read()
        return content


def _get_json(url: str, token: str) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(_open(url, token))
    return result


def previous_results(
    repo: str, workflow: str, exclude_run_id: str, artifact_name: str, token: str, limit: int
) -> list[dict[str, Any]]:
    """Return the ``artifact_name`` documents of up to ``limit`` earlier successful
    ``main`` runs of ``workflow``, newest first. Runs without a usable artifact are
    skipped."""
    runs = _get_json(
        f"{_API}/repos/{repo}/actions/workflows/{workflow}/runs"
        f"?branch=main&event=push&status=success&per_page={_RUN_SCAN}",
        token,
    )["workflow_runs"]
    found: list[dict[str, Any]] = []
    for run in runs:
        if len(found) >= limit:
            break
        run_id = str(run["id"])
        if run_id == exclude_run_id:
            continue
        artifacts = _get_json(f"{_API}/repos/{repo}/actions/runs/{run_id}/artifacts", token)[
            "artifacts"
        ]
        matches = [a for a in artifacts if a["name"] == artifact_name and not a["expired"]]
        if not matches:
            continue
        with zipfile.ZipFile(io.BytesIO(_open(matches[0]["archive_download_url"], token))) as zf:
            names = [n for n in zf.namelist() if n.endswith(".json")]
            if not names:
                continue
            found.append(json.loads(zf.read(names[0])))
    return found


def baseline_of(history: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """Fold earlier results (newest first) into one ``{"results": [...]}`` document
    whose value for each record name is the median over the runs that have it.

    A run whose unit differs from the newest run's for that name is left out, so a
    renamed or re-united record starts a fresh baseline rather than mixing scales.
    ``None`` when ``history`` holds no records."""
    by_name: dict[str, list[Mapping[str, Any]]] = {}
    for document in history:
        for name, record in results_by_name(document).items():
            by_name.setdefault(name, []).append(record)
    results: list[dict[str, Any]] = []
    for name, records in by_name.items():
        unit = records[0].get("unit")
        values = [float(r["value"]) for r in records if r.get("unit") == unit]
        results.append({"name": name, "unit": unit, "value": statistics.median(values)})
    return {"results": results} if results else None


def compare(
    current: Mapping[str, Any], previous: Mapping[str, Any] | None, threshold: float
) -> tuple[int, str]:
    """Return ``(exit_code, annotation)`` for ``current`` against ``previous``."""
    name, unit, value = current["name"], current["unit"], float(current["value"])
    if previous is None:
        return 0, f"::notice::no earlier main result; baseline {name}={value:.2f} {unit}"
    if previous.get("name") != name or previous.get("unit") != unit:
        return 0, (
            f"::notice::earlier result is {previous.get('name')!r} in {previous.get('unit')!r}, "
            f"not {name!r} in {unit!r}; {name}={value:.2f} {unit} is the new baseline"
        )
    previous_value = float(previous["value"])
    if previous_value <= 0:
        return 0, f"::warning::earlier {name}={previous_value} is not comparable; skipping"
    ratio = value / previous_value
    message = (
        f"{name}: {previous_value:.2f} -> {value:.2f} {unit} "
        f"({ratio:.2f}x), alert threshold {threshold:.2f}x"
    )
    if ratio >= threshold:
        return 1, f"::error::benchmark regression at or beyond threshold: {message}"
    return 0, f"::notice::benchmark within threshold: {message}"


def results_by_name(document: Mapping[str, Any] | None) -> dict[str, Mapping[str, Any]]:
    """Index a result file by record name: the ``{"results": [...]}`` shape, or the
    single bare record the benchmark wrote before #234."""
    if not document:
        return {}
    if "results" in document:
        return {str(r["name"]): r for r in document["results"]}
    if "name" in document:
        return {str(document["name"]): document}
    return {}


def compare_all(
    current: Mapping[str, Any], previous: Mapping[str, Any] | None, threshold: float
) -> tuple[int, list[str]]:
    """Compare every record in ``current`` with the record of the same name in
    ``previous``. Returns the worst exit code and one annotation per record."""
    earlier = None if previous is None else results_by_name(previous)
    code = 0
    annotations: list[str] = []
    for name, record in results_by_name(current).items():
        record_code, annotation = compare(
            record, None if earlier is None else earlier.get(name), threshold
        )
        code = max(code, record_code)
        annotations.append(annotation)
    if not annotations:
        return 0, ["::warning::the current benchmark result has no records; nothing to compare"]
    return code, annotations


def main(argv: list[str], fetch_previous: PreviousFetcher = previous_results) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--current", required=True, help="path to the current run's JSON result")
    parser.add_argument("--repo", required=True, help="OWNER/REPO")
    parser.add_argument("--workflow", required=True, help="workflow file name, e.g. ci.yml")
    parser.add_argument("--run-id", required=True, help="current run id, excluded from the search")
    parser.add_argument("--artifact-name", default="benchmark-result")
    parser.add_argument("--alert-threshold", type=float, default=2.0)
    parser.add_argument(
        "--baseline-runs",
        type=int,
        default=DEFAULT_BASELINE_RUNS,
        help="compare with the median of this many earlier main runs (default 5)",
    )
    parser.add_argument("--token", default=None, help="defaults to $GH_TOKEN / $GITHUB_TOKEN")
    args = parser.parse_args(argv)

    token = args.token or os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("::warning::no GitHub token available; skipping benchmark trend comparison")
        return 0

    with open(args.current, encoding="utf-8") as fh:
        current: dict[str, Any] = json.load(fh)

    try:
        history = fetch_previous(
            args.repo, args.workflow, args.run_id, args.artifact_name, token, args.baseline_runs
        )
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        # OSError covers urllib's URLError/HTTPError and socket timeouts;
        # ValueError covers a malformed JSON body.
        print(f"::warning::could not fetch the earlier benchmark result ({exc!r}); skipping")
        return 0

    if history:
        print(f"::notice::baseline is the median of {len(history)} earlier main run(s)")
    code, annotations = compare_all(current, baseline_of(history), args.alert_threshold)
    print("\n".join(annotations))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
