"""``donkey.strands.model(..., client_args=...)`` stays governed (#2266).

``connection_kwargs()`` nests the shared transport, the gateway headers and
``max_retries=0`` in one ``client_args`` dict. A caller's own ``client_args``
adds to it and never replaces the governed options.
"""

from __future__ import annotations

from typing import Any

import httpx

from donkey_kit.integrations.strands import _merged_client_args

_GOVERNED: dict[str, Any] = {
    "base_url": "https://proxy.example.internal/openai/",
    "api_key": "placeholder",
    "default_headers": {"client_id": "cid", "client_secret": "secret"},
    "http_client": httpx.AsyncClient(),
    "max_retries": 0,
}


def test_a_callers_client_args_keep_the_shared_transport_and_the_secret_headers() -> None:
    merged = _merged_client_args(_GOVERNED, {"timeout": 5.0})
    assert merged["http_client"] is _GOVERNED["http_client"]
    assert merged["max_retries"] == 0
    assert merged["default_headers"] == {"client_id": "cid", "client_secret": "secret"}
    assert merged["timeout"] == 5.0


def test_a_caller_cannot_swap_out_the_governed_options() -> None:
    merged = _merged_client_args(
        _GOVERNED,
        {
            "http_client": httpx.AsyncClient(),
            "max_retries": 5,
            "default_headers": {"client_id": "other", "x-extra": "1"},
        },
    )
    assert merged["http_client"] is _GOVERNED["http_client"]
    assert merged["max_retries"] == 0
    assert merged["default_headers"] == {
        "client_id": "cid",
        "client_secret": "secret",
        "x-extra": "1",
    }


def test_base_url_and_api_key_follow_the_caller() -> None:
    merged = _merged_client_args(_GOVERNED, {"base_url": "https://other.example/", "api_key": "k"})
    assert merged["base_url"] == "https://other.example/"
    assert merged["api_key"] == "k"
