"""Input events are built correctly. Nothing is sent: `send_input` is never called here."""

from __future__ import annotations

import ctypes

import pytest

from agent.actions.input import (
    EXTENDED_KEYS,
    KEYEVENTF_EXTENDEDKEY,
    KEYEVENTF_KEYUP,
    KEYEVENTF_UNICODE,
    Input,
    character_batch,
    key_batch,
    virtual_key,
)  # fmt: skip
from agent.actions.schema import KEYS, MODIFIERS


def keys(batch: list[Input]) -> list[tuple[int, int, int]]:
    return [(e.u.ki.wVk, e.u.ki.wScan, e.u.ki.dwFlags) for e in batch]


def test_structure_size_matches_windows() -> None:
    assert ctypes.sizeof(Input) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)


def test_every_named_key_has_a_code() -> None:
    codes = [virtual_key(name) for name in (*KEYS, *MODIFIERS)]
    assert len(set(codes)) == len(codes)
    with pytest.raises(ValueError):
        virtual_key("nope")


def test_combination_is_pressed_in_order_and_released_in_reverse() -> None:
    up = KEYEVENTF_KEYUP
    assert keys(key_batch(["ctrl", "c"])) == [
        (0x11, 0, 0), (0x43, 0, 0), (0x43, 0, up), (0x11, 0, up),
    ]  # fmt: skip


@pytest.mark.parametrize("name", [*KEYS, *MODIFIERS])
def test_no_key_is_ever_left_down(name: str) -> None:
    batch = keys(key_batch([name]))
    assert [code for code, _, flags in batch if not flags & KEYEVENTF_KEYUP] == [
        code for code, _, flags in batch if flags & KEYEVENTF_KEYUP
    ]
    assert all(bool(f & KEYEVENTF_EXTENDEDKEY) == (name in EXTENDED_KEYS) for _, _, f in batch)


@pytest.mark.parametrize(("char", "units"), [("a", 1), ("س", 1), ("👋", 2)])
def test_characters_are_sent_as_unicode(char: str, units: int) -> None:
    batch = keys(character_batch(char))
    assert len(batch) == 2 * units
    assert all(code == 0 and flags & KEYEVENTF_UNICODE for code, _, flags in batch)
    raw = b"".join(scan.to_bytes(2, "little") for _, scan, _ in batch[:units])
    assert raw.decode("utf-16-le") == char
