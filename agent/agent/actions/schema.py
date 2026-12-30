"""Action types and their JSON schemas.

Every type needs a schema here, an executor case, a classification in `safety/policy.py`
and a unit test. `ask_user` and `done` never touch the screen: the agent loop handles them
(`loop.py`), so they are `ModelAction`s but not `Action`s, which is what the runner takes.

A target is either an element id from the capture's UI tree or a point in screenshot
pixels. Both only make sense together with the capture they came from, so whoever runs
actions also passes that capture (`actions/runner.py`).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator

MAX_TEXT_CHARS = 2000
MAX_SCROLL_NOTCHES = 20
MAX_WAIT_S = 10.0
MAX_MESSAGE_CHARS = 500

Key = Literal[
    "enter", "tab", "escape", "space", "backspace", "delete", "insert", "home", "end",
    "page_up", "page_down", "up", "down", "left", "right",
    "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
]  # fmt: skip
AppName = Literal["notepad", "explorer", "chrome", "edge"]

KEYS: tuple[str, ...] = get_args(Key)
APP_NAMES: tuple[AppName, ...] = get_args(AppName)
MODIFIERS = ("ctrl", "alt", "shift", "win")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class ElementTarget(_Model):
    element: int = Field(ge=1, description="Element id from the UI tree, e.g. 7 for [7].")


class PointTarget(_Model):
    x: float = Field(ge=0, description="Screenshot pixels from the left.")
    y: float = Field(ge=0, description="Screenshot pixels from the top.")


Target = ElementTarget | PointTarget


class Click(_Model):
    type: Literal["click"] = "click"
    target: Target


class DoubleClick(_Model):
    type: Literal["double_click"] = "double_click"
    target: Target


class RightClick(_Model):
    type: Literal["right_click"] = "right_click"
    target: Target


class TypeText(_Model):
    """Type into `target`, or into the focused field when there is no target."""

    type: Literal["type_text"] = "type_text"
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS, repr=False)
    target: Target | None = None
    replace: bool = Field(default=False, description="Replace the field's whole content.")

    @field_validator("text")
    @classmethod
    def _plain_text(cls, text: str) -> str:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if any((ord(ch) < 32 and ch not in "\n\t") or ord(ch) == 127 for ch in text):
            raise ValueError("control characters are not allowed")
        if any(0xD800 <= ord(ch) <= 0xDFFF for ch in text):
            raise ValueError("text is not valid Unicode")
        return text


class PressKey(_Model):
    type: Literal["press_key"] = "press_key"
    key: Key


class Hotkey(_Model):
    """Modifiers followed by one key, e.g. ["ctrl", "c"]."""

    type: Literal["hotkey"] = "hotkey"
    keys: tuple[str, ...] = Field(min_length=2, max_length=4)

    @field_validator("keys")
    @classmethod
    def _modifiers_then_key(cls, keys: tuple[str, ...]) -> tuple[str, ...]:
        keys = tuple(key.lower() for key in keys)
        *modifiers, last = keys
        if len(set(modifiers)) != len(modifiers) or any(m not in MODIFIERS for m in modifiers):
            raise ValueError(f"keys must start with different modifiers from {MODIFIERS}")
        single = len(last) == 1 and last.isascii() and last.isalnum()
        if not (single or last in KEYS):
            raise ValueError("the last key must be a letter, a digit or a named key")
        return (*sorted(modifiers, key=MODIFIERS.index), last)


class Scroll(_Model):
    type: Literal["scroll"] = "scroll"
    target: Target
    direction: Literal["up", "down", "left", "right"]
    amount: int = Field(default=3, ge=1, le=MAX_SCROLL_NOTCHES, description="Wheel notches.")


class OpenApp(_Model):
    """Known apps only: no paths and no arguments."""

    type: Literal["open_app"] = "open_app"
    app: AppName


class Wait(_Model):
    type: Literal["wait"] = "wait"
    seconds: float = Field(ge=0.1, le=MAX_WAIT_S)


class AskUser(_Model):
    """Ask the user something the task does not say. Never for a password or code."""

    type: Literal["ask_user"] = "ask_user"
    question: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS, repr=False)


class Done(_Model):
    """The task is finished, or cannot be finished. `message` tells the user which."""

    type: Literal["done"] = "done"
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS, repr=False)


Action = Annotated[
    Click | DoubleClick | RightClick | TypeText | PressKey | Hotkey | Scroll | OpenApp | Wait,
    Field(discriminator="type"),
]
ModelAction = Annotated[
    Click
    | DoubleClick
    | RightClick
    | TypeText
    | PressKey
    | Hotkey
    | Scroll
    | OpenApp
    | Wait
    | AskUser
    | Done,
    Field(discriminator="type"),
]
MouseAction = Click | DoubleClick | RightClick | Scroll

ACTION_MODELS: tuple[type[_Model], ...] = (
    Click, DoubleClick, RightClick, TypeText, PressKey, Hotkey, Scroll, OpenApp, Wait,
    AskUser, Done,
)  # fmt: skip
ACTION_TYPES: tuple[str, ...] = tuple(m.model_fields["type"].default for m in ACTION_MODELS)

action_adapter: TypeAdapter[Action] = TypeAdapter(Action)
model_action_adapter: TypeAdapter[ModelAction] = TypeAdapter(ModelAction)


def json_schemas() -> dict[str, dict[str, Any]]:
    """JSON schema per action type (for the model adapters)."""
    return {m.model_fields["type"].default: m.model_json_schema() for m in ACTION_MODELS}
