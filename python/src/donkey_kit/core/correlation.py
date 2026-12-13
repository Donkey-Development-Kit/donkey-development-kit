"""The run-scoped correlation state (BG §1.1, #195, #196, #308, #310).

The contextvars and the ids derived from them: the run correlation id bound by
``donkey.run(...)`` (shared by every request in the block, the client-gateway
join key) and, for a run bound from an inbound request, whether that id was
adopted from the caller or minted here (#308), the per-run cost-tag overrides,
the per-request business group (``donkey.run(business_group=...)`` /
``donkey.attribution(...)``), and the fresh per-request call id.
Contextvar-bound, so a run's id and overrides reach calls on framework-spawned
``asyncio`` tasks, which copy the current context, with no threading through
framework state.

Moved out of :mod:`donkey_kit.core.telemetry` (#728): the transport's header
stamping needs this state, not the span machinery. ``core.telemetry`` re-exports
every name, so ``donkey_kit.core.telemetry.run_scope`` and the rest keep working.
"""

from __future__ import annotations

import re
import uuid
import warnings
from contextlib import contextmanager
from contextvars import ContextVar, Token
from typing import TYPE_CHECKING, Any, Literal

from ._scope_entry import pop_entry, push_entry
from .cost import CostTags, validate_tag_value
from .errors import ConfigError
from .runledger import (
    DEFAULT_MAX_ENTRIES,
    RunLedger,
    bind_run_ledger,
    checked_max_entries,
    current_run_ledger,
    release_run_ledger,
)
from .runspan import begin_run_span, current_run_span, finish_run_span

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from .refusals import TypedRefusals
    from .runledger import _Ledger
    from .runspan import RunScorer, TracerFactory

__all__ = [
    "AttributionScope",
    "CorrelationSource",
    "RunScope",
    "attribution_scope",
    "current_approvals_client",
    "current_business_group",
    "current_correlation_id",
    "current_correlation_source",
    "current_cost_tags",
    "new_call_id",
    "new_correlation_id",
    "request_correlation_id",
    "run_context",
    "run_scope",
]

#: ``"adopted"``: the caller sent the id. ``"minted"``: this process made it.
CorrelationSource = Literal["adopted", "minted"]

_correlation_id: ContextVar[str | None] = ContextVar("donkey_correlation_id", default=None)
# Where the bound id came from, for a run bound from an inbound request's headers
# (#308). ``None`` for any other run: an id the caller's own code passed to
# ``donkey.run(id=...)`` is neither adopted from a hop nor minted for one.
_correlation_source: ContextVar[CorrelationSource | None] = ContextVar(
    "donkey_correlation_source", default=None
)
# Per-run cost-tag overrides bound by ``donkey.run(team=..., ...)`` (#196). Like
# the correlation id it is contextvar-bound, so a run's overrides reach every
# model call in the block — including calls on framework-spawned asyncio tasks,
# which copy the current context — with no threading through framework state.
_cost_tags: ContextVar[CostTags | None] = ContextVar("donkey_cost_tags", default=None)
# The per-request business group (#310): one process serving several tenants or
# teams attributes each call to its own group. Read by the transport per send, so
# it overrides ``DonkeyConfig.business_group`` for the block only.
_business_group: ContextVar[str | None] = ContextVar("donkey_business_group", default=None)
# The approvals registry of the client whose ``donkey.run()`` or ``donkey.as_user()``
# block runs this code (#1423, ADR 0018): a gated tool records its pending call
# there. Typed ``object``: ``approvals.Approvals`` sits above this module.
_approvals_client: ContextVar[object | None] = ContextVar("donkey_approvals_client", default=None)


def current_approvals_client() -> object | None:
    """The approvals registry bound by the enclosing client scope, or ``None``."""
    return _approvals_client.get()


def new_correlation_id() -> str:
    """A fresh random run/correlation id (32 hex characters)."""
    return uuid.uuid4().hex


def new_call_id() -> str:
    """A fresh per-request **call id** (BG §1.1, #195).

    Unlike the run/correlation id — which is contextvar-bound and shared across
    every request in a ``donkey.run()`` block — this is
    generated anew for each logical request, so one call can be pinpointed within
    a run. It is client-generated, so it exists even when a request fails before
    any response (a transport error carries no gateway ``x-request-id``)."""
    return uuid.uuid4().hex


def current_correlation_id() -> str | None:
    """The correlation id bound by the enclosing run scope, or ``None`` outside one."""
    return _correlation_id.get()


def current_correlation_source() -> CorrelationSource | None:
    """``"adopted"`` or ``"minted"`` when the enclosing run was bound from an
    inbound request's headers, else ``None`` (#308). The GenAI span records it
    as ``donkey.correlation_id.source``, so a broken chain shows in the trace."""
    return _correlation_source.get()


def current_business_group() -> str | None:
    """The business group bound by the enclosing ``donkey.run(...)`` or
    ``donkey.attribution(...)`` block, or ``None`` outside one (#310). The
    transport sends it in place of the configured ``business_group``."""
    return _business_group.get()


#: What a run id may look like: it is sent as a request header on every call in
#: the run, so it must be header-safe, and it is the gateway's join key, so short.
#: The SDK's own ids (32 hex) and the gateway's dashed UUIDs fit. An inbound id is
#: adopted only when it matches (``core.inbound``); an explicit one must (#1994).
_RUN_ID_PATTERN = re.compile(r"[A-Za-z0-9._:-]{1,128}")


def _checked_run_id(run_id: str | None) -> str | None:
    """``run_id`` if it matches :data:`_RUN_ID_PATTERN`, else :class:`ConfigError`."""
    if run_id is not None and not (isinstance(run_id, str) and _RUN_ID_PATTERN.fullmatch(run_id)):
        raise ConfigError(
            "A run id must be 1 to 128 characters of letters, digits and . _ : -, since "
            "it is sent as a request header. Pass a ticket number or other short id, "
            "or leave it out to get a generated one."
        )
    return run_id


def _checked_group(business_group: str | None) -> str | None:
    """``business_group`` validated as a header-safe label: it is sent as a
    request header, so the cost-tag rule applies (#310)."""
    if business_group is not None:
        validate_tag_value("business_group", business_group, kind="Attribution")
    return business_group


def current_cost_tags() -> CostTags | None:
    """The cost-tag overrides bound by the enclosing ``donkey.run(...)`` block,
    or ``None`` outside one (#196). The transport and span recorder merge these
    over the configured tags, per field, so a run-scope dimension wins for its
    block and the rest fall back to config."""
    return _cost_tags.get()


class RunScope:
    """A **dual sync/async** context manager that sets the run correlation id
    for the governed calls made in its block (BG §1.1, #195).

    It binds the id to the :data:`_correlation_id` contextvar.

    This is what ``donkey.run(id=...)`` returns, so the same object works under
    both ``with donkey.run(...)`` and ``async with donkey.run(...)`` — binding a
    contextvar needs no ``await``, so both entry paths share one implementation.
    The bound id reaches every model call made inside the block (including calls
    on framework-spawned ``asyncio`` tasks, which copy the current context at
    creation), so a run id set here propagates without threading it through any
    framework state.

    Nested scopes rebind and restore via the contextvar token, so an inner run
    id shadows an outer one for its block and the outer id is restored on exit.
    The tokens are kept per entry, in the entering context, not on the object
    (#1484): one scope object entered by two tasks or threads at once restores
    each entry's own state on its exit, in either order.

    **Concurrency contract (#311).** A fan-out started inside the block
    (``asyncio.gather``, LangGraph parallel nodes, tool calls on child tasks)
    sends exactly one correlation ID on every call: each task copies the context
    when it is created, so it sees the block's ID. That includes a task that
    outlives the block. A task binding its own scope changes only its copy, never
    its parent's or a sibling's. A thread does not inherit the context: run it
    under :func:`contextvars.copy_context` or bind a scope inside it. Without a
    scope, nothing is grouped. Every logical request gets its own fresh ID
    (:func:`request_correlation_id`), so N concurrent calls send N IDs, and
    which task happened to call first changes nothing.

    Cost-attribution overrides (#196) layer on as additional bound state:
    ``donkey.run(team=..., project=..., env=..., enduser_id=...)`` binds a
    :class:`~donkey_kit.core.cost.CostTags` for the block, merged over the
    configured tags per field. They ride the same enter/exit token discipline as
    the correlation id, so a nested run's overrides shadow and restore cleanly,
    and the correlation binding is unaffected when no cost fields are given. A
    ``business_group`` (#310) binds the same way and replaces the configured
    group for the block.

    With ``refusals`` (the typed-refusal bridge, #724), an exception leaving the
    block is first unbound and then re-raised as its typed
    :class:`~donkey_kit.core.errors.DonkeyError` when it stands for one, exactly
    as :class:`~donkey_kit.core.refusals.TypedRefusals` does on its own.

    The block also binds a **run ledger** (#613): every governed call and
    refusal in it, read inside at ``donkey.current_run`` and after exit at
    :attr:`ledger`. A scope that rebinds the enclosing run's own id shares that
    run's ledger.

    With a tracer, the block also opens the run's ``donkey.run`` span and, on
    exit, records the ledger's rollup on it (#317, :mod:`~donkey_kit.core.runspan`).
    A nested run with a different id has its own ledger and span, so it rolls up
    to its own scope and the outer run's rollup excludes it.

    ``donkey.run()`` also binds its client's approvals registry (#1423), so an
    approval-gated tool called in the block is resolved on that client.
    """

    __slots__ = (
        "_run_id",
        "_source",
        "_cost",
        "_group",
        "_refusals",
        "_max_entries",
        "_surface",
        "_ledger",
        "_client",
        "_scorer",
        "_tracer",
    )

    def __init__(
        self,
        run_id: str | None = None,
        cost: CostTags | None = None,
        refusals: TypedRefusals | None = None,
        business_group: str | None = None,
        source: CorrelationSource | None = None,
        ledger_max_entries: int = DEFAULT_MAX_ENTRIES,
        surface: Callable[[], str | None] | None = None,
        client: object | None = None,
        scorer: RunScorer | None = None,
        tracer: TracerFactory | None = None,
    ) -> None:
        self._run_id = _checked_run_id(run_id)
        self._client = client
        self._scorer = scorer
        self._tracer = tracer
        self._source = source
        self._refusals = refusals
        self._max_entries = checked_max_entries(ledger_max_entries)
        self._surface = surface
        self._ledger: _Ledger | None = None
        # Store only a non-empty override, so a plain ``donkey.run(id=...)`` binds
        # nothing on the cost contextvar and leaves any outer run's tags in place.
        self._cost = cost if (cost is not None and not cost.is_empty) else None
        self._group = _checked_group(business_group)

    def _bind(self) -> str:
        rid = self._run_id or new_correlation_id()
        tokens: list[Token[Any]] = [_correlation_id.set(rid)]
        # Always rebound with the id, so a nested ``donkey.run(id=...)`` inside an
        # inbound run does not report the outer run's source for its own id.
        tokens.append(_correlation_source.set(self._source))
        if self._cost is not None:
            tokens.append(_cost_tags.set(self._cost))
        if self._group is not None:
            tokens.append(_business_group.set(self._group))
        self._ledger, ledger_token = bind_run_ledger(rid, self._max_entries)
        tokens.append(ledger_token)
        if self._client is not None:
            tokens.append(_approvals_client.set(self._client))
        tokens.extend(begin_run_span(self._tracer))
        push_entry(self, tokens)
        return rid

    @property
    def ledger(self) -> RunLedger | None:
        """A snapshot of this run's ledger (#613), or ``None`` before the block
        is entered. Still readable after the block exits, for what the run cost.
        When one object is entered more than once, this is the latest entry's."""
        if self._ledger is None:
            return None
        return self._ledger.snapshot(self._surface() if self._surface is not None else None)

    def _unbind(self) -> None:
        # Stop the run's clock first, so the rollup and any score see its final duration.
        release_run_ledger()
        span = current_run_span()
        if span is not None:
            # Roll up and score while this entry's run span and ledger are still bound.
            # The ledger this entry bound, not ``self.ledger``: one object entered by
            # two tasks keeps only the latest entry's ledger there (#2255).
            own = current_run_ledger(self._surface() if self._surface is not None else None)
            finish_run_span(span, self._scorer, own)
        pop_entry(self)

    def __enter__(self) -> str:
        return self._bind()

    def __exit__(self, *exc: Any) -> None:
        self._unbind()
        typed = self._refusals.resolve(exc[1]) if self._refusals is not None else None
        # Drop the frame's reference to the framework error before raising, as
        # TypedRefusals.__exit__ does.
        del exc
        if typed is not None:
            raise typed from typed.__cause__

    async def __aenter__(self) -> str:
        return self._bind()

    async def __aexit__(self, *exc: Any) -> None:
        self._unbind()
        typed = self._refusals.resolve(exc[1]) if self._refusals is not None else None
        del exc
        if typed is not None:
            raise typed from typed.__cause__


class AttributionScope:
    """A **dual sync/async** context manager that attributes the governed calls
    in its block to a business group and cost tags, without starting a run (#310).

    This is what ``donkey.attribution(...)`` returns. One process serving many
    tenants or teams keeps one client, pool, auth cache and budget, and states
    per request which group a call belongs to. It leaves the correlation ID
    alone, so it composes with ``donkey.run()`` and one run can span two cost
    centres.

    The business group replaces the configured one for the block. The cost tags
    merge, per field, over those already bound by an enclosing run or
    attribution block, so naming one dimension keeps the rest. Both ride
    contextvars: they reach framework-spawned ``asyncio`` tasks, a concurrent
    task never sees another's value, and nesting restores the outer value on
    exit. An empty scope binds nothing.
    """

    __slots__ = ("_cost", "_group")

    def __init__(self, cost: CostTags | None = None, business_group: str | None = None) -> None:
        self._cost = cost if (cost is not None and not cost.is_empty) else None
        self._group = _checked_group(business_group)

    def _bind(self) -> None:
        # Per-entry tokens, so one object entered concurrently restores each (#1484).
        tokens: list[Token[Any]] = []
        if self._cost is not None:
            outer = _cost_tags.get()
            merged = outer.merge(self._cost) if outer is not None else self._cost
            tokens.append(_cost_tags.set(merged))
        if self._group is not None:
            tokens.append(_business_group.set(self._group))
        push_entry(self, tokens)

    def _unbind(self) -> None:
        pop_entry(self)

    def __enter__(self) -> None:
        self._bind()

    def __exit__(self, *exc: Any) -> None:
        self._unbind()

    async def __aenter__(self) -> None:
        self._bind()

    async def __aexit__(self, *exc: Any) -> None:
        self._unbind()


@contextmanager
def _exact_attribution(cost: CostTags | None, business_group: str | None) -> Iterator[None]:
    """Bind exactly ``cost`` and ``business_group`` for the block, replacing
    (not merging over) whatever is bound, and restore on exit. ``None`` binds
    nothing, so the configured value applies. For a call deferred to another
    context, which runs with its requester's attribution (#1416)."""
    cost_token = _cost_tags.set(cost)
    group_token = _business_group.set(business_group)
    try:
        yield
    finally:
        _business_group.reset(group_token)
        _cost_tags.reset(cost_token)


def attribution_scope(
    cost: CostTags | None = None, business_group: str | None = None
) -> AttributionScope:
    """Build an :class:`AttributionScope` — the binding behind
    ``donkey.attribution(...)`` (#310)."""
    return AttributionScope(cost, business_group)


def run_scope(
    run_id: str | None = None,
    cost: CostTags | None = None,
    refusals: TypedRefusals | None = None,
    business_group: str | None = None,
    source: CorrelationSource | None = None,
    ledger_max_entries: int = DEFAULT_MAX_ENTRIES,
    surface: Callable[[], str | None] | None = None,
    client: object | None = None,
    scorer: RunScorer | None = None,
    tracer: TracerFactory | None = None,
) -> RunScope:
    """Build a :class:`RunScope` — the dual sync/async run correlation binding
    behind ``donkey.run(id=...)`` (BG §1.1, #195), optionally carrying per-run
    cost-tag overrides (#196), a per-request business group (#310), the
    typed-refusal bridge applied on exit (#724), and where an inbound run's id
    came from (#308), with a run ledger of ``ledger_max_entries`` (#613).
    ``surface`` names the adapters that cannot feed the ledger, if any. ``client``
    is the approvals registry of the ``Donkey`` opening the run, bound for the
    block so a gated tool called in it records its approval there (#1423). The
    run's ``donkey.run`` span (#317) is opened from the ``tracer`` factory, when
    one resolves, and carries the run's rollup on exit; a ``scorer`` (#232) adds
    its score there."""
    return RunScope(
        run_id,
        cost,
        refusals,
        business_group,
        source,
        ledger_max_entries,
        surface,
        client,
        scorer,
        tracer,
    )


def run_context(run_id: str | None = None) -> RunScope:
    """Deprecated: use :func:`run_scope`, or ``donkey.run(id=...)``.

    Binds a correlation ID for the block, exactly as :func:`run_scope` does,
    and emits a :class:`DeprecationWarning` (#720)."""
    warnings.warn(
        "donkey_kit.core.run_context() is deprecated; use donkey.run(id=...) "
        "or donkey_kit.core.telemetry.run_scope() instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    return run_scope(run_id)


def request_correlation_id() -> str:
    """The bound run's correlation ID, or a fresh one that is deliberately *not*
    bound (#803).

    Only a ``donkey.run()`` block binds a correlation ID; a
    call outside one is its own run. Binding on first use would pin the very
    first request's ID to the ambient context for its whole lifetime — the rest
    of a blocking process, or the rest of a long-lived ``asyncio.run(main())``
    (a queue consumer, a bot), including every task spawned after it — so
    unrelated calls would all report the same run. Grouping is opt-in.
    """
    return _correlation_id.get() or new_correlation_id()
