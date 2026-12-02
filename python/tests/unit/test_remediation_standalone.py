"""A remediation stands on its own text, not on a link (#320).

An operator with no route to the internet reads ``remediation`` in a log line.
A link there is a pointer at best. This audit strips every URL from each error
class's default remediation and requires what is left to say what to do, so
the link can never be the only guidance.
"""

from __future__ import annotations

import re

import pytest

# Importing the wallet module registers its DonkeyError subclass (WalletExhausted),
# so the walk below sees it.
from donkey_kit.core import wallet  # noqa: F401
from donkey_kit.core.errors import DonkeyError

_URL = re.compile(r"https?://\S+")
#: Enough words to name a concrete next step, not just "see the docs".
_MIN_WORDS = 8


def _subclasses(root: type) -> set[type]:
    found: set[type] = set()
    for sub in root.__subclasses__():
        found.add(sub)
        found |= _subclasses(sub)
    return found


def _classes_with_a_default_remediation() -> list[type]:
    classes = {DonkeyError} | _subclasses(DonkeyError)
    # Shipped classes only: other test modules subclass DonkeyError for their own cases.
    shipped = [c for c in classes if c.__module__.startswith("donkey_kit.")]
    with_text = [c for c in shipped if isinstance(getattr(c, "remediation", None), str)]
    return sorted(with_text, key=lambda c: c.__name__)


@pytest.mark.parametrize("cls", _classes_with_a_default_remediation(), ids=lambda c: c.__name__)
def test_a_default_remediation_says_what_to_do_without_its_link(cls: type) -> None:
    text = cls.remediation
    stripped = _URL.sub("", text)
    words = [w for w in re.split(r"\s+", stripped) if w.strip("().,;:") and w != "Docs:"]
    assert len(words) >= _MIN_WORDS, (
        f"{cls.__name__}.remediation is only a link or a pointer once its URL is removed: {text!r}"
    )


def test_the_audit_finds_the_error_taxonomy() -> None:
    """Sanity check: the walk reaches the taxonomy, so an empty list cannot pass."""
    names = {c.__name__ for c in _classes_with_a_default_remediation()}
    assert {"DonkeyError", "AuthError", "GatewayUnavailable", "PolicyViolation"} <= names
