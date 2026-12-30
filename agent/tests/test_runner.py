"""Confirmation, stop and pause, on a fake desktop. Stop must work within 500 ms from every
waiting state (safety rule 2)."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable
from typing import Any

import pytest
from action_fakes import NOTEPAD, FakeDevice, FakeHooks, FakeLauncher, desktop, wait_until

from agent.actions.control import PauseReason
from agent.actions.executor import Executor
from agent.actions.runner import (
    CONFIRM_TIMEOUT_S,
    ActionOutcome,
    ActionRunner,
    Confirmation,
    RunState,
    clean_name,
)  # fmt: skip
from agent.actions.schema import action_adapter
from agent.safety.policy import Rule

STOP_LIMIT_S = 0.5
WAIT_10: dict[str, Any] = {"type": "wait", "seconds": 10}
ENTER_IN_MENU: dict[str, Any] = {"type": "press_key", "key": "f2"}  # always asks
HELLO: dict[str, Any] = {"type": "type_text", "text": "hello"}


class App:
    """Plays the desktop app: records states and answers confirmations."""

    def __init__(self) -> None:
        self.states: list[tuple[RunState, int, PauseReason | None]] = []
        self.requests: list[Confirmation] = []
        self.answer: bool | None = None  # None: the user does not react

    async def state(self, state: RunState, index: int, reason: PauseReason | None) -> None:
        self.states.append((state, index, reason))

    async def confirm(self, request: Confirmation) -> bool:
        self.requests.append(request)
        while self.answer is None:  # noqa: ASYNC110
            await asyncio.sleep(0.005)
        return self.answer

    @property
    def last(self) -> str | None:
        return self.states[-1][0] if self.states else None


class Bench:
    def __init__(self, **options: Any) -> None:
        self.screen = desktop()
        self.device = FakeDevice(self.screen)
        self.launcher = FakeLauncher()
        self.hooks = FakeHooks()
        self.app = App()
        self.delay = options.pop("character_delay_s", 0)
        executor = Executor(self.screen, self.device, self.launcher,
                            character_delay_s=self.delay, settle_s=0)  # fmt: skip
        defaults: dict[str, Any] = {"quiet_s": 0.0, "quiet_limit_s": 0.2, "hooks": self.hooks}
        self.runner = ActionRunner(executor, **{**defaults, **options})
        self.snapshot = self.screen.snapshot(NOTEPAD)

    def start(self, *actions: dict[str, Any]) -> asyncio.Task[list[ActionOutcome]]:
        parsed = [action_adapter.validate_python(a) for a in actions]
        return asyncio.create_task(self.runner.run(parsed, self.snapshot, self.app))

    async def run(self, *actions: dict[str, Any]) -> list[str]:
        return [o.outcome for o in await asyncio.wait_for(self.start(*actions), 5)]


async def until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(3):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.005)


async def stop_and_time(bench: Bench) -> float:
    started = time.perf_counter()
    assert await bench.runner.stop()
    return time.perf_counter() - started


# --- running and confirming ---


async def test_safe_actions_run_in_order_without_asking() -> None:
    bench = Bench()
    assert await bench.run(HELLO, {"type": "press_key", "key": "enter"}) == ["done", "done"]
    assert bench.app.requests == [] and bench.device.typed == "hello"
    assert bench.app.last == "idle" and not bench.runner.active and not bench.hooks.running


async def test_risky_action_runs_only_after_approval() -> None:
    bench = Bench()
    task = bench.start(ENTER_IN_MENU)
    await until(lambda: bool(bench.app.requests))
    await asyncio.sleep(0.05)
    assert bench.device.events == [] and bench.app.last == "confirming"
    bench.app.answer = True
    assert [o.outcome for o in await task] == ["done"]
    assert bench.device.events == [("keys", "f2")]
    request = bench.app.requests[0]
    assert (request.rule, request.program, request.timeout_s) == (
        Rule.UNKNOWN_KEY, "notepad.exe", CONFIRM_TIMEOUT_S,
    )  # fmt: skip


async def test_approval_covers_one_action_only() -> None:
    bench = Bench()
    bench.app.answer = True
    assert await bench.run(ENTER_IN_MENU, ENTER_IN_MENU) == ["done", "done"]
    assert len(bench.app.requests) == 2


async def test_deny_runs_nothing_and_ends_the_run() -> None:
    bench = Bench()
    bench.app.answer = False
    assert await bench.run(ENTER_IN_MENU, HELLO) == ["denied", "not_run"]
    assert bench.device.events == []


async def test_no_answer_counts_as_deny() -> None:
    bench = Bench(confirm_timeout_s=0.1)
    assert await bench.run(ENTER_IN_MENU, HELLO) == ["confirm_timeout", "not_run"]
    bench.app.answer = True  # too late
    await asyncio.sleep(0.05)
    assert bench.device.events == []


def test_the_default_confirmation_limit_is_60_seconds() -> None:
    assert CONFIRM_TIMEOUT_S == 60


async def test_blocked_action_is_never_offered_for_approval() -> None:
    bench = Bench()
    bench.app.answer = True
    card = {"type": "type_text", "text": "4111 1111 1111 1111"}
    assert await bench.run(card) == ["blocked"]
    assert bench.app.requests == [] and bench.device.events == []


async def test_a_card_number_split_over_actions_is_blocked() -> None:
    bench = Bench()
    parts = [{"type": "type_text", "text": t} for t in ("41111111", "1111", "1111")]
    assert await bench.run(*parts) == ["done", "done", "blocked"]
    assert await bench.run(parts[2]) == ["blocked"]  # a new run does not reset it


async def test_failure_ends_the_run() -> None:
    bench = Bench()
    missing = {"type": "click", "target": {"element": 999}}
    assert await bench.run(missing, HELLO) == ["unknown_element", "not_run"]


async def test_only_one_run_at_a_time() -> None:
    bench = Bench()
    task = bench.start(WAIT_10)
    await until(lambda: bench.app.last == "running")
    with pytest.raises(RuntimeError):
        await bench.start(HELLO)
    await bench.runner.stop()
    await task


async def test_run_is_refused_when_user_input_cannot_be_watched() -> None:
    bench = Bench()
    bench.hooks.fail = True
    assert await bench.run(HELLO, HELLO) == ["input_monitor_failed", "not_run"]
    assert bench.device.events == []


async def test_an_unexpected_error_is_a_failed_action() -> None:
    bench = Bench()

    def broken() -> list[Any]:
        raise RuntimeError("surprise")

    bench.screen.focused_chain = broken  # type: ignore[method-assign]
    assert await bench.run(HELLO) == ["action_failed"]
    assert not bench.runner.active


# --- stop within 500 ms from every state ---


async def test_stop_while_waiting() -> None:
    bench = Bench()
    task = bench.start(WAIT_10, HELLO)
    await until(lambda: bench.app.last == "running")
    assert await stop_and_time(bench) < STOP_LIMIT_S
    assert [o.outcome for o in await task] == ["stopped", "not_run"]


async def test_stop_while_typing() -> None:
    bench = Bench(character_delay_s=0.005)
    task = bench.start({"type": "type_text", "text": "x" * 1000})
    await until(lambda: len(bench.device.typed) > 5)
    assert await stop_and_time(bench) < STOP_LIMIT_S
    assert [o.outcome for o in await task] == ["stopped"]
    await asyncio.sleep(0.03)
    typed = len(bench.device.typed)
    await asyncio.sleep(0.1)
    assert len(bench.device.typed) == typed < 1000


async def test_stop_while_confirming() -> None:
    bench = Bench()
    task = bench.start(ENTER_IN_MENU)
    await until(lambda: bool(bench.app.requests))
    assert await stop_and_time(bench) < STOP_LIMIT_S
    bench.app.answer = True  # a click on Allow that arrives after Stop
    assert [o.outcome for o in await task] == ["stopped"]
    await asyncio.sleep(0.05)
    assert bench.device.events == []


async def test_stop_while_paused() -> None:
    bench = Bench()
    task = bench.start(WAIT_10)
    await until(lambda: bench.app.last == "running")
    bench.hooks.user_types()
    await until(lambda: bench.app.last == "paused")
    assert await stop_and_time(bench) < STOP_LIMIT_S
    assert [o.outcome for o in await task] == ["stopped"]


async def test_stop_while_the_app_hangs_and_nothing_happens_afterwards() -> None:
    bench = Bench()
    release, entered = threading.Event(), threading.Event()
    find = bench.screen.focused_chain

    def hang() -> Any:
        entered.set()
        release.wait(5)
        return find()

    bench.screen.focused_chain = hang  # type: ignore[method-assign]
    task = bench.start({"type": "press_key", "key": "enter"})
    await until(entered.is_set)
    assert await stop_and_time(bench) < STOP_LIMIT_S
    assert [o.outcome for o in await task] == ["stopped"]
    release.set()  # the app answers late: the old thread must not act any more
    await asyncio.sleep(0.1)
    assert bench.device.events == []


async def test_stop_without_a_run() -> None:
    assert await Bench().runner.stop() is False


async def test_stop_right_after_the_start() -> None:
    bench = Bench()
    task = bench.start(HELLO)
    await asyncio.sleep(0)
    assert await bench.runner.stop()
    assert [o.outcome for o in await task] == ["stopped"]
    assert bench.device.events == []


# --- pause ---


@pytest.mark.parametrize(("source", "reason"), [("user_moves", "mouse"),
                                                ("user_types", "keyboard")])  # fmt: skip
async def test_user_input_pauses_until_resume(source: str, reason: str) -> None:
    bench = Bench(character_delay_s=0.004)
    text = "x" * 60
    task = bench.start({"type": "type_text", "text": text})
    await until(lambda: len(bench.device.typed) > 5)
    getattr(bench.hooks, source)()
    await until(lambda: bench.app.last == "paused")
    assert bench.app.states[-1] == ("paused", 0, reason)
    await asyncio.sleep(0.05)
    typed = len(bench.device.typed)
    await asyncio.sleep(0.15)
    assert len(bench.device.typed) == typed < 60  # nothing without the user's say-so
    await bench.runner.resume()
    assert [o.outcome for o in await asyncio.wait_for(task, 5)] == ["done"]
    assert bench.device.typed == text  # continued where it was: nothing lost or repeated


async def test_resume_does_not_type_into_a_field_the_user_moved_to() -> None:
    bench = Bench(character_delay_s=0.004)
    task = bench.start({"type": "type_text", "text": "x" * 60})
    await until(lambda: len(bench.device.typed) > 5)
    bench.hooks.user_types()
    await until(lambda: bench.app.last == "paused")
    await asyncio.sleep(0.03)
    typed = len(bench.device.typed)
    bench.screen.focus = bench.screen.node("Search heylazzy-test")
    await bench.runner.resume()
    assert [o.outcome for o in await asyncio.wait_for(task, 5)] == ["target_changed"]
    assert len(bench.device.typed) == typed


async def test_time_spent_paused_does_not_use_up_the_action_time() -> None:
    bench = Bench(time_limit=lambda action: 0.4)
    task = bench.start({"type": "wait", "seconds": 0.2})
    await until(lambda: bench.app.last == "running")
    bench.hooks.user_types()
    await until(lambda: bench.app.last == "paused")
    await asyncio.sleep(0.6)
    await bench.runner.resume()
    assert [o.outcome for o in await asyncio.wait_for(task, 5)] == ["done"]


async def test_resume_waits_for_quiet_and_stays_paused_otherwise() -> None:
    bench = Bench(quiet_s=0.05, quiet_limit_s=0.15)
    task = bench.start(WAIT_10)
    await until(lambda: bench.app.last == "running")
    bench.hooks.user_types()
    await until(lambda: bench.app.last == "paused")
    resuming = asyncio.create_task(bench.runner.resume())
    while not resuming.done():
        bench.hooks.user_types()
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)
    assert bench.app.last == "paused"
    await bench.runner.stop()
    await task


async def test_input_during_the_confirmation_does_not_pause() -> None:
    bench = Bench()
    task = bench.start(ENTER_IN_MENU)
    await until(lambda: bool(bench.app.requests))
    bench.hooks.user_moves()  # moving to the Allow button
    bench.app.answer = True
    assert [o.outcome for o in await asyncio.wait_for(task, 5)] == ["done"]
    assert "paused" not in [s[0] for s in bench.app.states]


async def test_the_pause_button_pauses_until_resume() -> None:
    bench = Bench()
    bench.runner.pause()  # nothing runs yet: harmless
    task = bench.start({"type": "wait", "seconds": 0.2}, HELLO)
    await until(lambda: bench.app.last == "running")
    bench.runner.pause()
    await until(lambda: bench.app.last == "paused")
    assert bench.app.states[-1] == ("paused", 0, "button")
    await asyncio.sleep(0.4)
    assert bench.device.events == [] and not task.done()
    await bench.runner.resume()
    assert [o.outcome for o in await asyncio.wait_for(task, 5)] == ["done", "done"]


async def test_the_pause_button_does_not_keep_a_question_open() -> None:
    """A paused question would never time out, and no answer must mean no."""
    bench = Bench(confirm_timeout_s=0.2)
    task = bench.start(ENTER_IN_MENU)
    await until(lambda: bool(bench.app.requests))
    bench.runner.pause()
    assert [o.outcome for o in await asyncio.wait_for(task, 5)] == ["confirm_timeout"]
    assert bench.device.events == []


async def test_resume_without_a_pause_does_nothing() -> None:
    await Bench().runner.resume()


# --- time limits ---


async def test_an_action_that_hangs_after_acting_is_unconfirmed() -> None:
    bench = Bench(time_limit=lambda action: 0.1)
    release = threading.Event()
    menu = bench.screen.node("File")
    menu.invokable, menu.on_invoke = True, lambda: release.wait(3) and None
    file_id = next(e.id for e in bench.snapshot.elements if e.name == "File")
    outcomes = await bench.run({"type": "click", "target": {"element": file_id}}, HELLO)
    release.set()
    assert outcomes == ["unconfirmed", "not_run"]
    await asyncio.to_thread(wait_until, lambda: menu.invoked == 1)
    assert bench.device.events == []


# --- dialog text ---


@pytest.mark.parametrize(
    ("raw", "shown"),
    [("Send\n\nAllow", "Send Allow"), ("Safe\u202eeteleD", "Safe eteleD"), ("a\u200bb", "a b"),
     ("x" * 100, "x" * 59 + "…"), ("بھیجیں", "بھیجیں")],
)  # fmt: skip
def test_names_are_cleaned_for_the_dialog(raw: str, shown: str) -> None:
    assert clean_name(raw) == shown
