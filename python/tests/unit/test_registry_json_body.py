"""A 2xx that is not the JSON a registry call expects is a ``RegistryError``
naming the status, never a ``JSONDecodeError``/``KeyError`` that aborts a
multi-asset run or prints a traceback (#2272)."""

from __future__ import annotations

import httpx
import pytest

from donkey_kit.core.errors import DonkeyError, RegistryError
from donkey_kit.registry import _scopes


def test_an_html_200_is_a_registry_error_with_the_status() -> None:
    response = httpx.Response(200, text="<html>Access denied by WAF</html>")
    with pytest.raises(RegistryError, match=r"deploying: HTTP 200 was not JSON .*WAF"):
        _scopes.json_body(response, "deploying")


def test_a_json_body_is_returned_whole() -> None:
    assert _scopes.json_body(httpx.Response(200, json={"id": 7}), "x") == {"id": 7}


@pytest.mark.parametrize("body", [{}, {"other": 1}, [1, 2], "text", None])
def test_a_body_missing_the_key_is_a_registry_error(body: object) -> None:
    with pytest.raises(DonkeyError, match="no 'id'"):
        _scopes.json_key(body, "id", "creating instance")


def test_a_present_key_is_returned() -> None:
    assert _scopes.json_key({"id": 3}, "id", "x") == 3
