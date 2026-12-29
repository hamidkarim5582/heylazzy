import json
import re
from pathlib import Path
from typing import get_args

import pytest

from agent.actions.runner import Outcome
from agent.actions.schema import APP_NAMES, KEYS, Click, ElementTarget, TypeText, Wait
from agent.protocol import (
    PROTOCOL_VERSION,
    ActionReport,
    CapturedElement,
    CaptureRequest,
    CaptureResult,
    ConfirmRequest,
    ConfirmResponse,
    ErrorMessage,
    Geometry,
    Hello,
    HelloAck,
    Message,
    ProtocolError,
    Resume,
    RunRequest,
    RunResult,
    RunStateChanged,
    Stop,
    StoppedMessage,
    dump_message,
    parse_message,
)
from agent.safety.policy import Risk, Rule

TOKEN = "t" * 40
BUTTON = CapturedElement(id=1, role="Button", name="Go", box=(0, 0, 10, 10))
GEOMETRY = Geometry(
    monitor_left=-1920, monitor_top=0, monitor_width=1920, monitor_height=1080,
    image_width=1280, image_height=720, scale_x=2 / 3, scale_y=2 / 3,
)  # fmt: skip


def test_hello_round_trip() -> None:
    hello = Hello(client="desktop", protocol_version=PROTOCOL_VERSION, token=TOKEN, app_pid=1)
    assert parse_message(dump_message(hello)) == hello


def test_hello_requires_a_token() -> None:
    raw = json.dumps(
        {"type": "hello", "client": "x", "protocol_version": PROTOCOL_VERSION, "app_pid": 1}
    )
    with pytest.raises(ProtocolError):
        parse_message(raw)


def test_token_is_not_in_repr() -> None:
    hello = Hello(client="desktop", protocol_version=PROTOCOL_VERSION, token=TOKEN, app_pid=1)
    assert TOKEN not in repr(hello)


def test_validation_errors_do_not_echo_input_values() -> None:
    raw = json.dumps({"type": "hello", "client": 5, "protocol_version": 1, "token": TOKEN})
    with pytest.raises(ProtocolError) as info:
        parse_message(raw)
    assert TOKEN not in str(info.value)


def test_parse_picks_type_from_field() -> None:
    raw = '{"type": "hello_ack", "agent_version": "0.1.0", "protocol_version": 2}'
    assert isinstance(parse_message(raw), HelloAck)


def test_capture_messages_round_trip() -> None:
    request = CaptureRequest(id=3, delay_ms=3000)
    result = CaptureResult(
        id=3, capture_id=8, elements=(BUTTON,), screenshot_png_base64="iVBORw0KGgo=",
        geometry=GEOMETRY, tree_text="# 0 elements",
        tree_status="timeout", element_count=0, tree_tokens_estimate=4,
        screenshot_ms=10.5, tree_ms=1500.0,
    )  # fmt: skip
    assert parse_message(dump_message(request)) == request
    assert parse_message(dump_message(result)) == result


@pytest.mark.parametrize("delay", [-1, 10_001])
def test_capture_delay_is_bounded(delay: int) -> None:
    with pytest.raises(ProtocolError):
        parse_message(json.dumps({"type": "capture_request", "id": 1, "delay_ms": delay}))


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "{}",
        '{"type": "launch_missiles"}',
        '{"type": "ping"}',
        '{"type": "ping", "id": 1, "extra": true}',
        '{"type": "capture_result", "id": 1}',
    ],
)
def test_invalid_messages_raise(raw: str) -> None:
    with pytest.raises(ProtocolError):
        parse_message(raw)


def test_error_message_defaults_and_id() -> None:
    error = ErrorMessage(code="internal_error")
    assert parse_message(dump_message(error)) == error
    tagged = ErrorMessage(code="capture_failed", id=9)
    assert parse_message(dump_message(tagged)) == tagged


CLICK = Click(target=ElementTarget(element=3))
MESSAGES: list[Message] = [
    RunRequest(id=1, capture_id=8, actions=(CLICK, TypeText(text="سلام"), Wait(seconds=1))),
    RunRequest(id=1, actions=(Wait(seconds=1),)),
    RunResult(
        id=1,
        reports=(
            ActionReport(action_type="click", outcome="denied", risk=Risk.NEEDS_APPROVAL,
                         rule=Rule.SEND, ms=12.5),
            ActionReport(action_type="type_text", outcome="not_run"),
        ),
    ),
    RunStateChanged(state="paused", index=0, total=2, reason="mouse"),
    ConfirmRequest(id=4, action=CLICK, rule=Rule.SEND, role="Button", name="Send",
                   program="chrome.exe", timeout_s=60),
    ConfirmResponse(id=4, allow=False),
    Stop(id=5),
    StoppedMessage(id=5, was_running=True),
    Resume(),
]  # fmt: skip


@pytest.mark.parametrize("message", MESSAGES, ids=lambda m: m.type)
def test_action_messages_round_trip(message: Message) -> None:
    assert parse_message(dump_message(message)) == message


@pytest.mark.parametrize(
    "raw",
    [
        {"type": "run_request", "id": 1, "actions": []},
        {"type": "run_request", "id": 1, "actions": [{"type": "wait", "seconds": 1}] * 11},
        {"type": "run_request", "id": 1, "actions": [{"type": "launch_missiles"}]},
        {"type": "confirm_response", "id": 1},
        {"type": "stop"},
    ],
)
def test_invalid_action_messages_are_refused(raw: dict[str, object]) -> None:
    with pytest.raises(ProtocolError):
        parse_message(json.dumps(raw))


def _outcomes() -> set[str]:
    return {code for part in get_args(Outcome) for code in (get_args(part) or (part,))}


def test_the_desktop_app_knows_every_code() -> None:
    """Protocol lists and user-facing texts on the TypeScript side cover the Python ones."""
    shared = Path(__file__).resolve().parents[2] / "apps" / "desktop" / "src" / "shared"
    protocol = (shared / "protocol.ts").read_text(encoding="utf-8")
    texts = (shared / "strings.ts").read_text(encoding="utf-8")
    assert f"PROTOCOL_VERSION = {PROTOCOL_VERSION};" in protocol
    codes = _outcomes() | {rule.value for rule in Rule}
    assert {c for c in codes if f"'{c}'" not in protocol} == set()
    assert {c for c in codes if not re.search(rf"\b{c}:", texts)} == set()
    assert {k for k in (*KEYS, *APP_NAMES) if f"'{k}'" not in protocol} == set()
