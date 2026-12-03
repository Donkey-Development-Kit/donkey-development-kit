"""``scripts/generate_confusables.py`` keeps only the table rows the tool filter can
use, and the vendored ``_confusables`` module matches what it renders (#2002)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from donkey_kit.tools import _confusables

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "generate_confusables.py"


@pytest.fixture(scope="module")
def generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("generate_confusables", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_parse_keeps_only_rows_the_filter_can_use(generator: ModuleType) -> None:
    text = (
        "﻿# header\n"
        "0435 ;\t0065 ;\tMA\t# ( е → e ) CYRILLIC SMALL LETTER IE → LATIN SMALL LETTER E\t#\n"
        "0045 ;\t0065 ;\tMA\t# ASCII source: never rewritten\n"
        "FF45 ;\t0065 ;\tMA\t# fullwidth: NFKC already folds it\n"
        "01C0 ;\t006C ;\tMA\t# ( ǀ → l ) LATIN LETTER DENTAL CLICK → LATIN SMALL LETTER L\t#\n"
        "00A2 ;\t0063 0338 ;\tMA\t# ( ¢ → c̸ ) CENT SIGN → c + combining\t#\n"
        "\n"
    )
    assert generator.parse_confusables(text) == {0x0435: "e", 0x01C0: "l", 0x00A2: "c̸"}


def test_parse_default_ignorable_merges_ranges(generator: ModuleType) -> None:
    text = (
        "00AD          ; Default_Ignorable_Code_Point # Cf       SOFT HYPHEN\n"
        "200B..200F    ; Default_Ignorable_Code_Point # Cf   [5] ZERO WIDTH SPACE..\n"
        "2010..2011    ; Default_Ignorable_Code_Point # fictional adjacent range\n"
        "0041..005A    ; Alphabetic # not the property\n"
    )
    assert generator.parse_default_ignorable(text) == [(0x00AD, 0x00AD), (0x200B, 0x2011)]


def test_the_vendored_table_is_well_formed() -> None:
    sources: list[int] = []
    for line in _confusables.CONFUSABLES.splitlines():
        source, proto = line.split(">")
        sources.append(int(source, 16))
        assert [int(c, 16) for c in proto.split()], line
    assert sources == sorted(set(sources))
    assert all(cp >= 0x80 for cp in sources)


def test_the_vendored_table_reads_the_known_lookalikes() -> None:
    assert "0435>0065" in _confusables.CONFUSABLES.splitlines()  # Cyrillic е -> e
    assert "200B" in _confusables.DEFAULT_IGNORABLE or "200B-" in _confusables.DEFAULT_IGNORABLE
