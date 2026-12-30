"""Action schemas: valid and invalid input for every action type."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from agent.actions.schema import (
    ACTION_TYPES,
    ElementTarget,
    PointTarget,
    action_adapter,
    json_schemas,
    model_action_adapter,
)

E3: dict[str, Any] = {"element": 3}
P: dict[str, Any] = {"x": 10.5, "y": 0}

VALID: list[dict[str, Any]] = [
    {"type": "click", "target": E3},
    {"type": "double_click", "target": P},
    {"type": "right_click", "target": E3},
    {"type": "type_text", "text": "سلام\n\tدنیا"},
    {"type": "type_text", "text": "x", "target": E3, "replace": True},
    {"type": "press_key", "key": "enter"},
    {"type": "hotkey", "keys": ["ctrl", "shift", "tab"]},
    {"type": "scroll", "target": P, "direction": "down", "amount": 20},
    {"type": "open_app", "app": "notepad"},
    {"type": "wait", "seconds": 0.5},
]
FOR_THE_MODEL: list[dict[str, Any]] = [
    {"type": "ask_user", "question": "Which one?"},
    {"type": "done", "message": "ہو گیا"},
]

INVALID: list[dict[str, Any]] = [
    {"type": "launch_missiles"},
    {"type": "click"},
    {"type": "click", "target": {"element": 0}},
    {"type": "click", "target": {"element": 1, "x": 1, "y": 1}},
    {"type": "click", "target": {"x": -1, "y": 5}},
    {"type": "click", "target": {"x": float("nan"), "y": 5}},
    {"type": "click", "target": {"x": float("inf"), "y": 5}},
    {"type": "double_click", "target": {"x": 1}},
    {"type": "right_click", "target": E3, "approved": True},
    {"type": "type_text", "text": ""},
    {"type": "type_text", "text": "x" * 2001},
    {"type": "type_text", "text": "bell\x07"},
    {"type": "type_text", "text": "\x1b[A"},
    {"type": "press_key", "key": "power"},
    {"type": "hotkey", "keys": ["c"]},
    {"type": "hotkey", "keys": ["ctrl", "ctrl", "c"]},
    {"type": "hotkey", "keys": ["c", "ctrl"]},
    {"type": "hotkey", "keys": ["ctrl", "ح"]},
    {"type": "scroll", "target": P, "direction": "sideways"},
    {"type": "scroll", "target": P, "direction": "up", "amount": 21},
    {"type": "open_app", "app": "cmd"},
    {"type": "open_app", "app": "notepad", "arguments": "x"},
    {"type": "open_app", "app": r"C:\Windows\notepad.exe"},
    {"type": "wait", "seconds": 0},
    {"type": "wait", "seconds": 11},
    {"type": "ask_user", "question": ""},
    {"type": "ask_user", "question": "x" * 501},
    {"type": "done"},
    {"type": "done", "message": "x" * 501},
]


@pytest.mark.parametrize("raw", VALID, ids=lambda r: str(r["type"]))
def test_valid_actions_round_trip(raw: dict[str, Any]) -> None:
    action = action_adapter.validate_python(raw)
    assert action_adapter.validate_json(action_adapter.dump_json(action)) == action


@pytest.mark.parametrize("raw", INVALID, ids=lambda r: ascii(r)[:60])
def test_invalid_actions_are_refused(raw: dict[str, Any]) -> None:
    for adapter in (action_adapter, model_action_adapter):
        with pytest.raises(ValidationError):
            adapter.validate_python(raw)


@pytest.mark.parametrize("raw", FOR_THE_MODEL, ids=lambda r: str(r["type"]))
def test_ask_user_and_done_are_for_the_model_only(raw: dict[str, Any]) -> None:
    action = model_action_adapter.validate_python(raw)
    assert model_action_adapter.validate_json(model_action_adapter.dump_json(action)) == action
    with pytest.raises(ValidationError):
        action_adapter.validate_python(raw)  # the runner never gets them


def test_every_type_has_valid_and_invalid_cases_and_a_schema() -> None:
    assert {r["type"] for r in VALID + FOR_THE_MODEL} == set(ACTION_TYPES) == set(json_schemas())
    assert set(ACTION_TYPES) <= {r["type"] for r in INVALID}


def test_targets_are_told_apart() -> None:
    by_id: Any = action_adapter.validate_python({"type": "click", "target": E3})
    by_point: Any = action_adapter.validate_python({"type": "click", "target": P})
    assert isinstance(by_id.target, ElementTarget)
    assert isinstance(by_point.target, PointTarget)


def test_text_and_hotkeys_are_normalised() -> None:
    text: Any = action_adapter.validate_python({"type": "type_text", "text": "a\r\nb\rc"})
    assert text.text == "a\nb\nc"
    keys: Any = action_adapter.validate_python({"type": "hotkey", "keys": ["Shift", "CTRL", "T"]})
    assert keys.keys == ("ctrl", "shift", "t")


def test_typed_text_is_not_in_repr() -> None:
    action = action_adapter.validate_python({"type": "type_text", "text": "private words"})
    assert "private" not in repr(action)
