"""Small Win32 helpers: the foreground window's rectangle (physical pixels), a window's
program file name and whether it is minimized. Titles are never read here."""

from __future__ import annotations

import ctypes
import ntpath
import sys
from ctypes import wintypes

from agent.perception.geometry import Rect

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MAX_PATH_CHARS = 1024


def foreground_window_rect() -> Rect | None:
    """Rectangle of the window the user is working in, or None if there is none."""
    if sys.platform != "win32":
        return None
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def program_name(pid: int) -> str | None:
    """File name of a process's program (e.g. "notepad.exe"), or None if it can't be read."""
    if sys.platform != "win32" or pid <= 0:
        return None
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        buffer = ctypes.create_unicode_buffer(MAX_PATH_CHARS)
        size = wintypes.DWORD(MAX_PATH_CHARS)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return None
        return ntpath.basename(buffer.value) or None
    finally:
        kernel32.CloseHandle(handle)


def foreground_program_name() -> str | None:
    """Program file name of the foreground window; never its title."""
    if sys.platform != "win32":
        return None
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return program_name(pid.value)


def is_minimized(hwnd: int) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    return bool(ctypes.windll.user32.IsIconic(hwnd))


def foreground_window_handle() -> int:
    if sys.platform != "win32":
        return 0
    return int(ctypes.windll.user32.GetForegroundWindow() or 0)


def window_program_name(hwnd: int) -> str | None:
    """Program file name of the process that owns `hwnd`; never its title."""
    if sys.platform != "win32" or not hwnd:
        return None
    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return program_name(pid.value)


WM_GETOBJECT = 0x003D
SMTO_ABORTIFHUNG = 0x0002
SEND_TIMEOUT_MS = 200
CLASS_NAME_CHARS = 256


def child_windows_of_class(hwnd: int, class_name: str) -> list[int]:
    """Descendant windows of `hwnd` with this window class (class names only, no titles)."""
    if sys.platform != "win32" or not hwnd:
        return []
    user32 = ctypes.windll.user32
    found: list[int] = []
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(child: int, _lparam: int) -> bool:
        buffer = ctypes.create_unicode_buffer(CLASS_NAME_CHARS)
        if user32.GetClassNameW(child, buffer, CLASS_NAME_CHARS) and buffer.value == class_name:
            found.append(int(child))
        return True

    user32.EnumChildWindows(hwnd, enum_proc(visit), 0)
    return found


def send_get_object(hwnd: int, object_id: int) -> None:
    """Send WM_GETOBJECT for `object_id`, giving up after 200 ms if the window is hung."""
    if sys.platform != "win32" or not hwnd:
        return
    result = ctypes.c_size_t()
    ctypes.windll.user32.SendMessageTimeoutW(
        hwnd, WM_GETOBJECT, 0, object_id, SMTO_ABORTIFHUNG, SEND_TIMEOUT_MS, ctypes.byref(result)
    )
