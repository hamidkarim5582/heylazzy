"""Notices when the user moves the mouse or types during a run (safety rule 3).

Two Windows low-level input hooks report every mouse and key event with a flag that says
whether a program sent it. Events without the flag come from the user's own mouse and
keyboard. The hooks exist only while a run is active. They note *that* there was input,
never which key: the key code is not even read.

`InputFilter` holds the decisions and is tested without Windows; `HookThread` is the thin
Windows part. If the hooks cannot be installed (some antivirus programs refuse them) the
run does not start, because the agent could not tell when the user takes over.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from typing import Any, Protocol

from agent.actions.control import PauseReason

MOVE_THRESHOLD_PX = 8  # a nudged desk is not "the user moves the mouse"
MOVE_WINDOW_S = 1.0
INSTALL_TIMEOUT_S = 2.0

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_MOUSEMOVE, WM_QUIT = 0x0200, 0x0012
LLKHF_INJECTED = 0x10
LLMHF_INJECTED = 0x01


class InputFilter:
    """Decides which events mean "the user took over". Called from the hook thread."""

    def __init__(
        self, on_user: Callable[[PauseReason], None], clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._on_user = on_user
        self._clock = clock
        self._armed = False
        self._start: tuple[int, int] | None = None
        self._start_time = 0.0
        self._own: tuple[int, int] | None = None
        self._last_user_input = clock()  # the hand that clicked Run may still be moving

    def arm(self) -> None:
        self._start = None
        self._armed = True

    def disarm(self) -> None:
        self._armed = False

    def quiet_for(self) -> float:
        """Seconds since the last input from the user."""
        return self._clock() - self._last_user_input

    def own_move(self, x: int, y: int) -> None:
        """The agent is about to put the pointer here."""
        self._own = (x, y)
        self._start = None

    def mouse_move(self, x: int, y: int, *, injected: bool) -> None:
        if injected or (x, y) == self._own:
            return
        now = self._clock()
        self._last_user_input = now
        if self._start is None or now - self._start_time > MOVE_WINDOW_S:
            self._start, self._start_time = self._own or (x, y), now
            self._own = None
        distance = max(abs(x - self._start[0]), abs(y - self._start[1]))
        if distance >= MOVE_THRESHOLD_PX:
            self._report("mouse")

    def mouse_button(self, *, injected: bool) -> None:
        if not injected:
            self._last_user_input = self._clock()
            self._report("mouse")

    def key(self, *, injected: bool) -> None:
        if not injected:
            self._last_user_input = self._clock()
            self._report("keyboard")

    def _report(self, reason: PauseReason) -> None:
        if self._armed:
            self._on_user(reason)


class HookError(OSError):
    """Windows (or security software) refused the input hooks."""


class InputHooks(Protocol):
    def start(self) -> None: ...

    def stop(self) -> None: ...


class _MouseEvent(ctypes.Structure):
    _fields_ = (
        ("pt", wintypes.POINT), ("mouseData", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    )  # fmt: skip


class _KeyEvent(ctypes.Structure):
    _fields_ = (
        ("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    )  # fmt: skip


class HookThread:
    """Installs the two hooks in their own thread and feeds an `InputFilter`."""

    def __init__(self, events: InputFilter) -> None:
        self._events = events
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self._failed = False

    def start(self) -> None:
        if sys.platform != "win32":
            raise HookError("input hooks need Windows")
        self._thread = threading.Thread(target=self._run, name="user-input", daemon=True)
        self._thread.start()
        if not self._ready.wait(INSTALL_TIMEOUT_S) or self._failed:
            self.stop()
            raise HookError("could not install the input hooks")

    def stop(self) -> None:
        if self._thread_id and sys.platform == "win32":
            ctypes.WinDLL("user32").PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread_id = 0

    def _run(self) -> None:
        if sys.platform != "win32":
            return
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32")
        lresult = ctypes.c_ssize_t
        callback = ctypes.WINFUNCTYPE(lresult, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int, callback, wintypes.HINSTANCE, wintypes.DWORD,
        ]  # fmt: skip
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        user32.CallNextHookEx.argtypes = [
            wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM,
        ]  # fmt: skip
        user32.CallNextHookEx.restype = lresult
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        def on_mouse(code: int, message: int, data: int) -> Any:
            if code >= 0:
                event = ctypes.cast(data, ctypes.POINTER(_MouseEvent)).contents
                injected = bool(event.flags & LLMHF_INJECTED)
                if message == WM_MOUSEMOVE:
                    self._events.mouse_move(event.pt.x, event.pt.y, injected=injected)
                else:
                    self._events.mouse_button(injected=injected)
            return user32.CallNextHookEx(None, code, message, data)

        def on_key(code: int, message: int, data: int) -> Any:
            if code >= 0:
                flags = ctypes.cast(data, ctypes.POINTER(_KeyEvent)).contents.flags
                self._events.key(injected=bool(flags & LLKHF_INJECTED))
            return user32.CallNextHookEx(None, code, message, data)

        callbacks = (callback(on_mouse), callback(on_key))  # kept alive until unhooked
        module = kernel32.GetModuleHandleW(None)
        hooks = [
            user32.SetWindowsHookExW(kind, function, module, 0)
            for kind, function in zip((WH_MOUSE_LL, WH_KEYBOARD_LL), callbacks, strict=True)
        ]
        self._failed = not all(hooks)
        message = wintypes.MSG()
        # Create this thread's message queue before start() can post WM_QUIT to it.
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
        self._thread_id = kernel32.GetCurrentThreadId()
        self._ready.set()
        try:
            while not self._failed and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                pass
        finally:
            for hook in filter(None, hooks):
                user32.UnhookWindowsHookEx(hook)
