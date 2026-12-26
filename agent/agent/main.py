"""Entry point: starts the local WebSocket server the desktop app connects to.

Run with `python -m agent.main`. The server always binds to 127.0.0.1 (safety rule 6).
M1 handles only the handshake and ping; tasks arrive in later milestones.
"""

from __future__ import annotations

import asyncio
import logging

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from agent import __version__
from agent.config import APP_NAME, BIND_HOST, load_settings
from agent.protocol import (
    PROTOCOL_VERSION,
    ErrorMessage,
    Hello,
    HelloAck,
    Message,
    Ping,
    Pong,
    ProtocolError,
    dump_message,
    parse_message,
)

log = logging.getLogger("agent")


def respond(raw: str | bytes) -> Message | None:
    """Turn one incoming message into the reply to send back (or None for no reply)."""
    try:
        message = parse_message(raw)
    except ProtocolError as exc:
        return ErrorMessage(code="invalid_message", detail=str(exc))
    if isinstance(message, Hello):
        return _answer_hello(message)
    if isinstance(message, Ping):
        return Pong(id=message.id)
    return None


def _answer_hello(hello: Hello) -> Message:
    if hello.protocol_version != PROTOCOL_VERSION:
        return ErrorMessage(
            code="protocol_mismatch",
            detail=f"agent speaks v{PROTOCOL_VERSION}, client sent v{hello.protocol_version}",
        )
    log.info("client connected: %s", hello.client)
    return HelloAck(agent_version=__version__, protocol_version=PROTOCOL_VERSION)


async def handle_connection(connection: ServerConnection) -> None:
    try:
        async for raw in connection:
            reply = respond(raw)
            if reply is not None:
                await connection.send(dump_message(reply))
    except ConnectionClosed:
        pass
    log.info("client disconnected")


async def start_server(port: int) -> Server:
    """Start the server on 127.0.0.1. Port 0 picks a free port (used by tests)."""
    return await serve(handle_connection, BIND_HOST, port)


async def run(port: int) -> None:
    server = await start_server(port)
    log.info("%s agent listening on ws://%s:%d", APP_NAME, BIND_HOST, port)
    await server.serve_forever()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = load_settings()
    try:
        asyncio.run(run(settings.port))
    except KeyboardInterrupt:
        log.info("agent stopped")


if __name__ == "__main__":
    main()
