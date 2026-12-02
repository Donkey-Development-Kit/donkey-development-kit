"""Find CI jobs that never got a runner, and decide whether to rerun them (#1966).

GitHub-hosted macOS runners intermittently never get assigned: the job queues for
about 15 minutes and is cancelled with ``runner_id`` 0, no steps and the
annotation "The job was not acquired by Runner of type hosted even after multiple
attempts" (community discussion 211885). Nothing was tested, yet the run fails
``ci-ok``. The ``Rerun unstarted jobs`` workflow reruns such a run; this script
holds the decision, so that a real failure, a cancelled run or a ``fail-fast``
sibling is never rerun.

A job is *unstarted* when it ended ``cancelled`` or ``failure`` on no runner
(``runner_id`` 0 or absent), with no steps, and its annotations say the runner
was never acquired. The jobs are one JSON object per line, as
``gh api --paginate '.../jobs' --jq '.jobs[]'`` prints them.

    candidates   print the id of each job that ended without a runner or steps
                 (the workflow fetches their annotations next)
    decide       exit 0 when the run should be rerun, 1 when it should not:
                 at least one job is unstarted, and every other job that failed
                 is the aggregate job (``--aggregate``, whose failure only
                 restates its needs)

Both read the jobs on stdin. ``decide`` reads each candidate's annotations from
``--annotations DIR/<job id>.json``, the body of ``GET /check-runs/<id>/annotations``;
a missing file counts as no annotation.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

#: Conclusions that fail a run. ``skipped`` and ``success`` never do.
_FAILED = {"failure", "cancelled", "timed_out", "startup_failure", "action_required"}
#: The jobs that can end this way without having run anything.
_NEVER_RAN = {"failure", "cancelled"}
#: GitHub's own wording, from the annotation on a job that no runner picked up.
NOT_ACQUIRED = "not acquired by Runner"


def read_jobs(text: str) -> list[dict[str, Any]]:
    """The jobs in ``text``, one JSON object per line."""
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _steps(job: dict[str, Any]) -> int:
    steps = job.get("steps")
    return len(steps) if isinstance(steps, list) else int(steps or 0)


def ended_without_a_runner(job: dict[str, Any]) -> bool:
    """Whether ``job`` ended cancelled or failed on no runner and ran no step."""
    return job.get("conclusion") in _NEVER_RAN and not job.get("runner_id") and _steps(job) == 0


def not_acquired(annotations: list[dict[str, Any]]) -> bool:
    """Whether the annotations say GitHub never found a runner for the job."""
    return any(NOT_ACQUIRED in str(a.get("message") or "") for a in annotations)


def candidates(jobs: list[dict[str, Any]]) -> list[int]:
    """The ids of the jobs worth fetching annotations for."""
    return [int(job["id"]) for job in jobs if ended_without_a_runner(job)]


def should_rerun(
    jobs: list[dict[str, Any]],
    annotations: dict[int, list[dict[str, Any]]],
    *,
    aggregate: str,
) -> bool:
    """Whether the run failed only because some jobs never got a runner."""
    unstarted = 0
    for job in jobs:
        if job.get("conclusion") not in _FAILED:
            continue
        if ended_without_a_runner(job) and not_acquired(annotations.get(int(job["id"]), [])):
            unstarted += 1
        elif job.get("name") != aggregate:
            return False  # a real failure, or a sibling cancelled by one
    return unstarted > 0


def _load_annotations(directory: Path, ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    found: dict[int, list[dict[str, Any]]] = {}
    for job_id in ids:
        path = directory / f"{job_id}.json"
        if path.is_file():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            found[job_id] = loaded if isinstance(loaded, list) else []
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("candidates", help="print the ids of jobs that ended without a runner")
    decide = sub.add_parser("decide", help="exit 0 when the run should be rerun")
    decide.add_argument("--annotations", type=Path, required=True, metavar="DIR")
    decide.add_argument("--aggregate", default="ci-ok", help="the job that restates its needs")
    args = parser.parse_args(argv)

    jobs = read_jobs(sys.stdin.read())
    if args.command == "candidates":
        for job_id in candidates(jobs):
            sys.stdout.write(f"{job_id}\n")
        return 0
    annotations = _load_annotations(args.annotations, candidates(jobs))
    rerun = should_rerun(jobs, annotations, aggregate=args.aggregate)
    sys.stdout.write("rerun\n" if rerun else "no rerun\n")
    return 0 if rerun else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
