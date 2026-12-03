"""The Host, Origin and JSON content-type checks on the SDK's local listeners
(``core/listener.py``): ``donkey.serve()``/``build_app``, the ``donkey dev``
ingress, and the simulator behind ``donkey mock`` and the ``gateway`` fixture.

A client with base URL ``http://127.0.0.1`` makes ``httpx.ASGITransport`` report
a loopback ``scope["server"]``, as uvicorn does for a loopback connection; a
``Host`` header set on the request then plays a DNS-rebinding page's name.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest

from donkey_kit.core.listener import guard_listener, host_allowed

_LOOPBACK = "http://127.0.0.1:8000"
_REBIND = {"host": "rebind.attacker.example:8000"}
_JSON = {"content-type": "application/json"}
_FORM = {"content-type": "application/x-www-form-urlencoded", "origin": "https://evil.example"}


def _send(text: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "SendMessage",
        "params": {"message": {"messageId": "m1", "role": "ROLE_USER", "parts": [{"text": text}]}},
    }


def _send_v03(text: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "message/send",
        "params": {
            "message": {
                "messageId": "m1",
                "role": "user",
                "parts": [{"kind": "text", "text": text}],
            }
        },
    }


class _Spy:
    """An ASGI app that records each request it is handed and answers 200."""

    def __init__(self) -> None:
        self.seen: list[str] = []

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        self.seen.append(scope["path"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})


@asynccontextmanager
async def _guarded(
    base_url: str = _LOOPBACK, **kwargs: Any
) -> AsyncIterator[tuple[httpx.AsyncClient, _Spy]]:
    spy = _Spy()
    app: Any = guard_listener(spy, **kwargs)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base_url) as c:
        yield c, spy


# --- the guard itself -----------------------------------------------------------


@pytest.mark.parametrize(
    "host",
    ["127.0.0.1:8000", "localhost", "LOCALHOST:1", "[::1]:8000", "127.5.6.7", "localhost."],
)
async def test_a_loopback_host_passes(host: str) -> None:
    async with _guarded() as (c, spy):
        response = await c.get("/", headers={"host": host})
    assert response.status_code == 200
    assert spy.seen == ["/"]


@pytest.mark.parametrize(
    "host",
    [
        "rebind.attacker.example",
        "rebind.attacker.example:8000",
        "127.0.0.1.nip.io",
        "localhost.attacker.example",
        "0.0.0.0",
        "",
        "a b",
        "127.0.0.1/path",
        "user@127.0.0.1",
    ],
)
async def test_a_rebinding_host_is_refused_before_the_app(host: str) -> None:
    async with _guarded() as (c, spy):
        response = await c.get("/", headers={"host": host})
    assert response.status_code == 400
    assert b"Host" in response.content
    assert spy.seen == []


@pytest.mark.parametrize("bind", ["0.0.0.0", "::", "[::]"])
async def test_a_bind_all_address_is_never_an_allowed_host(bind: str) -> None:
    # `donkey dev --host 0.0.0.0` passes its bind; it must not admit Host: 0.0.0.0.
    async with _guarded(allowed_hosts=[bind]) as (c, spy):
        response = await c.get("/", headers={"host": "0.0.0.0:8000"})
    assert response.status_code == 400
    assert spy.seen == []


async def test_an_allowed_host_and_docker_desktop_pass() -> None:
    async with _guarded(allowed_hosts=["gw.example"]) as (c, spy):
        allowed = await c.get("/", headers={"host": "GW.example:443"})
        docker = await c.get("/", headers={"host": "host.docker.internal:8000"})
        other = await c.get("/", headers={"host": "other.example"})
    assert (allowed.status_code, docker.status_code, other.status_code) == (200, 200, 400)
    assert len(spy.seen) == 2


async def test_a_request_from_another_interface_skips_the_host_check() -> None:
    # A gateway reaching a 0.0.0.0 bind over the network may send any Host.
    async with _guarded(base_url="http://10.0.0.5:8000") as (c, spy):
        response = await c.post(
            "/", headers={"host": "agent.internal", "origin": "https://x.example"}
        )
    assert response.status_code == 200
    assert spy.seen == ["/"]


async def test_an_ipv4_mapped_loopback_server_is_loopback() -> None:
    spy = _Spy()
    app = guard_listener(spy)
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "server": ("::ffff:127.0.0.1", 8000),
        "headers": [(b"host", b"rebind.attacker.example")],
    }
    await app(scope, receive, send)
    assert sent[0]["status"] == 400
    assert spy.seen == []


@pytest.mark.parametrize(
    "origin", ["https://evil.example", "null", "http://127.0.0.1.evil.example", "file://"]
)
async def test_a_cross_origin_post_is_refused(origin: str) -> None:
    async with _guarded() as (c, spy):
        response = await c.post("/", headers={"origin": origin, **_JSON}, content=b"{}")
    assert response.status_code == 403
    assert spy.seen == []


@pytest.mark.parametrize(
    "origin", ["http://localhost:3000", "http://127.0.0.1:8000", "http://[::1]"]
)
async def test_a_loopback_origin_post_passes(origin: str) -> None:
    async with _guarded() as (c, spy):
        response = await c.post("/", headers={"origin": origin, **_JSON}, content=b"{}")
    assert response.status_code == 200
    assert spy.seen == ["/"]


async def test_a_cross_origin_get_passes() -> None:
    # Browsers send Origin on some GETs; a GET changes nothing on these listeners.
    async with _guarded() as (c, spy):
        response = await c.get("/", headers={"origin": "https://evil.example"})
    assert response.status_code == 200
    assert spy.seen == ["/"]


@pytest.mark.parametrize(
    "content_type",
    [
        None,
        "text/plain",
        "text/plain;charset=UTF-8",
        "application/x-www-form-urlencoded",
        "multipart/form-data; boundary=x",
        "application/jsonx",
    ],
)
async def test_a_non_json_post_is_refused_with_json_post(content_type: str | None) -> None:
    headers = {"content-type": content_type} if content_type is not None else {}
    async with _guarded(json_post=True) as (c, spy):
        response = await c.post("/", headers=headers, content=b"{}")
    assert response.status_code == 415
    assert spy.seen == []


@pytest.mark.parametrize(
    "content_type", ["application/json", "Application/JSON; charset=utf-8", "application/a2a+json"]
)
async def test_a_json_post_passes_with_json_post(content_type: str) -> None:
    async with _guarded(json_post=True) as (c, spy):
        response = await c.post("/", headers={"content-type": content_type}, content=b"{}")
    assert response.status_code == 200


async def test_the_json_rule_holds_on_any_interface() -> None:
    async with _guarded(base_url="http://10.0.0.5:8000", json_post=True) as (c, spy):
        response = await c.post("/", headers={"content-type": "text/plain"}, content=b"{}")
    assert response.status_code == 415


async def test_lifespan_passes_through() -> None:
    seen: list[str] = []

    async def app(scope: Any, receive: Any, send: Any) -> None:
        seen.append(scope["type"])

    await guard_listener(app, json_post=True)({"type": "lifespan"}, None, None)  # type: ignore[arg-type]
    assert seen == ["lifespan"]


def test_host_allowed() -> None:
    assert host_allowed("localhost")
    assert host_allowed("::1")
    assert host_allowed("gw.example", ["GW.EXAMPLE"])
    assert not host_allowed(None)
    assert not host_allowed("")
    assert not host_allowed("evil.example", ["gw.example"])


# --- donkey.serve() / build_app ---------------------------------------------------


@asynccontextmanager
async def _agent(**kwargs: Any) -> AsyncIterator[tuple[httpx.AsyncClient, list[str]]]:
    pytest.importorskip("a2a", reason="needs the [a2a] extra")
    from donkey_kit import A2ATask, Donkey
    from donkey_kit.a2a import build_app

    ran: list[str] = []

    @Donkey.agent(name="echo", skills=["echo"])
    async def echo(task: A2ATask) -> str:
        """Echoes."""
        ran.append(task.input)
        return f"echo: {task.input}"

    app: Any = build_app(echo, **kwargs)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=_LOOPBACK) as c,
    ):
        yield c, ran


async def test_served_agent_refuses_a_rebinding_host() -> None:
    async with _agent() as (c, ran):
        card = await c.get("/.well-known/agent-card.json", headers=_REBIND)
        call = await c.post("/", json=_send("hi"), headers={"A2A-Version": "1.0", **_REBIND})
        tasks = await c.post(
            "/",
            json={"jsonrpc": "2.0", "id": 2, "method": "ListTasks", "params": {}},
            headers={"A2A-Version": "1.0", **_REBIND},
        )
    assert (card.status_code, call.status_code, tasks.status_code) == (400, 400, 400)
    assert ran == []


async def test_served_legacy_agent_refuses_a_cross_origin_form_post() -> None:
    # The 0.3.0 dispatcher accepts a call with no A2A-Version header, so only the
    # listener's checks stand between it and a browser's simple request.
    body = json.dumps(_send_v03("hi")).encode()
    async with _agent(protocol_version="0.3.0") as (c, ran):
        form = await c.post("/", content=body, headers=_FORM)
        plain = await c.post("/", content=body, headers={"content-type": "text/plain"})
        ok = await c.post("/", content=body, headers=_JSON)
    assert form.status_code == 403
    assert plain.status_code == 415
    assert ok.status_code == 200
    assert "error" not in ok.json()
    assert ran == ["hi"]


async def test_served_agent_accepts_its_own_url_host_and_a_loopback_call() -> None:
    async with _agent(url="https://gw.example/echo/") as (c, ran):
        via_url = await c.post(
            "/", json=_send("a"), headers={"A2A-Version": "1.0", "host": "gw.example"}
        )
        local = await c.post(
            "/",
            json=_send("b"),
            headers={"A2A-Version": "1.0", "origin": "http://localhost:5173"},
        )
    assert (via_url.status_code, local.status_code) == (200, 200)
    assert ran == ["a", "b"]


# --- donkey dev ingress --------------------------------------------------------------


@asynccontextmanager
async def _ingress(
    *specs: str, url: str = "http://127.0.0.1:8000/", **kwargs: Any
) -> AsyncIterator[httpx.AsyncClient]:
    pytest.importorskip("a2a", reason="needs the [a2a] extra")
    from donkey_kit import A2ATask, Donkey
    from donkey_kit.a2a import build_app
    from donkey_kit.simulator.ingress import build_ingress
    from donkey_kit.simulator.scenarios import parse_scenarios

    @Donkey.agent(name="echo", skills=["echo"])
    async def echo(task: A2ATask) -> str:
        """Echoes."""
        return f"echo: {task.input}"

    agent: Any = build_app(echo, url=url)
    app: Any = build_ingress(agent, parse_scenarios(list(specs)), **kwargs)
    async with (
        agent.router.lifespan_context(agent),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=_LOOPBACK) as c,
    ):
        yield c


async def test_ingress_refuses_before_a_scenario_counter_advances() -> None:
    from donkey_kit.simulator.app import SIMULATOR_HEADER

    headers = {"A2A-Version": "1.0", **_JSON}
    async with _ingress("pii_block:every=2") as c:
        rebound = await c.post("/", json=_send("x"), headers={**headers, **_REBIND})
        form = await c.post("/", content=json.dumps(_send("x")).encode(), headers=_FORM)
        first = await c.post("/", json=_send("x"), headers=headers)
        second = await c.post("/", json=_send("x"), headers=headers)
    assert rebound.status_code == 400
    assert form.status_code == 403
    assert rebound.headers[SIMULATOR_HEADER] == form.headers[SIMULATOR_HEADER] == "true"
    # every=2: the refused requests never counted, so the 2nd real call is the hit.
    assert first.status_code == 200
    assert second.status_code == 403


async def test_ingress_accepts_the_bound_host() -> None:
    # As `donkey dev --host dev-box.lan` wires it: the card URL and the ingress
    # both name the bound host.
    async with _ingress(url="http://dev-box.lan:8000/", allowed_hosts=("dev-box.lan",)) as c:
        response = await c.post(
            "/", json=_send("x"), headers={"A2A-Version": "1.0", "host": "dev-box.lan:8000"}
        )
    assert response.status_code == 200


# --- the simulator (donkey mock, the gateway fixture) -------------------------------


@asynccontextmanager
async def _simulator() -> AsyncIterator[httpx.AsyncClient]:
    pytest.importorskip("starlette", reason="needs the [local] extra")
    from donkey_kit.simulator import build_app

    app: Any = build_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=_LOOPBACK) as c:
        yield c


async def test_simulator_refuses_a_rebinding_host_and_a_cross_origin_post() -> None:
    from donkey_kit.simulator.app import SIMULATOR_HEADER

    body = {"model": "donkey-sim/pii-detected", "input": "x"}
    async with _simulator() as c:
        rebound = await c.get("/models", headers=_REBIND)
        cross = await c.post("/responses", json=body, headers={"origin": "https://evil.example"})
        local = await c.post("/responses", json=body)
    assert rebound.status_code == 400
    assert cross.status_code == 403
    assert rebound.headers[SIMULATOR_HEADER] == cross.headers[SIMULATOR_HEADER] == "true"
    assert local.status_code not in (400, 415)  # the captured refusal, not the guard
    assert b"Cross-origin" not in local.content
