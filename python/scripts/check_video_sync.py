"""Block a PR that changes code a gallery video shows until the video is updated.

The gallery videos (``website/data/videos.json``) each sit on one docs page, and
``check_docs_sync.py`` already maps every SDK code surface to the page(s) that
describe it. So the chain is: changed code -> surface -> docs page -> videos on
that page. A PR that changes such code must also re-record and republish the
video first: the video-making skill's ``gallery/publish.sh`` rewrites the
video's entry in ``website/public/videos.json`` (its ``dur`` and ``mb``), and
that changed entry in the PR's diff is the proof. A video entry may carry a ``code`` list of
globs (relative to ``python/src/donkey_kit/``) naming the code it actually shows; the video
is then stale only when a changed file matches one, so code its page describes but it does
not show (another framework's starter, #2231) leaves it alone. A ``symbols`` mapping
narrows a matched file further, from the file to the top-level names the video shows
(``{"core/errors.py": ["classify", "PIIDetected"]}``): a change to that file blocks the
video only when the syntax tree of one of those definitions changed, so an edit to a
class the video never shows leaves it alone (#2407). Unlike the docs-sync
reminder this is a gate: it exits 1 when any published video is stale.

A video with no entry in ``website/public/videos.json`` at the base is "coming
soon": nothing is published to go stale, so it never blocks.

    python scripts/check_video_sync.py --base origin/develop [--head HEAD]
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import json
import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from check_docs_sync import _DEFAULT_ROOT, _SRC, SURFACES, changed_files

_MAP = "website/data/videos.json"
_MANIFEST = "website/public/videos.json"
_PAGES = "website/content/"


@dataclass(frozen=True)
class Stale:
    """A published video whose code moved while its manifest entry did not."""

    video: str
    title: str
    changed: tuple[str, ...]

    def __str__(self) -> str:
        return f"{self.video} ({self.title}): {', '.join(self.changed)} changed without a new video"


def route_of(page: str) -> str:
    """The docs route of a content path: ``frameworks/routing.mdx`` -> ``/frameworks/routing``."""
    route = page.removeprefix(_PAGES)
    for suffix in (".mdx", ".md"):
        route = route.removesuffix(suffix)
    parts = route.split("/")
    if parts[-1] == "index":
        parts.pop()
    return "/" + "/".join(parts)


def definitions(source: str, names: list[str]) -> dict[str, str | None]:
    """The syntax tree, dumped, of each top-level ``def``, ``class`` or assignment in
    ``source`` named in ``names``; ``None`` for a name the module does not define.

    A dump ignores comments and formatting but keeps decorators and docstrings, so only
    a change to what the code does or says counts as a change.
    """
    found: dict[str, str | None] = dict.fromkeys(names)
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            targets = [node.name]
        elif isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            targets = [node.target.id]
        else:
            continue
        for name in targets:
            if name in found:
                found[name] = ast.dump(node)
    return found


def symbols_changed(old: str | None, new: str | None, names: list[str]) -> bool:
    """Whether a definition in ``names`` differs between the two versions of a module.

    Conservative: a file that is new, gone or does not parse, and a name that neither
    version defines (a typo in the list), all count as a change, so a bad entry blocks
    the video instead of silently exempting it.
    """
    if old is None or new is None:
        return True
    try:
        before, after = definitions(old, names), definitions(new, names)
    except SyntaxError:
        return True
    return any(before[n] != after[n] or after[n] is None for n in names)


def stale_videos(
    changed: list[str],
    video_map: dict[str, dict[str, object]],
    before: dict[str, dict[str, object]],
    after: dict[str, dict[str, object]],
    shows_changed: Callable[[str, list[str]], bool] | None = None,
) -> list[Stale]:
    """The published videos ``changed`` code makes stale, with no new manifest entry.

    ``before`` and ``after`` are the ``videos`` objects of the publish manifest
    at the base and at the head of the PR. Only code under ``python/src`` counts:
    a docs-only or ledger change does not move what a video shows. ``shows_changed(path,
    names)`` says whether a changed file's listed ``symbols`` differ; it is asked only for
    a video entry that lists symbols for that file, and without it every change counts.
    """
    touched: dict[str, set[str]] = {}
    for surface in SURFACES:
        code = {path for path in changed if surface.code_matches(path)}
        for page in surface.pages:
            touched.setdefault(route_of(page), set()).update(code)
    found: list[Stale] = []
    for video, entry in video_map.items():
        code_changed = touched.get(str(entry.get("page")), set())
        shown = entry.get("code")
        if isinstance(shown, list):
            code_changed = {
                path
                for path in code_changed
                if any(fnmatch.fnmatchcase(path, _SRC + str(glob)) for glob in shown)
            }
        symbols = entry.get("symbols")
        if isinstance(symbols, dict):
            code_changed = {
                path
                for path in code_changed
                if shows_changed is None
                or not _lists(symbols, path)
                or shows_changed(path, _lists(symbols, path))
            }
        published = video in before
        if code_changed and published and after.get(video) == before[video]:
            found.append(Stale(video, str(entry.get("title")), tuple(sorted(code_changed))))
    return found


def _lists(symbols: dict[str, object], path: str) -> list[str]:
    """The names a ``symbols`` mapping lists for the repo-relative ``path``, or ``[]``."""
    names = symbols.get(path.removeprefix(_SRC))
    return [str(n) for n in names] if isinstance(names, list) else []


def _git_text(root: Path, ref: str, path: str) -> str | None:
    """``path`` at ``ref`` as text, or ``None`` when the file does not exist there."""
    result = subprocess.run(
        ["git", "show", f"{ref}:{path}"], cwd=root, capture_output=True, text=True, check=False
    )
    return result.stdout if result.returncode == 0 else None


def _git_json(root: Path, ref: str, path: str) -> dict[str, dict[str, object]]:
    """``path`` at ``ref`` as JSON, or ``{}`` when the file does not exist there."""
    text = _git_text(root, ref, path)
    return json.loads(text) if text is not None else {}


def _merge_base(root: Path, base: str, head: str) -> str:
    """The commit ``head`` branched from ``base`` at, or ``base`` when git finds none."""
    result = subprocess.run(
        ["git", "merge-base", base, head], cwd=root, capture_output=True, text=True, check=False
    )
    return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else base


def _report(found: list[Stale]) -> None:
    annotate = os.environ.get("GITHUB_ACTIONS") == "true"
    for stale in found:
        if annotate:
            print(
                f"::error file={stale.changed[0]},title=video-sync::{stale}; re-record and "
                f"republish it, then commit its new entry in {_MANIFEST}"
            )
        else:
            print(f"video-sync: {stale}", file=sys.stderr)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and found:
        lines = [
            "## Video update required",
            "",
            "This PR changes code that a published gallery video shows. Re-record and "
            f"republish each video first (the video-making skill's `gallery/publish.sh`), "
            f"then commit its refreshed entry in `{_MANIFEST}`:",
            "",
            *(f"- `{s.video}` ({s.title}): `{'`, `'.join(s.changed)}`" for s in found),
            "",
        ]
        with Path(summary).open("a", encoding="utf-8") as handle:
            handle.write("\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=_DEFAULT_ROOT)
    parser.add_argument("--base", required=True, help="git ref the PR is merged into")
    parser.add_argument("--head", default="HEAD")
    args = parser.parse_args(argv)

    changed = changed_files(args.root, args.base, args.head)
    video_map = _git_json(args.root, args.head, _MAP)
    # The baseline is the manifest where the branch left its base, the same commit
    # ``changed_files`` diffs from, so a base that moved on does not change the verdict.
    fork = _merge_base(args.root, args.base, args.head)
    before = _git_json(args.root, fork, _MANIFEST).get("videos", {})
    after = _git_json(args.root, args.head, _MANIFEST).get("videos", {})

    def shows_changed(path: str, names: list[str]) -> bool:
        return symbols_changed(
            _git_text(args.root, fork, path), _git_text(args.root, args.head, path), names
        )

    found = stale_videos(changed, video_map, before, after, shows_changed)
    _report(found)
    if not found:
        print("video-sync: no published video is made stale by this diff.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
