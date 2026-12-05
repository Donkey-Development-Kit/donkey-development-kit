"""``donkey.tools.discover()``: Exchange MCP assets to a bindable ``ToolSet`` (BG §2.7, #221).

Composes three live registry reads, nothing new on the wire: ``search()`` for
the MCP assets (docs/verified-apis.md §7), ``explain()`` for each one's
governed state, and ``resolve_mcp()`` for its gateway endpoint (§6). None of
them opens an MCP connection; the ``ToolSet`` connects when it binds.

Nothing here branches on where a server runs. A Mule-hosted server and a
framework-built one are both an Exchange ``mcp`` asset with an API Manager
instance on a gateway, and are discovered and bound the same way.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import logging
import time
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime, timezone
from typing import Any, Literal

import httpx

from ..core import telemetry
from ..core.approvals import Approvals, NativePause
from ..core.bodies import read_capped
from ..core.cache import TTLCache
from ..core.config import DonkeyConfig
from ..core.errors import AuthError, RegistryError
from ..core.excerpt import excerpt
from ..core.identity import user_token_header
from ..registry.criteria import Check, GovernanceCriteria, GovernanceReport
from ..registry.exchange import ExchangeRegistry
from ..registry.models import AssetRef, McpServerHandle
from .auth import McpAuth, check_gateway_endpoint
from .lockfile import Lockfile, ToolLockDrift, compare_lock, server_key
from .session import ToolSet

__all__ = ["Discovery"]

_log = logging.getLogger(__name__)

#: How many MCP assets one discover() call reads at most; a catalog that reaches
#: it is logged, never cut silently.
DISCOVER_LIMIT = 200
#: Concurrent explain()/resolve_mcp() reads, so a large catalog does not burst
#: the control plane.
_CONCURRENCY = 8
#: The largest live agent card read, decoded (#1983); a card is a few KiB.
_CARD_CAP = 1024 * 1024

#: One span per discover() or warm() call (#1323). Its attributes say whether the
#: registry was read, so a cache hit and a read are told apart from the trace.
SPAN_DISCOVER = "donkey.tools.discover"
SPAN_WARM = "donkey.tools.warm"
#: ``hit`` when the set came from the cache, ``miss`` when the registry was read.
DONKEY_DISCOVER_CACHE = "donkey.discover.cache"
#: Servers in the returned set, and MCP assets left out as ungoverned.
DONKEY_DISCOVER_SERVERS = "donkey.discover.servers"
DONKEY_DISCOVER_LEFT_OUT = "donkey.discover.left_out"


@dataclasses.dataclass(frozen=True)
class _Simulated:
    servers: tuple[McpServerHandle, ...]
    auth: McpAuth
    transport: dict[str, Callable[..., Any]]


@dataclasses.dataclass(frozen=True)
class _Found:
    servers: tuple[McpServerHandle, ...]
    at: datetime
    started: float
    left_out: int = 0


class Discovery:
    """The state behind ``donkey.tools``: the discovery cache and what every
    discovered ``ToolSet`` binds with.

    Args:
        registry: The Exchange registry client.
        cfg: The resolved configuration (``registry_cache_ttl_s`` and the
            ``tool_warn_*`` thresholds).
        auth: The default gateway credential for bindings, built from ``cfg``
            by :func:`~donkey_kit.tools.auth.gateway_auth`; the endpoint check
            weighs it by the source of the fields it was built from.
        natives: The framework approval pauses (#1153).
        approvals: The client's ``donkey.approvals``, which a gated tool of a
            discovered set records on outside any client scope (ADR 0018).
    """

    def __init__(
        self,
        registry: ExchangeRegistry,
        cfg: DonkeyConfig,
        *,
        auth: McpAuth | None,
        natives: tuple[NativePause, ...] = (),
        approvals: Approvals | None = None,
    ) -> None:
        self._registry = registry
        self._cfg = cfg
        self._auth = auth
        self._natives = natives
        self._approvals = approvals
        self._cache: TTLCache[_Found] = TTLCache(ttl_s=cfg.registry_cache_ttl_s)
        self._said_unfiltered = False
        # Set only inside donkey.simulate_mcp(): the declared servers stand in for
        # Exchange, and every set built from them shares one offline transport (#1391).
        self._simulated: _Simulated | None = None

    @contextlib.contextmanager
    def simulated(
        self,
        servers: Sequence[McpServerHandle],
        *,
        auth: McpAuth,
        transport: dict[str, Callable[..., Any]],
    ) -> Iterator[None]:
        """Answer :meth:`discover`, :meth:`resolve` and :meth:`warm` from
        ``servers`` instead of the registry until the block exits (#1391,
        ADR 0023). Every ``ToolSet`` built inside binds with ``auth`` and shares
        ``transport``, so the caller decides what its MCP clients reach. No
        registry read and no endpoint check happens for them. Nesting refuses."""
        if self._simulated is not None:
            raise RuntimeError("donkey.simulate_mcp() blocks do not nest")
        self._simulated = _Simulated(tuple(servers), auth, transport)
        try:
            yield
        finally:
            self._simulated = None

    def _simulated_set(
        self, servers: Sequence[McpServerHandle], lock: Lockfile | None = None
    ) -> ToolSet:
        """A set of declared ``servers``. A ``lock`` is checked as a live
        :meth:`discover` checks it (#1671, ADR 0024): a pinned server that is
        not declared raises ``ToolLockDrift``, an unpinned one is dropped, and
        the set checks each ``tools/list`` against the lock."""
        # type narrowing: only a simulated discovery builds a set.
        assert self._simulated is not None  # noqa: S101
        kept = _pinned(lock, list(servers)) if lock is not None else list(servers)
        return ToolSet(
            kept,
            _lock=lock,
            _natives=self._natives,
            _approval_registry=self._approvals,
            _auth=self._simulated.auth,
            _limits=(self._cfg.tool_warn_count, self._cfg.tool_warn_tokens),
            _user_header=user_token_header(self._cfg),
            _mcp_transport=self._simulated.transport,
        )

    async def discover(
        self,
        *,
        domain: str | None,
        tags: Sequence[str] | None,
        governed: bool | GovernanceCriteria | None,
        auth: McpAuth | None,
        lock: Lockfile | None = None,
    ) -> ToolSet:
        """See ``ToolsFacade.discover``."""
        if self._simulated is not None:
            return self._simulated_set(self._simulated.servers, lock)
        criteria = governed if isinstance(governed, GovernanceCriteria) else GovernanceCriteria()
        if governed is None and not self._said_unfiltered:
            self._said_unfiltered = True
            _log.info(
                "donkey.tools.discover() is unfiltered (governed=None): it lists every MCP "
                "server, and binding refuses an ungoverned one. Leave governed at its "
                "default (True) to leave those out."
            )
        key = self._key(domain, tags, governed, criteria)
        with self._span(SPAN_DISCOVER) as record:
            found = self._cache.get(key)
            hit = found is not None
            if found is None:
                # Read past the registry's own lookups too: they were filled at other
                # times, so they may outlive this entry by up to one more TTL (#1483).
                found = await self._fill(key, domain, tags, governed, criteria, fresh=True)
            record(found, hit)
        servers = list(found.servers)
        if lock is not None:
            servers = _pinned(lock, servers)
        return ToolSet(
            servers,
            _lock=lock,
            _natives=self._natives,
            _approval_registry=self._approvals,
            _auth=auth if auth is not None else self._auth,
            _discovered=(found.at, found.started, self._cfg.registry_cache_ttl_s),
            _limits=(self._cfg.tool_warn_count, self._cfg.tool_warn_tokens),
            _user_header=user_token_header(self._cfg),
            _endpoint_check=self._endpoint_check(auth),
        )

    def _endpoint_check(self, auth: McpAuth | None) -> Callable[[bool, bool], None]:
        """The check a set runs before it lists or binds, given whether the
        gateway credential and the ``donkey.as_user()`` token go: the control
        plane the server URLs came from may refuse them (ADR 0019, #1479).
        ``auth`` is the ``discover(auth=...)`` credential, set in code; ``None``
        is the default one, built from the config."""
        origin: Literal["config", "code"] = "config" if auth is None else "code"

        def check(credential: bool, user: bool) -> None:
            check_gateway_endpoint(self._cfg, credential=origin if credential else None, user=user)

        return check

    async def warm(
        self,
        *,
        domain: str | None,
        tags: Sequence[str] | None,
        governed: bool | GovernanceCriteria | None,
    ) -> int:
        """See ``ToolsFacade.warm``."""
        if self._simulated is not None:
            return len(self._simulated.servers)
        criteria = governed if isinstance(governed, GovernanceCriteria) else GovernanceCriteria()
        key = self._key(domain, tags, governed, criteria)
        with self._span(SPAN_WARM) as record:
            # The registry caches its lookups too; warm() reads past both (#1419).
            self._registry.refresh()
            found = await self._fill(key, domain, tags, governed, criteria)
            record(found, False)
        return len(found.servers)

    @contextlib.contextmanager
    def _span(self, name: str) -> Iterator[Callable[[_Found, bool], None]]:
        """A span around one discovery, and the callback that sets its outcome.
        Inert when telemetry is off or OpenTelemetry is not installed. A failure
        sets ``error.type`` to the exception's class name only, never its message."""
        tracer = telemetry.tracer() if self._cfg.telemetry else None
        if tracer is None:
            yield _no_record
            return
        from opentelemetry.trace import Status, StatusCode

        with tracer.start_as_current_span(
            name, record_exception=False, set_status_on_exception=False
        ) as span:

            def record(found: _Found, hit: bool) -> None:
                span.set_attribute(DONKEY_DISCOVER_CACHE, "hit" if hit else "miss")
                span.set_attribute(DONKEY_DISCOVER_SERVERS, len(found.servers))
                span.set_attribute(DONKEY_DISCOVER_LEFT_OUT, found.left_out)

            try:
                yield record
            except Exception as exc:
                span.set_attribute("error.type", type(exc).__name__)
                span.set_status(Status(StatusCode.ERROR))
                raise

    def _key(
        self,
        domain: str | None,
        tags: Sequence[str] | None,
        governed: bool | GovernanceCriteria | None,
        criteria: GovernanceCriteria,
    ) -> str:
        return "discover:" + json.dumps(
            [
                self._cfg.environment,
                domain,
                sorted(tags or ()),
                bool(governed),
                dataclasses.asdict(criteria),
            ],
            sort_keys=True,
        )

    async def _fill(
        self,
        key: str,
        domain: str | None,
        tags: Sequence[str] | None,
        governed: bool | GovernanceCriteria | None,
        criteria: GovernanceCriteria,
        *,
        fresh: bool = False,
    ) -> _Found:
        found = await self._read(domain, tags, criteria, keep_ungoverned=not governed, fresh=fresh)
        self._cache.set(key, found)
        return found

    async def resolve(self, ref: AssetRef | str, *, auth: McpAuth | None) -> ToolSet:
        """A ``ToolSet`` of the one server ``ref``: its default-criteria verdict
        and its endpoint, as :meth:`discover` reads them for each asset, with no
        search. Nothing is cached here, but the registry's verdict and endpoint
        lookups are, for ``registry_cache_ttl_s`` seconds (:meth:`refresh` drops
        them). A server that does not resolve is in the set with a failed
        ``resolve_mcp`` check, so listing its tools refuses it."""
        asset = AssetRef.parse(ref)
        if self._simulated is not None:
            declared = [
                s for s in self._simulated.servers if s.ref.coordinates == asset.coordinates
            ]
            if not declared:
                raise RegistryError(
                    f"{asset.coordinates} is not one of the servers this "
                    "donkey.simulate_mcp() block declares.",
                    remediation=(
                        "Add it to simulate_mcp(servers=...), or resolve it outside the block."
                    ),
                )
            return self._simulated_set(declared)
        handle = await self._handle(asset, GovernanceCriteria())
        return ToolSet(
            [handle],
            _natives=self._natives,
            _approval_registry=self._approvals,
            _auth=auth if auth is not None else self._auth,
            _limits=(self._cfg.tool_warn_count, self._cfg.tool_warn_tokens),
            _user_header=user_token_header(self._cfg),
            _endpoint_check=self._endpoint_check(auth),
        )

    async def live_tools(self, ref: AssetRef | str) -> tuple[dict[str, object], ...]:
        """The tools MCP server ``ref`` lists now: its ``tools/list`` through its
        gateway instance, after the governance check and with the credential a
        :meth:`resolve` binding uses (§9). What ``Publication.verify()`` compares
        the published ``mcp-metadata`` tools against (#991). The ``tools/list``
        is never cached; the lookups behind :meth:`resolve` are."""
        (server,) = (await (await self.resolve(ref, auth=None)).describe()).servers
        return server.tool_descriptors or ()

    async def agent_card(self, ref: AssetRef | str) -> dict[str, Any]:
        """The A2A card agent ``ref`` serves through its gateway instance (#1354):
        ``GET <endpoint>/.well-known/agent-card.json``, with the gateway
        credential a ``ToolSet`` binding sends (docs/verified-apis.md §7).

        Like a binding, it reads the default-criteria verdict first and sends
        nothing to an agent that is not governed (ADR 0017), nor to a gateway
        URL read from a control plane the credential may not go to (ADR 0019).
        The card is read live every time; the registry's verdict and endpoint
        lookups are cached for ``registry_cache_ttl_s`` seconds (:meth:`refresh`
        drops them).

        Raises:
            RegistryError: The agent is not governed, does not resolve to one
                deployed A2A instance behind an ``https://`` gateway URL, or the
                card read failed, including a card larger than 1 MiB (#1983).
            ConfigError: ``base_url`` was read from the working directory's
                config files and the credential was not
                (:func:`~donkey_kit.tools.auth.check_gateway_endpoint`).
            AuthError: The gateway refused the credential (``401``/``403``).
        """
        asset = AssetRef.parse(ref)
        report = await self._registry.explain(asset, criteria=GovernanceCriteria())
        if not report.governed:
            raise RegistryError(
                f"Refusing to read the live card of {asset.coordinates}: it is not governed "
                f"({'; '.join(report.reasons_failed()) or 'not governed'}). No gateway "
                "credentials were sent.",
                remediation=(
                    "Front the agent with the gateway so its policies apply. Run "
                    "donkey.registry.explain(ref) to see which governance check failed."
                ),
            )
        handle = await self._registry.resolve_agent(asset)
        url = handle.endpoint_url + ".well-known/agent-card.json"
        check_gateway_endpoint(
            self._cfg, credential="config" if self._auth is not None else None, user=False
        )
        headers = await self._auth.headers() if self._auth is not None else {}
        # Its own client, as an MCP binding's is: the shared ones send credentials
        # only to their configured origins. Redirects are not followed, so the
        # credential goes to the gateway and nowhere else.
        try:
            async with (
                _card_client(self._cfg.timeout_s) as http,
                http.stream("GET", url, headers=headers) as streamed,
            ):
                response = await read_capped(streamed, _CARD_CAP)
        except httpx.HTTPError as exc:
            detail = excerpt(f"{type(exc).__name__}: {exc}", 200)
            raise RegistryError(
                f"Reading the live card of {asset.coordinates} failed ({detail})."
            ) from exc
        if response is None:
            raise RegistryError(
                f"The live card of {asset.coordinates} is larger than {_CARD_CAP} bytes; "
                "it was not read.",
                remediation="Check the agent's /.well-known/agent-card.json, then retry.",
            )
        if response.status_code in (401, 403):
            raise AuthError(
                f"The gateway refused the credential when reading the card of "
                f"{asset.coordinates} (HTTP {response.status_code} {excerpt(response.text, 200)})."
            )
        if not response.is_success:
            raise RegistryError(
                f"Reading the live card of {asset.coordinates} failed: HTTP "
                f"{response.status_code} {excerpt(response.text, 200)}"
            )
        try:
            card = response.json()
        except ValueError as exc:
            raise RegistryError(f"The live card of {asset.coordinates} is not JSON.") from exc
        if not isinstance(card, dict):
            raise RegistryError(f"The live card of {asset.coordinates} is not a JSON object.")
        return card

    def refresh(self) -> None:
        """Drop every cached discovery and the registry's cached lookups, so the
        next ``discover()`` reads Exchange and API Manager again."""
        self._cache.invalidate()
        self._registry.refresh()

    async def _read(
        self,
        domain: str | None,
        tags: Sequence[str] | None,
        criteria: GovernanceCriteria,
        *,
        keep_ungoverned: bool,
        fresh: bool = False,
    ) -> _Found:
        at, started = datetime.now(timezone.utc), time.monotonic()
        refs = await self._registry.search(
            asset_types=["mcp"],
            tags=list(tags) if tags else None,
            domain=domain,
            limit=DISCOVER_LIMIT,
            fresh=fresh,
        )
        if len(refs) == DISCOVER_LIMIT:
            _log.warning(
                "donkey.tools.discover() read the first %d MCP assets only; narrow it with "
                "tags= to see the rest.",
                DISCOVER_LIMIT,
            )
        gate = asyncio.Semaphore(_CONCURRENCY)

        async def one(ref: AssetRef) -> McpServerHandle:
            async with gate:
                return await self._handle(ref, criteria, fresh=fresh)

        handles = await asyncio.gather(*(one(ref) for ref in refs))
        kept: list[McpServerHandle] = []
        for handle in handles:
            report = handle.governance
            if keep_ungoverned or (report is not None and report.governed):
                kept.append(handle)
            else:
                _log.info(
                    "donkey.tools.discover() left out %s: %s",
                    handle.ref.coordinates,
                    "; ".join(report.reasons_failed() if report else ()) or "not governed",
                )
        if not kept:
            where = f"in environment {self._cfg.environment!r}"
            _log.info(
                "donkey.tools.discover() found no MCP server to bind %s: %s",
                where,
                f"{len(refs)} MCP asset(s) matched, none governed; run "
                "donkey.registry.explain(ref) to see why"
                if refs
                else f"no MCP asset in Exchange matched tags={list(tags or [])!r}",
            )
        return _Found(tuple(kept), at, started, left_out=len(handles) - len(kept))

    async def _handle(
        self, ref: AssetRef, criteria: GovernanceCriteria, *, fresh: bool = False
    ) -> McpServerHandle:
        """``ref``'s endpoint with its verdict. A server that does not resolve to
        exactly one deployed MCP instance is listed with an empty endpoint and a
        failed ``resolve_mcp`` check, so binding refuses it with that reason."""
        report = await self._registry.explain(ref, criteria=criteria, fresh=fresh)
        try:
            handle = await self._registry.resolve_mcp(ref, fresh=fresh)
        except RegistryError as exc:
            failed = Check("resolve_mcp", False, str(exc))
            report = GovernanceReport(governed=False, checks=[*report.checks, failed])
            return McpServerHandle(ref=ref, endpoint_url="", governance=report)
        return dataclasses.replace(handle, ref=ref, governance=report)


def _card_client(timeout_s: float) -> httpx.AsyncClient:
    """The client an agent card is read with; a test seam."""
    return httpx.AsyncClient(timeout=timeout_s)


def _no_record(_found: _Found, _hit: bool) -> None:
    """The outcome callback when no span is recorded."""


def _pinned(lock: Lockfile, servers: list[McpServerHandle]) -> list[McpServerHandle]:
    """The servers ``lock`` pins; no connection is made (BG §2.7).

    Raises:
        ToolLockDrift: A pinned server was not discovered.
    """
    drift, _ = compare_lock(lock, servers)
    if drift:
        raise ToolLockDrift.of(drift)
    kept = [s for s in servers if server_key(s) in lock.servers]
    for dropped in servers:
        if dropped not in kept:
            _log.warning(
                "MCP server %s is not pinned in donkey.lock; dropped. "
                "Re-run donkey.tools.lock() to pin it.",
                dropped.ref.coordinates,
            )
    return kept
