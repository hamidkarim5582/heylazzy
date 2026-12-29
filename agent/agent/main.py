"""Entry point: starts the local WebSocket server the desktop app connects to.

Normally launched by the desktop app (`npm run dev`) with `--token-stdin`. For manual
debugging, see `agent/session.py` and the README.

Safety: the server binds to 127.0.0.1 only, and a connection must send `hello` with the
session token before anything else; otherwise it is refused and closed (safety rule 6).
"""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import sys
import threading
from collections.abc import Sequence
from typing import Protocol

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from agent import __version__
from agent.config import APP_NAME, BIND_HOST, Settings, load_settings
from agent.perception.browser import PageAccessibility
from agent.perception.capture import Capture, Perceiver
from agent.perception.dpi import enable_per_monitor_dpi_awareness
from agent.perception.ui_tree import TreeReader
from agent.protocol import (
    PROTOCOL_VERSION,
    CaptureRequest,
    CaptureResult,
    ErrorMessage,
    Geometry,
    Hello,
    HelloAck,
    Message,
    Ping,
    Pong,
    ProtocolError,
    dump_message,
    parse_message,
)
from agent.session import SessionToken, TokenError, resolve_token, tokens_match

log = logging.getLogger("agent")

HELLO_TIMEOUT_S = 5.0
MAX_INCOMING_BYTES = 64 * 1024
POLICY_VIOLATION = 1008


class CaptureSource(Protocol):
    async def capture(self) -> Capture: ...


def capture_result(request_id: int, capture: Capture) -> CaptureResult:
    g = capture.geometry
    return CaptureResult(
        id=request_id,
        screenshot_png_base64=base64.b64encode(capture.screenshot.png).decode("ascii"),
        geometry=Geometry(
            monitor_left=g.monitor.left,
            monitor_top=g.monitor.top,
            monitor_width=g.monitor.width,
            monitor_height=g.monitor.height,
            image_width=g.image_width,
            image_height=g.image_height,
            scale_x=g.scale_x,
            scale_y=g.scale_y,
        ),
        tree_text=capture.tree.text,
        tree_status=capture.tree.status,
        element_count=capture.tree.element_count,
        tree_tokens_estimate=capture.tree_tokens_estimate,
        screenshot_ms=round(capture.screenshot_ms, 1),
        tree_ms=round(capture.tree_ms, 1),
    )


class AgentServer:
    """Per-connection protocol handling. Requires the session token before anything else."""

    def __init__(self, token: str, perception: CaptureSource) -> None:
        self._token = token
        self._perception = perception

    async def handle(self, connection: ServerConnection) -> None:
        if not await self._authenticate(connection):
            return
        try:
            async for raw in connection:
                reply = await self._dispatch(raw)
                if reply is not None:
                    await connection.send(dump_message(reply))
        except ConnectionClosed:
            pass
        log.info("client disconnected")

    async def _refuse(self, connection: ServerConnection, reply: ErrorMessage) -> bool:
        log.warning("connection refused: %s", reply.code)
        try:
            await connection.send(dump_message(reply))
            await connection.close(POLICY_VIOLATION, reply.code)
        except ConnectionClosed:
            pass
        return False

    async def _authenticate(self, connection: ServerConnection) -> bool:
        try:
            raw = await asyncio.wait_for(connection.recv(), HELLO_TIMEOUT_S)
            hello = parse_message(raw)
        except (TimeoutError, ConnectionClosed):
            await connection.close(POLICY_VIOLATION, "unauthorized")
            return False
        except ProtocolError:
            return await self._refuse(connection, ErrorMessage(code="unauthorized"))
        if not isinstance(hello, Hello):
            return await self._refuse(connection, ErrorMessage(code="unauthorized"))
        if hello.protocol_version != PROTOCOL_VERSION:
            detail = f"agent speaks v{PROTOCOL_VERSION}, client sent v{hello.protocol_version}"
            return await self._refuse(
                connection, ErrorMessage(code="protocol_mismatch", detail=detail)
            )
        if not tokens_match(hello.token, self._token):
            return await self._refuse(connection, ErrorMessage(code="unauthorized"))
        await connection.send(
            dump_message(HelloAck(agent_version=__version__, protocol_version=PROTOCOL_VERSION))
        )
        log.info("client connected: %s", hello.client)
        return True

    async def _dispatch(self, raw: str | bytes) -> Message | None:
        try:
            message = parse_message(raw)
        except ProtocolError as exc:
            return ErrorMessage(code="invalid_message", detail=str(exc))
        if isinstance(message, Ping):
            return Pong(id=message.id)
        if isinstance(message, CaptureRequest):
            return await self._capture(message)
        return None

    async def _capture(self, request: CaptureRequest) -> Message:
        if request.delay_ms:
            await asyncio.sleep(request.delay_ms / 1000)
        try:
            capture = await self._perception.capture()
        except Exception as exc:
            log.exception("capture failed")
            return ErrorMessage(code="capture_failed", detail=type(exc).__name__, id=request.id)
        return capture_result(request.id, capture)


async def start_server(port: int, agent_server: AgentServer) -> Server:
    """Start the server on 127.0.0.1. Port 0 picks a free port (used by tests)."""
    return await serve(agent_server.handle, BIND_HOST, port, max_size=MAX_INCOMING_BYTES)


def _watch_parent(stop: asyncio.Event) -> None:
    """Stop when the desktop app closes our stdin (it quit or crashed)."""
    loop = asyncio.get_running_loop()

    def wait_for_eof() -> None:
        sys.stdin.read()
        loop.call_soon_threadsafe(stop.set)

    threading.Thread(target=wait_for_eof, name="parent-watch", daemon=True).start()


async def run(settings: Settings, token: SessionToken) -> None:
    perceiver = Perceiver(
        max_side=settings.screenshot_max_side,
        tree_reader=TreeReader(
            settings.ui_tree_timeout_ms / 1000,
            include_other_windows=settings.ui_tree_include_other_windows,
        ),
        page_accessibility=PageAccessibility(enabled=settings.browser_page_accessibility),
    )
    stop = asyncio.Event()
    if token.source == "stdin":
        _watch_parent(stop)
    else:
        log.warning("manual mode: using %s (development only)", "HEYLAZZY_DEV_TOKEN")
    async with await start_server(settings.port, AgentServer(token.value, perceiver)):
        log.info("%s agent listening on ws://%s:%d", APP_NAME, BIND_HOST, settings.port)
        await stop.wait()
    log.info("desktop app closed the connection pipe; agent stopped")


def main(argv: Sequence[str] | None = None) -> None:
    dpi_aware = enable_per_monitor_dpi_awareness()  # before anything imports uiautomation
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not dpi_aware:
        log.warning("could not enable per-monitor DPI awareness; coordinates may be off")
    try:
        token = resolve_token(sys.argv[1:] if argv is None else argv, sys.stdin, os.environ)
    except TokenError as exc:
        log.error("%s", exc)
        sys.exit(2)
    settings = load_settings()
    try:
        asyncio.run(run(settings, token))
    except KeyboardInterrupt:
        log.info("agent stopped")
    except OSError as exc:
        log.error("could not start the server on port %d: %s", settings.port, exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
