"""Microsoft Agent Framework adapter (BG §1.8).

A deep, conformance-tested adapter (BG §1.8, #2135): ``build()`` in the shipped
example runs the public conformance kit in CI, and ``chat_client()`` is the native
entry point.

Current Python surface is ``from agent_framework import Agent`` with
``Agent(client=<ChatClient>, name=..., instructions=...)``. agent-framework-openai
ships two OpenAI-compatible chat clients, confirmed offline against
agent-framework 1.19.0 (docs/verified-apis.md §8):
``agent_framework.openai.OpenAIChatCompletionClient`` (Chat Completions,
``POST /chat/completions``) and ``agent_framework.openai.OpenAIChatClient``
(Responses API, ``POST /responses``). Both take ``model``, ``base_url``,
``api_key``, ``default_headers`` and ``async_client``. :meth:`chat_client`
builds the Chat Completions client by default: ``/chat/completions`` is the
only route every upstream behind an OpenAI-format proxy serves
(docs/verified-apis.md §2, per-upstream route matrix, #894). ``/responses``
404s on Azure OpenAI (#826) and streams only partially on transcoded upstreams,
so ``api="responses"`` is an opt-in for OpenAI-routed proxies (#1043). Both the
import and the construction stay guarded so a future upstream rename surfaces
as a ``_verify.blocked(...)`` refusal, never a raw ``ImportError``/``TypeError``
reaching the caller; a missing package raises the curated install hint every
adapter raises (#741).

Agent Framework has first-class middleware for intercepting chat calls.
:meth:`AgentFrameworkAdapter.policy_middleware` is a chat middleware that turns
a proxy refusal into the SDK's typed exception (for example
:class:`~donkey_kit.core.errors.PIIDetected`), so the run ends on the typed
refusal instead of a generic ``ChatClientException`` (BG §1.2).
"""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal, cast, overload

from ..core import _verify
from ..core.masking import masked
from ..core.refusals import translate
from . import AdapterCapabilities, typed_refusals
from ._base import Adapter, default_adapter

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from agent_framework.openai import OpenAIChatClient, OpenAIChatCompletionClient

    from ..core.errors import DonkeyError

__all__ = ["AgentFrameworkAdapter", "ChatAPI", "chat_client"]

ChatAPI = Literal["responses", "chat_completions"]
# The agent-framework.openai class each ``api=`` value builds (docs/verified-apis.md §8).
_CHAT_CLIENT_CLASSES: dict[str, str] = {
    "responses": "OpenAIChatClient",
    "chat_completions": "OpenAIChatCompletionClient",
}


class AgentFrameworkAdapter(Adapter):
    """Governed Microsoft Agent Framework objects, reached as ``donkey.agent_framework``.

    Each factory returns the framework's own native object, pointed at the governed
    LLM proxy with the SDK's headers and transport: ``chat_client(model)`` builds an
    ``OpenAIChatClient``. ``connection_kwargs()`` returns the same settings for
    building it yourself.

    A deep, conformance-tested adapter (`BG §1.8`, #2135): the shipped example's
    ``build(donkey)`` runs the public conformance kit in CI. ``connection_kwargs()``
    returns the same governed settings for building the native object yourself.

    The chat clients send through the SDK's shared client, so a call carries the
    run's correlation id and populates ``donkey.last_call`` (#740).

    Raises:
        ImportError: ``donkey.agent_framework`` was read without the
            ``agent_framework`` extra installed; the message carries the install
            command.
        ConfigError: The LLM-proxy settings are missing or incomplete.

    Docs: https://docs.donkey-kit.dev/frameworks/agent-framework
    """

    # The shared client, as async_client (#740, #946).
    factories = MappingProxyType(
        {
            "chat_client": AdapterCapabilities(
                transport="shared",
                sync=False,
                streaming=True,
                typed_refusals=True,
                observes_last_call=True,
            ),
        }
    )

    def connection_kwargs(self) -> dict[str, Any]:
        """Governed kwargs for an ``OpenAIChatClient(model=…, **kwargs)`` (or
        ``OpenAIChatCompletionClient``) you build yourself. Confirmed offline against
        agent-framework 1.19.0 (docs/verified-apis.md §8): both constructors
        accept ``base_url``/``api_key``/``default_headers``. ``async_client`` is
        an ``AsyncOpenAI`` that sends through the SDK's shared client, which does
        not follow redirects and sends credentials only to checked endpoints;
        the constructor uses it as given."""
        return masked(
            {
                **self._connection(),  # base_url, api_key, default_headers
                **self._proxy_openai_client_kwarg("async_client"),
            }
        )

    @overload
    def chat_client(
        self, model: str, *, api: Literal["chat_completions"] = ..., **kw: Any
    ) -> OpenAIChatCompletionClient: ...

    @overload
    def chat_client(
        self, model: str, *, api: Literal["responses"], **kw: Any
    ) -> OpenAIChatClient: ...

    def chat_client(
        self, model: str, *, api: ChatAPI = "chat_completions", **kw: Any
    ) -> OpenAIChatClient | OpenAIChatCompletionClient:
        """Return a native Agent Framework chat client at the proxy.

        ``api="chat_completions"`` (the default) returns an
        ``OpenAIChatCompletionClient``, which sends ``POST /chat/completions``,
        the route every upstream serves (docs/verified-apis.md §2, #894).
        ``api="responses"`` returns an ``OpenAIChatClient``, which sends
        ``POST /responses``; an Azure OpenAI route answers that with a 404
        (#826). A ``base_url`` override must pass the https check."""
        if api not in _CHAT_CLIENT_CLASSES:
            raise ValueError(f"api must be 'chat_completions' or 'responses', not {api!r}")
        cls_name = _CHAT_CLIENT_CLASSES[api]
        self._allow_endpoints(kw, "base_url")
        self._connection()
        # A missing module (the package or a dependency of it) is the curated
        # install hint; a missing name in a module that imports is a rename.
        with self._native_import():
            try:
                # Both class paths confirmed offline: docs/verified-apis.md §8 (1.19.0).
                if api == "chat_completions":
                    from agent_framework.openai import OpenAIChatCompletionClient as _completions

                    client_cls: type[Any] = _completions
                else:
                    from agent_framework.openai import OpenAIChatClient as _responses

                    client_cls = _responses
            except ImportError as exc:
                if isinstance(exc, ModuleNotFoundError):
                    raise
                raise _verify.blocked(
                    f"agent_framework.openai.{cls_name} import. The class path is confirmed "
                    "against agent-framework 1.19.0; an ImportError here means the "
                    "installed version has renamed the class again. Install "
                    "agent-framework 1.19.0, or report the rename "
                    "(https://docs.donkey-kit.dev/community/support)."
                ) from exc

        conn = self.connection_kwargs()
        if kw.get("base_url") is not None and "async_client" in conn:
            # The constructor uses async_client as given, so build it on the override.
            conn["async_client"] = self._proxy_openai_client(str(kw["base_url"]))
        try:
            return cast(
                "OpenAIChatClient | OpenAIChatCompletionClient",
                client_cls(
                    model=model,  # confirmed offline: docs/verified-apis.md §8 (1.19.0)
                    **{**conn, **kw},
                ),
            )
        except TypeError as exc:
            # A TypeError from the constructor means a kwarg this adapter relies on
            # was renamed upstream. Surface it as a verification refusal, not a raw
            # TypeError leaking out of the SDK (§0.3, BG §1.8).
            raise _verify.blocked(
                f"agent_framework.openai.{cls_name} constructor signature. Verified "
                "against agent-framework 1.19.0 (model=, base_url=, api_key=, "
                "default_headers=); a TypeError here means the installed version renamed "
                "a kwarg. Install agent-framework 1.19.0, or report the rename "
                "(https://docs.donkey-kit.dev/community/support)."
            ) from exc

    def policy_middleware(self) -> Callable[..., Any]:
        """A chat middleware for ``Agent(..., middleware=[...])`` that raises a
        proxy refusal as the SDK's typed exception (BG §1.2).

        Both chat clients wrap every openai error in a ``ChatClientException``
        (``OpenAIContentFilterException`` for a content-filter 400).
        This middleware applies the SDK's typed-refusal bridge
        (:func:`donkey_kit.typed_refusals`, #724), which sees through the wrapper
        to the openai error and raises the typed refusal instead, so a
        PII block ends ``agent.run()`` as
        :class:`~donkey_kit.core.errors.PIIDetected` with the correlation and
        call ids that were sent. The original is kept on ``.framework_error``.
        Streaming runs are covered too: the conversion is attached to each pull
        of the response stream, where a streamed refusal surfaces.

        The client sends through the shared client with retries off, so the
        refused request is sent once. Marked with ``@chat_middleware``, confirmed
        offline against agent-framework 1.19.0 (docs/verified-apis.md §8).

        Raises:
            ImportError: ``agent_framework`` (or a module it needs) is not
                installed; the message carries the install command.
            NotImplementedError: The installed version no longer exports
                ``chat_middleware`` (blocked on verification, §0.3).
        """
        # A missing module is the curated install hint; a missing name in a
        # module that imports is a rename.
        with self._native_import():
            try:
                from agent_framework import (
                    chat_middleware,  # confirmed offline: docs/verified-apis.md §8 (1.19.0)
                )
            except ImportError as exc:
                if isinstance(exc, ModuleNotFoundError):
                    raise
                raise _verify.blocked(
                    "agent_framework.chat_middleware import. The decorator is confirmed "
                    "against agent-framework 1.19.0; an ImportError here means the "
                    "installed version has renamed it. Install agent-framework 1.19.0, or "
                    "report the rename (https://docs.donkey-kit.dev/community/support)."
                ) from exc

        async def donkey_policy_middleware(
            context: Any, call_next: Callable[[], Awaitable[None]]
        ) -> None:
            with typed_refusals():
                await call_next()
            if context.stream and context.result is not None:
                # A streamed refusal surfaces when the caller pulls the stream,
                # after this middleware has returned.
                context.result.with_pull_context_manager(typed_refusals)

        # Called, not applied with @: the decorator is untyped without the package.
        return cast("Callable[..., Any]", chat_middleware(donkey_policy_middleware))


def refusal_translator(exc: BaseException) -> DonkeyError | None:
    """See through Agent Framework's exception wrappers for the typed-refusal
    bridge (#724).

    Both chat clients raise the openai error ``from`` inside an
    ``AgentFrameworkException`` subclass (``ChatClientException``, or
    ``ChatClientContentFilterException`` for a content-filter 400), which carries
    no ``request`` or ``response``. This hands the wrapped error back to
    :func:`~donkey_kit.core.refusals.translate`; the classification itself stays
    in core. Registered as the adapter's ``AdapterSpec.refusal_translator`` and
    only consulted once ``agent_framework`` is imported.
    """
    from agent_framework.exceptions import AgentFrameworkException

    if isinstance(exc, AgentFrameworkException) and exc.__cause__ is not None:
        return translate(exc.__cause__, (refusal_translator,))
    return None


@overload
def chat_client(
    model: str, *, api: Literal["chat_completions"] = ..., **kw: Any
) -> OpenAIChatCompletionClient: ...


@overload
def chat_client(model: str, *, api: Literal["responses"], **kw: Any) -> OpenAIChatClient: ...


def chat_client(
    model: str, *, api: ChatAPI = "chat_completions", **kw: Any
) -> OpenAIChatClient | OpenAIChatCompletionClient:
    """Module-level convenience: an Agent Framework chat client at the proxy
    using a cached default env-configured Donkey. Equivalent to
    ``Donkey.from_env().agent_framework.chat_client(model, api=api, **kw)``."""
    return default_adapter(AgentFrameworkAdapter).chat_client(model, api=api, **kw)
