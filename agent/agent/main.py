"""Entry point: starts the local WebSocket server the desktop app connects to.

Normally launched by the desktop app (`npm run dev`) with `--token-stdin`. For manual
debugging, see `agent/session.py` and the README.

Safety: the server binds to 127.0.0.1 only, and a connection must send `hello` with the
session token before anything else; otherwise it is refused and closed (safety rule 6).
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import logging
import os
import sys
import threading
from collections.abc import Coroutine, Sequence
from typing import Any

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from agent import __version__
from agent.actions.apps import WindowsLauncher
from agent.actions.control import PauseReason
from agent.actions.executor import Executor
from agent.actions.input import WindowsInput
from agent.actions.runner import ActionOutcome, ActionRunner, Confirmation, RunState, clean_name
from agent.actions.screen import WindowsScreen
from agent.actions.targets import CaptureSnapshot
from agent.config import APP_NAME, BIND_HOST, REPO_ROOT, Settings, data_dir, load_settings
from agent.live_account import LiveAccountGate
from agent.logging.step_log import StepLog
from agent.loop import MAX_STEPS, AgentLoop, CaptureSource, Limits, Question, StepView
from agent.models.base import ModelError
from agent.perception.browser import PageAccessibility
from agent.perception.capture import Capture, Perceiver
from agent.perception.dpi import enable_per_monitor_dpi_awareness
from agent.perception.ui_tree import TreeReader
from agent.platform_windows import ENVIRONMENT, SCRIPT_RULES
from agent.protocol import (
    PROTOCOL_VERSION,
    AccountConfirmed,
    ActionReport,
    CapturedElement,
    CaptureRequest,
    CaptureResult,
    ConfirmAccount,
    ConfirmRequest,
    ConfirmResponse,
    ErrorMessage,
    Geometry,
    Hello,
    HelloAck,
    Message,
    ModelInfo,
    Pause,
    Ping,
    Pong,
    ProtocolError,
    Resume,
    RunRequest,
    RunResult,
    RunStateChanged,
    ScriptInfo,
    Stop,
    StoppedMessage,
    TaskRequest,
    TaskResult,
    TaskStep,
    UserAnswer,
    UserQuestion,
    dump_message,
    parse_message,
)
from agent.session import SessionToken, TokenError, resolve_token, tokens_match
from agent.tasks import TaskService

log = logging.getLogger("agent")

HELLO_TIMEOUT_S = 5.0
MAX_INCOMING_BYTES = 256 * 1024
POLICY_VIOLATION = 1008
SCRIPTS_FOLDER = REPO_ROOT / "agent" / "scripts"


def capture_result(request_id: int, capture_id: int, capture: Capture) -> CaptureResult:
    g = capture.geometry
    return CaptureResult(
        id=request_id,
        capture_id=capture_id,
        elements=tuple(
            CapturedElement(id=e.id, role=e.role, name=e.name, box=e.box)
            for e in capture.tree.elements
        ),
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


class Client:
    """One authenticated connection: sends messages and carries confirmations back."""

    def __init__(self, connection: ServerConnection) -> None:
        self._connection = connection
        self._total = 0
        self._next_confirm_id = 1
        self._open: tuple[int, asyncio.Future[bool]] | None = None
        self._question: tuple[int, asyncio.Future[str | None]] | None = None
        self.tasks: set[asyncio.Task[None]] = set()
        self.runs = False  # this connection started the active run

    async def send(self, message: Message) -> None:
        with contextlib.suppress(ConnectionClosed):
            await self._connection.send(dump_message(message))

    def start(self, work: Coroutine[Any, Any, None]) -> None:
        """Run beside the receive loop, so `stop` is always read at once."""
        task = asyncio.create_task(work)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    def begin_run(self, total: int) -> None:
        self._total = total

    # --- RunListener ---

    async def state(self, state: RunState, index: int, reason: PauseReason | None) -> None:
        await self.send(RunStateChanged(state=state, index=index, total=self._total, reason=reason))

    async def confirm(self, request: Confirmation) -> bool:
        confirm_id = self._next_confirm_id
        self._next_confirm_id += 1
        answer: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._open = (confirm_id, answer)
        try:
            await self.send(
                ConfirmRequest(
                    id=confirm_id,
                    action=request.action,
                    rule=request.rule,
                    role=request.role,
                    name=request.name,
                    program=request.program,
                    timeout_s=request.timeout_s,
                )
            )
            return await answer
        finally:
            self._open = None

    def answer(self, response: ConfirmResponse) -> None:
        """Only the answer to the open question counts; late or repeated ones do nothing."""
        if self._open is None:
            return
        confirm_id, answer = self._open
        if response.id == confirm_id and not answer.done():
            answer.set_result(response.allow)

    # --- TaskListener ---

    async def step(self, view: StepView) -> None:
        await self.send(
            TaskStep(
                step=view.step,
                phase=view.phase,
                program=clean_name(view.program),
                window=clean_name(view.window),
                elements=view.elements,
                suspicious=view.suspicious,
                action=view.action,
                note=clean_name(view.note, 300),
                outcome=view.outcome,
                risk=view.risk,
                rule=view.rule,
                verified=view.verified,
                step_cost_usd=view.step_cost_usd,
                total_cost_usd=view.total_cost_usd,
            )
        )

    async def ask(self, question: Question) -> str | None:
        question_id = self._next_confirm_id
        self._next_confirm_id += 1
        answer: asyncio.Future[str | None] = asyncio.get_running_loop().create_future()
        self._question = (question_id, answer)
        try:
            await self.send(
                UserQuestion(
                    id=question_id,
                    question=question.text,
                    secret=question.secret,
                    refused=question.refused,
                )
            )
            return await answer
        finally:
            self._question = None

    def answer_question(self, response: UserAnswer) -> None:
        if self._question is None:
            return
        question_id, answer = self._question
        if response.id == question_id and not answer.done():
            text = (response.text or "").strip()
            answer.set_result(None if response.text is None else text or "(no text)")


def _report(outcome: ActionOutcome) -> ActionReport:
    return ActionReport(
        action_type=outcome.action_type,
        outcome=outcome.outcome,
        risk=outcome.risk,
        rule=outcome.rule,
        verified=outcome.verified,
        ms=outcome.ms,
    )


class AgentServer:
    """Per-connection protocol handling. Requires the session token before anything else."""

    def __init__(
        self,
        token: str,
        perception: CaptureSource,
        runner: ActionRunner,
        executor: Executor,
        tasks: TaskService,
        *,
        budget_usd: float,
    ) -> None:
        self._tasks = tasks
        self._budget_usd = budget_usd
        self._token = token
        self._perception = perception
        self._runner = runner
        self._executor = executor
        self._capture_id = 0
        self._snapshot: CaptureSnapshot | None = None  # the latest capture only

    async def handle(self, connection: ServerConnection) -> None:
        if not await self._authenticate(connection):
            return
        client = Client(connection)
        try:
            async for raw in connection:
                await self._dispatch(client, raw)
        except ConnectionClosed:
            pass
        finally:
            if client.runs:
                await self._runner.stop()  # nobody is left to approve or stop it
            for task in list(client.tasks):
                task.cancel()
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
            dump_message(
                HelloAck(
                    agent_version=__version__,
                    protocol_version=PROTOCOL_VERSION,
                    model=self._model_info(),
                )
            )
        )
        self._executor.app_pid = hello.app_pid
        log.info("client connected: %s", hello.client)
        return True

    def _model_info(self) -> ModelInfo:
        status = self._tasks.status()
        return ModelInfo(
            name=status.name,
            live=status.live,
            problem=status.problem,
            account=status.account,
            account_confirmed=status.account_confirmed,
            budget_usd=self._budget_usd,
            max_steps=MAX_STEPS,
            scripts=tuple(
                ScriptInfo(id=key, title=script.title, task=script.task)
                for key, script in self._tasks.scripts().items()
            ),
        )

    async def _dispatch(self, client: Client, raw: str | bytes) -> None:
        try:
            message = parse_message(raw)
        except ProtocolError as exc:
            await client.send(ErrorMessage(code="invalid_message", detail=str(exc)))
            return
        if isinstance(message, Stop):
            was_running = await self._runner.stop()
            await client.send(StoppedMessage(id=message.id, was_running=was_running))
        elif isinstance(message, ConfirmResponse):
            client.answer(message)
        elif isinstance(message, Pause):
            self._runner.pause()
        elif isinstance(message, Resume):
            client.start(self._runner.resume())
        elif isinstance(message, Ping):
            await client.send(Pong(id=message.id))
        elif isinstance(message, CaptureRequest):
            client.start(self._capture(client, message))
        elif isinstance(message, RunRequest):
            await self._start_run(client, message)
        elif isinstance(message, TaskRequest):
            await self._start_task(client, message)
        elif isinstance(message, UserAnswer):
            client.answer_question(message)
        elif isinstance(message, ConfirmAccount):
            confirmed = self._tasks.confirm_account(message.account)
            await client.send(AccountConfirmed(id=message.id, ok=confirmed))

    async def _start_run(self, client: Client, request: RunRequest) -> None:
        if self._runner.active or client.runs:
            await client.send(ErrorMessage(code="busy", id=request.id))
            return
        client.runs = True
        client.begin_run(len(request.actions))
        client.start(self._run(client, request))
        await asyncio.sleep(0)  # let it begin, so a `stop` right behind it is not lost

    async def _start_task(self, client: Client, request: TaskRequest) -> None:
        if self._runner.active or client.runs:
            await client.send(TaskResult(id=request.id, end="not_started", problem="busy"))
            return
        client.runs = True
        client.begin_run(MAX_STEPS)
        client.start(self._run_task(client, request))
        await asyncio.sleep(0)  # let it begin, so a `stop` right behind it is not lost

    async def _run_task(self, client: Client, request: TaskRequest) -> None:
        try:
            task, model = self._tasks.prepare(request.task, request.script)
            summary = await self._tasks.run(task, model, client)
            result = TaskResult(
                id=request.id,
                end=summary.end,
                problem=summary.problem,
                message=summary.message,
                steps=summary.steps,
                tokens=summary.usage.total_tokens,
                cost_usd=summary.usage.cost_usd,
            )
        except ModelError as exc:
            result = TaskResult(id=request.id, end="not_started", problem=exc.code)
        except Exception as exc:
            log.error("task failed: %s", type(exc).__name__)
            result = TaskResult(id=request.id, end="internal_error")
        finally:
            client.runs = False
        await client.send(result)

    async def _run(self, client: Client, request: RunRequest) -> None:
        try:
            snapshot = self._snapshot
            if request.capture_id is None:
                snapshot = None
            elif snapshot is None or snapshot.capture_id != request.capture_id:
                await client.send(self._stale(request))
                return
            outcomes = await self._runner.run(request.actions, snapshot, client)
            await client.send(RunResult(id=request.id, reports=tuple(_report(o) for o in outcomes)))
        except Exception as exc:
            log.error("run failed: %s", type(exc).__name__)
            await client.send(ErrorMessage(code="internal_error", id=request.id))
        finally:
            client.runs = False

    @staticmethod
    def _stale(request: RunRequest) -> RunResult:
        first, *rest = request.actions
        reports = [ActionReport(action_type=first.type, outcome="stale_capture")]
        reports += [ActionReport(action_type=a.type, outcome="not_run") for a in rest]
        return RunResult(id=request.id, reports=tuple(reports))

    async def _capture(self, client: Client, request: CaptureRequest) -> None:
        if request.delay_ms:
            await asyncio.sleep(request.delay_ms / 1000)
        if self._runner.active:
            await client.send(ErrorMessage(code="busy", id=request.id))
            return
        try:
            capture = await self._perception.capture()
        except Exception as exc:
            log.exception("capture failed")
            await client.send(
                ErrorMessage(code="capture_failed", detail=type(exc).__name__, id=request.id)
            )
            return
        self._capture_id += 1
        self._snapshot = CaptureSnapshot.of(self._capture_id, capture)
        await client.send(capture_result(request.id, self._capture_id, capture))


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
    executor = Executor(WindowsScreen(), WindowsInput(), WindowsLauncher(settings.browser_profiles))
    runner = ActionRunner(executor)
    folder = data_dir()
    loop = AgentLoop(
        runner,
        perceiver,
        ENVIRONMENT,
        Limits(budget_usd=settings.task_budget_usd),
        lambda: StepLog(folder / "logs", debug=settings.debug_logging),
    )
    tasks = TaskService(settings, loop, LiveAccountGate(folder), SCRIPTS_FOLDER, SCRIPT_RULES)
    threading.Thread(target=tasks.warm_up, name="warm-up", daemon=True).start()
    server = AgentServer(
        token.value, perceiver, runner, executor, tasks, budget_usd=settings.task_budget_usd
    )
    async with await start_server(settings.port, server):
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
