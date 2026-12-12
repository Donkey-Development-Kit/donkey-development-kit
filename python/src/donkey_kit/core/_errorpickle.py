"""Pickling for the SDK's errors (#2269).

``BaseException`` rebuilds an error as ``type(self)(*self.args)``. A subclass whose
constructor has required keyword-only arguments (``BudgetReserveReached``,
``ModelSubstituted``, the approval errors, ``GatewayAuthRequired``) cannot be
rebuilt that way, so it could not be pickled, copied or sent across a process
boundary. :class:`ReduceByState` rebuilds without calling ``__init__`` and restores
the attributes it set.
"""

from __future__ import annotations

from typing import Any


class ReduceByState:
    """A mixin for an exception: pickle and copy it from its type, args and state."""

    def __reduce__(self) -> tuple[Any, ...]:
        return (_rebuild, (type(self), self.args), self.__dict__)  # type: ignore[attr-defined]


def _rebuild(cls: type[BaseException], args: tuple[Any, ...]) -> BaseException:
    """An empty ``cls`` carrying ``args``; the reduce state restores the rest."""
    error = cls.__new__(cls)
    error.args = args
    return error
