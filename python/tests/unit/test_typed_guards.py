"""A guard on a value that may be ``None`` raises a typed error, not an ``assert`` (#2090).

``python -O`` strips an ``assert``, and the code after it then runs with ``None``: the
OpenAI client falls back to its default host, an Exchange URL names ``None``. Each
guard below used to be an assert; each test drives the ``None`` branch and expects a
:class:`~donkey_kit.core.errors.DonkeyError` that names what is missing and carries a
next step.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from donkey_kit.cli import publish as publish_command
from donkey_kit.cli import verify as verify_command
from donkey_kit.core.config import ConfigSource, DonkeyConfig, _binding_error
from donkey_kit.core.errors import ConfigError, RegistryError
from donkey_kit.llm import client as llm_client_module
from donkey_kit.llm.client import LLMClient
from donkey_kit.registry.exchange_publish import _gav
from donkey_kit.registry.expose import _Run
from donkey_kit.registry.expose_plan import ExposePlan
from donkey_kit.registry.publish_plan import PlannedAsset


def _asset(*, group_id: str | None, version: str | None, type_: str = "mcp") -> PlannedAsset:
    return PlannedAsset(
        service_id="sku-manager",
        type=type_,
        group_id=group_id,
        asset_id="sku-manager",
        version=version,
        name="SKU manager",
        description=None,
        endpoint=None,
        tools=(),
        digest="sha256:0",
    )


def _run(asset: PlannedAsset | None, cfg: DonkeyConfig, *, label: str | None = "sku") -> _Run:
    nothing: Any = None
    return _Run(
        ExposePlan(asset=asset, label=label),
        nothing,
        nothing,
        cfg,
        dry_run=False,
        source=None,
    )


def test_raw_llm_client_without_a_proxy_url_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("openai")
    # checked_llm_config refuses a missing URL first; the guard is the second line of
    # defence, so switch the first one off to reach it.
    monkeypatch.setattr(llm_client_module, "checked_llm_config", lambda *a, **k: None)
    nothing: Any = None
    client = LLMClient(DonkeyConfig(llm_proxy_url=None), nothing)

    with pytest.raises(ConfigError, match="llm_proxy_url") as caught:
        client.client()

    assert "DONKEY_LLM_PROXY_URL" in caught.value.remediation


async def test_publish_without_an_org_id_refuses() -> None:
    nothing: Any = None

    with pytest.raises(ConfigError, match="org id"):
        await publish_command._publish(
            DonkeyConfig(org_id=None), nothing, nothing, if_changed=False
        )


@pytest.mark.parametrize(("group_id", "version"), [(None, "1.0.0"), ("org-1", None), (None, None)])
async def test_verify_reports_an_undeclared_coordinate_as_that_assets_error(
    group_id: str | None, version: str | None
) -> None:
    nothing: Any = None

    outcome = await verify_command._verify_one(nothing, _asset(group_id=group_id, version=version))

    assert outcome.status == "error"
    assert "no group id or version" in outcome.detail
    assert "Declare group_id and version" in outcome.detail


@pytest.mark.parametrize(("group_id", "version"), [(None, "1.0.0"), ("org-1", None), (None, None)])
def test_an_exchange_publication_needs_both_coordinates(
    group_id: str | None, version: str | None
) -> None:
    with pytest.raises(RegistryError, match="no group id or version"):
        _gav(_asset(group_id=group_id, version=version))

    assert _gav(_asset(group_id="org-1", version="1.0.0")) == ("org-1", "sku-manager", "1.0.0")


def test_an_expose_run_needs_an_asset_and_a_label() -> None:
    cfg = DonkeyConfig(org_id="org-1")
    with pytest.raises(RegistryError, match="no asset or label"):
        _run(None, cfg)
    with pytest.raises(RegistryError, match="no asset or label"):
        _run(_asset(group_id="org-1", version="1.0.0"), cfg, label=None)


@pytest.mark.parametrize(("group_id", "version"), [(None, "1.0.0"), ("org-1", None)])
async def test_the_registry_step_needs_both_coordinates(
    group_id: str | None, version: str | None
) -> None:
    run = _run(_asset(group_id=group_id, version=version), DonkeyConfig(org_id="org-1"))

    with pytest.raises(RegistryError, match="no group id or version"):
        await run.registry()


async def test_the_registry_step_needs_an_org_id() -> None:
    run = _run(_asset(group_id="org-1", version="1.0.0"), DonkeyConfig(org_id=None))

    with pytest.raises(RegistryError, match="org id") as caught:
        await run.registry()

    assert "ANYPOINT_ORG_ID" in caught.value.remediation


def test_a_binding_error_for_a_source_without_a_path_names_the_source_not_none() -> None:
    err = _binding_error(
        key="llm_proxy_url",
        env_var="DONKEY_LLM_PROXY_URL",
        url="https://gw.example.invalid/x/",
        origin=ConfigSource("project", None),
        credentials=["client_secret"],
        offer_local_file=True,
    )

    assert isinstance(err, ConfigError)
    assert "None" not in str(err)
    assert "keep the credentials in" not in str(err)  # no file, so no sibling to suggest


def test_a_binding_error_for_a_file_source_names_the_file_and_offers_the_local_one() -> None:
    err = _binding_error(
        key="llm_proxy_url",
        env_var="DONKEY_LLM_PROXY_URL",
        url="https://gw.example.invalid/x/",
        origin=ConfigSource("project", Path("/work/.donkey-kit.toml")),
        credentials=["client_secret"],
        offer_local_file=True,
    )

    assert "/work/.donkey-kit.toml" in str(err)
    assert "keep the credentials in /work/.donkey-kit.local.toml" in str(err)
