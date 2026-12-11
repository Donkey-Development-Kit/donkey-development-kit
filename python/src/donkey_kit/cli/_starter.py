"""The starter-project templates ``donkey new`` writes, and how they are rendered
(#2185, epic #2183).

Templates are plain files shipped as package data under
``donkey_kit/cli/_templates/<kind>/``. The ``agent`` kind has one directory per
supported framework, named by the pyproject extra (``langgraph``,
``openai-agents``, ``adk``). The ``mcp`` kind (#2194) is a single directory: the
``donkey new mcp`` server on the official MCP SDK. A template is a real, valid
file with its default values, so CI can type-check and run it directly; only
non-code files carry tokens.

Rendering is :class:`string.Template` substitution over a fixed token set, so
no new runtime dependency is needed and the output is deterministic: no
timestamps, no absolute paths, files in sorted order. The tokens are:

``$project_name``
    The validated project name (:func:`validate_name`): lowercase letters,
    digits and single hyphens, so it needs no escaping in TOML or Markdown.
``$donkey_kit_version``
    The installed ``donkey_kit.__version__``, written as the generated
    project's floor (``donkey-kit[...]>=$donkey_kit_version``). A floor, never
    a ceiling (extras policy, ``docs/dependencies.md``).
``$framework``
    The framework's extra name (``agent`` templates only).

A literal ``$`` in a template is written ``$$``. A token that is not in the set
raises :class:`TemplateError`, so a typo in a template fails its tests, not a
user's run.

The framework set is what ships under ``_templates/agent/``, restricted to the
conformance-tested adapters in :data:`donkey_kit.integrations.ADAPTERS`; a
template directory for any other name is ignored here and flagged by
``tests/unit/test_adapter_roster.py``.
"""

from __future__ import annotations

import re
import string
import sys
from importlib import resources
from typing import TYPE_CHECKING, Final

from .. import __version__
from ..integrations import ADAPTERS

if TYPE_CHECKING:
    if sys.version_info >= (3, 11):
        from importlib.resources.abc import Traversable
    else:  # 3.10 has no importlib.resources.abc
        from importlib.abc import Traversable

__all__ = [
    "NAME_PATTERN",
    "RESERVED_NAMES",
    "TemplateError",
    "frameworks",
    "mcp_template_root",
    "render",
    "render_mcp",
    "template_root",
    "validate_name",
]

NAME_PATTERN: Final = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
MAX_NAME_LENGTH: Final = 50
# The project's distribution name must not shadow the SDK it depends on.
RESERVED_NAMES: Final = frozenset({"donkey", "donkey-kit"})
# What a template directory may contain: no directories deeper than this keep a
# generated project flat and reviewable.
_MAX_DEPTH: Final = 2


class TemplateError(Exception):
    """A template is malformed (unknown token, unreadable or not UTF-8)."""


def validate_name(name: str) -> str | None:
    """Why ``name`` cannot name a project, or ``None`` when it can.

    The name reaches only the generated ``pyproject.toml``, ``README.md`` and
    ``.donkey-kit.toml`` application name, never a Python identifier or a path
    outside the target directory, so this rule is what makes it safe to insert
    unescaped.
    """
    if not name:
        return "the project name is empty"
    if len(name) > MAX_NAME_LENGTH:
        return f"the project name is longer than {MAX_NAME_LENGTH} characters"
    if not NAME_PATTERN.fullmatch(name):
        return (
            "the project name must be lowercase letters, digits and single hyphens, "
            "starting with a letter (for example `support-triage`)"
        )
    if name in RESERVED_NAMES:
        return f"`{name}` is reserved: it would shadow the donkey-kit distribution"
    return None


def template_root() -> Traversable:
    """The packaged ``_templates/agent`` directory. A seam for tests."""
    return resources.files("donkey_kit.cli") / "_templates" / "agent"


def mcp_template_root() -> Traversable:
    """The packaged ``_templates/mcp`` directory (#2194). A seam for tests."""
    return resources.files("donkey_kit.cli") / "_templates" / "mcp"


def _supported_extras() -> frozenset[str]:
    return frozenset(spec.extra for spec in ADAPTERS.values() if spec.conformance_tested)


def frameworks(root: Traversable | None = None) -> tuple[str, ...]:
    """The frameworks that have a starter template, sorted."""
    base = root if root is not None else template_root()
    if not base.is_dir():
        return ()
    supported = _supported_extras()
    return tuple(
        sorted(entry.name for entry in base.iterdir() if entry.is_dir() and entry.name in supported)
    )


def _walk(directory: Traversable, prefix: str, depth: int) -> dict[str, str]:
    found: dict[str, str] = {}
    for entry in directory.iterdir():
        relative = f"{prefix}{entry.name}"
        if entry.is_dir():
            if depth >= _MAX_DEPTH:
                raise TemplateError(f"{relative}/ is nested deeper than {_MAX_DEPTH} levels")
            found.update(_walk(entry, f"{relative}/", depth + 1))
        elif entry.name == "__pycache__" or entry.name.endswith(".pyc"):
            continue
        else:
            try:
                found[relative] = entry.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise TemplateError(f"{relative} could not be read as UTF-8") from exc
    return found


def render(framework: str, name: str, root: Traversable | None = None) -> dict[str, str]:
    """The files of ``framework``'s starter for project ``name``, by relative path.

    Paths use ``/`` and are returned in sorted order. ``name`` must already have
    passed :func:`validate_name`.

    Raises:
        TemplateError: There is no template for ``framework``, or a template
            holds an unknown token or an unreadable file.
    """
    base = root if root is not None else template_root()
    directory = base / framework
    if framework not in frameworks(base) or not directory.is_dir():
        raise TemplateError(f"no starter template for {framework!r}")
    tokens = {"project_name": name, "donkey_kit_version": __version__, "framework": framework}
    return _render_tree(directory, tokens)


def render_mcp(name: str, root: Traversable | None = None) -> dict[str, str]:
    """The files of the ``donkey new mcp`` starter for project ``name`` (#2194).

    As :func:`render`, with the tokens ``$project_name`` and
    ``$donkey_kit_version`` only: the MCP starter names no framework extra.

    Raises:
        TemplateError: The template is missing, or holds an unknown token or an
            unreadable file.
    """
    directory = root if root is not None else mcp_template_root()
    if not directory.is_dir():
        raise TemplateError("no MCP server starter template is packaged")
    return _render_tree(directory, {"project_name": name, "donkey_kit_version": __version__})


def _render_tree(directory: Traversable, tokens: dict[str, str]) -> dict[str, str]:
    rendered: dict[str, str] = {}
    for relative, text in sorted(_walk(directory, "", 0).items()):
        try:
            rendered[relative] = string.Template(text).substitute(tokens)
        except (KeyError, ValueError) as exc:
            raise TemplateError(f"{relative}: bad token ({exc})") from exc
    return rendered
