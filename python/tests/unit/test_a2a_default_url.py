"""The card URL ``serve()`` advertises for a bind address (#2278): an IPv6 host
is bracketed, or the URL does not parse and ``guard_listener`` gets no
``allowed_hosts`` entry from it."""

from __future__ import annotations

import pytest

from donkey_kit.a2a._server import _default_url
from donkey_kit.core.endpoints import host_of


@pytest.mark.parametrize(
    ("host", "url", "parsed"),
    [
        ("127.0.0.1", "http://127.0.0.1:8000/", "127.0.0.1"),
        ("localhost", "http://localhost:8000/", "localhost"),
        ("::1", "http://[::1]:8000/", "::1"),
        ("::", "http://[::]:8000/", "::"),
        ("[::1]", "http://[::1]:8000/", "::1"),
    ],
)
def test_the_default_card_url_parses_back_to_its_host(host: str, url: str, parsed: str) -> None:
    assert _default_url(host, 8000) == url
    assert host_of(url) == parsed
