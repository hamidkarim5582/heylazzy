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
from agent.actions.schema import Action, ModelAction
from agent.loop import End, Phase
from agent.models.base import ProblemCode
from agent.safety.policy import Risk, Rule

PROTOCOL_VERSION = 5
MAX_CAPTURE_DELAY_MS = 10_000
MAX_ACTIONS_PER_RUN = 10
MAX_TASK_CHARS = 2000
MAX_ANSWER_CHARS = 1000


class _Message(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Hello(_Message):
    """Desktop app -> agent: first message after connecting. Carries the session token."""

    type: Literal["hello"] = "hello"
    client: str
    protocol_version: int
    token: str = Field(repr=False)
    app_pid: int = Field(gt=0)  # the app's windows are off limits for actions


class ScriptInfo(_Message):
    """A script for `AGENT_MODEL=scripted`, for the picker in the command box."""

    id: str
    title: str
    task: str


class ModelInfo(_Message):
    """Which model runs tasks, and what is in the way, if anything. Never the API key."""

    name: str
    live: bool  # an AI chooses the actions: costs money, needs the test account
    problem: ProblemCode | None = None
    account: str  # the Windows account the agent runs in
    account_confirmed: bool
    budget_usd: float
    max_steps: int
    scripts: tuple[ScriptInfo, ...] = ()


class HelloAck(_Message):
    """Agent -> desktop app: reply to `hello` when the version and token are right."""

    type: Literal["hello_ack"] = "hello_ack"
    agent_version: str
    protocol_version: int
    model: ModelInfo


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
    reason: Literal["mouse", "keyboard", "button"] | None = None  # why it paused


class TaskRequest(_Message):
    """Desktop app -> agent: carry out a task. `script` only with the scripted model."""

    type: Literal["task_request"] = "task_request"
    id: int
    task: str = Field(default="", max_length=MAX_TASK_CHARS, repr=False)
    script: str | None = None


class TaskStep(_Message):
    """Agent -> desktop app: the current step, sent again whenever it changes.

    `program`, `window` and `note` can contain screen content.
    """

    type: Literal["task_step"] = "task_step"
    step: int
    phase: Phase
    program: str
    window: str = Field(repr=False)
    elements: int
    suspicious: bool
    action: ModelAction | None = None
    note: str = Field(default="", repr=False)
    outcome: Outcome | Literal["invalid_action", "answered", "user_took_over"] | None = None
    risk: Risk | None = None
    rule: Rule | None = None
    verified: bool | None = None
    step_cost_usd: float
    total_cost_usd: float


class UserQuestion(_Message):
    """Agent -> desktop app: the model asks the user something.

    With `secret`, the user enters the value into the other program, not here. `refused`:
    the last answer looked like a password or number and was thrown away.
    """

    type: Literal["user_question"] = "user_question"
    id: int
    question: str = Field(repr=False)
    secret: bool
    refused: bool


class UserAnswer(_Message):
    """Desktop app -> agent. `text` is None if the user closed the question."""

    type: Literal["user_answer"] = "user_answer"
    id: int
    text: str | None = Field(default=None, max_length=MAX_ANSWER_CHARS, repr=False)


class TaskResult(_Message):
    """Agent -> desktop app: the task is over, or did not start (`not_started`)."""

    type: Literal["task_result"] = "task_result"
    id: int
    end: End
    problem: ProblemCode | None = None
    message: str = Field(default="", repr=False)
    steps: int = 0
    tokens: int = 0
    cost_usd: float = 0.0


class ConfirmAccount(_Message):
    """Desktop app -> agent: the user confirmed that `account` is the test account."""

    type: Literal["confirm_account"] = "confirm_account"
    id: int
    account: str


class AccountConfirmed(_Message):
    type: Literal["account_confirmed"] = "account_confirmed"
    id: int
    ok: bool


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


class Pause(_Message):
    """Desktop app -> agent: the user pressed Pause."""

    type: Literal["pause"] = "pause"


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
    | TaskRequest
    | TaskStep
    | UserQuestion
    | UserAnswer
    | TaskResult
    | ConfirmAccount
    | AccountConfirmed
    | ConfirmRequest
    | ConfirmResponse
    | Stop
    | StoppedMessage
    | Pause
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
