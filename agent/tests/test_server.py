"""Tests for the local WebSocket server in `agent.main` (loopback + session token)."""

import asyncio
import base64
import json
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import TypeVar

import pytest
from action_fakes import APP_PID, GEOMETRY, NOTEPAD, FakeDevice, FakeHooks, FakeLauncher, desktop
from PIL import Image
from websockets.asyncio.client import ClientConnection, connect
from websockets.asyncio.server import Server
from websockets.exceptions import ConnectionClosed

import agent.main as agent_main
from agent.actions.executor import Executor
from agent.actions.runner import ActionRunner
from agent.actions.schema import Action, PressKey, Wait
from agent.config import BIND_HOST, ModelName, Settings
from agent.live_account import LiveAccountGate
from agent.logging.step_log import StepLog
from agent.loop import AgentLoop, Limits
from agent.main import SCRIPTS_FOLDER, AgentServer, start_server
from agent.perception.capture import Capture
from agent.perception.geometry import Monitor
from agent.perception.screenshot import encode_screenshot
from agent.perception.ui_tree import TreeResult
from agent.platform_windows import ENVIRONMENT, SCRIPT_RULES
from agent.protocol import (
    PROTOCOL_VERSION,
    AccountConfirmed,
    CaptureRequest,
    CaptureResult,
    ConfirmAccount,
    ConfirmRequest,
    ConfirmResponse,
    ErrorMessage,
    Hello,
    HelloAck,
    Ping,
    Pong,
    RunRequest,
    RunResult,
    RunStateChanged,
    Stop,
    StoppedMessage,
    TaskRequest,
    TaskResult,
    TaskStep,
    dump_message,
    parse_message,
)
from agent.tasks import TaskService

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

    def end_task(self) -> None:
        return None


def make_server(
    perception: FakePerception, folder: Path, model: ModelName = "scripted"
) -> AgentServer:
    screen = desktop()
    device = FakeDevice(screen)
    executor = Executor(screen, device, FakeLauncher(), character_delay_s=0, settle_s=0)
    runner = ActionRunner(executor, hooks=FakeHooks(), quiet_s=0)
    loop = AgentLoop(
        runner, perception, ENVIRONMENT, Limits(settle_s=0), lambda: StepLog(folder, debug=False)
    )
    settings = Settings(port=1, agent_model=model, debug_logging=False)
    gate = LiveAccountGate(folder, "lazzytest")
    tasks = TaskService(settings, loop, gate, SCRIPTS_FOLDER, SCRIPT_RULES)
    server = AgentServer(TOKEN, perception, runner, executor, tasks, budget_usd=0.5)
    server.test_device = device  # type: ignore[attr-defined]
    return server


@pytest.fixture
def perception() -> FakePerception:
    return FakePerception()


@pytest.fixture
async def server(perception: FakePerception, tmp_path: Path) -> AsyncIterator[Server]:
    srv = await start_server(port=0, agent_server=make_server(perception, tmp_path))
    yield srv
    srv.close()
    await srv.wait_closed()


def _url(server: Server) -> str:
    port = next(iter(server.sockets)).getsockname()[1]
    return f"ws://127.0.0.1:{port}"


def _hello(token: str = TOKEN, version: int = PROTOCOL_VERSION) -> str:
    return dump_message(
        Hello(client="test", protocol_version=version, token=token, app_pid=APP_PID)
    )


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
        json.dumps(
            {"type": "hello", "client": "x", "protocol_version": PROTOCOL_VERSION, "app_pid": 1}
        ),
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


async def test_capture_failure_is_reported_with_request_id(tmp_path: Path) -> None:
    failing = make_server(FakePerception(fail=True), tmp_path)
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


# --- running actions over the connection ---

F2 = PressKey(key="f2")  # always needs approval
M = TypeVar("M")


class ActionServer:
    """A server whose captures show the fake Notepad."""

    def __init__(self, folder: Path) -> None:
        self.agent = make_server(self, folder)  # type: ignore[arg-type]
        self.device: FakeDevice = self.agent.test_device  # type: ignore[attr-defined]

    async def capture(self) -> Capture:
        elements = self.device.screen.snapshot(NOTEPAD).elements
        image = Image.new("RGB", (GEOMETRY.monitor.width, GEOMETRY.monitor.height))
        shot = encode_screenshot(image, GEOMETRY.monitor, GEOMETRY.image_width)
        text = "\n".join(["# tree"] + [f"[{e.id}] {e.role}" for e in elements])
        tree = TreeResult(text, len(elements), "complete", elements=elements, window=NOTEPAD,
                          program="notepad.exe")  # fmt: skip
        return Capture(shot, tree, screenshot_ms=1, tree_ms=1, tree_tokens_estimate=1)

    def end_task(self) -> None:
        return None


@pytest.fixture
async def actions(tmp_path: Path) -> AsyncIterator[tuple[ActionServer, Server]]:
    fake = ActionServer(tmp_path)
    srv = await start_server(port=0, agent_server=fake.agent)
    yield fake, srv
    srv.close()
    await srv.wait_closed()


async def _next(ws: ClientConnection, kind: type[M]) -> M:
    async with asyncio.timeout(3):
        while True:
            message = parse_message(await ws.recv())
            if isinstance(message, kind):
                return message
            assert isinstance(message, RunStateChanged), message


async def _captured(ws: ClientConnection) -> CaptureResult:
    await _authed(ws)
    await ws.send(dump_message(CaptureRequest(id=1)))
    return await _next(ws, CaptureResult)


async def _run(ws: ClientConnection, capture_id: int | None, *actions: Action) -> None:
    await ws.send(dump_message(RunRequest(id=2, capture_id=capture_id, actions=actions)))


async def test_capture_lists_elements_for_the_picker(
    actions: tuple[ActionServer, Server],
) -> None:
    async with connect(_url(actions[1]), max_size=None) as ws:
        capture = await _captured(ws)
    editor = next(e for e in capture.elements if e.role == "Document")
    assert (editor.name, editor.box) == ("Text Editor", (0, 30, 500, 390))


@pytest.mark.parametrize(("allow", "outcome"), [(True, "done"), (False, "denied")])
async def test_confirmation_over_the_connection(
    actions: tuple[ActionServer, Server], allow: bool, outcome: str
) -> None:
    fake, srv = actions
    async with connect(_url(srv), max_size=None) as ws:
        capture = await _captured(ws)
        await _run(ws, capture.capture_id, F2)
        question = await _next(ws, ConfirmRequest)
        await ws.send(dump_message(ConfirmResponse(id=question.id + 1, allow=True)))  # not ours
        await ws.send(dump_message(Ping(id=9)))
        assert await _next(ws, Pong) == Pong(id=9)
        assert fake.device.events == []
        await ws.send(dump_message(ConfirmResponse(id=question.id, allow=allow)))
        result = await _next(ws, RunResult)
    assert [r.outcome for r in result.reports] == [outcome]
    assert fake.device.events == ([("keys", "f2")] if allow else [])


async def test_stop_is_answered_quickly_while_an_action_runs(
    actions: tuple[ActionServer, Server],
) -> None:
    async with connect(_url(actions[1]), max_size=None) as ws:
        await _authed(ws)
        await _run(ws, None, Wait(seconds=10))
        await _next(ws, RunStateChanged)
        started = time.perf_counter()
        await ws.send(dump_message(Stop(id=7)))
        replies = {type(r).__name__: r for r in [await _next(ws, object) for _ in range(3)]}
        assert time.perf_counter() - started < 0.5
    assert replies["StoppedMessage"] == StoppedMessage(id=7, was_running=True)
    result = replies["RunResult"]
    assert isinstance(result, RunResult) and result.reports[0].outcome == "stopped"


async def test_stop_sent_right_behind_the_run_is_not_lost(
    actions: tuple[ActionServer, Server],
) -> None:
    async with connect(_url(actions[1]), max_size=None) as ws:
        await _authed(ws)
        await _run(ws, None, Wait(seconds=10))
        await ws.send(dump_message(Stop(id=7)))
        result = await _next_of(ws, RunResult)
    assert result.reports[0].outcome == "stopped"


async def _next_of(ws: ClientConnection, kind: type[M]) -> M:
    """The next message of this kind, skipping all others."""
    async with asyncio.timeout(3):
        while True:
            message = parse_message(await ws.recv())
            if isinstance(message, kind):
                return message


async def test_stop_without_a_run_is_answered(server: Server) -> None:
    async with connect(_url(server)) as ws:
        await _authed(ws)
        await ws.send(dump_message(Stop(id=3)))
        assert await _next(ws, StoppedMessage) == StoppedMessage(id=3, was_running=False)


async def test_disconnect_while_confirming_runs_nothing(
    actions: tuple[ActionServer, Server],
) -> None:
    fake, srv = actions
    async with connect(_url(srv), max_size=None) as ws:
        capture = await _captured(ws)
        await _run(ws, capture.capture_id, F2)
        await _next(ws, ConfirmRequest)
    async with asyncio.timeout(3):
        while fake.agent._runner.active:  # noqa: ASYNC110
            await asyncio.sleep(0.01)
    assert fake.device.events == []


async def test_only_the_latest_capture_can_be_used(
    actions: tuple[ActionServer, Server],
) -> None:
    fake, srv = actions
    async with connect(_url(srv), max_size=None) as ws:
        old = await _captured(ws)
        await ws.send(dump_message(CaptureRequest(id=2)))
        await _next(ws, CaptureResult)
        await _run(ws, old.capture_id, F2, F2)
        result = await _next(ws, RunResult)
    assert [r.outcome for r in result.reports] == ["stale_capture", "not_run"]
    assert fake.device.events == []


async def test_a_second_run_or_capture_is_refused_while_one_is_active(
    actions: tuple[ActionServer, Server],
) -> None:
    async with connect(_url(actions[1]), max_size=None) as ws:
        await _authed(ws)
        await _run(ws, None, Wait(seconds=10))
        await _next(ws, RunStateChanged)
        for message in (RunRequest(id=5, actions=(F2,)), CaptureRequest(id=5)):
            await ws.send(dump_message(message))
            assert await _next(ws, ErrorMessage) == ErrorMessage(code="busy", id=5)


# --- tasks over the connection ---


async def test_a_scripted_task_from_request_to_result(
    actions: tuple[ActionServer, Server],
) -> None:
    async with connect(_url(actions[1]), max_size=None) as ws:
        await ws.send(_hello())
        ack = await _next(ws, HelloAck)
        assert (ack.model.name, ack.model.live, ack.model.problem) == ("scripted", False, None)
        assert "notepad-hello" in [script.id for script in ack.model.scripts]
        await ws.send(dump_message(TaskRequest(id=4, script="notepad-hello")))
        question = await _next_of(ws, ConfirmRequest)
        await ws.send(dump_message(TaskRequest(id=5, script="notepad-hello")))
        refused = await _next_of(ws, TaskResult)
        assert (refused.id, refused.end, refused.problem) == (5, "not_started", "busy")
        await ws.send(dump_message(ConfirmResponse(id=question.id, allow=False)))
        step = await _next_of(ws, TaskStep)
        assert (step.phase, step.outcome) == ("finished", "denied")
        result = await _next_of(ws, TaskResult)
    assert (result.id, result.end, result.steps) == (4, "done", 4)
    assert result.tokens > 0 and result.cost_usd > 0


async def test_stop_right_behind_a_task_is_not_lost(
    actions: tuple[ActionServer, Server],
) -> None:
    async with connect(_url(actions[1]), max_size=None) as ws:
        await _authed(ws)
        await ws.send(dump_message(TaskRequest(id=4, script="notepad-hello")))
        await ws.send(dump_message(Stop(id=7)))
        assert (await _next_of(ws, TaskResult)).end == "stopped"
    assert actions[0].device.events == []


async def test_disconnect_ends_a_task(actions: tuple[ActionServer, Server]) -> None:
    fake, srv = actions
    async with connect(_url(srv), max_size=None) as ws:
        await _authed(ws)
        await ws.send(dump_message(TaskRequest(id=4, script="notepad-hello")))
        await _next_of(ws, ConfirmRequest)
        typed = fake.device.typed
    async with asyncio.timeout(3):
        while fake.agent._runner.active:  # noqa: ASYNC110
            await asyncio.sleep(0.01)
    assert fake.device.typed == typed


async def test_without_a_key_the_app_is_told_and_nothing_starts(tmp_path: Path) -> None:
    agent = make_server(FakePerception(), tmp_path, "claude")
    srv = await start_server(port=0, agent_server=agent)
    try:
        async with connect(_url(srv)) as ws:
            await ws.send(_hello())
            model = (await _next(ws, HelloAck)).model
            assert (model.live, model.problem) == (True, "missing_api_key")
            await ws.send(dump_message(TaskRequest(id=1, task="write a note")))
            result = await _next(ws, TaskResult)
            assert (result.end, result.problem) == ("not_started", "missing_api_key")
            for account, ok in (("someone", False), ("lazzytest", True)):
                await ws.send(dump_message(ConfirmAccount(id=2, account=account)))
                assert (await _next(ws, AccountConfirmed)).ok is ok
    finally:
        srv.close()
        await srv.wait_closed()
