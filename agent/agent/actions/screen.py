"""What is on the live screen right now: windows and UI Automation elements.

`WindowsScreen` is the real one; tests use a fake `Screen`. UI Automation objects only work
in the thread that created them, so every use happens inside `thread_context()` in one
thread and nothing live is kept between threads.

No window titles are read here, and nothing is logged.
"""

from __future__ import annotations

import contextlib
import ctypes
import sys
import time
from collections import deque
from collections.abc import Sequence
from ctypes import wintypes
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from agent.actions.input import empty_input
from agent.perception.ui_tree import LEAF_ROLES, ElementInfo, UiaElement, uia_thread_context
from agent.perception.uia_cache import UiaBatch, cached_runtime_id
from agent.perception.windows import program_name

if TYPE_CHECKING:
    import uiautomation

RuntimeId = tuple[int, ...]

MAX_ANCESTORS = 60
MAX_FIND_ELEMENTS = 5000
ACTIVATE_WAIT_S = 0.5
GA_ROOT, GA_ROOTOWNER = 2, 3
SW_RESTORE = 9
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x8
TOKEN_ELEVATION = 20


@dataclass(frozen=True)
class WindowFacts:
    handle: int
    pid: int
    program: str | None
    elevated: bool = False  # runs as administrator: Windows ignores our input there


class LiveElement(Protocol):
    def runtime_id(self) -> RuntimeId: ...

    def info(self) -> ElementInfo: ...

    def invoke(self) -> bool:
        """Call the Invoke pattern. False if the element does not have it."""
        ...

    def set_value(self, text: str, *, replace: bool) -> bool:
        """Set the whole value. False if it is not allowed, or if the field already has
        text and `replace` is off (setting a value overwrites everything)."""
        ...

    def focus(self) -> None: ...


@dataclass(frozen=True)
class Located:
    element: LiveElement
    ancestors: tuple[RuntimeId, ...]  # nearest last


class Screen(Protocol):
    def thread_context(self) -> contextlib.AbstractContextManager[None]: ...

    def foreground(self) -> int: ...

    def activate(self, handle: int) -> bool: ...

    def window(self, handle: int) -> WindowFacts | None: ...

    def window_at(self, x: int, y: int) -> tuple[int, int]:
        """The top-level window under a point, and the window that owns it (for menus)."""
        ...

    def chain_at(self, x: int, y: int) -> Sequence[LiveElement]:
        """The element under a point, then its ancestors."""
        ...

    def find(self, handle: int, runtime_id: RuntimeId, limit_s: float) -> Located | None: ...

    def focused_chain(self) -> Sequence[LiveElement]:
        """The element with keyboard focus, then its ancestors."""
        ...


class UiaLiveElement:
    def __init__(self, control: uiautomation.Control) -> None:
        self._control = control

    def runtime_id(self) -> RuntimeId:
        try:
            return tuple(int(part) for part in self._control.GetRuntimeId() or ())
        except Exception:
            return ()

    def info(self) -> ElementInfo:
        return UiaElement(self._control).info()

    def invoke(self) -> bool:
        import uiautomation as auto

        pattern = self._control.GetPattern(auto.PatternId.InvokePattern)
        if pattern is None:
            return False
        pattern.Invoke(waitTime=0)
        return True

    def set_value(self, text: str, *, replace: bool) -> bool:
        import uiautomation as auto

        pattern = self._control.GetPattern(auto.PatternId.ValuePattern)
        if pattern is None or pattern.IsReadOnly or (pattern.Value and not replace):
            return False
        return bool(pattern.SetValue(text, waitTime=0))

    def focus(self) -> None:
        self._control.SetFocus()


def _chain(control: uiautomation.Control | None) -> list[LiveElement]:
    chain: list[LiveElement] = []
    while control is not None and len(chain) < MAX_ANCESTORS:
        chain.append(UiaLiveElement(control))
        control = control.GetParentControl()
    return chain


def _user32() -> Any:
    # A private WinDLL: `uiautomation` calls the shared one with other argument types.
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
    user32.GetAncestor.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    return user32


def is_elevated(pid: int) -> bool:
    """Whether a process runs as administrator. Unreadable counts as yes (fail-safe)."""
    if sys.platform != "win32":
        return False
    kernel32, advapi32 = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32")
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE),
    ]  # fmt: skip
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]  # fmt: skip
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        return True
    token = wintypes.HANDLE()
    try:
        if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
            return True
        value, size = wintypes.DWORD(), wintypes.DWORD()
        ok = advapi32.GetTokenInformation(
            token, TOKEN_ELEVATION, ctypes.byref(value), ctypes.sizeof(value), ctypes.byref(size)
        )
        return not ok or bool(value.value)
    finally:
        if token:
            kernel32.CloseHandle(token)
        kernel32.CloseHandle(process)


class WindowsScreen:
    def __init__(self) -> None:
        self._user32 = _user32()

    def thread_context(self) -> contextlib.AbstractContextManager[None]:
        return uia_thread_context()

    def foreground(self) -> int:
        return int(self._user32.GetForegroundWindow() or 0)

    def activate(self, handle: int) -> bool:
        if self.foreground() == handle:
            return True
        if not self._user32.IsWindow(handle):
            return False
        if self._user32.IsIconic(handle):
            self._user32.ShowWindow(handle, SW_RESTORE)
        self._user32.SetForegroundWindow(handle)
        if self._wait_for_foreground(handle, ACTIVATE_WAIT_S / 2):
            return True
        empty_input()  # Windows refused; it allows it for the program that sent the last input
        self._user32.SetForegroundWindow(handle)
        return self._wait_for_foreground(handle, ACTIVATE_WAIT_S / 2)

    def _wait_for_foreground(self, handle: int, limit_s: float) -> bool:
        deadline = time.monotonic() + limit_s
        while self.foreground() != handle:
            if time.monotonic() > deadline:
                return False
            time.sleep(0.02)
        return True

    def window(self, handle: int) -> WindowFacts | None:
        if not handle or not self._user32.IsWindow(handle):
            return None
        pid = wintypes.DWORD()
        self._user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        return WindowFacts(handle, pid.value, program_name(pid.value), is_elevated(pid.value))

    def window_at(self, x: int, y: int) -> tuple[int, int]:
        handle = self._user32.WindowFromPoint(wintypes.POINT(x, y))
        root = self._user32.GetAncestor(handle, GA_ROOT) if handle else 0
        owner = self._user32.GetAncestor(handle, GA_ROOTOWNER) if handle else 0
        return int(root or 0), int(owner or 0)

    def chain_at(self, x: int, y: int) -> Sequence[LiveElement]:
        import uiautomation as auto

        return _chain(auto.ControlFromPoint(x, y))

    def focused_chain(self) -> Sequence[LiveElement]:
        import uiautomation as auto

        return _chain(auto.GetFocusedControl())

    def find(self, handle: int, runtime_id: RuntimeId, limit_s: float) -> Located | None:
        """Walk the window's on-screen elements for this id, breadth-first."""
        import uiautomation as auto

        batch, window = UiaBatch.create(), auto.ControlFromHandle(handle)
        if batch is None or window is None:
            return None
        deadline = time.monotonic() + limit_s
        queue: deque[tuple[Any, tuple[RuntimeId, ...]]] = deque(
            [(batch.refresh(window.Element), ())]
        )
        visited = 0
        while queue and time.monotonic() < deadline and visited < MAX_FIND_ELEMENTS:
            element, ancestors = queue.popleft()
            visited += 1
            current = cached_runtime_id(element)
            if current == runtime_id:
                control = auto.Control.CreateControlFromElement(element)
                return None if control is None else Located(UiaLiveElement(control), ancestors)
            try:
                if batch.role(element.CachedControlType) in LEAF_ROLES:
                    continue
                queue.extend((child, (*ancestors, current)) for child in batch.children(element))
            except Exception:  # an element vanished during the walk
                continue
        return None
