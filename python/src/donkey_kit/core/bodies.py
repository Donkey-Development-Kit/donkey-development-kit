"""Reading a response body the SDK did not write, within a byte cap (#1983).

A governed server, an Exchange host or the pre-signed link a file sits behind
decides how long its body is. :func:`read_capped` reads a streamed response's
decoded bytes and stops at ``cap``, so a hostile or broken upstream cannot fill
the agent process's memory. Within the cap it hands back a buffered copy of the
response, which the caller reads as any other.
"""

from __future__ import annotations

import httpx

__all__ = ["read_capped"]

# The response is rebuilt from decoded bytes, so these no longer describe it.
_ENCODING_HEADERS = frozenset({"content-encoding", "content-length", "transfer-encoding"})


async def read_capped(response: httpx.Response, cap: int) -> httpx.Response | None:
    """A buffered copy of ``response`` when its decoded body is at most ``cap``
    bytes, or ``None`` when it is larger. The decoded size is the one counted, so
    a compressed body cannot expand past the cap. ``response`` is closed either
    way; call this inside ``client.stream(...)``.
    """
    chunks: list[bytes] = []
    size = 0
    try:
        async for chunk in response.aiter_bytes():
            size += len(chunk)
            if size > cap:
                return None
            chunks.append(chunk)
    finally:
        await response.aclose()
    headers = [(k, v) for k, v in response.headers.multi_items() if k not in _ENCODING_HEADERS]
    return httpx.Response(
        response.status_code,
        headers=headers,
        content=b"".join(chunks),
        request=response.request,
    )
