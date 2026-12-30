"""The agent loop: look -> decide -> safety check -> act -> verify, until the task is done.

One `runner.session` spans the whole task, so stop, pause and the input hooks work in every
part of it, also while the model is thinking. The loop itself never sends input: every
action goes through `ActionRunner.act`, which applies the policy and asks for approval.

Safety rule 4: the task is a parameter that is passed to the model once and never assigned
again. When a screen contains instructions aimed at the assistant, the words are withheld
and `suspicious` stays on for the rest of the task: every action that changes something then
needs approval.

A task ends when the model says `done`, on stop, after `max_steps`, after three failed steps
in a row, when the next model call could exceed the budget, or on an error.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Literal, Protocol

from agent.actions.control import Stopped
from agent.actions.runner import ActionRunner, Outcome, RunListener
from agent.actions.schema import AskUser, Done, ModelAction
from agent.actions.targets import ActionError, CaptureSnapshot
from agent.config import DEFAULT_BUDGET_USD
from agent.logging.step_log import StepLog
from agent.models.base import (
    ActionResult,
    AgentModel,
    Environment,
    ModelError,
    ModelSession,
    ModelTurn,
    Observation,
    ProblemCode,
    Usage,
)
from agent.perception.capture import Capture
from agent.safety.policy import Risk, Rule
from agent.safety.secrets_guard import (
    has_card_number,
    has_iban,
    has_labelled_secret,
    is_secret_field,
    is_short_code,
)
from agent.screen_text import SafeScreen, safe_screen

log = logging.getLogger("agent.loop")

MAX_STEPS = 25
MAX_FAILURES = 3
SETTLE_S = 0.5  # windows need a moment after an action (and after our own window hides)
CAPTURE_LIMIT_S = 20.0
MODEL_LIMIT_S = 200.0  # above the adapter's own time limit including its retries
ANSWER_LIMIT_S = 300.0

End = Literal["done", "stopped", "step_limit", "too_many_failures", "budget", "no_answer",
              "model_error", "capture_failed", "input_monitor_failed", "internal_error",
              "not_started"]  # fmt: skip
Phase = Literal["looking", "thinking", "acting", "finished"]


@dataclass(frozen=True)
class StepView:
    """One step as the app shows it: what the agent saw, decided and did."""

    step: int
    phase: Phase = "looking"
    program: str = ""
    window: str = field(default="", repr=False)
    elements: int = 0
    suspicious: bool = False  # this screen contains instructions aimed at the assistant
    action: ModelAction | None = None
    note: str = field(default="", repr=False)
    outcome: Outcome | Literal["invalid_action", "answered", "user_took_over"] | None = None
    risk: Risk | None = None
    rule: Rule | None = None
    verified: bool | None = None
    step_cost_usd: float = 0.0
    total_cost_usd: float = 0.0


@dataclass(frozen=True)
class Question:
    text: str = field(repr=False)
    secret: bool  # the user should enter it into the other program, not into HeyLazzy
    refused: bool = False  # the last answer looked like a secret and was thrown away


@dataclass(frozen=True)
class TaskSummary:
    end: End
    message: str = field(default="", repr=False)
    problem: ProblemCode | None = None
    steps: int = 0
    usage: Usage = field(default_factory=Usage)


class TaskListener(RunListener, Protocol):
    async def step(self, view: StepView) -> None: ...

    async def ask(self, question: Question) -> str | None:
        """The user's answer, or None if they closed the question."""
        ...


class CaptureSource(Protocol):
    async def capture(self) -> Capture: ...

    def end_task(self) -> None: ...


@dataclass(frozen=True)
class Limits:
    budget_usd: float = DEFAULT_BUDGET_USD
    max_steps: int = MAX_STEPS
    max_failures: int = MAX_FAILURES
    settle_s: float = SETTLE_S


class _Finished(Exception):
    def __init__(self, end: End, message: str = "") -> None:
        super().__init__(end)
        self.end: End = end
        self.message = message


@dataclass(frozen=True)
class _Screen:
    capture: Capture
    safe: SafeScreen
    snapshot: CaptureSnapshot

    def same_as(self, other: _Screen | None) -> bool:
        return (
            other is not None
            and self.safe.text == other.safe.text
            and self.capture.screenshot.png == other.capture.screenshot.png
        )


def _is_secret(answer: str, question: str) -> bool:
    """A password or code must not reach the model, even if the user types it by mistake."""
    return (
        has_labelled_secret(answer)
        or has_card_number(answer)
        or has_iban(answer)
        or (is_secret_field(question) and is_short_code(answer))
    )


class AgentLoop:
    def __init__(
        self,
        runner: ActionRunner,
        perception: CaptureSource,
        environment: Environment,
        limits: Limits,
        new_log: Callable[[], StepLog],
    ) -> None:
        self._runner = runner
        self._perception = perception
        self._environment = environment
        self._limits = limits
        self._new_log = new_log

    async def run(self, task: str, model: AgentModel, listener: TaskListener) -> TaskSummary:
        """Runs one task to its end. Never raises for anything that went wrong in it."""
        steps = self._new_log()
        steps.start(
            model=model.name,
            task=task,
            budget_usd=self._limits.budget_usd,
            max_steps=self._limits.max_steps,
        )
        job = _Task(self._runner, self._perception, self._limits, listener, steps)
        problem: ProblemCode | None = None
        end: End
        message = ""
        try:
            async with self._runner.session(listener):
                session = model.start(task, self._environment)
                try:
                    await job.work(session)
                finally:
                    await session.close()
            end = "internal_error"  # `work` only ends by raising
        except _Finished as finished:
            end, message = finished.end, finished.message
        except Stopped:
            end = "stopped"
        except ModelError as exc:
            end, problem = "model_error", exc.code
            job.spent += exc.usage or Usage()
        except ActionError:
            end = "input_monitor_failed"
        except Exception as exc:
            log.error("task failed: %s", type(exc).__name__)
            end = "internal_error"
        finally:
            self._perception.end_task()
        steps.end(end=end, problem=problem, steps=job.number, usage=job.spent)
        return TaskSummary(end, message, problem, job.number, job.spent)


class _Task:
    """The state of one task."""

    def __init__(
        self,
        runner: ActionRunner,
        perception: CaptureSource,
        limits: Limits,
        listener: TaskListener,
        steps: StepLog,
    ) -> None:
        self._runner = runner
        self._perception = perception
        self._limits = limits
        self._listener = listener
        self._log = steps
        self.number = 0
        self.spent = Usage()
        self._seen = 0  # user takeovers when the current screen was captured
        self._suspicious = False
        self._failures = 0
        self._result: ActionResult | None = None
        self._answer: str | None = None
        self._last: tuple[ModelAction, _Screen] | None = None
        self._end: _Finished | Stopped | None = None  # ends the task once the step is logged

    async def work(self, session: ModelSession) -> None:
        for number in range(1, self._limits.max_steps + 1):
            self.number = number
            await self._step(session)
            if self._failures >= self._limits.max_failures:
                raise _Finished("too_many_failures")
        raise _Finished("step_limit")

    async def _step(self, session: ModelSession) -> None:
        started = time.perf_counter()
        view = StepView(self.number, total_cost_usd=self.spent.cost_usd)
        await self._listener.step(view)
        screen = await self._look()
        self._suspicious = self._suspicious or screen.safe.suspicious
        view = replace(
            view,
            phase="thinking",
            program=screen.safe.program,
            window=screen.safe.window_title,
            elements=len(screen.safe.elements),
            suspicious=screen.safe.suspicious,
        )
        await self._listener.step(view)
        turn = await self._decide(session, screen)
        self.spent += turn.usage
        view = replace(
            view,
            phase="acting",
            action=turn.action,
            note=turn.note,
            step_cost_usd=turn.usage.cost_usd,
            total_cost_usd=self.spent.cost_usd,
        )
        await self._listener.step(view)
        try:
            view = await self._carry_out(turn.action, screen, view)
        finally:
            await self._finish_step(view, turn, screen, started)
        if self._end is not None:
            raise self._end

    async def _look(self) -> _Screen:
        """The screen now. Looks again if the user took over while it was being captured."""
        while True:
            screen = await self._capture()
            if self._runner.interruptions == self._seen:
                return screen

    async def _capture(self) -> _Screen:
        async def look() -> tuple[Capture, SafeScreen]:
            self._seen = self._runner.interruptions
            await asyncio.sleep(self._limits.settle_s)
            capture = await self._perception.capture()
            return capture, await asyncio.to_thread(safe_screen, capture.tree)

        try:
            capture, safe = await self._runner.wait(look, CAPTURE_LIMIT_S, self.number - 1)
        except Stopped:
            raise
        except Exception as exc:
            log.error("capture failed: %s", type(exc).__name__)
            raise _Finished("capture_failed") from exc
        return _Screen(capture, safe, CaptureSnapshot.of(self.number, capture))

    async def _decide(self, session: ModelSession, screen: _Screen) -> ModelTurn:
        shot = screen.capture.screenshot
        observation = Observation(
            screenshot_png=shot.png,
            image_size=(shot.geometry.image_width, shot.geometry.image_height),
            screen_text=screen.safe.text,
            elements=screen.safe.elements,
            program=screen.safe.program,
            window_title=screen.safe.window_title,
            result=self._result,
            answer=self._answer,
        )
        if self.spent.cost_usd + session.max_cost(observation) > self._limits.budget_usd:
            raise _Finished("budget")
        try:
            return await self._runner.wait(
                lambda: session.next(observation), MODEL_LIMIT_S, self.number - 1
            )
        except TimeoutError as exc:
            raise ModelError("offline") from exc

    # --- acting ---

    async def _carry_out(
        self, action: ModelAction | None, screen: _Screen, view: StepView
    ) -> StepView:
        self._answer = None
        if action is None:
            return self._judge(replace(view, outcome="invalid_action"), None, screen)
        if self._runner.interruptions != self._seen:
            # The screen the model looked at may be out of date: let it look again.
            self._result = ActionResult("user_took_over")
            return replace(view, outcome="user_took_over")
        if isinstance(action, Done):
            self._end = _Finished("done", action.message)
            return replace(view, outcome="done")
        if isinstance(action, AskUser):
            self._answer = await self._ask(action.question)
            self._failures, self._result = 0, ActionResult("answered")
            return replace(view, outcome="answered")
        outcome = await self._runner.act(
            action, screen.snapshot, self.number - 1, suspicious_screen=self._suspicious
        )
        view = replace(
            view,
            outcome=outcome.outcome,
            risk=outcome.risk,
            rule=outcome.rule,
            verified=outcome.verified,
        )
        if outcome.outcome == "stopped":
            self._end = Stopped()
            return view
        return self._judge(view, action, screen)

    def _judge(self, view: StepView, action: ModelAction | None, screen: _Screen) -> StepView:
        """Counts failures in a row. Repeating an action that changes nothing is one too."""
        result = ActionResult(str(view.outcome), view.verified)
        stuck = (
            action is not None
            and self._last is not None
            and self._last[0] == action
            and screen.same_as(self._last[1])
        )
        self._failures = 0 if result.ok and not stuck else self._failures + 1
        self._result = result
        self._last = None if action is None else (action, screen)
        return view

    async def _ask(self, question: str) -> str:
        secret = is_secret_field(question)
        refused = False
        while True:
            asked = self._listener.ask(Question(question, secret, refused))
            try:
                answer = await self._runner.ask(asked, ANSWER_LIMIT_S)
            except TimeoutError as exc:
                raise _Finished("no_answer") from exc
            if answer is None:
                raise _Finished("no_answer")
            if secret:
                return "I have entered it myself."  # whatever was typed is not passed on
            if not _is_secret(answer, question):
                return answer
            refused = True

    async def _finish_step(
        self, view: StepView, turn: ModelTurn, screen: _Screen, started: float
    ) -> None:
        await self._listener.step(replace(view, phase="finished"))
        action = view.action
        self._log.step(
            self.number,
            {
                "action": action.type if action is not None else None,
                "outcome": view.outcome,
                "risk": view.risk,
                "rule": view.rule,
                "verified": view.verified,
                "signals": screen.safe.signals,
                "elements": view.elements,
                "tree_status": screen.capture.tree.status,
                "capture_ms": round(max(screen.capture.screenshot_ms, screen.capture.tree_ms)),
                "step_ms": round((time.perf_counter() - started) * 1000),
            },
            turn.usage,
            content={
                "program": view.program,
                "window": view.window,
                "decision": action.model_dump() if action is not None else None,
                "note": view.note,
                "screen_text": screen.safe.text,
            },
            screenshot_png=screen.capture.screenshot.png,
        )
