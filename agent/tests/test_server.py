"""Tests for the local WebSocket server in `agent.main` (loopback + session token)."""

import base64
import json
from collections.abc import AsyncIterator

import pytest
from PIL import Image
from websockets.asyncio.client import ClientConnection, connect
from websockets.asyncio.server import Server
from websockets.exceptions import ConnectionClosed

import agent.main as agent_main
from agent.config import BIND_HOST
from agent.main import AgentServer, start_server
from agent.perception.capture import Capture
from agent.perception.geometry import Monitor
from agent.perception.screenshot import encode_screenshot
from agent.perception.ui_tree import TreeResult
from agent.protocol import (
    PROTOCOL_VERSION,
    CaptureRequest,
    CaptureResult,
    ErrorMessage,
    Hello,
    HelloAck,
    Ping,
    Pong,
    dump_message,
    parse_message,
)

TOKEN = "test-token-" + "0123456789abcdef" * 2


class FakePerception:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    async def capture(self) -> Capture:
        self.calls += 1
        if self.fail:
            raise RuntimeError("screen unavailable")
        monitor = Monitor(0, 0, 1920, 1080)
        shot = encode_screenshot(Image.new("RGB", (1920, 1080)), monitor, 1280)
        tree = TreeResult(text="# 1 elements\n[1] Window \"W\" @(0,0,1280,720)", element_count=1,
                          status="complete")  # fmt: skip
        return Capture(shot, tree, screenshot_ms=12.34, tree_ms=56.78, tree_tokens_estimate=9)


@pytest.fixture
def perception() -> FakePerception:
    return FakePerception()


@pytest.fixture
async def server(perception: FakePerception) -> AsyncIterator[Server]:
    srv = await start_server(port=0, agent_server=AgentServer(TOKEN, perception))
    yield srv
    srv.close()
    await srv.wait_closed()


def _url(server: Server) -> str:
    port = next(iter(server.sockets)).getsockname()[1]
    return f"ws://127.0.0.1:{port}"


def _hello(token: str = TOKEN, version: int = PROTOCOL_VERSION) -> str:
    return dump_message(Hello(client="test", protocol_version=version, token=token))


async def _authed(ws: ClientConnection) -> None:
    await ws.send(_hello())
    assert isinstance(parse_message(await ws.recv()), HelloAck)


async def _expect_refused(ws: ClientConnection, code: str) -> None:
    reply = parse_message(await ws.recv())
    assert isinstance(reply, ErrorMessage) and reply.code == code
    with pytest.raises(ConnectionClosed):
        await ws.recv()


def test_bind_host_is_loopback() -> None:
    assert BIND_HOST == "127.0.0.1"


async def test_server_listens_on_loopback_only(server: Server) -> None:
    hosts = {sock.getsockname()[0] for sock in server.sockets}
    assert hosts == {"127.0.0.1"}


async def test_hello_with_right_token_gets_ack(server: Server) -> None:
    async with connect(_url(server)) as ws:
        await ws.send(_hello())
        reply = parse_message(await ws.recv())
    assert isinstance(reply, HelloAck)
    assert reply.protocol_version == PROTOCOL_VERSION


async def test_wrong_token_is_refused_and_closed(server: Server) -> None:
    async with connect(_url(server)) as ws:
        await ws.send(_hello(token="wrong-token-" + "x" * 30))
        await _expect_refused(ws, "unauthorized")


async def test_reply_to_wrong_token_does_not_leak_the_token(server: Server) -> None:
    async with connect(_url(server)) as ws:
        await ws.send(_hello(token="wrong-token-" + "x" * 30))
        raw = await ws.recv()
    assert TOKEN not in str(raw)


@pytest.mark.parametrize(
    "first",
    [
        dump_message(Ping(id=1)),
        dump_message(CaptureRequest(id=1)),
        "not json",
        json.dumps({"type": "hello", "client": "x", "protocol_version": PROTOCOL_VERSION}),
    ],
)
async def test_anything_before_a_valid_hello_is_refused(server: Server, first: str) -> None:
    async with connect(_url(server)) as ws:
        await ws.send(first)
        await _expect_refused(ws, "unauthorized")


async def test_capture_without_token_never_reaches_perception(
    server: Server, perception: FakePerception
) -> None:
    async with connect(_url(server)) as ws:
        await ws.send(dump_message(CaptureRequest(id=1)))
        await _expect_refused(ws, "unauthorized")
    assert perception.calls == 0


async def test_silent_client_is_closed(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_main, "HELLO_TIMEOUT_S", 0.2)
    async with connect(_url(server)) as ws:
        with pytest.raises(ConnectionClosed):
            await ws.recv()


async def test_wrong_protocol_version_is_refused(server: Server) -> None:
    async with connect(_url(server)) as ws:
        await ws.send(_hello(version=PROTOCOL_VERSION + 1))
        await _expect_refused(ws, "protocol_mismatch")


async def test_ping_gets_pong(server: Server) -> None:
    async with connect(_url(server)) as ws:
        await _authed(ws)
        await ws.send(dump_message(Ping(id=7)))
        assert parse_message(await ws.recv()) == Pong(id=7)


async def test_garbage_after_auth_gets_error_and_connection_stays_open(server: Server) -> None:
    async with connect(_url(server)) as ws:
        await _authed(ws)
        await ws.send("not json")
        first = parse_message(await ws.recv())
        await ws.send(dump_message(Ping(id=1)))
        second = parse_message(await ws.recv())
    assert isinstance(first, ErrorMessage) and first.code == "invalid_message"
    assert second == Pong(id=1)


async def test_capture_returns_screenshot_tree_and_timings(server: Server) -> None:
    async with connect(_url(server), max_size=None) as ws:
        await _authed(ws)
        await ws.send(dump_message(CaptureRequest(id=42, delay_ms=20)))
        reply = parse_message(await ws.recv())
    assert isinstance(reply, CaptureResult)
    assert reply.id == 42
    assert base64.b64decode(reply.screenshot_png_base64).startswith(b"\x89PNG")
    assert (reply.geometry.image_width, reply.geometry.image_height) == (1280, 720)
    assert reply.geometry.scale_x == pytest.approx(2 / 3)
    assert reply.tree_text.startswith("# 1 elements")
    assert (reply.tree_status, reply.element_count, reply.tree_tokens_estimate) == (
        "complete", 1, 9,
    )  # fmt: skip
    assert (reply.screenshot_ms, reply.tree_ms) == (12.3, 56.8)


async def test_capture_failure_is_reported_with_request_id(server: Server) -> None:
    failing = AgentServer(TOKEN, FakePerception(fail=True))
    srv = await start_server(port=0, agent_server=failing)
    try:
        async with connect(_url(srv)) as ws:
            await _authed(ws)
            await ws.send(dump_message(CaptureRequest(id=5)))
            reply = parse_message(await ws.recv())
    finally:
        srv.close()
        await srv.wait_closed()
    assert isinstance(reply, ErrorMessage)
    assert (reply.code, reply.id, reply.detail) == ("capture_failed", 5, "RuntimeError")


async def test_oversized_message_closes_the_connection(server: Server) -> None:
    async with connect(_url(server)) as ws:
        await _authed(ws)
        await ws.send("x" * (agent_main.MAX_INCOMING_BYTES + 1))
        with pytest.raises(ConnectionClosed):
            await ws.recv()
