"""The SSE usage scanner's line buffer is linear and bounded (#1983).

A streamed completion's usage is in its terminal event, so the scanner holds
each partial line until its newline. A stream with no newline must neither make
that quadratic nor grow it without limit.
"""

from __future__ import annotations

import json
import time

import pytest

from donkey_kit.core.transport import streaming
from donkey_kit.core.transport.streaming import _SseUsageScanner

_USAGE = b'data: {"usage": {"prompt_tokens": 7, "completion_tokens": 3}}'


def _feed(scanner: _SseUsageScanner, body: bytes, size: int) -> None:
    for start in range(0, len(body), size):
        scanner.feed(body[start : start + size])


@pytest.mark.parametrize("size", [1, 3, 64, 10_000])
def test_usage_is_read_across_any_chunk_boundary(size: int) -> None:
    body = b'data: {"choices": []}\n\n' + _USAGE + b"\n\ndata: [DONE]\n\n"
    scanner = _SseUsageScanner()

    _feed(scanner, body, size)
    scanner.close()

    assert (scanner.counts["input_tokens"], scanner.counts["output_tokens"]) == (7, 3)


def test_a_final_line_without_a_newline_is_scanned_on_close() -> None:
    scanner = _SseUsageScanner()

    scanner.feed(_USAGE[:10])
    scanner.feed(_USAGE[10:])
    scanner.close()

    assert scanner.counts["input_tokens"] == 7


def test_a_newline_free_stream_holds_at_most_the_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(streaming, "_SSE_LINE_CAP", 1024)
    scanner = _SseUsageScanner()

    for _ in range(1000):
        scanner.feed(b'"usage' + b"x" * 500)
        assert sum(len(p) for p in scanner._parts) <= 1024

    scanner.close()
    assert scanner.counts["input_tokens"] is None


def test_the_line_after_an_overlong_one_is_still_scanned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(streaming, "_SSE_LINE_CAP", 256)
    overlong = b"data: " + json.dumps({"usage": {"prompt_tokens": 99}, "pad": "x" * 400}).encode()
    scanner = _SseUsageScanner()

    _feed(scanner, overlong + b"\n" + _USAGE + b"\n", 50)

    assert scanner.counts["input_tokens"] == 7


def test_a_large_newline_free_stream_scans_in_linear_time() -> None:
    """8 MiB in 4 KiB chunks took about 2.6 s with the old ``bytes +=`` buffer."""
    chunk = b"x" * 4096
    scanner = _SseUsageScanner()

    started = time.perf_counter()
    for _ in range(2048):
        scanner.feed(chunk)
    scanner.close()

    assert time.perf_counter() - started < 1.0
