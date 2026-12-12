"""The connected-app scope each control-plane call needs (docs/scopes.md, #23).

Each scope was isolated with a fresh ``client_credentials`` app per candidate
set (docs/verified-apis.md §1): a scope removed from an app keeps working for a
while, so a reused app over-reports. A missing scope does not have one shape:
Accounts answers ``401``; API Manager, Exchange, Gateway Manager and API
Governance answer ``403``; the Exchange Graph search answers ``200`` with no
assets, so that one cannot be caught here.
"""

from __future__ import annotations

from typing import Any

import httpx

from ..core.errors import AuthError, RegistryError
from ..core.excerpt import excerpt

#: The consumer page listing every scope.
SCOPES_DOC = "https://docs.donkey-kit.dev/reference/scopes"

ENVIRONMENTS = "view:environment"
EXCHANGE_READ = "read:exchange"
EXCHANGE_PUBLISH = "manage:exchange"
API_READ = "read:api_configuration"
POLICIES_READ = "read:api_policies"
GATEWAY_READ = "read:servers"
# What ``donkey expose`` writes with (#226): the instance create also needs
# EXCHANGE_READ, the deploy also GATEWAY_READ.
API_WRITE = "manage:api_configuration"
POLICIES_WRITE = "manage:api_policies"
DEPLOY = "manage:api_proxies"


def missing_scope(
    response: httpx.Response, message: str, *, scope: str, org_id: str | None
) -> AuthError:
    """The :class:`AuthError` for a ``401``/``403`` on a call that needs ``scope``."""
    where = f"business group {org_id}" if org_id else "the business group"
    return AuthError(
        message,
        remediation=(
            f"The connected app likely lacks the scope '{scope}' on {where}. Grant it to "
            f"the app in Access Management, then re-run. See {SCOPES_DOC}."
        ),
        response=response,
    )


def json_body(response: httpx.Response, what: str) -> Any:  # noqa: ANN401 - JSON
    """The decoded JSON of a successful ``response``.

    A gateway or WAF can answer ``200`` with an HTML page; that is a
    :class:`RegistryError` naming the status, not a ``JSONDecodeError`` that
    aborts a multi-asset run (#2272).
    """
    try:
        return response.json()
    except ValueError as exc:
        raise RegistryError(
            f"{what}: HTTP {response.status_code} was not JSON ({excerpt(response.text)})"
        ) from exc


def json_key(body: object, key: str, what: str) -> Any:  # noqa: ANN401 - JSON
    """``body[key]``, or a :class:`RegistryError` when the body has no such key."""
    if not isinstance(body, dict) or key not in body:
        raise RegistryError(f"{what}: the response has no {key!r}")
    return body[key]
