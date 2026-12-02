"""Every verification guard is a documented known gap (#1957, #262).

``_verify.blocked(...)`` refuses a surface whose platform contract is unverified
(§0.3). ``website/content/reference/unsupported-boundary.mdx`` lists each guard
under "Known gaps" so a reviewer does not have to read the source to find them.
This test walks the package for guard call sites and holds that list to them in
both directions: a new guard without a row fails, and so does a row whose guard
was removed (remove the row in the same change that records the VERIFIED date
in ``docs/verified-apis.md``).

A site is keyed by its file and enclosing function, not its line number, so
unrelated edits above a guard do not break the test.
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from donkey_kit.registry.introspect import _adk

_ROOT = Path(__file__).resolve().parents[3]
_SRC = _ROOT / "python/src/donkey_kit"
_PAGE = _ROOT / "website/content/reference/unsupported-boundary.mdx"

_Site = tuple[str, str]  # (path relative to the package, dotted enclosing scope)
_SOURCE_CELL = re.compile(r"`([\w/]+\.py)` · `([\w.]+)`")


def _is_guard(call: ast.Call) -> bool:
    func = call.func
    if isinstance(func, ast.Attribute):
        return (
            func.attr == "blocked"
            and isinstance(func.value, ast.Name)
            and func.value.id == "_verify"
        )
    # The hidden CLI command refuses through this helper, which exits 3.
    return isinstance(func, ast.Name) and func.id == "_exit_blocked"


class _Finder(ast.NodeVisitor):
    def __init__(self, rel: str, found: Counter[_Site]) -> None:
        self._rel = rel
        self._found = found
        self._scope: list[str] = []

    def _enter(self, node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self._scope.append(node.name)
        self.generic_visit(node)
        self._scope.pop()

    visit_ClassDef = visit_FunctionDef = visit_AsyncFunctionDef = _enter

    def visit_Call(self, node: ast.Call) -> None:
        if _is_guard(node):
            self._found[(self._rel, ".".join(self._scope))] += 1
        self.generic_visit(node)


def _guards_in_source() -> Counter[_Site]:
    found: Counter[_Site] = Counter()
    for path in sorted(_SRC.rglob("*.py")):
        rel = path.relative_to(_SRC).as_posix()
        _Finder(rel, found).visit(ast.parse(path.read_text()))
    return found


def _known_gap_rows() -> list[list[str]]:
    text = _PAGE.read_text()
    start = text.index("\n## Known gaps\n")
    end = text.index("\n## ", start + 1)
    rows: list[list[str]] = []
    for line in text[start:end].splitlines():
        if not line.startswith("|") or set(line) <= set("|- "):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells[0] != "Guard":
            rows.append(cells)
    return rows


def _documented() -> Counter[_Site]:
    documented: Counter[_Site] = Counter()
    for cells in _known_gap_rows():
        match = _SOURCE_CELL.fullmatch(cells[1])
        assert match, f"source cell is not '`file.py` · `Scope`': {cells[1]!r}"
        documented[(match[1], match[2])] += 1
    return documented


def test_the_guard_scan_finds_the_guards() -> None:
    # A scan that silently matched nothing would make the drift test vacuous.
    found = _guards_in_source()
    assert sum(found.values()) >= 15
    assert ("registry/exchange.py", "ExchangeRegistry.search") in found
    assert ("cli/_blocked.py", "status") in found


def test_every_guard_in_the_source_is_a_documented_known_gap() -> None:
    missing = _guards_in_source() - _documented()
    assert not missing, (
        "guards with no row under 'Known gaps' in "
        f"website/content/reference/unsupported-boundary.mdx: {sorted(missing.items())}"
    )


def test_every_documented_known_gap_has_a_guard_in_the_source() -> None:
    stale = _documented() - _guards_in_source()
    assert not stale, (
        "rows under 'Known gaps' whose guard is gone (record the VERIFIED date in "
        f"docs/verified-apis.md and delete the row): {sorted(stale.items())}"
    )


def test_every_known_gap_row_says_why_and_what_would_lift_it() -> None:
    for cells in _known_gap_rows():
        assert len(cells) == 5, f"expected 5 columns, got {len(cells)}: {cells[0]}"
        assert all(cells), f"an empty cell in the row for {cells[0]}"


def test_an_adk_tool_without_a_schema_is_refused_not_guessed() -> None:
    # ADK's declaration is a private read (ledger §10). With no schema the SDK has
    # nothing to put in a descriptor, so it refuses instead of publishing an empty one.
    declaration = SimpleNamespace(name="t", description="d", parameters_json_schema=None)
    tool = SimpleNamespace(_get_declaration=lambda: declaration)
    with pytest.raises(NotImplementedError, match=r"^blocked.*parameters_json_schema"):
        _adk(tool)
    gone = SimpleNamespace(_get_declaration=lambda: None)
    with pytest.raises(NotImplementedError, match=r"^blocked on verification:"):
        _adk(gone)
