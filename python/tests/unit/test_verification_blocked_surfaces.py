"""Regression coverage for verification-blocked SDK surfaces (§0.3).

The CLI has no blocked command left: the hidden ``status`` was removed (#1962).
The refused governance/provisioning stubs were deleted, not kept blocked (#730). When a surface is
verified, remove its row here in the same change that records the VERIFIED date
and source in ``docs/verified-apis.md``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import pytest

from donkey_kit import Donkey, DonkeyConfig
from donkey_kit.core.auth import StaticToken
from donkey_kit.experimental import Publication, PublicationAssetType

# Publication.verify() is verified for MCP servers and A2A agents (§7). An API asset has no
# verified drift read, so it stays blocked on verification. preview(), export() and
# publish_if_changed() are declined, not blocked: see test_registry_shapes.py (#1963).
_API_PUBLICATION = Publication(
    asset_type=PublicationAssetType.API,
    group_id="com.example",
    asset_id="blocked-asset",
    version="1.0.0",
    name="Blocked asset",
    description="An API asset whose drift read remains verification-blocked.",
)
_CONFIG = DonkeyConfig(
    telemetry=False,
    correlation_header="X-Test-Correlation-Id",
    call_id_header="X-Test-Call-Id",
)


_ASYNC_BLOCKED_SURFACES: tuple[tuple[str, Callable[[Donkey], Awaitable[object]]], ...] = (
    (
        "publication.verify (api)",
        lambda donkey: _API_PUBLICATION.verify(donkey),
    ),
)


@pytest.mark.parametrize(
    ("_surface", "invoke"),
    _ASYNC_BLOCKED_SURFACES,
    ids=[surface for surface, _ in _ASYNC_BLOCKED_SURFACES],
)
async def test_async_verification_blocked_surfaces_remain_blocked(
    _surface: str,
    invoke: Callable[[Donkey], Awaitable[object]],
) -> None:
    async with Donkey(_CONFIG, auth=StaticToken("unused")) as donkey:
        with pytest.raises(NotImplementedError, match=r"^blocked on verification:"):
            await invoke(donkey)
