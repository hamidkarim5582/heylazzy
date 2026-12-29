"""Mouse and keyboard output. The only place that sends real input.

- Mouse moves, clicks and vertical scrolling use `pyautogui`. Its corner fail-safe stays on.
- Keys and text use Windows `SendInput` directly. `pyautogui` cannot type Urdu, and it looks
  letters up in the active keyboard layout, so with an Urdu layout Ctrl+C would silently do
  nothing. Key codes and Unicode characters work with every layout.
- Each key press or combination goes out as one batch, press and release together, so
  stopping (or killing) the agent can never leave a key held down.

Tests use a fake `InputDevice`; importing this module sends nothing.
"""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Sequence
from ctypes import wintypes
from typing import Any, Literal, Protocol

from agent.actions.schema import MODIFIERS

WHEEL_NOTCH = 120
MouseButton = Literal["left", "right"]
Direction = Literal["up", "down", "left", "right"]

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x1, 0x2, 0x4
MOUSEEVENTF_HWHEEL = 0x1000

VIRTUAL_KEYS: dict[str, int] = {
    "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
    "enter": 0x0D, "tab": 0x09, "escape": 0x1B, "space": 0x20, "backspace": 0x08,
    "delete": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
    "page_up": 0x21, "page_down": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    **{f"f{n}": 0x6F + n for n in range(1, 13)},
}  # fmt: skip
EXTENDED_KEYS = frozenset(
    {"win", "delete", "insert", "home", "end", "page_up", "page_down",
     "left", "up", "right", "down"}
)  # fmt: skip


class InputDevice(Protocol):
    def move(self, x: int, y: int) -> None: ...

    def click(self, button: MouseButton, count: int) -> None: ...

    def scroll(self, direction: Direction, notches: int) -> None: ...

    def keys(self, names: Sequence[str]) -> None: ...

    def character(self, char: str) -> None: ...


class _MouseInput(ctypes.Structure):
    _fields_ = (
        ("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    )  # fmt: skip


class _KeyboardInput(ctypes.Structure):
    _fields_ = (
        ("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    )  # fmt: skip


class _InputUnion(ctypes.Union):
    _fields_ = (("mi", _MouseInput), ("ki", _KeyboardInput))


class Input(ctypes.Structure):
    _fields_ = (("type", wintypes.DWORD), ("u", _InputUnion))


def virtual_key(name: str) -> int:
    if name in VIRTUAL_KEYS:
        return VIRTUAL_KEYS[name]
    if len(name) == 1 and name.isascii() and name.isalnum():
        return ord(name.upper())  # A-Z and 0-9 key codes, the same in every layout
    raise ValueError(f"unknown key {name!r}")


def _key(code: int, scan: int, flags: int) -> Input:
    return Input(INPUT_KEYBOARD, _InputUnion(ki=_KeyboardInput(code, scan, flags, 0, 0)))


def key_batch(names: Sequence[str]) -> list[Input]:
    """Press the keys in order and release them in reverse."""

    def event(name: str, up: bool) -> Input:
        flags = KEYEVENTF_EXTENDEDKEY if name in EXTENDED_KEYS else 0
        return _key(virtual_key(name), 0, flags | (KEYEVENTF_KEYUP if up else 0))

    return [event(n, False) for n in names] + [event(n, True) for n in reversed(names)]


def character_batch(char: str) -> list[Input]:
    raw = char.encode("utf-16-le")
    units = [int.from_bytes(raw[i : i + 2], "little") for i in range(0, len(raw), 2)]
    downs = [_key(0, unit, KEYEVENTF_UNICODE) for unit in units]
    return downs + [_key(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP) for unit in units]


def _mouse(flags: int, data: int) -> Input:
    unsigned = data & 0xFFFFFFFF
    return Input(INPUT_MOUSE, _InputUnion(mi=_MouseInput(0, 0, unsigned, flags, 0, 0)))


def send_input(events: Sequence[Input]) -> None:
    if sys.platform != "win32":
        raise OSError("input needs Windows")
    # A private WinDLL: argument types set here must not affect other users of user32.
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    array = (Input * len(events))(*events)
    sent = user32.SendInput(len(events), array, ctypes.sizeof(Input))
    if sent != len(events):
        raise OSError(f"Windows accepted {sent} of {len(events)} input events")


def empty_input() -> None:
    """An event that does nothing. Windows lets a program that just sent input bring a
    window to the front (`screen.WindowsScreen.activate`)."""
    send_input([_mouse(0, 0)])


class WindowsInput:
    def __init__(self) -> None:
        import pyautogui

        self._mouse: Any = pyautogui

    def move(self, x: int, y: int) -> None:
        self._mouse.moveTo(x, y, _pause=False)

    def click(self, button: MouseButton, count: int) -> None:
        # "primary"/"secondary" respect a left-handed mouse setting.
        name = "primary" if button == "left" else "secondary"
        self._mouse.click(button=name, clicks=count, interval=0.05, _pause=False)

    def scroll(self, direction: Direction, notches: int) -> None:
        amount = notches * WHEEL_NOTCH
        if direction in ("up", "down"):
            self._mouse.scroll(amount if direction == "up" else -amount, _pause=False)
        else:
            sign = 1 if direction == "right" else -1
            send_input([_mouse(MOUSEEVENTF_HWHEEL, sign * amount)])

    def keys(self, names: Sequence[str]) -> None:
        assert all(name in MODIFIERS for name in names[:-1])
        send_input(key_batch(names))

    def character(self, char: str) -> None:
        send_input(character_batch(char))
