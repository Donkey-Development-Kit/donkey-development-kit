"""The residency assertion (#239): a declared region requirement that
``DonkeyConfig.validated()`` checks, refusing a mismatch instead of rerouting.

The control-plane half compares against the verified ``REGION_HOSTS``; the LLM
half can only compare the caller's ``llm_proxy_region`` declaration, because no
verified mapping from a gateway host to a region exists (docs/verified-apis.md §1).
"""

from __future__ import annotations

import pytest

from donkey_kit.core._verify import REGION_HOSTS
from donkey_kit.core.config import DonkeyConfig
from donkey_kit.core.errors import ConfigError
from donkey_kit.core.telemetry import DONKEY_RESIDENCY, build_genai_attributes

_CP = {"client_id": "id", "client_secret": "secret", "org_id": "org"}
_LLM = {"llm_proxy_url": "https://gw.example.com/proxy/", "llm_proxy_client_id": "c"}
_LLM_SECRET = {"llm_proxy_client_secret": "s"}


def _cp(**kw: object) -> DonkeyConfig:
    return DonkeyConfig(**_CP, **kw)  # type: ignore[arg-type]


def _llm(**kw: object) -> DonkeyConfig:
    return DonkeyConfig(**_LLM, **_LLM_SECRET, **kw)  # type: ignore[arg-type]


# --- no requirement: nothing changes -------------------------------------------


def test_unset_residency_checks_nothing() -> None:
    assert DonkeyConfig().residency is None
    _cp(region="jp", llm_proxy_region="eu").validated(need="control_plane")
    _llm(region="jp", llm_proxy_region="eu").validated(need="llm")


# --- control plane ---------------------------------------------------------------


@pytest.mark.parametrize("region", sorted(REGION_HOSTS))
def test_control_plane_region_matching_residency_passes(region: str) -> None:
    cfg = _cp(region=region, residency=region)
    assert cfg.validated(need="control_plane") is cfg


def test_control_plane_region_mismatch_raises_without_falling_back() -> None:
    with pytest.raises(ConfigError) as info:
        _cp(region="us", residency="eu").validated(need="control_plane")
    message = str(info.value)
    assert "Residency requirement not met for 'control_plane'" in message
    assert "residency is 'eu' (set in code)" in message
    assert "region is 'us' (set in code)" in message
    assert "never falls back" in info.value.remediation


def test_base_url_on_the_required_regions_host_passes_whatever_region_says() -> None:
    # base_url wins over region for the requests, so it wins for the check too.
    cfg = _cp(region="us", base_url="https://eu1.anypoint.mulesoft.com/", residency="eu")
    cfg.validated(need="control_plane")


@pytest.mark.parametrize(
    "base_url",
    [
        "https://anypoint.mulesoft.com",  # another region's host
        "https://cp.example.internal",  # a private control plane: region unknown
        "https://eu1.anypoint.mulesoft.com.evil.example",  # host suffix trick
    ],
)
def test_base_url_off_the_required_regions_host_raises(base_url: str) -> None:
    cfg = _cp(region="eu", base_url=base_url, residency="eu")
    with pytest.raises(ConfigError, match="not that region's control-plane host") as info:
        cfg.validated(need="control_plane")
    assert REGION_HOSTS["eu"] in str(info.value)


def test_the_control_plane_check_does_not_read_the_llm_declaration() -> None:
    # The two capabilities are independent, like their credentials (BG §1.1).
    _cp(region="eu", residency="eu").validated(need="control_plane")


# --- LLM proxy -------------------------------------------------------------------


def test_llm_declared_region_matching_residency_passes() -> None:
    cfg = _llm(residency="eu", llm_proxy_region="eu", region="us")
    assert cfg.validated(need="llm") is cfg  # the control-plane region is not read


def test_llm_without_a_declared_region_raises() -> None:
    with pytest.raises(ConfigError, match="llm_proxy_region is not set") as info:
        _llm(residency="eu").validated(need="llm")
    assert "DONKEY_LLM_PROXY_REGION" in str(info.value)


def test_llm_declared_region_mismatch_raises() -> None:
    with pytest.raises(ConfigError) as info:
        _llm(residency="eu", llm_proxy_region="us").validated(need="llm")
    assert str(info.value).startswith(
        "Residency requirement not met for 'llm': residency is 'eu' (set in code), "
        "but llm_proxy_region is 'us' (set in code)."
    )


def test_missing_fields_are_reported_before_residency() -> None:
    cfg = DonkeyConfig(residency="eu")
    with pytest.raises(ConfigError, match="incomplete"):
        cfg.validated(need="llm")


# --- resolution ------------------------------------------------------------------


def test_env_values_parse_case_insensitively_and_name_their_source(monkeypatch) -> None:
    monkeypatch.setenv("DONKEY_RESIDENCY", " EU ")
    monkeypatch.setenv("DONKEY_LLM_PROXY_REGION", "Us")
    for key, value in {**_LLM, **_LLM_SECRET}.items():
        monkeypatch.setenv(f"DONKEY_{key.upper()}", value)
    cfg = DonkeyConfig.resolve()
    assert (cfg.residency, cfg.llm_proxy_region) == ("eu", "us")
    with pytest.raises(ConfigError) as info:
        cfg.validated(need="llm")
    assert "set in the environment (DONKEY_RESIDENCY)" in str(info.value)
    assert "set in the environment (DONKEY_LLM_PROXY_REGION)" in str(info.value)


def test_a_blank_env_value_means_unset(monkeypatch) -> None:
    monkeypatch.setenv("DONKEY_RESIDENCY", "  ")
    assert DonkeyConfig.resolve().residency is None


@pytest.mark.parametrize("field", ["residency", "llm_proxy_region"])
def test_an_unknown_region_is_refused_on_construction(field: str) -> None:
    with pytest.raises(ConfigError, match=f"{field} is 'mars'.*expected one of 'ca', 'eu'"):
        DonkeyConfig(**{field: "mars"})  # type: ignore[arg-type]


def test_an_unknown_region_from_the_environment_is_refused(monkeypatch) -> None:
    monkeypatch.setenv("DONKEY_RESIDENCY", "emea")
    with pytest.raises(ConfigError, match="residency is 'emea'"):
        DonkeyConfig.resolve()


# --- surfaces --------------------------------------------------------------------


def test_the_span_attribute_is_omitted_when_unset() -> None:
    assert build_genai_attributes(residency="eu") == {DONKEY_RESIDENCY: "eu"}
    assert DONKEY_RESIDENCY not in build_genai_attributes(residency=None)
