"""Fixture-driven validation of the registry value types against real data.

The fixtures under ``tests/fixtures/a2d/`` are faithful captures from the A2D
platform's MCP tools (see that directory's README). These tests prove the SDK's
``McpServerHandle`` / ``ToolDescriptor`` / ``AssetRef`` types can represent
real-world shapes (BG §1.5) — WITHOUT wiring the (still-blocked) ``ExchangeRegistry``
to any live endpoint. The raw→domain mapping lives here in the test, not in the
SDK, precisely because the direct Anypoint REST contract is still UNVERIFIED
(verification discipline); only the shapes are confirmed.
"""

from __future__ import annotations

import inspect
import json
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from donkey_kit.core.config import DonkeyConfig
from donkey_kit.core.transport import DonkeyAsyncClient
from donkey_kit.experimental import AssetRef, AssetType, Publication, PublicationAssetType
from donkey_kit.registry.exchange import ExchangeRegistry
from donkey_kit.registry.models import McpServerHandle
from donkey_kit.registry.publication import publish_if_changed
from donkey_kit.tools.filter import ToolDescriptor, resolve_collisions

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "a2d"

# Observed transport kinds → the SDK's normalized transport identifier.
_TRANSPORT_NORMALIZATION = {"streamableHttp": "streamable_http"}

_REF = AssetRef(group_id="com.example", asset_id="blocked-asset", version="1.0.0")
_REGISTRY = ExchangeRegistry(
    DonkeyConfig(client_id="client", client_secret="secret", org_id="org"),
    cast(DonkeyAsyncClient, object()),
)
_PUBLICATION = Publication(
    asset_type=PublicationAssetType.MCP_SERVER,
    group_id=_REF.group_id,
    asset_id=_REF.asset_id,
    version=_REF.version,
    name="Blocked asset",
    description="An asset whose publication surfaces remain verification-blocked.",
)

_DECLINED_SURFACES: tuple[tuple[str, Callable[[], object], str], ...] = (
    (
        "publication.preview",
        lambda: _PUBLICATION.preview(object()),
        "check_description_quality",
    ),
    ("publication.export", _PUBLICATION.export, "donkey publish"),
    (
        "publish_if_changed",
        lambda: publish_if_changed(_PUBLICATION, object()),
        "donkey publish --if-changed",
    ),
    (
        "registry.search(governed=)",
        lambda: _REGISTRY.search(governed=True),
        "donkey.tools.discover",
    ),
    (
        "registry.search(environment=)",
        lambda: _REGISTRY.search(environment="Production"),
        "donkey.tools.discover",
    ),
    ("registry.warm", lambda: _REGISTRY.warm(), "donkey.tools.warm"),
)


def test_package_root_asset_types_share_discovery_literal_values() -> None:
    discovery_type: AssetType = "mcp"
    ref = AssetRef(group_id="com.acme", asset_id="tools", version="1.0.0", type=discovery_type)

    assert ref.type == "mcp"
    assert PublicationAssetType.MCP_SERVER.value == ref.type
    assert PublicationAssetType.A2A_AGENT.value == "a2a-agent"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def _endpoint_for(environments: list[dict], asset_id: str, env_type: str) -> str:
    for env in environments:
        if (
            env["asset_type"] == "mcp_server"
            and env["asset_id"] == asset_id
            and env["environment_type"] == env_type
        ):
            return env["base_url"]
    raise LookupError(f"no mcp_server env for {asset_id} / {env_type}")


def test_mcp_server_spec_maps_to_handle() -> None:
    spec = _load("mcp_server_spec.account_management.json")["spec"]
    environments = _load("environments.sample.json")["environments"]

    # A production mcp_server endpoint exists in the captured environments.
    asset_id = "00000000-0000-4000-8000-45f2a580d11e"
    endpoint = _endpoint_for(environments, asset_id, "prod")

    handle = McpServerHandle(
        ref=AssetRef(group_id="a2d", asset_id=asset_id, version="prod"),
        endpoint_url=endpoint,
        transport=_TRANSPORT_NORMALIZATION[spec["transport"]["kind"]],
        auth_required=False,  # captured envs report auth_type=null
        tool_descriptors=tuple(spec["tools"]),
    )

    assert handle.transport == "streamable_http"
    assert handle.endpoint_url.endswith(f"/api/platform/{asset_id}/mcp")
    assert handle.tool_descriptors is not None
    assert len(handle.tool_descriptors) == 3
    # Every captured tool carries the MCP-standard name/description/inputSchema.
    for tool in handle.tool_descriptors:
        assert set(tool) >= {"name", "description", "inputSchema"}
        assert tool["inputSchema"]["type"] == "object"


def test_spec_tools_become_filterable_descriptors() -> None:
    spec = _load("mcp_server_spec.account_management.json")["spec"]
    descriptors = [
        ToolDescriptor(server="account-management", name=t["name"], description=t["description"])
        for t in spec["tools"]
    ]
    exposed, name_map = resolve_collisions(descriptors)

    # No collisions within one server → names are unprefixed and round-trip.
    assert set(name_map.values()) == {"listAccounts", "getAccount", "createAccount"}
    assert exposed["getAccount"].description == "Get account by ID"


def test_a2d_uuid_identity_is_not_a_maven_ref() -> None:
    """FINDING: A2D assets are identified by a bare UUID, but AssetRef.parse
    expects Anypoint Maven coordinates (group/asset/version). The resolver that
    bridges the two is a real design gap recorded in docs/verified-apis.md."""
    server = _load("mcp_servers.list.json")["servers"][0]
    with pytest.raises(ValueError):
        AssetRef.parse(server["id"])  # e.g. "00000000-0000-4000-8000-..."


@pytest.mark.parametrize(
    ("surface", "invoke", "alternative"),
    _DECLINED_SURFACES,
    ids=[surface for surface, _, _ in _DECLINED_SURFACES],
)
async def test_declined_surfaces_are_not_blocked_on_verification(
    surface: str, invoke: Callable[[], object], alternative: str
) -> None:
    """The governed-state join and index (#1961), and the Publication preview, export and
    CI publish (#1963), stay unbuilt by decision.

    Their platform reads are VERIFIED where a read is needed (docs/verified-apis.md §7,
    §10), so the error must not say "blocked on verification"; it names the supported
    alternative. To build one, remove its row here and the matching known-gaps row in
    ``website/content/reference/unsupported-boundary.mdx`` in the same change.
    """
    with pytest.raises(NotImplementedError, match=r"^not built, by decision: ") as excinfo:
        result = invoke()
        if inspect.isawaitable(result):
            await result
    assert alternative in str(excinfo.value)
    assert "blocked on verification" not in str(excinfo.value)


@pytest.mark.parametrize(
    "ref",
    ["g/../x", "g/a?x/1.0.0", "g/a#/1.0.0", "g/a/1.0.0?q", "com.acme/a b/1.0.0", "..//1.0.0"],
)
def test_an_asset_ref_with_a_segment_that_rewrites_the_path_is_refused(ref: str) -> None:
    """``AssetRef.parse`` feeds Exchange URL paths, so each segment is checked (#2252)."""
    with pytest.raises(ValueError):
        AssetRef.parse(ref)


def test_an_asset_ref_keeps_reverse_dns_uuid_and_semver_segments() -> None:
    ref = AssetRef.parse("68ef9520-24e9-4cf2-b2f5-620025690913/mcp_support.v2/1.0.0-rc.1+build.5")

    assert ref.asset_id == "mcp_support.v2"
    assert ref.version == "1.0.0-rc.1+build.5"
