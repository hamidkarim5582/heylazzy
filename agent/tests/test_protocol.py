import pytest

from agent.protocol import (
    PROTOCOL_VERSION,
    ErrorMessage,
    Hello,
    HelloAck,
    ProtocolError,
    dump_message,
    parse_message,
)


def test_hello_round_trip() -> None:
    hello = Hello(client="desktop", protocol_version=PROTOCOL_VERSION)
    assert parse_message(dump_message(hello)) == hello


def test_parse_picks_type_from_field() -> None:
    raw = '{"type": "hello_ack", "agent_version": "0.1.0", "protocol_version": 1}'
    assert isinstance(parse_message(raw), HelloAck)


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "{}",
        '{"type": "launch_missiles"}',
        '{"type": "ping"}',
        '{"type": "ping", "id": 1, "extra": true}',
    ],
)
def test_invalid_messages_raise(raw: str) -> None:
    with pytest.raises(ProtocolError):
        parse_message(raw)


def test_error_message_defaults() -> None:
    error = ErrorMessage(code="internal_error")
    assert parse_message(dump_message(error)) == error
