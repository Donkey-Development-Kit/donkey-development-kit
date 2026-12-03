"""Regenerate ``donkey_kit/tools/_confusables.py`` from the Unicode data files (#2002).

The tool-access deny filter maps a tool name through the UTS #39 confusables
table before it matches a pattern (``donkey_kit.tools.filter``), so a Cyrillic
``е`` in ``dеlete_user`` is read as the Latin ``e``. The table is vendored
rather than imported from a package: it is data, not code, and every direct
dependency is a reviewed decision (#936).

    python scripts/generate_confusables.py [UNICODE_VERSION]

Reads ``confusables.txt`` (UTS #39) and
``DerivedCoreProperties.txt`` (the Default_Ignorable_Code_Point property) for
``UNICODE_VERSION`` (default ``18.0.0``) from unicode.org and rewrites the module
in place. Run ``ruff format`` on it afterwards. The output is deterministic, so
a rerun with the same version changes nothing.

Entries kept are only those the filter can use: it never rewrites an ASCII
character, and it folds (NFKC, then casefold) before it looks a character up, so
a source the fold already changes can never be looked up as itself.
"""

from __future__ import annotations

import re
import sys
import unicodedata
import urllib.request
from pathlib import Path

_DEFAULT_VERSION = "18.0.0"
_OUT = Path(__file__).resolve().parents[1] / "src" / "donkey_kit" / "tools" / "_confusables.py"
_CONFUSABLES_URL = "https://www.unicode.org/Public/{version}/security/confusables.txt"
_PROPERTIES_URL = "https://www.unicode.org/Public/{version}/ucd/DerivedCoreProperties.txt"


def _fetch(url: str) -> str:
    with urllib.request.urlopen(url, timeout=60) as response:
        return str(response.read().decode("utf-8"))


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def parse_confusables(text: str) -> dict[int, str]:
    """The ``source -> prototype`` mappings the filter can use, by source code point."""
    mappings: dict[int, str] = {}
    for line in text.splitlines():
        body = line.split("#", 1)[0].strip().lstrip("\ufeff")
        if not body:
            continue
        source, proto, *_ = (field.strip() for field in body.split(";"))
        codepoint = int(source, 16)
        prototype = "".join(chr(int(c, 16)) for c in proto.split())
        if (
            codepoint < 0x80
            or _fold(chr(codepoint)) != chr(codepoint)
            or prototype == chr(codepoint)
        ):
            continue
        mappings[codepoint] = prototype
    return mappings


def parse_default_ignorable(text: str) -> list[tuple[int, int]]:
    """The Default_Ignorable_Code_Point ranges, merged and sorted."""
    ranges: list[tuple[int, int]] = []
    for line in text.splitlines():
        match = re.match(
            r"^([0-9A-F]+)(?:\.\.([0-9A-F]+))?\s*;\s*Default_Ignorable_Code_Point\b", line
        )
        if match:
            start = int(match.group(1), 16)
            ranges.append((start, int(match.group(2) or match.group(1), 16)))
    merged: list[tuple[int, int]] = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def render(version: str, mappings: dict[int, str], ignorable: list[tuple[int, int]]) -> str:
    lines = [
        f"{cp:04X}>{' '.join(f'{ord(c):04X}' for c in mappings[cp])}" for cp in sorted(mappings)
    ]
    ranges = "\n".join(f"{a:04X}" if a == b else f"{a:04X}-{b:04X}" for a, b in ignorable)
    body = "\n".join(lines)
    return f'''"""UTS #39 confusables data for the tool-access filter. GENERATED, do not edit.

Regenerate with ``python scripts/generate_confusables.py`` (#2002). Source: the
Unicode Security Mechanisms data files, version {version}. Copyright (c) Unicode,
Inc. Distributed under the Unicode License v3 (https://www.unicode.org/license.txt).
"""

from __future__ import annotations

# ``<source hex>><prototype hex...>``, one per line: ASCII sources and sources that
# NFKC plus casefolding already change are left out (the filter folds first).
CONFUSABLES = """\\
{body}
"""

# Default_Ignorable_Code_Point, as ``<hex>`` or ``<first>-<last>`` (UTS #39 drops these
# when it builds a skeleton).
DEFAULT_IGNORABLE = """\\
{ranges}
"""
'''


def main(argv: list[str]) -> int:
    version = argv[1] if len(argv) > 1 else _DEFAULT_VERSION
    mappings = parse_confusables(_fetch(_CONFUSABLES_URL.format(version=version)))
    ignorable = parse_default_ignorable(_fetch(_PROPERTIES_URL.format(version=version)))
    _OUT.write_text(render(version, mappings, ignorable), encoding="utf-8")
    print(f"wrote {_OUT} ({len(mappings)} mappings, {len(ignorable)} ignorable ranges)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
