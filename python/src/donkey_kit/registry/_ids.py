"""What an Exchange group id, asset id or version may be before it is put in a URL path (#2252).

Exchange group ids are reverse-DNS names or organization UUIDs and asset ids are
slugs, so ``/``, ``?``, ``#``, ``\\``, whitespace and ``..`` have no place in them;
each would be re-read by the HTTP stack as a different path or a query string.
"""

from __future__ import annotations

import re
from urllib.parse import quote

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")


def is_exchange_id(value: object) -> bool:
    """Whether ``value`` is usable as an Exchange group id or asset id."""
    return isinstance(value, str) and _ID.fullmatch(value) is not None and ".." not in value


def is_exchange_version(value: object) -> bool:
    """Whether ``value`` is usable as an Exchange version path segment."""
    return isinstance(value, str) and _VERSION.fullmatch(value) is not None and ".." not in value


def segment(value: str) -> str:
    """``value`` as one URL path segment: every reserved character escaped."""
    return quote(value, safe="")
