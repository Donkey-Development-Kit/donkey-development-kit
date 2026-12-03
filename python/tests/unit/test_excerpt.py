"""``core.excerpt``: redaction stays correct and costs bounded work on hostile text.

The text :func:`excerpt` quotes comes from a remote party, so its cost must not
grow with the size of what that party sends. The bound is asserted structurally
(what the patterns are handed) rather than by a tight wall-clock limit; the one
timing test uses a bound two orders of magnitude above the linear cost, so it
fails only on quadratic behaviour, never on a slow CI runner.
"""

from __future__ import annotations

import re
import time

import pytest

from donkey_kit.core import excerpt as excerpt_module
from donkey_kit.core.excerpt import excerpt

_EMAIL = excerpt_module._PATTERNS[-1][0]


class _RecordingPattern:
    """Wraps a compiled pattern and records the length of every text it is given."""

    def __init__(self, pattern: re.Pattern[str], seen: list[int]) -> None:
        self._pattern = pattern
        self._seen = seen

    def sub(self, replacement: str, text: str) -> str:
        self._seen.append(len(text))
        return self._pattern.sub(replacement, text)


@pytest.mark.parametrize("limit", [1, 200, 256, 300])
def test_the_patterns_only_see_a_bounded_window(
    monkeypatch: pytest.MonkeyPatch, limit: int
) -> None:
    seen: list[int] = []
    monkeypatch.setattr(
        excerpt_module,
        "_PATTERNS",
        tuple((_RecordingPattern(p, seen), r) for p, r in excerpt_module._PATTERNS),
    )
    out = excerpt("a" * 1_000_000, limit)
    assert seen
    assert max(seen) <= excerpt_module._WINDOW_FACTOR * limit
    assert len(out) <= limit
    assert out.endswith("…")


@pytest.mark.parametrize(
    "hostile",
    [
        "a" * 200_000,
        "a." * 100_000,
        "a-b.c+d_" * 25_000,
        "x@" + "a" * 200_000,
    ],
    ids=["word-run", "dotted-run", "mixed-local-part", "at-then-run"],
)
def test_the_email_pattern_is_linear_on_a_run_without_a_domain(hostile: str) -> None:
    # Linear cost here is a few milliseconds; the old pattern took minutes.
    start = time.perf_counter()
    _EMAIL.sub("***", hostile)
    assert time.perf_counter() - start < 2.0


def test_a_huge_hostile_error_body_still_excerpts_quickly() -> None:
    start = time.perf_counter()
    out = excerpt("a" * 1_000_000)
    assert time.perf_counter() - start < 2.0
    assert len(out) == 300
    assert out.endswith("…")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("contact jane.doe+ops@example.co.uk now", "contact *** now"),
        ("mail:<ops@example.com>", "mail:<***>"),
        ("a,b@example.com", "a,***"),
        ("user@localhost", "user@localhost"),
        ("Authorization: Bearer abcdefgh12345678", "Authorization: *** ***"),
        ("short text", "short text"),
    ],
)
def test_redaction_is_unchanged_for_ordinary_text(text: str, expected: str) -> None:
    assert excerpt(text) == expected


def test_a_secret_cut_by_the_window_is_dropped_not_half_shown() -> None:
    limit = 10
    window = excerpt_module._WINDOW_FACTOR * limit
    # The key starts inside the window and ends past it: a cut mid-token could
    # leave a fragment shorter than the pattern's minimum, so it must not show.
    key = "sk-" + "Z" * 40
    text = "x" * (window - 8) + " " + key
    out = excerpt(text, limit)
    assert "Z" not in out
    assert "sk-" not in out


def test_text_inside_the_window_but_over_the_limit_is_redacted_then_cut() -> None:
    text = "see ops@example.com " + "word " * 150
    assert len(text) < excerpt_module._WINDOW_FACTOR * 300
    out = excerpt(text)
    assert out.startswith("see *** word")
    assert len(out) <= 300
    assert out.endswith("…")
