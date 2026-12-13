"""The approval value object and the approval errors (BG §2.3, #211, #1423).

:class:`Approval` is one call of an approval-gated tool. The errors split by who
decided, and when:

* :class:`ApprovalRequired`: the tool was called and is waiting for a human.
* :class:`ApprovalTimedOut`: nobody decided before the approval expired.
* :class:`ApprovalNotFound`: the id names no pending approval of this client.
* :class:`ApprovalError`: an approval was refused. A human said no
  (:class:`ApprovalRejected`), or the gateway's step-up said no
  (``core.step_up.GatewayApprovalDenied``, which is also a ``PolicyViolation``).
  ``except ApprovalError`` catches both refusals and nothing else.

The module sits just above ``errors`` so that ``step_up`` can subclass
:class:`ApprovalError` (ADR 0018); ``approvals`` re-exports everything here.
"""

from __future__ import annotations

import copy
import inspect
import struct
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .errors import ConfigError, DonkeyError

__all__ = [
    "Approval",
    "ApprovalError",
    "ApprovalNotFound",
    "ApprovalRejected",
    "ApprovalRequired",
    "ApprovalTimedOut",
]


@dataclass(frozen=True)
class Approval:
    """One call of an approval-gated tool, waiting for a human (BG §2.3). A
    framework adapter's approval helpers carry the framework's own object on ``native``.

    ``arguments`` is the call's arguments bound to the tool's parameter names,
    defaults included, so the approver sees the whole call. ``correlation_id`` is
    the enclosing ``donkey.run()`` id, or a fresh one outside a run; the resumed
    call runs under it, so the gateway records join to the approval.
    ``requested_at`` and ``expires_at`` are Unix timestamps; ``expires_at`` is
    ``math.inf`` for a call a framework holds, such as a LangGraph interrupt,
    which never expires.

    ``native`` is the pause on an approval ``pending_approvals()`` returns, and what
    to resume the framework with on one ``approve()`` / ``reject()`` returns (#1422).
    ``None`` for a raise-and-resume approval. It is left out of equality and the repr.

    ``arguments`` is a detached snapshot of built-in data, not the execution
    arguments. Changing its nested containers cannot change a pending call.
    Custom objects and cyclic containers cannot be safely snapshotted and raise
    ``ConfigError``; pass their built-in data representation instead (ADR 0026).
    """

    id: str
    tool: str
    arguments: Mapping[str, Any]
    risk: str | None
    correlation_id: str
    requested_at: float
    expires_at: float
    native: Any = field(default=None, compare=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "arguments", _Arguments(_snapshot(dict(self.arguments))))

    def __reduce__(self) -> tuple[Any, ...]:
        """Pickle without ``native``: the framework's own pause object belongs to the
        process that holds it and is not picklable in general (#2269)."""
        return (
            _rebuild_approval,
            (
                self.id,
                self.tool,
                dict(self.arguments),
                self.risk,
                self.correlation_id,
                self.requested_at,
                self.expires_at,
            ),
        )

    def __deepcopy__(self, memo: dict[int, Any]) -> Approval:
        """A copy that shares ``native`` (the live framework pause) and detaches the rest."""
        return Approval(
            self.id,
            self.tool,
            dict(self.arguments),
            self.risk,
            self.correlation_id,
            self.requested_at,
            self.expires_at,
            native=self.native,
        )

    @property
    def expired(self) -> bool:
        """True once ``expires_at`` has passed: the approval can no longer be resolved."""
        return time.time() >= self.expires_at


class _Arguments(dict[str, Any]):
    """A read-only ``dict``: a mapping every mutator refuses, that still pickles, copies
    and passes ``dataclasses.asdict``, which a ``MappingProxyType`` does not (#2269)."""

    __slots__ = ()

    def _refuse(self, *_a: object, **_k: object) -> Any:  # noqa: ANN401
        raise TypeError("an approval's arguments are read-only")

    __setitem__ = __delitem__ = __ior__ = _refuse
    clear = pop = popitem = setdefault = update = _refuse

    def __reduce__(self) -> tuple[Any, ...]:
        return (_Arguments, (dict(self),))

    def __deepcopy__(self, memo: dict[int, Any]) -> _Arguments:
        return _Arguments(copy.deepcopy(dict(self), memo))


def _rebuild_approval(*fields: Any) -> Approval:
    return Approval(*fields)


def _snapshot(value: Any, active: set[int] | None = None) -> Any:  # noqa: ANN401
    """Copy only exact built-in data types, without invoking user copy hooks."""
    kind = type(value)
    if kind in (type(None), bool, int, float, complex, str, bytes, range):
        return value
    if active is None:
        active = set()
    if len(active) >= 64:
        raise ConfigError(
            "tool approval argument nesting exceeds the 64-container snapshot limit",
            remediation=(
                "Reduce argument nesting to at most 64 containers, including the parameter "
                "mapping, before requesting a fresh approval."
            ),
        )
    if kind not in (dict, list, tuple, set, frozenset, bytearray) or id(value) in active:
        raise ConfigError(
            "tool approval cannot safely snapshot custom objects or cyclic arguments",
            remediation=(
                "Pass acyclic built-in data (dict, list, tuple, set, frozenset, bytearray "
                "and scalar values) to approval-gated tools. Convert custom objects to "
                "built-in data before requesting a fresh approval; copy hooks are not trusted."
            ),
        )
    active.add(id(value))
    try:
        if kind is dict:
            return {_snapshot(k, active): _snapshot(v, active) for k, v in value.items()}
        if kind is bytearray:
            return bytearray(value)
        return kind(_snapshot(item, active) for item in value)
    finally:
        active.remove(id(value))


def _matches(left: Any, right: Any) -> bool:  # noqa: ANN401
    """Match exact scalar representations; NaNs match only identical binary data."""
    if type(left) is not type(right):
        return False
    if type(left) is range:
        return (left.start, left.stop, left.step) == (right.start, right.stop, right.step)
    if type(left) is float:
        return struct.pack("!d", left) == struct.pack("!d", right)
    if type(left) is complex:
        return struct.pack("!dd", left.real, left.imag) == struct.pack(
            "!dd", right.real, right.imag
        )
    if type(left) in (dict, set, frozenset):
        return _matches_unordered(left, right)
    if type(left) in (list, tuple):
        return len(left) == len(right) and all(
            _matches(a, b) for a, b in zip(left, right, strict=True)
        )
    return bool(left == right)


def _matches_unordered(left: Any, right: Any) -> bool:  # noqa: ANN401
    """Match two same-typed dicts or sets entry by entry, in any order."""
    if len(left) != len(right):
        return False
    remaining = list(right.items() if type(right) is dict else right)
    for item in left.items() if type(left) is dict else left:
        for index, other in enumerate(remaining):
            if _matches(item, other):
                remaining.pop(index)
                break
        else:
            return False
    return True


def _bound_snapshots(
    signature: inspect.Signature,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    injected: Mapping[str, Any],
    execution_defaults: bool,
) -> tuple[inspect.BoundArguments, dict[str, Any]]:
    """Separate trusted framework injections from snapshotted review data."""
    bound = signature.bind(*args, **kwargs)
    for name, value in injected.items():
        if name not in bound.arguments or bound.arguments[name] is not value:
            raise ConfigError(
                "tool execution context differs from the framework injection",
                remediation=(
                    "Let the framework pass its own context arguments to the approved call; "
                    "do not replace or rebuild them between the approval and the run."
                ),
            )
    supplied = {k: v for k, v in bound.arguments.items() if k not in injected}
    bound.apply_defaults()
    reviewed = _snapshot({k: v for k, v in bound.arguments.items() if k not in injected})
    call = inspect.BoundArguments(
        signature, {**_snapshot(reviewed if execution_defaults else supplied), **injected}
    )
    return call, reviewed


class ApprovalRequired(DonkeyError):
    """A ``@donkey.tool(approval="required")`` tool was called, and was not run
    (BG §2.3).

    :attr:`approval` is the pending call. Get a decision out of band (Slack,
    ServiceNow, your own UI), then pass its id to
    ``donkey.approvals.resolve(...)`` or ``reject(...)`` on the client that
    recorded it. ``correlation_id`` is the approval's run id.

    The approval is client-side and advisory: the gateway still judges every
    model call the resumed tool makes.
    """

    remediation = (
        "This tool needs a human decision before it runs. Show err.approval "
        "(tool, arguments, risk) to an approver, then call "
        "donkey.approvals.resolve(err.approval.id, approved_by=...) to run it, or "
        "donkey.approvals.reject(err.approval.id, rejected_by=...) to drop it, "
        "before the approval times out."
    )

    def __init__(self, message: str, *, approval: Approval, remediation: str | None = None) -> None:
        super().__init__(message, remediation=remediation, correlation_id=approval.correlation_id)
        self.approval = approval

    @property
    def tool(self) -> str:
        """The gated tool's name."""
        return self.approval.tool

    @property
    def arguments(self) -> Mapping[str, Any]:
        """The call's arguments, by parameter name."""
        return self.approval.arguments

    @property
    def risk(self) -> str | None:
        """The ``risk=`` the tool declared, if any."""
        return self.approval.risk


class ApprovalError(DonkeyError):
    """An approval was refused, so the call it gated did not happen (#1423).

    Two subclasses, by who refused: :class:`ApprovalRejected` (a human, through
    DDK's own approval) and ``GatewayApprovalDenied`` (the user, through the
    gateway's CIBA step-up; it is also a ``PolicyViolation``). Waiting, expiry and
    an unknown id are not refusals and are not ``ApprovalError``.
    """

    remediation = (
        "The call was refused at its approval step, so it did not run. Tell the "
        "user or the agent that the action was not authorized; do not retry it "
        "unchanged."
    )


class ApprovalRejected(ApprovalError):
    """A human rejected an approval-gated call that a framework paused natively,
    so the tool was not run (BG §2.3, #212). :attr:`approval` is the call.

    Raised where the framework resumes the call and reports a rejection by
    raising: a LangGraph tool resumed on the ``Command`` its adapter's ``reject()``
    builds. The other frameworks report the rejection to the model as the tool's
    result (#213), and ``donkey.approvals.reject()`` just drops the call.
    """

    remediation = (
        "A human rejected this tool call, so it was not run. Tell the agent, or "
        "let the framework turn the error into a tool message (LangGraph: "
        "ToolNode(handle_tool_errors=True))."
    )

    def __init__(self, message: str, *, approval: Approval, remediation: str | None = None) -> None:
        super().__init__(message, remediation=remediation, correlation_id=approval.correlation_id)
        self.approval = approval


class ApprovalTimedOut(DonkeyError):
    """A pending approval passed its timeout before anyone resolved it, so the
    call was not made (BG §2.3). :attr:`approval` is the expired call."""

    remediation = (
        "Nobody resolved this approval within its timeout, so the tool was not "
        "run. Call the tool again to request a fresh approval, or give the tool a "
        "longer approval_timeout."
    )

    def __init__(self, message: str, *, approval: Approval, remediation: str | None = None) -> None:
        super().__init__(message, remediation=remediation, correlation_id=approval.correlation_id)
        self.approval = approval


class ApprovalNotFound(DonkeyError, KeyError):
    """No approval with this id is pending in this client's ``donkey.approvals``
    (#1423): it was already resolved or rejected, it was recorded by another
    ``Donkey`` or process, or the process restarted. :attr:`approval_id` is the id.

    Also a :class:`KeyError`, so an ``except KeyError`` written for the earlier
    builtin keeps working.
    """

    remediation = (
        "Decide each approval once, on the Donkey that recorded it: the client whose "
        "donkey.run() or donkey.as_user() block ran the gated call, else the one the "
        "tool was declared on. Pending approvals live in that client's memory, so "
        "after a restart call the tool again to request a fresh approval."
    )

    def __init__(
        self, message: str, *, approval_id: str | None = None, remediation: str | None = None
    ) -> None:
        super().__init__(message, remediation=remediation)
        self.approval_id = approval_id

    def __str__(self) -> str:
        # KeyError's own __str__ quotes the message as a repr.
        return Exception.__str__(self)
