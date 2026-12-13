"""Tool filtering, collision resolution and descriptor token accounting (BG §2.7).

Pure logic, no framework or network dependency, so it is fully implemented and
unit-testable now.

A filter can only narrow (#222): ``ToolSet.filter()`` calls stack, a tool must
pass every one of them, and nothing here can add a tool the servers did not
expose.
"""

from __future__ import annotations

import json
import math
import unicodedata
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import cache

from ..core.errors import ConfigError
from ._confusables import CONFUSABLES, DEFAULT_IGNORABLE

__all__ = [
    "ToolDescriptor",
    "ToolFilter",
    "check_patterns",
    "descriptor_tokens",
    "resolve_collisions",
    "unresolved_dropped",
]

# A rough tokens-per-character ratio for English text and JSON under the common
# BPE tokenizers. descriptor_tokens() is an estimate, not a tokenizer count.
_CHARS_PER_TOKEN = 4


@dataclass(frozen=True)
class ToolDescriptor:
    """A tool as seen before binding: which server it came from, its name, and
    metadata used for filtering and token-cost accounting (BG §2.7).

    ``input_schema`` is the tool's JSON Schema ``inputSchema``, when the server
    published one. It is left out of equality and hashing."""

    server: str  # short server name
    name: str
    description: str | None = None
    tags: tuple[str, ...] = ()
    input_schema: Mapping[str, object] | None = field(default=None, compare=False)

    @property
    def qualified_name(self) -> str:
        """``<server>__<name>``, the name collision resolution exposes on a clash."""
        return f"{self.server}__{self.name}"


@dataclass(frozen=True)
class ToolExclusion:
    """A tool a server lists that a ``ToolSet`` does not expose (#312): its name,
    its server's short name and why, such as ``"filter"`` for one a
    ``filter()`` call removed."""

    name: str
    server: str
    reason: str


def _matches(patterns: Iterable[str], tool: ToolDescriptor) -> bool:
    """Whether a pattern matches ``tool``'s name exactly (case and code points)."""
    return any(fnmatchcase(tool.name, p) or fnmatchcase(tool.qualified_name, p) for p in patterns)


def _fold(text: str) -> str:
    """``text`` NFKC-normalised, then casefolded: ``Delete_user`` and a fullwidth
    ``ｄｅｌｅｔｅ_user`` both fold to ``delete_user`` (#1985)."""
    return unicodedata.normalize("NFKC", text).casefold()


@cache
def _tables() -> tuple[dict[str, str], tuple[int, ...], tuple[int, ...]]:
    """The vendored UTS #39 data, parsed on first use: ``source -> prototype``,
    and the Default_Ignorable ranges as sorted first and last code points."""
    mapping = {
        chr(int(source, 16)): "".join(chr(int(c, 16)) for c in proto.split())
        for source, proto in (line.split(">") for line in CONFUSABLES.splitlines())
    }
    firsts: list[int] = []
    lasts: list[int] = []
    for token in DEFAULT_IGNORABLE.split():
        first, _, last = token.partition("-")
        firsts.append(int(first, 16))
        lasts.append(int(last or first, 16))
    return mapping, tuple(firsts), tuple(lasts)


def _ignorable(char: str) -> bool:
    """Whether ``char`` is a Default_Ignorable code point: invisible, so UTS #39
    drops it, and a zero-width space inside a name must not hide it from a pattern."""
    _, firsts, lasts = _tables()
    i = bisect_right(firsts, ord(char)) - 1
    return i >= 0 and ord(char) <= lasts[i]


def _skeleton(text: str) -> str:
    """``text`` folded, with each non-ASCII character read as the character it
    looks like (the UTS #39 skeleton, #2002) and invisible ones removed, so the
    Cyrillic ``е`` in ``dеlete_user`` becomes ``e``. ASCII is never rewritten:
    ``l``, ``1`` and ``I`` stay apart. A lookalike of a glob character stays as
    written, on a name and on a pattern alike, so it never turns into a wildcard."""
    mapping, _, _ = _tables()
    out: list[str] = []
    for char in _fold(text):
        if char.isascii():
            out.append(char)
        elif _ignorable(char):
            continue
        else:
            proto = mapping.get(char, char)
            out.append(char if any(g in proto for g in "*?[]") else proto)
    return _fold("".join(out))


_OPAQUE = frozenset({"Cn", "Co", "Cs"})


def _unresolved(name: str) -> bool:
    """Whether ``name`` keeps a character the skeleton cannot read: any control
    character (ASCII ones too, since ``_skeleton`` keeps ASCII as written, so
    ``get\\x00user`` would otherwise dodge ``get*user`` on a client that drops the
    byte, #2262), or a non-ASCII unassigned, private-use or surrogate code point.
    Nothing is known of what such a character looks like, so no pattern could be
    trusted to catch a lookalike made of it (#1985)."""
    return any(
        unicodedata.category(c) == "Cc" or (not c.isascii() and unicodedata.category(c) in _OPAQUE)
        for c in _skeleton(name)
    )


def _literal_globs(pattern: str) -> str:
    """``pattern`` with each glob character that NFKC would *make* out of a
    non-ASCII one written as a one-character class, so the fullwidth ``＊`` in
    ``get_＊`` matches a literal ``*`` and never every name (#2275). An ASCII
    glob character is the author's wildcard and stays one."""
    out: list[str] = []
    for char in pattern:
        if char.isascii():
            out.append(char)
            continue
        out.extend(f"[{g}]" if g in "*?[]" else g for g in unicodedata.normalize("NFKC", char))
    return "".join(out)


def _folded_match(patterns: Iterable[str], tool: ToolDescriptor) -> bool:
    """Whether a pattern matches ``tool``, both sides as skeletons (#1985, #2002)."""
    name, qualified = _skeleton(tool.name), _skeleton(tool.qualified_name)
    return any(
        fnmatchcase(name, p) or fnmatchcase(qualified, p)
        for p in (_skeleton(_literal_globs(p)) for p in patterns)
    )


def _denied(patterns: frozenset[str], tool: ToolDescriptor) -> bool:
    """Whether a deny list drops ``tool``: a pattern matches its skeleton, or the
    list is not empty and the name has a character the skeleton cannot read
    (#1985). A name with a genuinely non-ASCII character that no pattern matches
    stays (#2002)."""
    if not patterns:
        return False
    return _unresolved(tool.name) or _folded_match(patterns, tool)


def unresolved_dropped(f: ToolFilter, tools: Iterable[ToolDescriptor]) -> list[ToolDescriptor]:
    """The tools ``f``'s deny list drops only because the name has a character the
    skeleton cannot read, not because a pattern matches it (#1985, #2002)."""
    if not f.deny:
        return []
    return [t for t in tools if _unresolved(t.name) and not _folded_match(f.deny, t)]


@dataclass(frozen=True)
class ToolFilter:
    """Allow-list, deny-list and predicate applied to tool descriptors; deny wins.

    ``allow`` and ``deny`` hold exact names or glob patterns (``get_*``), each
    matched against the bare tool name and the server-qualified one
    (``hr__get_employee``, ``hr__*``).

    Each side fails closed (#1985, #2002). ``deny`` matches names and patterns as
    skeletons: NFKC-normalised, casefolded, with each non-ASCII character read as
    the one it looks like (UTS #39) and invisible characters removed. So
    ``deny=["delete_*"]`` also drops ``Delete_user`` and a ``dеlete_user`` with a
    Cyrillic ``е``, while a tool with a genuinely non-ASCII name no pattern
    matches stays. With any deny entry, a tool whose name keeps a character the
    skeleton cannot read (a control, unassigned or private-use code point) is
    dropped, and ``ToolSet`` logs a warning naming it. ``allow`` stays exact, so
    it never admits a variant it does not name."""

    allow: frozenset[str] | None = None
    deny: frozenset[str] = frozenset()
    predicate: Callable[[ToolDescriptor], bool] | None = None

    def accepts(self, tool: ToolDescriptor) -> bool:
        """True when ``tool`` passes the deny-list, the allow-list and the predicate."""
        if _denied(self.deny, tool):
            return False
        if self.allow is not None and not _matches(self.allow, tool):
            return False
        if self.predicate is not None and not self.predicate(tool):
            return False
        return True


def check_patterns(f: ToolFilter, tools: Sequence[ToolDescriptor]) -> None:
    """Refuse an ``allow`` or ``deny`` entry that matches none of ``tools``, so a
    typo never silently empties the set or leaves a tool exposed.

    ``tools`` is every tool the servers expose, before any filter.

    Raises:
        ConfigError: An entry matches no tool.
    """
    unmatched = sorted(
        {p for p in f.allow or frozenset() if not any(_matches((p,), t) for t in tools)}
        | {p for p in f.deny if not any(_folded_match((p,), t) for t in tools)}
    )
    if unmatched:
        raise ConfigError(
            f"filter() names tools no server in this ToolSet exposes: {', '.join(unmatched)}.",
            remediation=(
                "Use a tool name or glob pattern that matches a tool the servers expose "
                "(see ToolSet.name_map), or '<server>__<tool>' to name one server's tool."
            ),
        )


def resolve_collisions(
    tools: list[ToolDescriptor],
) -> tuple[dict[str, ToolDescriptor], dict[str, str]]:
    """Resolve name collisions across servers by prefixing with the server's
    short name (BG §2.7): ``hr__get_employee``.

    Returns ``(exposed_name -> descriptor, exposed_name -> original_name)`` so a
    developer can debug why the model called ``hr__get_employee`` via
    ``ToolSet.name_map`` (BG §2.7).

    Raises:
        ConfigError: Two tools would still be exposed under one name, such as
            two servers sharing a short name, or a tool literally named like
            another's prefixed form. Neither is dropped silently.
    """

    counts: dict[str, int] = {}
    for tool in tools:
        counts[tool.name] = counts.get(tool.name, 0) + 1

    exposed: dict[str, ToolDescriptor] = {}
    name_map: dict[str, str] = {}
    clashes: set[str] = set()
    for tool in tools:
        exposed_name = tool.qualified_name if counts[tool.name] > 1 else tool.name
        if exposed_name in exposed:
            clashes.add(exposed_name)
        exposed[exposed_name] = tool
        name_map[exposed_name] = tool.name
    if clashes:
        raise ConfigError(
            f"Several tools would be exposed to the model as: {', '.join(sorted(clashes))}.",
            remediation=(
                "Keep the clashing tools apart with filter(deny=[...]), or leave one of "
                "the servers that share a short name out of the ToolSet."
            ),
        )
    return exposed, name_map


def _model_form(name: str, tool: ToolDescriptor) -> dict[str, object]:
    """The descriptor as a model's ``tools`` list carries it."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": tool.description or "",
            "parameters": dict(tool.input_schema or {"type": "object", "properties": {}}),
        },
    }


def descriptor_tokens(exposed: Mapping[str, ToolDescriptor]) -> int:
    """Estimate the prompt tokens the ``exposed`` descriptors cost on every model
    call (#222): the JSON of each as an OpenAI-style function tool, at about four
    characters per token. Tokenizers differ by model, so treat it as a guide for
    comparing tool sets, not a bill."""
    chars = sum(
        len(json.dumps(_model_form(name, tool), separators=(",", ":"), default=str))
        for name, tool in exposed.items()
    )
    return math.ceil(chars / _CHARS_PER_TOKEN)
