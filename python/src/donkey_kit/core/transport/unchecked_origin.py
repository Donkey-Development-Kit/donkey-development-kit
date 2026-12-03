"""Header policy for a request to an origin the SDK did not check (#1994, #2005).

A request to an origin outside the checked set (a redirect hop, a URL a
framework was handed, or the static header snapshot a native framework client
carries) must not carry the SDK's credentials, nor its attribution, cost or
cache headers. The gateway origin keeps them. Pure functions over a request and
a config; no I/O (#728).
"""

from __future__ import annotations

import httpx

from .. import _wire
from ..config import DonkeyConfig
from .headers import _COST_HEADER_SOURCES, credential_headers, strip_credential_headers

__all__ = ["strip_unchecked_origin_headers"]


def _strip_governance_headers(cfg: DonkeyConfig, request: httpx.Request) -> None:
    """Remove the attribution, cache and cost headers (custom dimensions too) from
    an A2A request or one to an unchecked origin, such as a redirect hop (#1994)."""
    names = {
        _wire.ATTRIBUTION_APP_HEADER_PLACEHOLDER,
        _wire.ATTRIBUTION_BUSINESS_GROUP_HEADER_PLACEHOLDER,
        _wire.CACHE_SKIP_HEADER,
        _wire.CACHE_NO_STORE_HEADER,
        _wire.CACHE_TTL_HEADER,
        _wire.CACHE_THRESHOLD_HEADER,
        _wire.CACHE_PRINCIPAL_ID_HEADER,
    }
    names |= {n for _f, a, d in _COST_HEADER_SOURCES for n in (d, getattr(cfg, a) or d)}
    strip_credential_headers(request, frozenset(name.lower() for name in names))
    prefix = _wire.COST_DIMENSION_HEADER_PREFIX.lower()
    for name in [n for n in request.headers if n.lower().startswith(prefix)]:
        del request.headers[name]


def strip_unchecked_origin_headers(cfg: DonkeyConfig, request: httpx.Request) -> None:
    """Remove everything an unchecked origin must not receive: the credential
    headers and the attribution, cost and cache headers. A framework's native
    client sets these as static defaults, so a request to any other origin would
    otherwise carry them (#2005). The gateway origin keeps them. Also the A2A
    rule: an A2A request is stripped the same way (#1994)."""
    strip_credential_headers(request, credential_headers(cfg))
    _strip_governance_headers(cfg, request)
