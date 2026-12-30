"""Runs actions: classify -> confirm -> act, with stop and pause at every point.

A run is a `session`: the input hooks and the stop flag live as long as it does. The agent
loop opens one session per task and calls `act` for each step and `wait` for everything
else it waits for (a capture, the model), so stop and pause work there too. The debug panel
uses `run`, a session for a fixed list that ends at the first action that is not done.
One session at a time.

- Stop ends every waiting state at once. A worker thread stuck inside another app is given
  up; it can never send input afterwards (`control.Phase`).
- User input pauses the run; only an explicit resume continues it.
- The user's own mouse and keyboard are ignored while the confirmation is open, and until
  they have been still for a moment afterwards (the hand is still moving after "Allow").

Only action types and result codes are logged: never typed text, names or titles.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import logging
import re
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol, TypeVar

from agent.actions.control import PauseReason, Phase, RunControl, Stopped
from agent.actions.executor import Executor, Inspection, RunFacts
from agent.actions.schema import Action, TypeText, Wait
from agent.actions.targets import ActionError, CaptureSnapshot, FailureCode
from agent.actions.user_input import HookError, HookThread, InputFilter, InputHooks
from agent.safety.policy import Risk, Rule

log = logging.getLogger("agent.runner")

CONFIRM_TIMEOUT_S = 60.0
QUIET_S = 0.4
QUIET_LIMIT_S = 3.0
ACTION_LIMIT_S = 6.0
LIMIT_PER_CHARACTER_S = 0.05
RECENT_TEXT_S = 120.0
RECENT_TEXT_CHARS = 40
TICK_S = 0.05

Outcome = Literal["done", "unconfirmed", "denied", "confirm_timeout", "blocked", "stopped",
                  "not_run"] | FailureCode  # fmt: skip
RunState = Literal["running", "confirming", "asking", "paused", "idle"]
T = TypeVar("T")


@dataclass(frozen=True)
class ActionOutcome:
    action_type: str
    outcome: Outcome
    risk: Risk | None = None
    rule: Rule | None = None
    verified: bool | None = None
    ms: float = 0.0


@dataclass(frozen=True)
class Confirmation:
    """What the dialog shows. Screen names are cleaned; the app builds the sentence."""

    action: Action
    rule: Rule
    role: str
    name: str
    program: str
    timeout_s: float


class RunListener(Protocol):
    async def state(self, state: RunState, index: int, reason: PauseReason | None) -> None: ...

    async def confirm(self, request: Confirmation) -> bool:
        """Ask the user. Cancelled when the time is up or the run is stopped."""
        ...


_SPOOFING = re.compile("[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]")


def clean_name(text: str, limit: int = 60) -> str:
    """A screen name safe to show in the dialog: one line, no hidden or direction characters
    that could make it read as something else."""
    flat = " ".join(_SPOOFING.sub(" ", text).split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def _time_limit(action: Action) -> float:
    if isinstance(action, TypeText):
        return ACTION_LIMIT_S + LIMIT_PER_CHARACTER_S * len(action.text)
    return ACTION_LIMIT_S + (action.seconds if isinstance(action, Wait) else 0)


class ActionRunner:
    def __init__(
        self,
        executor: Executor,
        *,
        hooks: Callable[[InputFilter], InputHooks] = HookThread,
        confirm_timeout_s: float = CONFIRM_TIMEOUT_S,
        quiet_s: float = QUIET_S,
        quiet_limit_s: float = QUIET_LIMIT_S,
        time_limit: Callable[[Action], float] = _time_limit,
    ) -> None:
        self._executor = executor
        self._hooks = hooks
        self._confirm_timeout_s = confirm_timeout_s
        self._quiet_s = quiet_s
        self._quiet_limit_s = quiet_limit_s
        self._time_limit = time_limit
        self._control: RunControl | None = None
        self._changed = asyncio.Event()  # stop, pause or resume happened
        self._filter: InputFilter | None = None
        self._resuming = False
        self._recent: list[tuple[float, str]] = []
        self._index = 0
        self._listener: RunListener | None = None
        self._reported: tuple[RunState, int] | None = None
        self._finished = asyncio.Event()
        self._finished.set()

    # --- called by the server ---

    @property
    def active(self) -> bool:
        return not self._finished.is_set()

    async def stop(self) -> bool:
        """Stop now. Returns whether a run was active; waits until it has ended."""
        control = self._control
        if control is None:
            return False
        control.stop()
        await self._finished.wait()
        return True

    def pause(self) -> None:
        """The Pause button. An open question already waits for the user, so not then."""
        state = self._reported[0] if self._reported else "running"
        if self._control is not None and state not in ("confirming", "asking"):
            self._control.pause("button")

    async def resume(self) -> None:
        """Continue a paused run once the user's hands are off mouse and keyboard."""
        control, events = self._control, self._filter
        if control is None or events is None or not control.paused or self._resuming:
            return
        self._resuming = True
        try:
            events.disarm()
            if await self._quiet(control, events):
                events.arm()
                control.resume()
            else:
                events.arm()  # still in use: stay paused
        except Stopped:
            pass
        finally:
            self._resuming = False

    @contextlib.asynccontextmanager
    async def session(self, listener: RunListener) -> AsyncIterator[None]:
        """Raises ActionError("input_monitor_failed") if user input cannot be watched."""
        if self.active:
            raise RuntimeError("a run is already active")
        self._finished.clear()
        loop = asyncio.get_running_loop()

        def changed() -> None:  # may be called from the hook thread
            with contextlib.suppress(RuntimeError):  # the loop is closing
                loop.call_soon_threadsafe(self._changed.set)

        control = self._control = RunControl(changed)
        events = self._filter = InputFilter(control.pause)
        self._executor.on_move = events.own_move
        self._listener, self._reported, self._index = listener, None, 0
        hooks = self._hooks(events)
        try:
            try:
                await asyncio.to_thread(hooks.start)
            except HookError as exc:
                log.warning("input hooks could not be installed; run refused")
                raise ActionError("input_monitor_failed") from exc
            yield
        finally:
            control.stop()  # nothing of this run may act any more
            events.disarm()
            hooks.stop()
            self._control = self._filter = None
            self._finished.set()
            with contextlib.suppress(Exception):  # the app may be gone
                await listener.state("idle", self._index, None)

    async def run(
        self, actions: Sequence[Action], snapshot: CaptureSnapshot | None, listener: RunListener
    ) -> list[ActionOutcome]:
        outcomes: list[ActionOutcome] = []
        try:
            async with self.session(listener):
                for index, action in enumerate(actions):
                    outcomes.append(await self.act(action, snapshot, index))
                    if outcomes[-1].outcome != "done":
                        break
        except ActionError as exc:
            outcomes.append(ActionOutcome(actions[0].type, exc.code))
        return outcomes + [ActionOutcome(a.type, "not_run") for a in actions[len(outcomes) :]]

    # --- inside a session ---

    @property
    def interruptions(self) -> int:
        """How often the user has taken over in this session."""
        return self._control.pauses if self._control is not None else 0

    async def act(
        self,
        action: Action,
        snapshot: CaptureSnapshot | None,
        index: int,
        *,
        suspicious_screen: bool = False,
    ) -> ActionOutcome:
        """One action, from classification to verification. Never raises: see `outcome`."""
        self._index = index
        started = time.perf_counter()
        inspection: Inspection | None = None
        verified: bool | None = None
        outcome: Outcome
        try:
            await self._settle()
            await self._report("running")
            facts = RunFacts(self._recent_text(), suspicious_screen)
            inspection = await self._inspect(action, snapshot, facts)
            outcome = await self._decide(action, inspection)
            if outcome == "done":
                outcome, verified = await self._perform(action, snapshot, facts, inspection)
        except Stopped:
            outcome = "stopped"
        except ActionError as exc:
            outcome = exc.code
        except Exception as exc:
            log.error("action %s failed: %s", action.type, type(exc).__name__)
            outcome = "action_failed"
        decision = inspection.decision if inspection else None
        log.info("action %s: %s (%s)", action.type, outcome, decision.rule if decision else "-")
        return ActionOutcome(
            action.type,
            outcome,
            decision.risk if decision else None,
            decision.rule if decision else None,
            verified,
            round((time.perf_counter() - started) * 1000, 1),
        )

    async def wait(self, work: Callable[[], Awaitable[T]], limit_s: float, index: int) -> T:
        """Do `work` (a capture, the model). Stop raises Stopped at once and cancels it.

        It starts only while the run is not paused. If the user takes over meanwhile, this
        returns only after they resumed.
        """
        self._index = index
        await self._settle()
        await self._report("running")
        await self._until_resumed()
        task = asyncio.ensure_future(work())
        try:
            result = await self._until_stopped(task, limit_s)
            await self._until_resumed()
            return result
        finally:
            task.cancel()

    async def ask(self, question: Awaitable[T], limit_s: float) -> T:
        """Await the user's answer. Their mouse and keyboard are free meanwhile."""
        control, events = self._control, self._filter
        assert control is not None and events is not None
        events.disarm()
        control.resume()
        await self._report("asking")
        task = asyncio.ensure_future(question)
        try:
            return await self._until_stopped(task, limit_s)
        finally:
            task.cancel()

    async def _inspect(
        self, action: Action, snapshot: CaptureSnapshot | None, facts: RunFacts
    ) -> Inspection:
        def work(phase: Phase) -> Inspection:
            return self._executor.inspect(phase, action, snapshot, facts)

        return await self._in_thread(work, ACTION_LIMIT_S)

    async def _decide(self, action: Action, inspection: Inspection) -> Outcome:
        """`done` here means: cleared to act."""
        decision = inspection.decision
        if decision.risk is Risk.BLOCKED:
            return "blocked"
        if decision.risk is Risk.SAFE:
            return "done"
        element = inspection.element
        request = Confirmation(
            action=action,
            rule=decision.rule,
            role=element.role if element else "",
            name=clean_name(element.name) if element else "",
            program=clean_name(inspection.program or ""),
            timeout_s=self._confirm_timeout_s,
        )
        answer = await self._ask(request)
        if answer is None:
            return "confirm_timeout"
        if not answer:
            return "denied"
        await self._settle()
        await self._report("running")
        return "done"

    async def _ask(self, request: Confirmation) -> bool | None:
        """The user's answer; None when the time is up. Anything but a clear yes is no."""
        control, events, listener = self._control, self._filter, self._listener
        assert control is not None and events is not None and listener is not None
        events.disarm()
        # A pause that arrived just before the dialog: resuming is part of answering it.
        control.resume()
        await self._report("confirming")
        question = asyncio.ensure_future(listener.confirm(request))
        try:
            return await self._until_stopped(question, self._confirm_timeout_s)
        except TimeoutError:
            return None
        finally:
            question.cancel()

    async def _perform(
        self,
        action: Action,
        snapshot: CaptureSnapshot | None,
        facts: RunFacts,
        inspection: Inspection,
    ) -> tuple[Outcome, bool | None]:
        if isinstance(action, TypeText):  # remembered even if it ends up half typed
            self._recent.append((time.monotonic(), action.text))
        phases: list[Phase] = []

        def work(phase: Phase) -> bool | None:
            phases.append(phase)
            return self._executor.perform(phase, action, snapshot, facts, inspection)

        try:
            return "done", await self._in_thread(work, self._time_limit(action))
        except ActionError as exc:
            if exc.code == "timeout" and phases and phases[0].acted:
                return "unconfirmed", None  # e.g. the click opened a dialog and is waiting
            raise

    def _recent_text(self) -> str:
        """Text typed in the last two minutes, so a card number cannot be typed in parts."""
        limit = time.monotonic() - RECENT_TEXT_S
        self._recent = [entry for entry in self._recent if entry[0] > limit]
        return "".join(text for _, text in self._recent)[-RECENT_TEXT_CHARS:]

    # --- waiting, always interruptible by stop ---

    async def _until_stopped(self, work: Awaitable[T], limit_s: float) -> T:
        """Await `work`; Stopped on stop, TimeoutError after `limit_s` of unpaused time."""
        control = self._control
        assert control is not None
        task = asyncio.ensure_future(work)
        used, last = 0.0, time.monotonic()
        while True:
            if control.stopped:
                raise Stopped
            await self._report_pause()
            self._changed.clear()
            if control.stopped:
                raise Stopped
            change = asyncio.ensure_future(self._changed.wait())
            try:
                await asyncio.wait({task, change}, timeout=TICK_S,
                                   return_when=asyncio.FIRST_COMPLETED)  # fmt: skip
            finally:
                change.cancel()
            if control.stopped:
                raise Stopped
            if task.done():
                return task.result()
            now = time.monotonic()
            used += 0.0 if control.paused else now - last
            last = now
            if used >= limit_s:
                raise TimeoutError

    async def _until_resumed(self) -> None:
        control = self._control
        assert control is not None
        while control.paused:
            if control.stopped:
                raise Stopped
            await self._report_pause()
            await asyncio.sleep(TICK_S / 2)
        if control.stopped:
            raise Stopped
        await self._report_pause()

    async def _in_thread(self, work: Callable[[Phase], T], limit_s: float) -> T:
        control = self._control
        assert control is not None
        phase = Phase(control)
        future: concurrent.futures.Future[T] = concurrent.futures.Future()

        def body() -> None:
            try:
                result = work(phase)
            except BaseException as exc:
                with contextlib.suppress(concurrent.futures.InvalidStateError):
                    future.set_exception(exc)
            else:
                with contextlib.suppress(concurrent.futures.InvalidStateError):
                    future.set_result(result)

        threading.Thread(target=body, name="action", daemon=True).start()
        waiting = asyncio.wrap_future(future)
        waiting.add_done_callback(lambda f: f.cancelled() or f.exception())  # mark as seen
        try:
            return await self._until_stopped(waiting, limit_s)
        except TimeoutError:
            raise ActionError("timeout") from None
        finally:
            phase.cancel()  # a thread that is given up can never act later

    async def _quiet(self, control: RunControl, events: InputFilter) -> bool:
        """Wait until the user has not touched mouse or keyboard for a moment."""
        deadline = time.monotonic() + self._quiet_limit_s
        while events.quiet_for() < self._quiet_s:
            if control.stopped:
                raise Stopped
            if time.monotonic() > deadline:
                return False
            await asyncio.sleep(TICK_S / 2)
        return True

    async def _settle(self) -> None:
        """Start watching for user input, or pause if the user is still busy."""
        control, events = self._control, self._filter
        assert control is not None and events is not None
        if control.paused:  # paused between two actions: the worker waits for the resume
            return
        events.disarm()
        quiet = await self._quiet(control, events)
        events.arm()
        if not quiet:
            control.pause("mouse")

    async def _report_pause(self) -> None:
        control = self._control
        if control is None or self._reported is None:
            return
        state = self._reported[0]
        if control.paused and state == "running":
            await self._report("paused")
        elif not control.paused and state == "paused":
            await self._report("running")

    async def _report(self, state: RunState) -> None:
        listener, control = self._listener, self._control
        if listener is None or self._reported == (state, self._index):
            return
        self._reported = (state, self._index)
        reason = control.pause_reason if control is not None and state == "paused" else None
        await listener.state(state, self._index, reason)
