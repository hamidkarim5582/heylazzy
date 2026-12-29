"""JSON messages exchanged between the desktop app and the agent over the local WebSocket.

Mirrored in `apps/desktop/src/shared/protocol.ts`. Change both files together and bump
`PROTOCOL_VERSION` when a change is not backwards compatible.

Every message is a JSON object with a `type` field that picks the message kind. The first
message on a connection must be `hello` with the session token (safety rule 6).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from agent.actions.runner import Outcome, RunState
from agent.actions.schema import Action
from agent.safety.policy import Risk, Rule

PROTOCOL_VERSION = 3
MAX_CAPTURE_DELAY_MS = 10_000
MAX_ACTIONS_PER_RUN = 10


class _Message(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Hello(_Message):
    """Desktop app -> agent: first message after connecting. Carries the session token."""

    type: Literal["hello"] = "hello"
    client: str
    protocol_version: int
    token: str = Field(repr=False)
    app_pid: int = Field(gt=0)  # the app's windows are off limits for actions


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


class CapturedElement(_Message):
    """One element of the UI tree, for picking a target in the debug panel."""

    id: int
    role: str
    name: str = Field(repr=False)
    box: tuple[int, int, int, int]  # screenshot pixels: left, top, right, bottom


class CaptureResult(_Message):
    """Agent -> desktop app: the screenshot (PNG, base64), the UI tree text and timings."""

    type: Literal["capture_result"] = "capture_result"
    id: int
    capture_id: int  # actions name the capture their targets come from
    elements: tuple[CapturedElement, ...] = Field(repr=False)
    screenshot_png_base64: str = Field(repr=False)
    geometry: Geometry
    tree_text: str = Field(repr=False)
    tree_status: TreeStatus
    element_count: int
    tree_tokens_estimate: int
    screenshot_ms: float
    tree_ms: float


class RunRequest(_Message):
    """Desktop app -> agent: run these actions in order (debug panel)."""

    type: Literal["run_request"] = "run_request"
    id: int
    capture_id: int | None = None  # must be the latest capture; not needed for open_app/wait
    actions: tuple[Action, ...] = Field(min_length=1, max_length=MAX_ACTIONS_PER_RUN)


class ActionReport(_Message):
    action_type: str
    outcome: Outcome
    risk: Risk | None = None
    rule: Rule | None = None
    verified: bool | None = None
    ms: float = 0.0


class RunResult(_Message):
    """Agent -> desktop app: the run is over. One report per requested action."""

    type: Literal["run_result"] = "run_result"
    id: int
    reports: tuple[ActionReport, ...]


class RunStateChanged(_Message):
    type: Literal["run_state"] = "run_state"
    state: RunState
    index: int
    total: int
    reason: Literal["mouse", "keyboard"] | None = None  # why it paused


class ConfirmRequest(_Message):
    """Agent -> desktop app: ask the user. `role`, `name` and `program` are screen content."""

    type: Literal["confirm_request"] = "confirm_request"
    id: int
    action: Action
    rule: Rule
    role: str
    name: str = Field(repr=False)
    program: str
    timeout_s: float


class ConfirmResponse(_Message):
    type: Literal["confirm_response"] = "confirm_response"
    id: int
    allow: bool


class Stop(_Message):
    """Desktop app -> agent: end the run now. Always answered with `stopped`."""

    type: Literal["stop"] = "stop"
    id: int


class StoppedMessage(_Message):
    type: Literal["stopped"] = "stopped"
    id: int
    was_running: bool


class Resume(_Message):
    """Desktop app -> agent: the user wants a paused run to continue."""

    type: Literal["resume"] = "resume"


ErrorCode = Literal[
    "invalid_message", "protocol_mismatch", "unauthorized", "capture_failed", "busy",
    "internal_error",
]  # fmt: skip


class ErrorMessage(_Message):
    """Agent -> desktop app. `code` is stable and translatable; `detail` is for developers.

    `id` echoes the request id when the error answers a specific request.
    """

    type: Literal["error"] = "error"
    code: ErrorCode
    detail: str = ""
    id: int | None = None


Message = Annotated[
    Hello
    | HelloAck
    | Ping
    | Pong
    | CaptureRequest
    | CaptureResult
    | RunRequest
    | RunResult
    | RunStateChanged
    | ConfirmRequest
    | ConfirmResponse
    | Stop
    | StoppedMessage
    | Resume
    | ErrorMessage,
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
