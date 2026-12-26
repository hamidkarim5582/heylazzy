"""Tests for the local WebSocket server in `agent.main`."""

from collections.abc import AsyncIterator

import pytest
from websockets.asyncio.client import connect
from websockets.asyncio.server import Server

from agent.config import BIND_HOST
from agent.main import start_server
from agent.protocol import (
    PROTOCOL_VERSION,
    ErrorMessage,
    Hello,
    HelloAck,
    Ping,
    Pong,
    dump_message,
    parse_message,
)


@pytest.fixture
async def server() -> AsyncIterator[Server]:
    srv = await start_server(port=0)
    yield srv
    srv.close()
    await srv.wait_closed()


def _url(server: Server) -> str:
    port = next(iter(server.sockets)).getsockname()[1]
    return f"ws://127.0.0.1:{port}"


def test_bind_host_is_loopback() -> None:
    assert BIND_HOST == "127.0.0.1"


async def test_server_listens_on_loopback_only(server: Server) -> None:
    hosts = {sock.getsockname()[0] for sock in server.sockets}
    assert hosts == {"127.0.0.1"}


async def test_hello_gets_ack(server: Server) -> None:
    async with connect(_url(server)) as ws:
        await ws.send(dump_message(Hello(client="test", protocol_version=PROTOCOL_VERSION)))
        reply = parse_message(await ws.recv())
    assert isinstance(reply, HelloAck)
    assert reply.protocol_version == PROTOCOL_VERSION


async def test_wrong_protocol_version_is_rejected(server: Server) -> None:
    async with connect(_url(server)) as ws:
        await ws.send(dump_message(Hello(client="test", protocol_version=PROTOCOL_VERSION + 1)))
        reply = parse_message(await ws.recv())
    assert isinstance(reply, ErrorMessage)
    assert reply.code == "protocol_mismatch"


async def test_ping_gets_pong(server: Server) -> None:
    async with connect(_url(server)) as ws:
        await ws.send(dump_message(Ping(id=7)))
        reply = parse_message(await ws.recv())
    assert reply == Pong(id=7)


async def test_garbage_gets_error_and_connection_stays_open(server: Server) -> None:
    async with connect(_url(server)) as ws:
        await ws.send("not json")
        first = parse_message(await ws.recv())
        await ws.send(dump_message(Ping(id=1)))
        second = parse_message(await ws.recv())
    assert isinstance(first, ErrorMessage)
    assert first.code == "invalid_message"
    assert second == Pong(id=1)
