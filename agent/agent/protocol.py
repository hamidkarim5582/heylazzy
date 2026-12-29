"""JSON messages exchanged between the desktop app and the agent over the local WebSocket.

Mirrored in `apps/desktop/src/shared/protocol.ts`. Change both files together and bump
`PROTOCOL_VERSION` when a change is not backwards compatible.

Every message is a JSON object with a `type` field that picks the message kind. The first
message on a connection must be `hello` with the session token (safety rule 6).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

PROTOCOL_VERSION = 2
MAX_CAPTURE_DELAY_MS = 10_000


class _Message(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Hello(_Message):
    """Desktop app -> agent: first message after connecting. Carries the session token."""

    type: Literal["hello"] = "hello"
    client: str
    protocol_version: int
    token: str = Field(repr=False)


class HelloAck(_Message):
    """Agent -> desktop app: reply to `hello` when the version and token are right."""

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


class CaptureRequest(_Message):
    """Desktop app -> agent: take a screenshot + UI tree (debug view)."""

    type: Literal["capture_request"] = "capture_request"
    id: int
    delay_ms: int = Field(default=0, ge=0, le=MAX_CAPTURE_DELAY_MS)


class Geometry(_Message):
    """Captured monitor (physical pixels) and the downscaled screenshot size."""

    monitor_left: int
    monitor_top: int
    monitor_width: int
    monitor_height: int
    image_width: int
    image_height: int
    scale_x: float
    scale_y: float


TreeStatus = Literal["complete", "limit", "timeout", "busy"]


class CaptureResult(_Message):
    """Agent -> desktop app: the screenshot (PNG, base64), the UI tree text and timings."""

    type: Literal["capture_result"] = "capture_result"
    id: int
    screenshot_png_base64: str = Field(repr=False)
    geometry: Geometry
    tree_text: str = Field(repr=False)
    tree_status: TreeStatus
    element_count: int
    tree_tokens_estimate: int
    screenshot_ms: float
    tree_ms: float


ErrorCode = Literal[
    "invalid_message", "protocol_mismatch", "unauthorized", "capture_failed", "internal_error"
]


class ErrorMessage(_Message):
    """Agent -> desktop app. `code` is stable and translatable; `detail` is for developers.

    `id` echoes the request id when the error answers a specific request.
    """

    type: Literal["error"] = "error"
    code: ErrorCode
    detail: str = ""
    id: int | None = None


Message = Annotated[
    Hello | HelloAck | Ping | Pong | CaptureRequest | CaptureResult | ErrorMessage,
    Field(discriminator="type"),
]

_adapter: TypeAdapter[Message] = TypeAdapter(Message)


class ProtocolError(ValueError):
    """Raised when incoming text is not a valid protocol message."""


def parse_message(raw: str | bytes) -> Message:
    try:
        return _adapter.validate_json(raw)
    except ValidationError as exc:
        raise ProtocolError(_safe_error_text(exc)) from exc


def _safe_error_text(exc: ValidationError) -> str:
    """Validation errors without the input values (they could contain the token)."""
    return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())


def dump_message(message: Message) -> str:
    return message.model_dump_json()
