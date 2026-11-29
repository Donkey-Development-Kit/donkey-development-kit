"""User overrides of the bundled model-capability table (BG §1.1, #1872).

``donkey.llm.resolve(model_id)`` falls back to a heuristic table that cannot
know an org-specific deployment name such as ``acme-gpt4o-eu``. This module
holds what a user says instead: a table of model id to capability flags, from the
``[donkey.llm.capabilities."<id>"]`` tables of the config files and from
``Donkey.from_env(llm_capabilities=...)``. It only validates and stores them; the
lookup is ``llm/catalog.py``, which owns :class:`ModelCapabilities`.

The flag names live here, in ``core``, because the config validates them and
``core`` cannot import ``llm``; a unit test pins them to ``ModelCapabilities``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Final

from .errors import ConfigError

__all__ = ["CAPABILITY_FLAGS", "CapabilityOverrides", "resolve_capability_overrides"]

#: The capability flags an override may set: the ``bool`` fields of
#: ``ModelCapabilities`` (everything but ``is_heuristic``, which an override
#: always clears).
CAPABILITY_FLAGS: Final[tuple[str, ...]] = ("function_calling", "vision", "json_output")

_Flags = tuple[tuple[str, bool], ...]


class CapabilityOverrides(Mapping[str, Mapping[str, bool]]):
    """A read-only, validated mapping of model id to the capability flags the
    user set for it, ordered by id. A flag an entry leaves out is not overridden.

    Build one from a mapping (or another ``CapabilityOverrides``); a bad entry
    raises :class:`~donkey_kit.core.errors.ConfigError` listing every problem.
    ``source`` names where the mapping came from, for that error.
    """

    __slots__ = ("_items",)
    _items: tuple[tuple[str, _Flags], ...]

    def __init__(self, raw: object = None, *, source: str = "llm_capabilities") -> None:
        if raw is None:
            raw = {}
        if not isinstance(raw, Mapping):
            raise ConfigError(
                f"{source} must be a table of model id to capability flags, such as "
                f'{{"acme-gpt4o-eu": {{"vision": True}}}}; got {type(raw).__name__}.'
            )
        problems: list[str] = []
        items: list[tuple[str, _Flags]] = []
        for model_id, entry in raw.items():
            if not isinstance(model_id, str) or not model_id.strip():
                problems.append(f"model id {model_id!r} must be a non-empty string")
            elif not isinstance(entry, Mapping):
                problems.append(f"{model_id!r} must be a table of capability flags")
            else:
                flags = _flags(model_id, entry, problems)
                items.append((model_id, tuple(sorted(flags.items()))))
        if problems:
            known = ", ".join(CAPABILITY_FLAGS)
            raise ConfigError(
                f"Invalid {source}:\n  - " + "\n  - ".join(problems) + f"\nThe capability flags "
                f"are {known}, each true or false."
            )
        object.__setattr__(self, "_items", tuple(sorted(items)))

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError(f"{type(self).__name__} is read-only")

    def __reduce__(self) -> tuple[type[CapabilityOverrides], tuple[dict[str, Mapping[str, bool]]]]:
        return (CapabilityOverrides, (dict(self.items()),))

    def __getitem__(self, model_id: str) -> Mapping[str, bool]:
        for key, flags in self._items:
            if key == model_id:
                return dict(flags)
        raise KeyError(model_id)

    def __iter__(self) -> Iterator[str]:
        return (key for key, _ in self._items)

    def __len__(self) -> int:
        return len(self._items)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, CapabilityOverrides):
            return self._items == other._items
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self._items)

    def __repr__(self) -> str:
        return f"CapabilityOverrides({dict(self.items())!r})"

    def merge(self, other: CapabilityOverrides) -> CapabilityOverrides:
        """``self`` with every flag ``other`` sets applied on top, per model id
        and per flag: the same layering as the cost tags."""
        merged = {key: dict(flags) for key, flags in self._items}
        for key, flags in other._items:
            merged.setdefault(key, {}).update(flags)
        return CapabilityOverrides(merged)


def _flags(model_id: str, entry: Mapping[object, object], problems: list[str]) -> dict[str, bool]:
    flags: dict[str, bool] = {}
    for name, value in entry.items():
        if name not in CAPABILITY_FLAGS:
            problems.append(f"{model_id!r} has the unknown capability {name!r}")
        elif not isinstance(value, bool):
            problems.append(f"{model_id!r} sets {name} to {value!r}, not true or false")
        else:
            flags[str(name)] = value
    return flags


def resolve_capability_overrides(toml_llm: object, given: object) -> CapabilityOverrides:
    """The overrides from the config files' ``[donkey.llm]`` table (``toml_llm``,
    its ``capabilities`` key) and from code (``given``, ``llm_capabilities=``),
    code winning per model id and flag. Either may be ``None``."""
    if toml_llm is not None and not isinstance(toml_llm, Mapping):
        raise ConfigError("[donkey.llm] must be a table.")
    base = CapabilityOverrides(
        None if toml_llm is None else toml_llm.get("capabilities"),
        source="[donkey.llm.capabilities]",
    )
    return base if given is None else base.merge(CapabilityOverrides(given))
