"""``donkey.serve()`` — the A2A listener wrapping the official ``a2a-sdk``
(BG §2.9.1, #224).

Every round trip is raw JSON-RPC over ``httpx.ASGITransport``: the caller uses
no ``a2a-sdk`` client, so these tests pin the wire contract a partner agent in
any language sees, not just what the SDK's own client tolerates.
"""

from __future__ import annotations

import asyncio
import builtins
import importlib
import logging
import subprocess
import sys
import warnings
from typing import Any

import httpx
import pytest

pytest.importorskip("a2a", reason="needs the [a2a] extra")

# a2a-sdk 1.4 warns once, on the first import of `a2a.utils.telemetry` (when OpenTelemetry is
# installed), that its legacy tracing is deprecated. Whichever test builds the first app would
# catch it, so the tests that assert on or forbid warnings would depend on the run order (#1864).
with warnings.catch_warnings():
    warnings.simplefilter("ignore", DeprecationWarning)
    importlib.import_module("a2a.utils.telemetry")

from donkey_kit import A2AResult, A2ATask, Donkey
from donkey_kit.a2a import _server as a2a_server
from donkey_kit.a2a import build_app, serve
from donkey_kit.core.errors import ConfigWarning

_CARD = "/.well-known/agent-card.json"


def _send(text: str | None = None, data: Any = None) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    if text is not None:
        parts.append({"text": text})
    if data is not None:
        parts.append({"data": data})
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "SendMessage",
        "params": {"message": {"messageId": "m1", "role": "ROLE_USER", "parts": parts}},
    }


async def _call(handler: Any, body: dict[str, Any]) -> dict[str, Any]:
    app: Any = build_app(handler)
    transport = httpx.ASGITransport(app=app)
    # Inside the lifespan, as uvicorn runs it: shutdown drains the SDK's tasks.
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://agent") as client,
    ):
        response = await client.post("/", json=body, headers={"A2A-Version": "1.0"})
    assert response.status_code == 200, response.text
    payload: dict[str, Any] = response.json()
    assert "error" not in payload, payload
    task: dict[str, Any] = payload["result"]["task"]
    return task


def _echo() -> Any:
    @Donkey.agent(name="echo", skills=["echo", "shout"])
    async def echo(task: A2ATask) -> str:
        """Echoes the caller's text back."""
        return f"echo: {task.input}"

    return echo


async def test_card_is_generated_from_the_agent_marker() -> None:
    transport = httpx.ASGITransport(app=build_app(_echo(), url="https://gw.example/echo/"))
    async with httpx.AsyncClient(transport=transport, base_url="http://agent") as client:
        card = (await client.get(_CARD)).json()
    assert card["name"] == "echo"
    assert card["description"] == "Echoes the caller's text back."
    assert [s["id"] for s in card["skills"]] == ["echo", "shout"]
    assert card["supportedInterfaces"][0]["url"] == "https://gw.example/echo/"
    assert card["supportedInterfaces"][0]["protocolBinding"] == "JSONRPC"


async def test_a_str_result_completes_the_task_with_a_text_artifact() -> None:
    task = await _call(_echo(), _send("hello"))
    assert task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert task["artifacts"][0]["parts"] == [{"text": "echo: hello"}]


async def test_an_a2a_result_carries_text_and_data_artifacts() -> None:
    seen: list[A2ATask] = []

    @Donkey.agent(name="totals")
    async def totals(task: A2ATask) -> A2AResult:
        """Sums the numbers it is sent."""
        seen.append(task)
        return A2AResult(text="done", data={"sum": sum(task.data[0]["n"])})

    task = await _call(totals, _send("add these", {"n": [1, 2, 3]}))
    assert task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert [a["parts"] for a in task["artifacts"]] == [[{"text": "done"}], [{"data": {"sum": 6}}]]
    assert seen[0].input == "add these"
    assert seen[0].task_id == task["id"]
    assert seen[0].context_id == task["contextId"]


async def test_a_sync_handler_runs_in_a_worker_thread() -> None:
    @Donkey.agent(name="sync-echo")
    def sync_echo(task: A2ATask) -> str:
        """Echoes, synchronously."""
        return task.input.upper()

    task = await _call(sync_echo, _send("quiet"))
    assert task["artifacts"][0]["parts"] == [{"text": "QUIET"}]


async def test_a_raising_handler_fails_the_task_with_the_type_name_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    @Donkey.agent(name="broken")
    async def broken(task: A2ATask) -> str:
        """Always fails."""
        raise RuntimeError("db password is hunter2")

    with caplog.at_level(logging.ERROR, logger="donkey_kit.a2a._server"):
        task = await _call(broken, _send("hi"))
    assert task["status"]["state"] == "TASK_STATE_FAILED"
    text, error = task["status"]["message"]["parts"]
    assert text["text"] == "the agent failed: RuntimeError"
    assert error["data"]["error"]["type"] == "RuntimeError"
    assert error["data"]["error"]["refusal"] is False
    assert "hunter2" not in str(task)
    assert "RuntimeError" in caplog.text
    assert "hunter2" not in caplog.text
    assert all(record.exc_info is None and record.exc_text is None for record in caplog.records)


async def test_a_result_that_is_not_str_or_a2a_result_fails_the_task() -> None:
    @Donkey.agent(name="wrong-type")
    async def wrong(task: A2ATask) -> Any:
        """Returns the wrong type."""
        return 42

    task = await _call(wrong, _send("hi"))
    assert task["status"]["state"] == "TASK_STATE_FAILED"
    assert task["status"]["message"]["parts"][0]["text"] == "the agent failed: TypeError"


def test_an_unmarked_handler_is_rejected() -> None:
    async def plain(task: A2ATask) -> str:
        return ""

    with pytest.raises(TypeError, match="not marked with @donkey.agent"):
        build_app(plain)


def test_a_missing_extra_names_the_install_command(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def no_a2a(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "a2a" or name.startswith("a2a."):
            raise ImportError(f"No module named {name!r}", name="a2a")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_a2a)
    with pytest.raises(ImportError, match=r'pip install "donkey-kit\[a2a\]"'):
        build_app(_echo())


def test_serve_binds_to_localhost_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: calls.append(kw))
    serve(_echo())
    assert calls == [{"host": "127.0.0.1", "port": 8000}]


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "127.0.0.2"])
def test_a_loopback_bind_does_not_warn(monkeypatch: pytest.MonkeyPatch, host: str) -> None:
    import uvicorn

    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: None)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        serve(_echo(), host=host)


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "10.0.0.5", "agent.internal"])
def test_a_non_loopback_bind_warns_that_the_gateway_belongs_in_front(
    monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    import uvicorn

    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: calls.append(kw))
    with pytest.warns(ConfigWarning, match="authenticates no caller") as record:
        serve(_echo(), host=host, port=9002)
    assert host in str(record[0].message)
    assert "gateway" in str(record[0].message)
    assert calls == [{"host": host, "port": 9002}]  # a warning, not a refusal


async def _get_task(client: httpx.AsyncClient, task_id: str) -> dict[str, Any]:
    body = {"jsonrpc": "2.0", "id": 2, "method": "GetTask", "params": {"id": task_id}}
    response = await client.post("/", json=body, headers={"A2A-Version": "1.0"})
    payload: dict[str, Any] = response.json()
    return payload


async def test_the_oldest_finished_task_is_dropped_past_the_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(a2a_server, "_MAX_FINISHED_TASKS", 2)
    app: Any = build_app(_echo())
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://a") as c,
    ):
        ids = []
        for n in range(3):
            response = await c.post("/", json=_send(f"t{n}"), headers={"A2A-Version": "1.0"})
            ids.append(response.json()["result"]["task"]["id"])
        oldest, *kept = [await _get_task(c, task_id) for task_id in ids]
    assert "error" in oldest, oldest
    assert [k["result"]["artifacts"][0]["parts"] for k in kept] == [
        [{"text": "echo: t1"}],
        [{"text": "echo: t2"}],
    ]


async def test_a_running_task_is_never_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(a2a_server, "_MAX_FINISHED_TASKS", 1)
    release = asyncio.Event()
    started: list[str] = []

    @Donkey.agent(name="gate")
    async def gate(task: A2ATask) -> str:
        """Waits on the first task; answers the others at once."""
        if task.input == "wait":
            started.append(task.task_id)
            await release.wait()
        return task.input

    app: Any = build_app(gate)
    headers = {"A2A-Version": "1.0"}
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://a") as c,
    ):
        waiting = asyncio.create_task(c.post("/", json=_send("wait"), headers=headers))
        while not started:
            await asyncio.sleep(0)
        for n in range(3):
            await c.post("/", json=_send(f"done {n}"), headers=headers)
        running = await _get_task(c, started[0])
        release.set()
        await waiting
    assert running["result"]["status"]["state"] == "TASK_STATE_WORKING"


def test_donkey_serve_delegates_with_its_governance_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import donkey_kit.a2a
    from donkey_kit.core.config import DonkeyConfig
    from donkey_kit.core.refusals import TypedRefusals

    calls: list[tuple[Any, dict[str, Any]]] = []
    monkeypatch.setattr(donkey_kit.a2a, "serve", lambda h, **kw: calls.append((h, kw)))
    handler = _echo()
    donkey = Donkey(DonkeyConfig(telemetry=False, correlation_header="X-Run-Id"))
    donkey.serve(handler, port=9001)
    ((got, kwargs),) = calls
    assert got is handler
    assert isinstance(kwargs.pop("refusals"), TypedRefusals)
    assert kwargs == {
        "host": "127.0.0.1",
        "port": 9001,
        "url": None,
        "version": "0.0.0",
        "telemetry": False,
        "correlation_header": "X-Run-Id",
        "trust_inbound_correlation": False,
    }


def test_donkey_serve_forwards_trust_inbound_correlation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#1988: the setting reaches ``serve()``; it is off unless configured."""
    import donkey_kit.a2a
    from donkey_kit.core.config import DonkeyConfig

    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(donkey_kit.a2a, "serve", lambda h, **kw: calls.append(kw))
    Donkey(DonkeyConfig(telemetry=False, trust_inbound_correlation=True)).serve(_echo())
    assert calls[0]["trust_inbound_correlation"] is True


def test_importing_donkey_kit_does_not_load_the_a2a_sdk() -> None:
    code = (
        "import sys, donkey_kit\n"
        "donkey_kit.A2ATask\n"
        "import donkey_kit.a2a\n"
        "assert not any(m == 'a2a' or m.startswith('a2a.') for m in sys.modules), 'a2a loaded'\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


@pytest.mark.parametrize("header", [None, "0.3", "0.3.0", "0.3.1"])
async def test_legacy_card_and_handler_use_official_sdk_compatibility(header: str | None) -> None:
    from a2a.compat.v0_3.types import AgentCard

    app: Any = build_app(_echo(), protocol_version="0.3.0", version="2.4.0")
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://agent") as c,
    ):
        card = (await c.get(_CARD)).json()
        parsed = AgentCard.model_validate(card)
        assert parsed.protocol_version == "0.3.0"
        assert parsed.version == "2.4.0"
        assert parsed.url == "http://127.0.0.1:8000/"
        assert card["supportedInterfaces"] == [
            {"url": parsed.url, "protocolBinding": "JSONRPC", "protocolVersion": "0.3.0"}
        ]
        response = await c.post(
            "/",
            headers={"A2A-Version": header} if header is not None else {},
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "message/send",
                "params": {
                    "message": {
                        "messageId": "legacy",
                        "role": "user",
                        "parts": [{"kind": "text", "text": "hello"}],
                    }
                },
            },
        )
        assert response.status_code == 200
        task = response.json()["result"]
        assert task["kind"] == "task"
        assert task["status"]["state"] == "completed"
        assert task["artifacts"][0]["parts"] == [{"kind": "text", "text": "echo: hello"}]
        wrong = await c.post("/", json=_send("wrong"), headers={"A2A-Version": "1.0"})
        assert "error" in wrong.json()
        assert "0.3.0 only" in wrong.json()["error"]["message"]


@pytest.mark.parametrize("header", ["1.0.0", "v1.0", "malformed", "1..0"])
async def test_legacy_server_rejects_wrong_or_malformed_header_before_handler(header: str) -> None:
    @Donkey.agent(name="must-not-run")
    async def agent(task: A2ATask) -> str:
        """Fails if version validation lets an invalid request through."""
        pytest.fail("invalid version reached handler")

    app: Any = build_app(agent, protocol_version="0.3.0")
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://agent") as c,
    ):
        response = await c.post("/", json=_send("wrong"), headers={"A2A-Version": header})
    assert "error" in response.json()


def test_build_app_rejects_unknown_protocol_before_loading_handler() -> None:
    with pytest.raises(ValueError, match="unsupported A2A protocol version"):
        build_app(lambda: None, protocol_version="2.0")


# --- Task ownership (GHSA-mp47-jqh9-fgxf) ---------------------------------------------------


def _rpc(method: str, params: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": 9, "method": method, "params": params}


def _bearer_auth(app: Any) -> Any:
    """Wrap ``app`` in Starlette's AuthenticationMiddleware: the bearer token is the user name.

    It stands in for whatever verified-identity middleware a deployment puts in front.
    """
    from starlette.authentication import (
        AuthCredentials,
        AuthenticationBackend,
        SimpleUser,
    )
    from starlette.middleware.authentication import AuthenticationMiddleware

    class _Bearer(AuthenticationBackend):
        async def authenticate(self, conn: Any) -> Any:
            scheme, _, token = conn.headers.get("authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not token:
                return None
            return AuthCredentials(["authenticated"]), SimpleUser(token)

    return AuthenticationMiddleware(app, backend=_Bearer())


async def _post(client: httpx.AsyncClient, body: dict[str, Any], who: str | None) -> Any:
    headers = {"A2A-Version": "1.0"}
    if who is not None:
        headers["Authorization"] = f"Bearer {who}"
    response = await client.post("/", json=body, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def test_an_authenticated_caller_never_sees_another_callers_task() -> None:
    release = asyncio.Event()
    started: list[str] = []

    @Donkey.agent(name="private")
    async def private(task: A2ATask) -> str:
        """Holds the "wait" task open so it can be cancelled."""
        if task.input == "wait":
            started.append(task.task_id)
            await release.wait()
        return f"for the caller: {task.input}"

    inner: Any = build_app(private, telemetry=False)
    app = _bearer_auth(inner)
    async with (
        inner.router.lifespan_context(inner),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://a") as c,
    ):
        done = (await _post(c, _send("alice's secret"), "alice"))["result"]["task"]["id"]
        waiting = asyncio.create_task(_post(c, _send("wait"), "alice"))
        while not started:
            await asyncio.sleep(0)
        running = started[0]
        # The SDK saves the task just after the handler starts: wait until its owner sees it.
        for _ in range(200):
            if "result" in await _post(c, _rpc("GetTask", {"id": running}), "alice"):
                break
            await asyncio.sleep(0.005)

        listed = await _post(c, _rpc("ListTasks", {"includeArtifacts": True}), "bob")
        got = await _post(c, _rpc("GetTask", {"id": done}), "bob")
        cancelled = await _post(c, _rpc("CancelTask", {"id": running}), "bob")
        follow_up = _send("bob continues")
        follow_up["params"]["message"]["taskId"] = done
        continued = await _post(c, follow_up, "bob")
        anonymous = await _post(c, _rpc("GetTask", {"id": done}), None)
        own = await _post(c, _rpc("ListTasks", {}), "alice")
        own_get = await _post(c, _rpc("GetTask", {"id": running}), "alice")
        release.set()
        await waiting

    assert listed["result"].get("tasks", []) == []
    assert "alice" not in str(listed)
    for refused in (got, cancelled, continued, anonymous):
        assert "error" in refused, refused
        assert "alice" not in str(refused)
    # Bob's cancel did not reach Alice's running task.
    assert own_get["result"]["status"]["state"] == "TASK_STATE_WORKING"
    assert {t["id"] for t in own["result"]["tasks"]} == {done, running}


async def test_list_tasks_is_refused_without_an_authenticated_caller() -> None:
    app: Any = build_app(_echo(), telemetry=False)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://a") as c,
    ):
        task_id = (await _post(c, _send("first caller"), None))["result"]["task"]["id"]
        listed = await _post(c, _rpc("ListTasks", {"includeArtifacts": True}), "anyone")
        subscribed = await c.post(
            "/", json=_rpc("SubscribeToTask", {"id": task_id}), headers={"A2A-Version": "1.0"}
        )
        # The creator, who was sent the server-generated id, can still read its task.
        own = await _post(c, _rpc("GetTask", {"id": task_id}), None)
    assert listed["error"]["code"] == -32004, listed
    assert "authenticated caller" in listed["error"]["message"]
    assert "first caller" not in str(listed)
    assert "first caller" not in subscribed.text
    assert "error" in subscribed.text
    assert own["result"]["id"] == task_id


def test_only_a_named_authenticated_user_gets_its_own_owner() -> None:
    from a2a.auth.user import User
    from a2a.server.context import ServerCallContext

    class _User(User):
        def __init__(self, name: str, authenticated: bool = True) -> None:
            self._name, self._authenticated = name, authenticated

        @property
        def is_authenticated(self) -> bool:
            return self._authenticated

        @property
        def user_name(self) -> str:
            return self._name

    def owner(user: User | None = None) -> str:
        context = ServerCallContext() if user is None else ServerCallContext(user=user)
        return a2a_server._task_owner(context)

    anonymous = owner()
    assert owner(_User("")) == anonymous  # authenticated but nameless: never a shared name
    assert owner(_User("alice", authenticated=False)) == anonymous
    assert owner(_User("alice")) != anonymous
    assert owner(_User("alice")) != owner(_User("bob"))


async def test_a_declared_body_over_the_cap_is_a_413_before_the_sdk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#1984: the a2a-sdk reads a whole body with ``request.json()``, so the cap
    answers first and the handler never runs."""
    from donkey_kit.a2a import limits

    @Donkey.agent(name="must-not-run")
    async def agent(task: A2ATask) -> str:
        """Fails if an oversized body reaches the handler."""
        pytest.fail("an oversized body reached the handler")

    monkeypatch.setattr(limits, "MAX_BODY_BYTES", 64)
    app: Any = build_app(agent)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://agent") as c,
    ):
        response = await c.post(
            "/",
            content=b"x" * 65,
            headers={"A2A-Version": "1.0", "content-type": "application/json"},
        )
        card = await c.get(_CARD)
    assert response.status_code == 413
    assert response.headers["connection"] == "close"
    assert response.content == b"request body over the donkey.serve() limit of 64 bytes\n"
    assert card.status_code == 200  # a GET with no body is untouched


async def test_a_body_at_the_cap_reaches_the_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    from donkey_kit.a2a import limits

    body = httpx.Request("POST", "http://agent/", json=_send("hi")).content
    monkeypatch.setattr(limits, "MAX_BODY_BYTES", len(body))
    app: Any = build_app(_echo())
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://agent") as c,
    ):
        response = await c.post(
            "/",
            content=body,
            headers={"A2A-Version": "1.0", "content-type": "application/json"},
        )
    assert response.status_code == 200, response.text
    assert response.json()["result"]["task"]["artifacts"][0]["parts"] == [{"text": "echo: hi"}]


async def test_a_streamed_body_stops_being_read_at_the_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No ``content-length``: the cap counts the chunks and stops reading at it."""
    from donkey_kit.a2a import limits

    monkeypatch.setattr(limits, "MAX_BODY_BYTES", 10)
    chunks = [b"x" * 6, b"x" * 6, b"never read"]
    read = 0

    async def receive() -> dict[str, Any]:
        nonlocal read
        read += 1
        return {"type": "http.request", "body": chunks[read - 1], "more_body": True}

    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    app: Any = build_app(_echo())
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"agent"), (b"content-type", b"application/json")],
        "client": ("127.0.0.1", 1),
        "server": ("agent", 80),
        "app": app,
    }
    async with app.router.lifespan_context(app):
        await app(scope, receive, send)
    assert read == 2
    assert sent[0]["status"] == 413


def test_serve_runs_the_capped_app(monkeypatch: pytest.MonkeyPatch) -> None:
    """``serve()`` hands uvicorn the same capped app ``build_app`` returns."""
    import uvicorn

    from donkey_kit.a2a.limits import BodyLimit

    ran: list[Any] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **_: ran.append(app))
    serve(_echo())
    (app,) = ran
    assert any(m.cls is BodyLimit for m in app.user_middleware)


async def test_serve_answers_a_body_one_byte_over_the_real_cap_with_a_413() -> None:
    """The acceptance case at the shipped 4 MiB cap, not a monkeypatched one."""
    from donkey_kit.a2a.limits import MAX_BODY_BYTES

    assert MAX_BODY_BYTES == 4 * 1024 * 1024
    app: Any = build_app(_echo())
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://agent") as c,
    ):
        response = await c.post(
            "/",
            content=b"x" * (MAX_BODY_BYTES + 1),
            headers={"A2A-Version": "1.0", "content-type": "application/json"},
        )
    assert response.status_code == 413
