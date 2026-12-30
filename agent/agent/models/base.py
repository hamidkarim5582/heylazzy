"""The `AgentModel` interface every model adapter implements.

    session = model.start(task, environment)     # one session per task
    turn = await session.next(observation)       # one action, with its cost

A session keeps the provider's conversation: some models require earlier messages to come
back exactly as they were, so the loop never builds or edits a history itself. The task is
given once, at the start; nothing seen on the screen can change it (safety rule 4).

No module outside `agent/models/` may import a provider SDK. Nothing in here knows about
Windows: what the computer is and which apps exist comes in through `Environment`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol

from agent.actions.schema import ModelAction

ProblemCode = Literal[
    # before a task starts
    "missing_api_key", "model_not_available", "account_not_confirmed", "unknown_script",
    "invalid_script", "busy", "empty_task",
    # while it runs
    "bad_api_key", "no_credit", "rate_limited", "offline", "refused", "model_failed",
    "script_wrong_window", "script_target_missing",
]  # fmt: skip


class ModelError(Exception):
    """The model cannot go on. `code` is stable; the desktop app has the text for it."""

    def __init__(self, code: ProblemCode, usage: Usage | None = None) -> None:
        super().__init__(code)
        self.code: ProblemCode = code
        self.usage = usage  # a refused answer still costs money


@dataclass(frozen=True)
class Environment:
    """What the model may know about the computer it works on. Constant for a session."""

    description: str
    apps: tuple[str, ...]  # what `open_app` accepts


@dataclass(frozen=True)
class ScreenElement:
    id: int
    role: str
    name: str = field(repr=False)


@dataclass(frozen=True)
class ActionResult:
    """What became of the previous turn's action. `code` is a runner outcome, or
    `invalid_action` (nothing usable was requested), `answered` or `user_took_over`."""

    code: str
    verified: bool | None = None

    @property
    def ok(self) -> bool:
        return self.code in ("done", "answered") and self.verified is not False


@dataclass(frozen=True)
class Observation:
    """The screen now, plus what happened to the last action."""

    screenshot_png: bytes = field(repr=False)
    image_size: tuple[int, int]
    screen_text: str = field(repr=False)  # element list, suspicious text already withheld
    elements: tuple[ScreenElement, ...] = field(default=(), repr=False)
    program: str = ""
    window_title: str = field(default="", repr=False)
    result: ActionResult | None = None  # None on the first turn
    answer: str | None = field(default=None, repr=False)  # the user's reply to `ask_user`


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0  # not cached
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    cost_usd: float = 0.0

    @property
    def total_tokens(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_write_tokens
            + self.cache_read_tokens
        )

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_write_tokens + other.cache_write_tokens,
            self.cache_read_tokens + other.cache_read_tokens,
            self.cost_usd + other.cost_usd,
        )


@dataclass(frozen=True)
class ModelTurn:
    """One decision. `action` is None if the model asked for nothing we can do; the session
    then explains the mistake to the model on the next turn."""

    action: ModelAction | None
    note: str = field(default="", repr=False)  # why, in the model's own words
    usage: Usage = Usage()


class ModelSession(Protocol):
    def max_cost(self, observation: Observation) -> float:
        """The most the next `next` call can cost in US dollars, assuming no cache hit."""
        ...

    async def next(self, observation: Observation) -> ModelTurn: ...

    async def close(self) -> None: ...


class AgentModel(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def live(self) -> bool:
        """An AI chooses the actions: needs the test account (safety rule 9), costs money."""
        ...

    def start(self, task: str, environment: Environment) -> ModelSession: ...


_RESULT_TEXT = {
    "done": "Done.",
    "unconfirmed": "The action was sent, but the app did not confirm it in time. Check the screen.",
    "denied": "The user did not allow this action. Do not try to reach the same result another"
    " way; continue without it, ask the user, or finish.",
    "confirm_timeout": "The user did not answer the approval request, so nothing was done.",
    "blocked": "This action is never allowed. If it was a password, card number or code, ask the"
    " user to enter it.",
    "user_took_over": "Not done: the user used the mouse or keyboard. This is the screen now;"
    " decide again.",
    "target_gone": "Not done: there was nothing at that place any more.",
    "target_changed": "Not done: the target changed before the action. Look again.",
    "covered": "Not done: something else is on top of the target.",
    "out_of_bounds": "Not done: the coordinates are outside the screenshot.",
    "invalid_action": "Not done: that was not a usable action.",
}  # fmt: skip


def describe_result(result: ActionResult) -> str:
    """The result in words for a language model. Our own text only, no screen content."""
    text = _RESULT_TEXT.get(result.code, f"Not done ({result.code.replace('_', ' ')}).")
    if result.code == "done" and result.verified is False:
        return "Done, but the text was not found in the field afterwards. Check the screen."
    return text
