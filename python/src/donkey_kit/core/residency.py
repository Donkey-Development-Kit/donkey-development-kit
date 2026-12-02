"""The residency assertion: a declared region requirement, checked before any call (#239).

``residency`` names the one region the caller requires. The SDK checks it against
the two endpoints it has a region for and raises :class:`~donkey_kit.core.errors.ConfigError`
on a mismatch, never falling back to another region:

* the **control plane** has a verified host per region (``REGION_HOSTS``,
  ``docs/verified-apis.md`` §1), so the check is a fact: the effective base URL
  must be that region's host;
* the **LLM proxy** URL is the caller's own gateway, and the SDK holds no verified
  map from a gateway host to a region. The caller declares it
  (``llm_proxy_region``) and the SDK checks the declaration against the
  requirement. That catches a config that drifted between environments; it does
  not prove where the gateway runs.

This is a configuration check, not a data-residency guarantee. It does not cover
the model provider the gateway routes to, an OTLP collector, A2A peers or MCP
servers. Nothing is sent on the wire for it: no region header exists, and none is
invented (§0.3).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol
from urllib.parse import urlsplit

from ._verify import REGION_HOSTS
from .errors import ConfigError

__all__ = ["ResidencyConfig", "check_residency"]

_REMEDIATION = (
    "Make every endpoint the SDK uses match the residency requirement: set `region` (or a "
    "`base_url` on that region's host) for the control plane and `llm_proxy_region` for the "
    "LLM proxy, or unset `residency`. The SDK never falls back to another region. This "
    "checks configuration; it does not guarantee where the gateway or its model provider "
    "runs, so confirm that with the gateway's owners."
)


class ResidencyConfig(Protocol):
    """The config fields the check reads; :class:`~donkey_kit.core.config.DonkeyConfig`
    has them all. A protocol, so this module needn't import the config module."""

    @property
    def residency(self) -> str | None:
        """The required region, or ``None`` for no requirement."""

    @property
    def region(self) -> str:
        """The control-plane region."""

    @property
    def base_url(self) -> str | None:
        """An explicit control-plane host, which wins over ``region``."""

    @property
    def llm_proxy_region(self) -> str | None:
        """The region the caller declares for the LLM proxy."""


def _host(url: str) -> str | None:
    try:
        return urlsplit(url).hostname
    except ValueError:  # an unparseable URL has no host to match
        return None


def _problem(need: str, cfg: ResidencyConfig, where: Callable[[str], str]) -> str | None:
    """How ``need``'s endpoint fails the requirement, or ``None`` when it holds or no
    ``residency`` is set. ``where(key)`` says where ``key`` was set."""
    residency, declared, base_url = cfg.residency, cfg.llm_proxy_region, cfg.base_url
    if residency is None:
        return None
    if need == "llm":
        if declared is None:
            return (
                f"residency is {residency!r} (set in {where('residency')}), but "
                "llm_proxy_region is not set, so the SDK can't tell which region the LLM "
                "proxy is in. Declare it with llm_proxy_region (DONKEY_LLM_PROXY_REGION)."
            )
        if declared != residency:
            return (
                f"residency is {residency!r} (set in {where('residency')}), but "
                f"llm_proxy_region is {declared!r} (set in {where('llm_proxy_region')})."
            )
        return None
    if need != "control_plane":
        return None
    expected = REGION_HOSTS[residency]
    if base_url:
        if _host(base_url) != _host(expected):
            return (
                f"residency is {residency!r} (set in {where('residency')}), but base_url "
                f"(set in {where('base_url')}) is not that region's control-plane host. "
                f"Remove base_url or set it to {expected}."
            )
        return None
    if cfg.region != residency:
        return (
            f"residency is {residency!r} (set in {where('residency')}), but the control-plane "
            f"region is {cfg.region!r} (set in {where('region')})."
        )
    return None


def check_residency(need: str, cfg: ResidencyConfig, where: Callable[[str], str]) -> None:
    """Raise :class:`ConfigError` when ``need``'s endpoint fails the residency
    requirement; return when it holds or none is set."""
    problem = _problem(need, cfg, where)
    if problem is not None:
        raise ConfigError(
            f"Residency requirement not met for {need!r}: {problem}", remediation=_REMEDIATION
        )
