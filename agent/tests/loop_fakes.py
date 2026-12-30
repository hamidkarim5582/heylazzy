"""Fakes for agent-loop tests: a fake desktop that can be captured, a scripted brain and an
app that records what it is shown. No real screen, input or network."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any

from action_fakes import GEOMETRY, FakeDevice, FakeHooks, FakeLauncher, FakeScreen, desktop
from PIL import Image

from agent.actions.control import PauseReason
from agent.actions.executor import Executor
from agent.actions.runner import ActionRunner, Confirmation, RunState
from agent.actions.schema import ModelAction, model_action_adapter
from agent.logging.step_log import StepLog
from agent.loop import AgentLoop, Limits, Question, StepView, TaskSummary
from agent.models.base import AgentModel, Environment, ModelTurn, Observation, Usage
from agent.perception.capture import Capture
from agent.perception.screenshot import encode_screenshot
from agent.perception.ui_tree import DesktopWindows, walk_windows

ENVIRONMENT = Environment("A test computer.", ("notepad", "chrome"))
BLANK = encode_screenshot(
    Image.new("RGB", (GEOMETRY.monitor.width, GEOMETRY.monitor.height)),
    GEOMETRY.monitor,
    GEOMETRY.image_width,
)

Move = dict[str, Any] | None | Exception | Callable[[], Awaitable[None]]


class DesktopPerception:
    """Captures the front window of the fake desktop."""

    def __init__(self, screen: FakeScreen) -> None:
        self.screen = screen
        self.captures = 0
        self.ended = 0
        self.fail = False
        self.on_capture: Callable[[], None] = lambda: None

    async def capture(self) -> Capture:
        self.captures += 1
        self.on_capture()
        if self.fail:
            raise RuntimeError("private window title")
        window = self.screen.windows[self.screen.foreground()]
        tree = walk_windows(
            DesktopWindows(window.root, (), window.program, window.handle), GEOMETRY
        )
        return Capture(BLANK, tree, screenshot_ms=1, tree_ms=1, tree_tokens_estimate=1)

    def end_task(self) -> None:
        self.ended += 1


class FakeModel:
    """Plays a list of moves. An action dict may name its target: {"element": "File"}.

    A move can also be None (nothing usable), an exception to raise, or an async function to
    run while "thinking" (the next move follows in the same turn).
    """

    name = "fake"
    live = False

    def __init__(self, *moves: Move, cost: float = 0.01) -> None:
        self.moves = list(moves)
        self.cost = cost
        self.tasks: list[str] = []
        self.seen: list[Observation] = []
        self.closed = 0

    def start(self, task: str, environment: Environment) -> FakeModel:
        self.tasks.append(task)
        return self

    def max_cost(self, observation: Observation) -> float:
        return self.cost

    async def next(self, observation: Observation) -> ModelTurn:
        self.seen.append(observation)
        move = self.moves.pop(0) if len(self.moves) > 1 else self.moves[0]
        while callable(move):
            await move()
            move = self.moves.pop(0)
        if isinstance(move, Exception):
            raise move
        action = None if move is None else self._resolve(move, observation)
        return ModelTurn(action, "because", Usage(100, 10, 0, 0, self.cost))

    async def close(self) -> None:
        self.closed += 1

    @staticmethod
    def _resolve(raw: dict[str, Any], observation: Observation) -> ModelAction:
        target = raw.get("target")
        if isinstance(target, str):
            element = next(e.id for e in observation.elements if e.name == target)
            raw = {**raw, "target": {"element": element}}
        return model_action_adapter.validate_python(raw)


class TaskApp:
    """Plays the desktop app during a task."""

    def __init__(self) -> None:
        self.states: list[RunState] = []
        self.steps: list[StepView] = []
        self.confirmations: list[Confirmation] = []
        self.questions: list[Question] = []
        self.allow: bool | None = True  # None: the user does not react
        self.answers: list[str | None] = []

    async def state(self, state: RunState, index: int, reason: PauseReason | None) -> None:
        self.states.append(state)

    async def step(self, view: StepView) -> None:
        self.steps.append(view)

    async def confirm(self, request: Confirmation) -> bool:
        self.confirmations.append(request)
        while self.allow is None:  # noqa: ASYNC110
            await asyncio.sleep(0.005)
        return self.allow

    async def ask(self, question: Question) -> str | None:
        self.questions.append(question)
        while not self.answers:  # noqa: ASYNC110
            await asyncio.sleep(0.005)
        return self.answers.pop(0)

    @property
    def outcomes(self) -> list[str | None]:
        return [s.outcome for s in self.steps if s.phase == "finished"]


class LoopBench:
    def __init__(
        self,
        logs: Path,
        *,
        screen: FakeScreen | None = None,
        debug: bool = False,
        limits: Limits | None = None,
        hooks_fail: bool = False,
    ) -> None:
        self.screen = screen or desktop()
        self.device = FakeDevice(self.screen)
        self.launcher = FakeLauncher()
        self.hooks = FakeHooks(fail=hooks_fail)
        self.perception = DesktopPerception(self.screen)
        self.app = TaskApp()
        self.logs = logs
        executor = Executor(
            self.screen, self.device, self.launcher, character_delay_s=0, settle_s=0
        )
        self.runner = ActionRunner(executor, hooks=self.hooks, quiet_s=0, quiet_limit_s=0.2)
        self.loop = AgentLoop(
            self.runner,
            self.perception,
            ENVIRONMENT,
            limits or Limits(settle_s=0),
            lambda: StepLog(logs, debug=debug),
        )

    def start(self, model: AgentModel, task: str = "the task") -> asyncio.Task[TaskSummary]:
        return asyncio.create_task(self.loop.run(task, model, self.app))

    async def run(self, model: AgentModel, task: str = "the task") -> TaskSummary:
        return await asyncio.wait_for(self.start(model, task), 10)

    def log_text(self) -> str:
        return "".join(p.read_text(encoding="utf-8") for p in sorted(self.logs.glob("*.jsonl")))


async def until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(3):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.005)


def typed(events: Sequence[tuple[Any, ...]]) -> str:
    return "".join(e[1] for e in events if e[0] == "char")
