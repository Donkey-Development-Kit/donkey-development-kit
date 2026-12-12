"""Pickling for the SDK's errors (#2269).

``BaseException`` rebuilds an error as ``type(self)(*self.args)``. A subclass whose
constructor has required keyword-only arguments (``BudgetReserveReached``,
``ModelSubstituted``, the approval errors, ``GatewayAuthRequired``) cannot be
rebuilt that way, so it could not be pickled, copied or sent across a process
boundary. :func:`reduce_by_state` rebuilds without calling ``__init__`` and restores
the attributes it set.
"""

from __future__ import annotations

from typing import Any


def reduce_by_state(error: BaseException) -> tuple[Any, ...]:
    """Pickle and copy an exception from its type, args and attributes.

    Assign it as ``__reduce__`` on the base class: ``__reduce__ = reduce_by_state``."""
    return (_rebuild, (type(error), error.args), error.__dict__)


def _rebuild(cls: type[BaseException], args: tuple[Any, ...]) -> BaseException:
    """An empty ``cls`` carrying ``args``; the reduce state restores the rest."""
    error = cls.__new__(cls)
    error.args = args
    return error
