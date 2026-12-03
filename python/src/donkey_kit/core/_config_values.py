"""Value parsers and checks for the config field table (#1872).

Moved out of ``core/config.py`` unchanged to make room under its size ratchet
(``tests/unit/test_architecture.py``). A parser turns a raw environment or TOML
value into a field's type, raising ``ValueError`` when it can't; a check
returns what the field expects when a value is out of range, else ``None``.
"""

from __future__ import annotations

from collections.abc import Callable

__all__ = [
    "FALSE_TOKENS",
    "TRUE_TOKENS",
    "as_bool",
    "as_float",
    "as_int",
    "as_token",
    "is_bool",
    "non_negative_int",
    "one_of",
    "opt",
    "opt_token",
    "optional",
    "positive_number",
]

TRUE_TOKENS = ("1", "true", "yes", "on")
FALSE_TOKENS = ("0", "false", "no", "off")


def opt(v: object) -> str | None:
    return None if v is None else str(v)


def as_int(v: object) -> int:
    if not isinstance(v, bool):
        try:
            return int(str(v).strip())
        except ValueError:
            pass
    raise ValueError("expected a whole number")


def as_float(v: object) -> float:
    if not isinstance(v, bool):
        try:
            return float(str(v).strip())
        except ValueError:
            pass
    raise ValueError("expected a number")


def as_bool(v: object) -> bool:
    """A switch, parsed strictly: an unrecognised value such as ``"flase"`` is an
    error, never a silent False (#809)."""
    if isinstance(v, bool):
        return v
    token = str(v).strip().lower()
    if token in TRUE_TOKENS:
        return True
    if token in FALSE_TOKENS:
        return False
    raise ValueError(f"expected one of {', '.join(TRUE_TOKENS + FALSE_TOKENS)}")


def as_token(v: object) -> str:
    """A choice value, case-insensitive; :func:`_value_problems` checks it."""
    return str(v).strip().lower()


def opt_token(v: object) -> str | None:
    """An optional choice value: :func:`as_token`, with a blank value meaning unset."""
    token = as_token(v) if v is not None else ""
    return token or None


def optional(check: Callable[[object], str | None]) -> Callable[[object], str | None]:
    """``check``, but accepting ``None`` (the field is unset)."""

    def check_optional(value: object) -> str | None:
        return None if value is None else check(value)

    return check_optional


def one_of(*choices: str) -> Callable[[object], str | None]:
    """A check that accepts exactly ``choices``.

    An unknown choice is reported, never replaced by the default: a silent
    fall-back would leave a caller who typed ``llm_proxy_auth="oauth"`` believing
    they had selected the wallet ingress (BG §1.1, #509), or
    ``on_model_substitution="error"`` believing they had opted into strictness
    (#309)."""
    expected = "one of " + ", ".join(repr(c) for c in choices)

    def check(value: object) -> str | None:
        return None if value in choices else expected

    return check


def positive_number(value: object) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > 0:
        return "a number of seconds greater than 0"
    return None


def non_negative_int(value: object) -> str | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return "a whole number, 0 or more"
    return None


def is_bool(value: object) -> str | None:
    return None if isinstance(value, bool) else "True or False"
