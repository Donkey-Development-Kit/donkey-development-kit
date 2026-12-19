"""Model catalog (BG §1.1).

``list_models()`` is unavailable: the gateway has no ``/models`` endpoint (it
answers 404) and offline there is no other source, so it raises ``ConfigError``;
``list_models(live=True)`` reports the verified 404. ``resolve()`` takes a
model's capabilities from the ``llm_capabilities`` override when one is set,
then from a bundled heuristic capability table (#2285).

``ModelHandle`` carries enough capability metadata to feed any framework that
requires explicit capability flags and to let a developer branch on
function-calling support (BG §1.1).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field, replace

__all__ = ["ModelCapabilities", "ModelHandle", "heuristic_capabilities", "resolve_capabilities"]

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ModelCapabilities:
    """Capability flags. Conservative defaults where unknown (BG §1.1)."""

    function_calling: bool = True
    vision: bool = False
    json_output: bool = False
    # True when derived from the bundled heuristic table rather than from the user's
    # own override (``llm_capabilities``, #1872) or the platform.
    is_heuristic: bool = True


@dataclass(frozen=True)
class ModelHandle:
    """One logical model the proxy exposes, with its capability flags (BG §1.1)."""

    id: str
    provider: str | None = None
    display_name: str | None = None
    capabilities: ModelCapabilities = field(default_factory=ModelCapabilities)


# Bundled heuristic capability table (BG §1.1), keyed by well-known model IDs.
# Clearly a heuristic; users may override. NOT authoritative.
_HEURISTIC_CAPS: dict[str, ModelCapabilities] = {
    "gpt-4o": ModelCapabilities(function_calling=True, vision=True, json_output=True),
    "gpt-4o-mini": ModelCapabilities(function_calling=True, vision=True, json_output=True),
    "claude-opus-5": ModelCapabilities(function_calling=True, vision=True, json_output=True),
    "claude-sonnet-5": ModelCapabilities(function_calling=True, vision=True, json_output=True),
    "claude-haiku-4-5": ModelCapabilities(function_calling=True, vision=True, json_output=True),
    # Current ids served by the DDK proxies or in common use (#1413). Lookup is
    # exact, so a dated id gets its own row. OpenAI retired `gpt-5-mini` (the
    # proxies' OpenAI routes serve `gpt-5.4-mini`, #2302); its row stays for the
    # Azure deployments still named `gpt-5-mini`.
    "gpt-5-mini": ModelCapabilities(function_calling=True, vision=True, json_output=True),
    "gpt-5.4-mini": ModelCapabilities(function_calling=True, vision=True, json_output=True),
    "gpt-5.1": ModelCapabilities(function_calling=True, vision=True, json_output=True),
    "claude-opus-5-5": ModelCapabilities(function_calling=True, vision=True, json_output=True),
    "claude-fable-5-1": ModelCapabilities(function_calling=True, vision=True, json_output=True),
    "claude-sonnet-5-5": ModelCapabilities(function_calling=True, vision=True, json_output=True),
    "claude-haiku-4-5-20251001": ModelCapabilities(
        function_calling=True, vision=True, json_output=True
    ),
    "gemini-3.8-flash": ModelCapabilities(function_calling=True, vision=True, json_output=True),
}


def heuristic_capabilities(model_id: str) -> ModelCapabilities:
    """Best-effort capability lookup, marked ``is_heuristic=True``.

    Conservative fallback for unknown models: function calling on, vision/json
    off. Frameworks that demand explicit capability flags can seed them from
    this (BG §1.1).
    """

    return _HEURISTIC_CAPS.get(model_id, ModelCapabilities())


# Model ids already warned about, so the heuristic warning fires once per id per
# process however many times it is resolved (#1872).
_warned: set[str] = set()
_warned_lock = threading.Lock()


def resolve_capabilities(
    model_id: str, overrides: Mapping[str, Mapping[str, bool]] | None = None
) -> ModelCapabilities:
    """Capabilities for ``model_id``: the user's override if there is one, else the heuristic.

    ``overrides`` is ``DonkeyConfig.llm_capabilities``. An override sets only the
    flags it names; the rest come from the heuristic row (or the conservative
    default), and the result has ``is_heuristic=False``: the user said so. With no
    override the heuristic is returned and logged as a ``WARNING`` the first time
    this process resolves ``model_id``, never on a later call (#1872).
    """

    override = (overrides or {}).get(model_id)
    if override is not None:
        return replace(heuristic_capabilities(model_id), **override, is_heuristic=False)
    caps = heuristic_capabilities(model_id)
    with _warned_lock:
        first = model_id not in _warned
        _warned.add(model_id)
    if first:
        source = "from the bundled heuristic table" if model_id in _HEURISTIC_CAPS else "defaulted"
        _log.warning(
            "Capabilities for model %r are %s (function_calling=%s, vision=%s, json_output=%s), "
            "not read from the platform, so they may be wrong for this model. To state them, set "
            'them under [donkey.llm.capabilities."%s"] in .donkey-kit.toml or pass '
            "llm_capabilities={%r: {...}} to Donkey.from_env().",
            model_id,
            source,
            caps.function_calling,
            caps.vision,
            caps.json_output,
            model_id,
            model_id,
        )
    return caps
