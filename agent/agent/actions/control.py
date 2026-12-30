"""Stop and pause for one run of actions (safety rules 2 and 3).

`RunControl` is shared by the event loop, the action thread and the input hook thread. It
only sets flags, and never holds a lock while input is sent: sending input makes Windows
call our own input hook, so a lock could deadlock both.

Every piece of input goes through `Phase.check()` first. A thread that is still stuck
inside another app when the run is stopped can therefore never act later.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Literal

PauseReason = Literal["mouse", "keyboard", "button"]
POLL_S = 0.02


class Stopped(Exception):
    """The run was stopped, or this phase was given up. Nothing more may be done."""


class PauseRequested(Exception):
    """The user took over. Wait for resume, then look at the target again."""


class RunControl:
    def __init__(self, on_change: Callable[[], None] = lambda: None) -> None:
        self._stop = threading.Event()
        self._pause = threading.Event()
        self._on_change = on_change  # must be thread-safe and quick
        self.pause_reason: PauseReason | None = None
        self.pauses = 0  # how often the user took over in this run

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    @property
    def paused(self) -> bool:
        return self._pause.is_set()

    def stop(self) -> None:
        self._stop.set()
        self._on_change()

    def pause(self, reason: PauseReason) -> None:
        if self._pause.is_set():
            return
        self.pause_reason = reason
        self.pauses += 1
        self._pause.set()
        self._on_change()

    def resume(self) -> None:
        self.pause_reason = None
        self._pause.clear()
        self._on_change()


class Phase:
    """One piece of work in a thread. Cancelling it does not affect later phases."""

    def __init__(self, control: RunControl) -> None:
        self._control = control
        self._cancelled = threading.Event()
        self.acted = False  # input was sent or a pattern was called

    def cancel(self) -> None:
        self._cancelled.set()

    def _check_stop(self) -> None:
        if self._control.stopped or self._cancelled.is_set():
            raise Stopped

    def check(self) -> None:
        """Call right before every input. Raises instead of letting it through."""
        self._check_stop()
        if self._control.paused:
            raise PauseRequested

    def act(self, emit: Callable[[], None]) -> None:
        self.check()
        self.acted = True
        emit()

    def wait_for_resume(self) -> None:
        while self._control.paused:
            self._check_stop()
            time.sleep(POLL_S)
        self._check_stop()

    def sleep(self, seconds: float) -> None:
        """Sleep that ends at once on stop, and does not count paused time."""
        remaining = seconds
        while remaining > 0:
            self.wait_for_resume()
            started = time.monotonic()
            time.sleep(min(POLL_S, remaining))
            remaining -= time.monotonic() - started
        self._check_stop()
