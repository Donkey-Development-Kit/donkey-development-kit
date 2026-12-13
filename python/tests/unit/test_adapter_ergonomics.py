"""The two additive adapter ergonomics (BG §1.8), alongside the existing
``donkey.<framework>.<factory>()`` methods:

  1. ``connection_kwargs()`` — governed kwargs you spread into the framework's
     own constructor yourself.
  2. module-level factories (e.g. ``langgraph.chat_model``) backed by a cached
     default env-configured adapter.

These are framework-free where possible: ``connection_kwargs`` and the default
adapter build without importing any framework (adapter modules import their
framework lazily inside the native factory only). Tests that must construct the
native object ``importorskip`` the framework.
"""

from __future__ import annotations

import builtins
import importlib
import sys
import types
import warnings
from typing import Any, NamedTuple

import pytest

from donkey_kit.core import runtime
from donkey_kit.core.config import DonkeyConfig
from donkey_kit.core.errors import ConfigError
from donkey_kit.core.transport import DonkeyAsyncClient, build_http_client
from donkey_kit.integrations._base import Adapter, default_adapter
from donkey_kit.integrations.langgraph import LangGraphAdapter


def _cfg() -> DonkeyConfig:
    return DonkeyConfig(
        llm_proxy_url="https://proxy",
        llm_proxy_client_id="cid",
        llm_proxy_client_secret="csecret",
    )


def _adapter() -> LangGraphAdapter:
    cfg = _cfg()
    return LangGraphAdapter(cfg, build_http_client(cfg, None))


def test_connection_kwargs_carry_governed_values() -> None:
    kw = _adapter().connection_kwargs()
    assert kw["base_url"] == "https://proxy"
    assert "client_id" in kw["default_headers"]
    assert "client_secret" in kw["default_headers"]
    assert kw["max_retries"] == 0  # we retry in transport, not the framework
    assert kw["http_async_client"] is not None  # our shared, hooked client
    # /chat/completions, the route every upstream serves (docs/verified-apis.md §2, #1043)
    assert kw["use_responses_api"] is False
    # No model id — the caller supplies that: ChatOpenAI(model=…, **kw)
    assert "model" not in kw


def test_connection_kwargs_requires_proxy_config() -> None:
    cfg = DonkeyConfig()  # no proxy creds
    adapter = LangGraphAdapter(cfg, build_http_client(cfg, None))
    with pytest.raises(ConfigError):
        adapter.connection_kwargs()


def test_adk_connection_kwargs_use_litellm_names() -> None:
    # LiteLLM uses api_base/extra_headers rather than base_url/default_headers,
    # and owns its own transport (no shared http client injected).
    from donkey_kit.integrations.adk import ADKAdapter

    cfg = _cfg()
    kw = ADKAdapter(cfg, build_http_client(cfg, None)).connection_kwargs()
    assert kw["api_base"] == "https://proxy"
    assert "client_id" in kw["extra_headers"]
    assert "base_url" not in kw
    assert "http_client" not in kw


def test_default_adapter_is_cached_per_class(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DONKEY_LLM_PROXY_URL", "https://proxy")
    monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_ID", "cid")
    monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_SECRET", "csecret")
    runtime.close_default()

    a1 = default_adapter(LangGraphAdapter)
    a2 = default_adapter(LangGraphAdapter)
    assert a1 is a2  # cached
    assert isinstance(a1, LangGraphAdapter)


def test_module_level_factory_matches_method(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("langchain_openai")
    monkeypatch.setenv("DONKEY_LLM_PROXY_URL", "https://proxy")
    monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_ID", "cid")
    monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_SECRET", "csecret")
    runtime.close_default()

    from donkey_kit.integrations.langgraph import chat_model

    model = chat_model("gpt-4o", temperature=0.1)
    assert type(model).__name__ == "ChatOpenAI"  # native object, no wrapper
    assert model.openai_api_base == "https://proxy"
    assert model.temperature == 0.1  # kwargs pass through


# --- connection_kwargs() works for all eight (seven deep, one shallow; #197, #1959, #2137) ---
#
# The roster cut (BG §1.8) leaves seven frameworks supported at connection_kwargs()
# only, so that accessor is their entire governed surface — each gets a test here
# proving it still carries the proxy base URL and the verified consumer-auth
# headers. These build offline (no framework import): connection_kwargs() only
# validates proxy config and shapes a dict.


def _http() -> DonkeyAsyncClient:
    return build_http_client(_cfg(), None)


def test_strands_connection_kwargs_inject_client_and_headers() -> None:
    from donkey_kit.integrations.strands import StrandsAdapter

    kw = StrandsAdapter(_cfg(), _http()).connection_kwargs()
    args = kw["client_args"]  # Strands forwards these to the OpenAI client
    assert args["base_url"] == "https://proxy"
    assert "client_id" in args["default_headers"]
    assert args["http_client"] is not None  # full transport injection


async def test_strands_real_model_is_built_and_called_through_our_transport() -> None:
    """With strands installed: ``model()`` builds the native ``OpenAIModel`` and
    a call goes through the shared DonkeyAsyncClient. The OpenAI module is
    imported directly, not skipped: the strands extra must pull in openai itself
    (``strands-agents[openai]``), or this fails (#743). The governed connection
    does not stream (#830), so the proxy answers with one whole completion."""
    pytest.importorskip("strands")
    import json

    import httpx
    import strands.models.openai  # noqa: F401 — must import under the strands extra alone

    from donkey_kit.integrations.strands import StrandsAdapter

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        message = {"role": "assistant", "content": "PONG"}
        return httpx.Response(
            200,
            json={
                "id": "c1",
                "object": "chat.completion",
                "created": 0,
                "model": "gpt-4o",
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
            },
        )

    cfg = _cfg()
    http = DonkeyAsyncClient(cfg, None, transport=httpx.MockTransport(handler))
    m = StrandsAdapter(cfg, http).model("gpt-4o")
    events = [e async for e in m.stream([{"role": "user", "content": [{"text": "hi"}]}])]

    assert any(
        e.get("contentBlockDelta", {}).get("delta", {}).get("text") == "PONG" for e in events
    )
    sent = seen[0]
    assert sent.url.path == "/chat/completions"
    assert sent.headers["client_id"] == "cid"
    assert json.loads(sent.content)["stream"] is False


def test_agent_framework_connection_kwargs_are_the_openai_connection() -> None:
    from donkey_kit.integrations.agent_framework import AgentFrameworkAdapter

    kw = AgentFrameworkAdapter(_cfg(), _http()).connection_kwargs()
    assert kw["base_url"] == "https://proxy"
    assert "client_id" in kw["default_headers"]


def test_anthropic_connection_kwargs_carry_proxy_and_shared_client() -> None:
    from donkey_kit.integrations.anthropic import AnthropicAdapter

    # The proxy's Anthropic-native route is LIVE-verified (#304), so connection_kwargs()
    # no longer emits an unverified-route warning.
    kw = AnthropicAdapter(_cfg(), _http()).connection_kwargs()
    assert kw["base_url"] == "https://proxy"
    assert "client_id" in kw["default_headers"]
    assert kw["http_client"] is not None
    assert kw["max_retries"] == 0  # we retry in transport (BG §1.1)


def test_crewai_connection_kwargs_use_extra_headers() -> None:
    from donkey_kit.integrations.crewai import CrewAIAdapter

    # crewai.LLM routes to its native OpenAI provider, which takes extra_headers and
    # builds its own client, so no shared http client is injected (BG §1.8 exemption;
    # the conformance kit).
    kw = CrewAIAdapter(_cfg(), _http()).connection_kwargs()
    assert kw["base_url"] == "https://proxy"
    assert "client_id" in kw["extra_headers"]
    assert "default_headers" not in kw
    assert "http_client" not in kw


def test_llamaindex_connection_kwargs_use_api_base_and_chat_flags() -> None:
    from donkey_kit.integrations.llamaindex import LlamaIndexAdapter

    kw = LlamaIndexAdapter(_cfg(), _http()).connection_kwargs()
    assert kw["api_base"] == "https://proxy"  # LlamaIndex name, not base_url
    assert "base_url" not in kw
    assert "client_id" in kw["default_headers"]
    assert kw["is_chat_model"] is True  # never omit — completions-endpoint gotcha
    assert kw["is_function_calling_model"] is True


def test_llamaindex_llm_leaves_retries_to_the_transport() -> None:
    """``OpenAILike`` retries 3 times by default; its calls now go through the
    SDK's client, which already retries, so the framework must not retry too."""
    pytest.importorskip("llama_index.llms.openai_like")
    from donkey_kit.integrations.llamaindex import LlamaIndexAdapter

    adapter = LlamaIndexAdapter(_cfg(), _http())
    assert adapter.connection_kwargs()["max_retries"] == 0
    assert adapter.llm("m").max_retries == 0


def test_openai_agents_connection_kwargs_carry_governed_client() -> None:
    """The OpenAI Agents SDK wants a *pre-built* client, so unlike the
    OpenAI-compatible adapters this one's connection_kwargs() returns a single
    ``openai_client`` key holding a native AsyncOpenAI bound to the proxy — header
    AND transport injection travel as one object (BG §1.8)."""
    openai = pytest.importorskip("openai")

    from donkey_kit.integrations.openai_agents import OpenAIAgentsAdapter

    kw = OpenAIAgentsAdapter(_cfg(), _http()).connection_kwargs()
    assert set(kw) == {"openai_client"}  # not loose base_url/default_headers
    client = kw["openai_client"]
    assert isinstance(client, openai.AsyncOpenAI)
    assert str(client.base_url) == "https://proxy"
    assert client.default_headers["client_id"] == "cid"
    assert client.max_retries == 0  # we retry in transport (BG §1.1)


def test_seven_deep_adapters_are_conformance_tested() -> None:
    """Seven deep, one shallow (BG §1.8, #197): LangGraph, the OpenAI Agents SDK
    (promoted by Phase 1 demand, #223), Google ADK (#1959), Strands Agents
    (#1960), Microsoft Agent Framework (#2135), the Anthropic SDK (#2136) and
    LlamaIndex (#2137) are the conformance-tested adapters; CrewAI is present in
    the registry but supported at connection_kwargs() only — no code deletion."""
    from donkey_kit.integrations import ADAPTERS

    tested = {k for k, spec in ADAPTERS.items() if spec.conformance_tested}
    assert tested == {
        "langgraph",
        "openai_agents",
        "adk",
        "strands",
        "agent_framework",
        "anthropic",
        "llamaindex",
    }
    assert set(ADAPTERS) - tested == {"crewai"}


# --- Agent Framework behavior (BG §1.2) -------------------------------------
# policy_middleware() on a real Agent: test_agent_framework_policy_middleware.py.


def test_agent_framework_policy_middleware_blocks_unverified_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from donkey_kit.integrations.agent_framework import AgentFrameworkAdapter

    import_error = ImportError("chat_middleware is unavailable")
    original_import = builtins.__import__

    def fail_framework_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "agent_framework":
            raise import_error
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fail_framework_import)
    adapter = AgentFrameworkAdapter(_cfg(), _http())

    with pytest.raises(NotImplementedError, match=r"^blocked on verification:") as exc_info:
        adapter.policy_middleware()

    assert exc_info.value.__cause__ is import_error


def test_agent_framework_chat_client_blocks_unverified_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from donkey_kit.integrations.agent_framework import AgentFrameworkAdapter

    import_error = ImportError("OpenAIChatClient is unavailable")
    original_import = builtins.__import__

    def fail_openai_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "agent_framework.openai":
            raise import_error
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fail_openai_import)
    adapter = AgentFrameworkAdapter(_cfg(), _http())

    with pytest.raises(NotImplementedError, match=r"^blocked on verification:") as exc_info:
        adapter.chat_client("gpt-4o")

    assert exc_info.value.__cause__ is import_error


def test_agent_framework_chat_client_constructs_with_package_present() -> None:
    """The mirror of the blocks-on-import test (#520): with agent-framework
    actually installed, the factory returns a real ``OpenAIChatCompletionClient``
    built with the VERIFIED ``model=`` kwarg — the path the acceptance harness
    hit that the package-absent test never exercised. ``api="responses"``
    returns the Responses client instead (#826, #1043). VERIFIED: agent-framework
    1.19.0 (docs/verified-apis.md §8)."""
    pytest.importorskip("agent_framework")
    from agent_framework.openai import OpenAIChatClient, OpenAIChatCompletionClient

    from donkey_kit.integrations.agent_framework import AgentFrameworkAdapter

    adapter = AgentFrameworkAdapter(_cfg(), _http())
    assert isinstance(adapter.chat_client("gpt-4o"), OpenAIChatCompletionClient)
    assert isinstance(adapter.chat_client("gpt-4o", api="responses"), OpenAIChatClient)


def test_agent_framework_chat_client_rejects_an_unknown_api() -> None:
    from donkey_kit.integrations.agent_framework import AgentFrameworkAdapter

    adapter = AgentFrameworkAdapter(_cfg(), _http())
    with pytest.raises(ValueError, match="responses"):
        adapter.chat_client("gpt-4o", api="completions")  # type: ignore[call-overload]


def test_agent_framework_chat_client_blocks_on_constructor_rename(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A future upstream kwarg rename must surface as a ``_verify.blocked(...)``
    refusal, not the raw ``TypeError`` that reached callers in 0.1.0.dev4 (#520,
    §0.3). Stub ``OpenAIChatClient`` with a constructor that rejects ``model=``
    (as a rename would); the widened guard turns the resulting ``TypeError``
    into a verification-blocked error, for either ``api=`` (#826). Runs without
    the package installed."""
    from donkey_kit.integrations.agent_framework import AgentFrameworkAdapter

    class _RenamedChatClient:
        def __init__(self, *, renamed_model: str, **_kw: Any) -> None:  # no ``model``
            self.renamed_model = renamed_model

    for name in ("agent_framework", "agent_framework.openai"):
        if name not in sys.modules:
            monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    pkg, openai_mod = sys.modules["agent_framework"], sys.modules["agent_framework.openai"]
    monkeypatch.setattr(pkg, "openai", openai_mod, raising=False)
    for attr in ("OpenAIChatClient", "OpenAIChatCompletionClient"):
        monkeypatch.setattr(openai_mod, attr, _RenamedChatClient, raising=False)

    adapter = AgentFrameworkAdapter(_cfg(), _http())
    for api in ("responses", "chat_completions"):
        with pytest.raises(NotImplementedError, match=r"^blocked on verification:") as exc_info:
            adapter.chat_client("gpt-4o", api=api)  # type: ignore[call-overload]

        assert isinstance(exc_info.value.__cause__, TypeError)


# --- The two paths cannot drift (issue #33 AC) ------------------------------
#
# Each framework exposes the SAME governed native object two ways: (a) the
# documented "eject" path — spread ``connection_kwargs()`` into the framework's
# own constructor yourself; (b) the module-level factory, which builds it for
# you. If the factory ever passed the native constructor different connection
# values than ``connection_kwargs()`` advertises, the docs' manual-equivalent
# block would silently lie. These tests pin the two paths together per framework.
#
# The check is offline for all eight: we replace each framework's native class
# with a spy that records the kwargs it is constructed with, then assert those
# kwargs carry exactly the governed values ``connection_kwargs()`` returns — no
# real framework install and no per-framework attribute introspection needed.


class _F(NamedTuple):
    module: str  # submodule under donkey_kit.integrations
    factory: str  # module-level factory function name
    adapter_cls: str  # adapter class name (for the shared default-adapter cache)
    native_module: str  # dotted module the factory imports its native class from
    native_attr: str  # native class attribute name to spy on
    args: tuple[str, ...]  # positional args the factory takes (model id, if any)
    override_key: str  # connection kwarg the caller can replace
    override_value: Any
    # Further (dotted module, attr) pairs the factory imports lazily
    also_stub: tuple[tuple[str, str], ...] = ()


# Every adapter whose connection_kwargs() is a plain value dict spread straight
# into the native constructor. openai_agents is exercised separately below
# because its governed value is a freshly-built client object (BG §1.8).
_FACTORIES = [
    _F(
        "langgraph",
        "chat_model",
        "LangGraphAdapter",
        "langchain_openai",
        "ChatOpenAI",
        ("gpt-4o",),
        "use_responses_api",
        False,
        # chat_model() attaches a last_call callback handler (#850)
        (("langchain_core.callbacks", "BaseCallbackHandler"),),
    ),
    _F(
        "adk",
        "model",
        "ADKAdapter",
        "google.adk.models.lite_llm",
        "LiteLlm",
        ("gpt-4o",),
        "api_base",
        "https://override",
        # model() passes a LiteLLMClient subclass as llm_client (#969)
        (("google.adk.models.lite_llm", "LiteLLMClient"),),
    ),
    _F(
        "strands",
        "model",
        "StrandsAdapter",
        "strands.models.openai",
        "OpenAIModel",
        ("gpt-4o",),
        "client_args",
        {"sentinel": object()},
    ),
    _F(
        "agent_framework",
        "chat_client",
        "AgentFrameworkAdapter",
        "agent_framework.openai",
        "OpenAIChatCompletionClient",
        ("gpt-4o",),
        "base_url",
        "https://override",
    ),
    _F(
        "anthropic",
        "client",
        "AnthropicAdapter",
        "anthropic",
        "AsyncAnthropic",
        (),
        "base_url",
        "https://override",
    ),
    _F(
        "crewai",
        "llm",
        "CrewAIAdapter",
        "crewai",
        "LLM",
        ("gpt-4o",),
        "base_url",
        "https://override",
    ),
    _F(
        "llamaindex",
        "llm",
        "LlamaIndexAdapter",
        "llama_index.llms.openai_like",
        "OpenAILike",
        ("gpt-4o",),
        "is_chat_model",
        False,
    ),
]


def _install_native_stub(
    monkeypatch: pytest.MonkeyPatch,
    dotted: str,
    attr: str,
    model_fields: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Replace ``<dotted>.<attr>`` (the native class a factory imports lazily)
    with a spy that records its constructor kwargs, registering stub modules for
    any part of ``dotted`` that is not installed so the lazy ``from`` import
    resolves offline. ``model_fields`` mimics a pydantic model's declared fields
    for factories that check them. Returns the dict the spy populates."""
    captured: dict[str, Any] = {}

    class _Spy:
        def __init__(self, **kwargs: Any) -> None:
            captured.update(kwargs)

    if model_fields:
        _Spy.model_fields = dict.fromkeys(model_fields)  # type: ignore[attr-defined]

    parts = dotted.split(".")
    for i in range(1, len(parts) + 1):
        name = ".".join(parts[:i])
        if name not in sys.modules:
            monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
        if i > 1:  # link submodule onto its parent so `from a.b import c` resolves
            parent = sys.modules[".".join(parts[: i - 1])]
            monkeypatch.setattr(parent, parts[i - 1], sys.modules[name], raising=False)
    monkeypatch.setattr(sys.modules[dotted], attr, _Spy, raising=False)
    return captured


def _set_proxy_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DONKEY_LLM_PROXY_URL", "https://proxy")
    monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_ID", "cid")
    monkeypatch.setenv("DONKEY_LLM_PROXY_CLIENT_SECRET", "csecret")
    runtime.close_default()


@pytest.mark.parametrize("f", _FACTORIES, ids=lambda f: f.module)
def test_factory_and_connection_kwargs_do_not_drift(f: _F, monkeypatch: pytest.MonkeyPatch) -> None:
    _set_proxy_env(monkeypatch)
    mod = importlib.import_module(f"donkey_kit.integrations.{f.module}")
    factory = getattr(mod, f.factory)
    adapter_cls: type[Adapter] = getattr(mod, f.adapter_cls)

    captured = _install_native_stub(monkeypatch, f.native_module, f.native_attr)
    for dotted, attr in f.also_stub:
        _install_native_stub(monkeypatch, dotted, attr)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # suppress any one-time adapter construction warnings
        factory(*f.args)

    # The factory built the native object through the process-wide cached default
    # adapter; read connection_kwargs() off that same instance, so the shared http
    # client compares by identity and the header dicts by value.
    adapter = default_adapter(adapter_cls)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        expected = adapter.connection_kwargs()

    # Every governed kwarg the eject path documents reached the native constructor
    # with an identical value. (captured also holds model/model_id — not governed.)
    # A pre-built OpenAI client is made fresh on each call, so compare what it is
    # bound to.
    assert {k: _comparable(captured[k]) for k in expected} == {
        k: _comparable(v) for k, v in expected.items()
    }


def _shared_client(client: Any) -> Any:
    """The client a pre-built OpenAI client sends through: its ``http_client``
    itself, or, for the per-call ``httpx2`` bridge openai>=3 gets (#728), the
    shared client the bridge forwards to."""
    transport = getattr(client, "_transport", None)
    if type(transport).__name__ == "DonkeyForwardingTransport":
        return transport._client
    return client


def _comparable(value: Any) -> Any:
    if type(value).__name__ == "AsyncOpenAI":
        return (
            "AsyncOpenAI",
            str(value.base_url),
            value.default_headers["client_id"],
            value.default_headers["client_secret"],
            value.max_retries,
            id(_shared_client(value._client)),
        )
    return value


@pytest.mark.parametrize("f", _FACTORIES, ids=lambda f: f.module)
def test_factory_caller_kwargs_override_connection_defaults(
    f: _F, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_proxy_env(monkeypatch)
    mod = importlib.import_module(f"donkey_kit.integrations.{f.module}")
    factory = getattr(mod, f.factory)
    captured = _install_native_stub(monkeypatch, f.native_module, f.native_attr)
    for dotted, attr in f.also_stub:
        _install_native_stub(monkeypatch, dotted, attr)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        factory(*f.args, **{f.override_key: f.override_value})

    if f.module == "strands":
        # Strands' client_args is a dict the caller adds to; it never replaces the
        # governed client, so the caller's key lands beside http_client (#2266).
        merged = captured[f.override_key]
        assert merged["sentinel"] is f.override_value["sentinel"]
        assert merged["http_client"] is not None
        return
    assert captured[f.override_key] is f.override_value


def test_openai_agents_factory_and_connection_kwargs_do_not_drift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """openai_agents' governed value is a pre-built AsyncOpenAI, freshly made on
    each call, so the two paths yield *distinct* client objects — assert they
    carry identical governed values rather than object identity (BG §1.8)."""
    pytest.importorskip("openai")  # _proxy_openai_client builds a real AsyncOpenAI
    _set_proxy_env(monkeypatch)

    captured = _install_native_stub(monkeypatch, "agents", "OpenAIChatCompletionsModel")
    from donkey_kit.integrations.openai_agents import OpenAIAgentsAdapter, model

    model("gpt-4o")
    factory_client = captured["openai_client"]
    accessor_client = default_adapter(OpenAIAgentsAdapter).connection_kwargs()["openai_client"]

    def _governed(c: Any) -> tuple[str, str, str, int]:
        return (
            str(c.base_url),
            c.default_headers["client_id"],
            c.default_headers["client_secret"],
            c.max_retries,
        )

    assert _governed(factory_client) == _governed(accessor_client)


def test_openai_agents_factory_caller_openai_client_overrides_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_proxy_env(monkeypatch)
    captured = _install_native_stub(monkeypatch, "agents", "OpenAIChatCompletionsModel")
    from donkey_kit.integrations.openai_agents import OpenAIAgentsAdapter, model

    default_client = object()
    caller_client = object()
    monkeypatch.setattr(OpenAIAgentsAdapter, "_proxy_openai_client", lambda self: default_client)

    model("gpt-4o", openai_client=caller_client)

    assert captured["openai_client"] is caller_client


# --- ADK native Gemini on a Format=Gemini proxy (#691) -----------------------


def _install_gemini_stub(
    monkeypatch: pytest.MonkeyPatch,
    model_fields: tuple[str, ...] = ("model", "base_url", "client_kwargs"),
) -> dict[str, Any]:
    """A spy ``Gemini`` declaring the fields of google-adk >= 2.4 by default."""
    return _install_native_stub(monkeypatch, "google.adk.models", "Gemini", model_fields)


def test_adk_gemini_connection_kwargs_inject_the_shared_client() -> None:
    # ADK replaces its own http_options with client_kwargs, so every governed
    # value rides there — including OUR http client (full injection).
    from donkey_kit.integrations.adk import ADKAdapter

    cfg = _cfg()
    http = build_http_client(cfg, None)
    kw = ADKAdapter(cfg, http).gemini_connection_kwargs()
    opts = kw["client_kwargs"]["http_options"]
    assert kw["base_url"] == opts["base_url"] == "https://proxy"
    assert opts["api_version"] == ""  # the proxy route has no /v1beta segment
    assert opts["httpx_async_client"] is http.view()
    assert opts["headers"]["client_id"] == "cid"
    assert opts["timeout"] == int(cfg.timeout_s * 1000)  # genai sends None otherwise
    assert kw["client_kwargs"]["api_key"]  # google-genai requires the slot


def test_adk_gemini_base_url_override_reaches_both_slots() -> None:
    from donkey_kit.integrations.adk import ADKAdapter

    kw = ADKAdapter(_cfg(), _http()).gemini_connection_kwargs(base_url="https://gw/gem/")
    assert kw["base_url"] == kw["client_kwargs"]["http_options"]["base_url"] == "https://gw/gem/"


def test_adk_gemini_factory_and_connection_kwargs_do_not_drift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_proxy_env(monkeypatch)
    captured = _install_gemini_stub(monkeypatch)
    from donkey_kit.integrations.adk import ADKAdapter, gemini

    gemini("gemini-3.8-flash", base_url="https://gw/gem/")

    adapter = default_adapter(ADKAdapter)
    expected = adapter.gemini_connection_kwargs(base_url="https://gw/gem/")
    assert captured["model"] == "gemini-3.8-flash"  # bare id, no provider prefix
    assert {k: captured[k] for k in expected} == expected


def test_adk_gemini_caller_kwargs_override_connection_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _set_proxy_env(monkeypatch)
    captured = _install_gemini_stub(monkeypatch)
    from donkey_kit.integrations.adk import gemini

    caller = {"api_key": "k"}
    gemini("gemini-3.8-flash", client_kwargs=caller)
    assert captured["client_kwargs"] is caller


@pytest.mark.parametrize(
    ("factories", "status"),
    [
        (("model",), "UNOBSERVED"),
        (("gemini",), "UNOBSERVED"),
        (("model", "gemini"), "UNOBSERVED"),
        (("gemini", "model"), "UNOBSERVED"),
    ],
)
def test_adk_last_call_status_does_not_depend_on_factory_order(
    monkeypatch: pytest.MonkeyPatch, factories: tuple[str, ...], status: str
) -> None:
    # Both ADK factories send through the shared client (#691, #740), so a cold
    # read is UNOBSERVED whichever factory ran, in any order (#741).
    from donkey_kit import Donkey
    from donkey_kit.core import lastcall
    from donkey_kit.core.lastcall import LastCallStatus

    _install_gemini_stub(monkeypatch)
    _install_native_stub(monkeypatch, "google.adk.models.lite_llm", "LiteLlm")
    _install_native_stub(monkeypatch, "google.adk.models.lite_llm", "LiteLLMClient")
    monkeypatch.setattr("donkey_kit.donkey._missing_module", lambda _probe: None)
    token = lastcall._last_call.set(None)
    try:
        with Donkey(_cfg()) as donkey:
            for factory in factories:
                getattr(donkey.adk, factory)("gemini-3.8-flash")
            assert donkey.last_call.status is LastCallStatus[status]
    finally:
        lastcall._last_call.reset(token)


@pytest.mark.parametrize(
    ("fields", "missing"),
    [
        (("model", "base_url"), "client_kwargs"),  # google-adk 2.0-2.3
        (("model",), "base_url, client_kwargs"),  # google-adk < 2.0
    ],
)
def test_adk_gemini_refuses_a_gemini_that_would_drop_the_governed_client(
    monkeypatch: pytest.MonkeyPatch, fields: tuple[str, ...], missing: str
) -> None:
    # ADK's pydantic config ignores unknown fields, so on google-adk < 2.4 the
    # governed client would be dropped silently and the model would talk to
    # Google directly (#735). gemini() must refuse before constructing it.
    captured = _install_gemini_stub(monkeypatch, fields)
    from donkey_kit.integrations.adk import ADKAdapter

    adapter = ADKAdapter(_cfg(), _http())
    with pytest.raises(NotImplementedError, match="blocked on verification") as exc_info:
        adapter.gemini("gemini-3.8-flash")
    assert f"lacks {missing}" in str(exc_info.value)
    assert "google-adk>=2.4" in str(exc_info.value)
    assert captured == {}  # never constructed


async def test_adk_gemini_real_round_trip_is_governed_by_our_transport() -> None:
    """With google-adk installed: the native Gemini sends through the shared
    DonkeyAsyncClient — consumer auth, the per-run correlation id, the native
    route — and the reply populates donkey.last_call; a refusal surfaces as
    google-genai's APIError whose ``.response`` classify() types (#691)."""
    pytest.importorskip("google.adk")
    import httpx
    from google.adk.models.llm_request import LlmRequest
    from google.genai import errors as genai_errors
    from google.genai import types as genai_types

    from donkey_kit.core.errors import UpstreamRequestError, classify
    from donkey_kit.core.lastcall import LastCallStatus, current_last_call
    from donkey_kit.core.telemetry import run_scope
    from donkey_kit.integrations.adk import ADKAdapter

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "no-such-model" in request.url.path:
            return httpx.Response(404, json={"error": {"code": 404, "status": "NOT_FOUND"}})
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"role": "model", "parts": [{"text": "PONG"}]}}],
                "usageMetadata": {
                    "promptTokenCount": 9,
                    "candidatesTokenCount": 2,
                    "totalTokenCount": 32,
                    "thoughtsTokenCount": 21,
                },
            },
            headers={"x-envoy-decorator-operation": "api-instance-90363882.env.svc"},
        )

    cfg = _cfg()
    http = DonkeyAsyncClient(cfg, None, transport=httpx.MockTransport(handler))
    adapter = ADKAdapter(cfg, http)

    def _request(model: str) -> LlmRequest:
        return LlmRequest(
            model=model,
            contents=[genai_types.Content(role="user", parts=[genai_types.Part(text="hi")])],
        )

    async with http:
        with run_scope("run-691"):
            m = adapter.gemini("gemini-3.8-flash", base_url="https://gw/ddk-gemini-inbound/")
            async for _ in m.generate_content_async(_request("gemini-3.8-flash")):
                pass
            record = current_last_call()

            bad = adapter.gemini("no-such-model", base_url="https://gw/ddk-gemini-inbound/")
            with pytest.raises(genai_errors.APIError) as exc_info:
                async for _ in bad.generate_content_async(_request("no-such-model")):
                    pass

    sent = seen[0]
    assert sent.url.path == "/ddk-gemini-inbound/models/gemini-3.8-flash:generateContent"
    assert sent.headers["client_id"] == "cid"
    assert sent.headers[http._correlation_header] == "run-691"
    assert "model" not in json_body(sent)  # the wire body stays pure Gemini
    assert record is not None and record.status is LastCallStatus.OBSERVED
    assert record.requested_model == "gemini-3.8-flash"
    assert (record.input_tokens, record.total_tokens, record.reasoning_tokens) == (9, 32, 21)
    assert isinstance(classify(exc_info.value.response), UpstreamRequestError)


def json_body(request: Any) -> dict[str, Any]:
    import json

    body: dict[str, Any] = json.loads(request.content)
    return body
