"""``reached`` trips exactly at the reserve boundary (#2274). In floats
``1.0 - 0.18`` is ``0.8200000000000001`` and ``0.82`` is below it, so a used
fraction compared to ``1 - reserve`` let the boundary request through."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from donkey_kit.core._window import Window, reached

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _window(limit: int, remaining: int) -> Window:
    window = Window()
    window.limit = limit
    window.remaining = remaining
    return window


@pytest.mark.parametrize("percent", range(1, 100))
def test_the_boundary_trips_for_every_two_decimal_reserve(percent: int) -> None:
    reserve = percent / 100
    assert reached(_window(100, percent), reserve, NOW) is not None


@pytest.mark.parametrize("percent", range(1, 100))
def test_one_above_the_boundary_does_not_trip(percent: int) -> None:
    assert reached(_window(100, percent + 1), percent / 100, NOW) is None
