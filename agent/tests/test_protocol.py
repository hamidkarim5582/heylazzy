import json

import pytest

from agent.protocol import (
    PROTOCOL_VERSION,
    CaptureRequest,
    CaptureResult,
    ErrorMessage,
    Geometry,
    Hello,
    HelloAck,
    ProtocolError,
    dump_message,
    parse_message,
)

TOKEN = "t" * 40
GEOMETRY = Geometry(
    monitor_left=-1920, monitor_top=0, monitor_width=1920, monitor_height=1080,
    image_width=1280, image_height=720, scale_x=2 / 3, scale_y=2 / 3,
)  # fmt: skip


def test_hello_round_trip() -> None:
    hello = Hello(client="desktop", protocol_version=PROTOCOL_VERSION, token=TOKEN)
    assert parse_message(dump_message(hello)) == hello


def test_hello_requires_a_token() -> None:
    raw = json.dumps({"type": "hello", "client": "x", "protocol_version": PROTOCOL_VERSION})
    with pytest.raises(ProtocolError):
        parse_message(raw)


def test_token_is_not_in_repr() -> None:
    hello = Hello(client="desktop", protocol_version=PROTOCOL_VERSION, token=TOKEN)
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
        id=3, screenshot_png_base64="iVBORw0KGgo=", geometry=GEOMETRY, tree_text="# 0 elements",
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
