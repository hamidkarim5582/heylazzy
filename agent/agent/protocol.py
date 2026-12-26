"""JSON messages exchanged between the desktop app and the agent over the local WebSocket.

Mirrored in `apps/desktop/src/shared/protocol.ts`. Change both files together and bump
`PROTOCOL_VERSION` when a change is not backwards compatible.

Every message is a JSON object with a `type` field that picks the message kind.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

PROTOCOL_VERSION = 1


class _Message(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Hello(_Message):
    """Desktop app -> agent: first message after connecting."""

    type: Literal["hello"] = "hello"
    client: str
    protocol_version: int


class HelloAck(_Message):
    """Agent -> desktop app: reply to `hello` when the protocol versions match."""

    type: Literal["hello_ack"] = "hello_ack"
    agent_version: str
    protocol_version: int


class Ping(_Message):
    """Either side: liveness check. The other side answers with `pong` and the same id."""

    type: Literal["ping"] = "ping"
    id: int


class Pong(_Message):
    type: Literal["pong"] = "pong"
    id: int


ErrorCode = Literal["invalid_message", "protocol_mismatch", "internal_error"]


class ErrorMessage(_Message):
    """Agent -> desktop app. `code` is stable and translatable; `detail` is for developers."""

    type: Literal["error"] = "error"
    code: ErrorCode
    detail: str = ""


Message = Annotated[
    Hello | HelloAck | Ping | Pong | ErrorMessage,
    Field(discriminator="type"),
]

_adapter: TypeAdapter[Message] = TypeAdapter(Message)


class ProtocolError(ValueError):
    """Raised when incoming text is not a valid protocol message."""


def parse_message(raw: str | bytes) -> Message:
    try:
        return _adapter.validate_json(raw)
    except ValidationError as exc:
        raise ProtocolError(str(exc)) from exc


def dump_message(message: Message) -> str:
    return message.model_dump_json()
