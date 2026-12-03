"""A short, redacted excerpt of text the SDK did not write, for an error message.

An error message is printed, logged and pasted into tickets, so a response body
or a provider's error text quoted in one must not carry a credential or an email
address. :func:`excerpt` is the one place that text passes through: it collapses
whitespace, masks credential-shaped substrings and email addresses, and caps the
length. The full, unredacted response stays on the exception's ``.response``.

The text is a remote party's (an upstream provider, a gateway, an Exchange or
agent-card host), so redaction must cost time linear in a bounded slice of it:
the patterns only ever see a window a few times the cap, and none of them can
backtrack quadratically on a long run of word characters.
"""

from __future__ import annotations

import re

__all__ = ["excerpt"]

_MASK = "***"

#: Credential-shaped substrings, each replaced by the mask. The ``key=value`` and
#: ``"key": "value"`` forms keep the key, so the reader still sees what was there.
_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), rf"\1 {_MASK}"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]*"), _MASK),
    (
        re.compile(
            r"(?i)(\"?\b(?:client[_-]?secret|secret|password|passwd|api[_-]?key|"
            r"access[_-]?token|refresh[_-]?token|id[_-]?token|token|authorization|"
            r"x-api-key|cookie)\"?\s*[:=]\s*\"?)[^\s\",&;}]+"
        ),
        rf"\1{_MASK}",
    ),
    (
        re.compile(
            r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}|\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{30,}"
            r"|\bgh[pousr]_[A-Za-z0-9]{20,}|\bxox[abpr]-[A-Za-z0-9-]{10,}"
        ),
        _MASK,
    ),
    # The lookbehind lets a match start only where a local-part run starts, so
    # a long run with no ``@`` is scanned once instead of once per position.
    (re.compile(r"(?<![\w.+-])[\w.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"), _MASK),
)

#: How much of the flattened text the patterns see, as a multiple of ``limit``.
#: It bounds the redaction work and leaves room for the masks to shorten the
#: text; a window that is mostly secrets can come out under ``limit``, and the
#: ellipsis still marks that it was cut.
_WINDOW_FACTOR = 4


def excerpt(text: object, limit: int = 300) -> str:
    """``text`` on one line, credentials and email addresses masked, at most
    ``limit`` characters (an ellipsis marks a cut). Redaction runs before the
    cut, so a secret straddling the limit is never half shown."""
    flat = " ".join(str(text).split())
    window = _WINDOW_FACTOR * max(limit, 1)
    cut = len(flat) > window
    if cut:
        # Drop the token the window cuts through: a secret whose tail was cut
        # off could fall below its pattern's minimum length and go unmasked.
        flat = flat[:window].rsplit(" ", 1)[0]
    for pattern, replacement in _PATTERNS:
        flat = pattern.sub(replacement, flat)
    if not cut and len(flat) <= limit:
        return flat
    return flat[: limit - 1].rstrip() + "…"
