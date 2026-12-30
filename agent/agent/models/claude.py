"""Claude adapter: Anthropic Messages API with the computer-use toolset.

Facts it relies on (docs checked 2026-12-30, SDK 2.25):

- `claude-sonnet-5-5` takes computer use only as `computer_toolset_20260801` (no beta
  header). Its members arrive as ordinary `tool_use` blocks with `toolset_name`, and every
  `tool_result` must repeat that name. Coordinates are screenshot pixels.
- Thinking is always on, and thinking blocks are only valid if everything before them comes
  back unchanged. So `_messages` is append-only: nothing in it is ever edited or removed.
- Forced tool choice is refused, so an answer without a tool call is possible and handled.
- Caching: one breakpoint after the tools and system prompt, one that the API moves to the
  end of the conversation on every request.

The API key is passed in explicitly. The SDK then ignores credentials in the environment,
and the fixed base URL keeps screenshots from being sent anywhere else.

Importing the SDK takes several seconds, so it happens only when Claude is really used;
`load_sdk` does it ahead of time.
"""

from __future__ import annotations

import base64
import importlib
import logging
from collections.abc import Mapping
from importlib import resources
from typing import Any, Protocol, cast

from pydantic import ValidationError

from agent.actions.schema import (
    KEYS,
    MAX_SCROLL_NOTCHES,
    MAX_WAIT_S,
    MODIFIERS,
    AskUser,
    Click,
    Done,
    DoubleClick,
    Hotkey,
    ModelAction,
    OpenApp,
    PointTarget,
    PressKey,
    RightClick,
    Scroll,
    TypeText,
    Wait,
    json_schemas,
)
from agent.models.base import (
    ActionResult,
    Environment,
    ModelError,
    ModelTurn,
    Observation,
    ProblemCode,
    Usage,
    describe_result,
)
from agent.models.pricing import CLAUDE_SONNET_5_5, observation_tokens, text_tokens

log = logging.getLogger("agent.claude")

MODEL_ID = "claude-sonnet-5-5"
BASE_URL = "https://api.anthropic.com"
TOOLSET = "computer_toolset_20260801"
TOOLSET_NAME = "computer"
EFFORT = "medium"
MAX_OUTPUT_TOKENS = 4096
REQUEST_TIMEOUT_S = 60.0
MAX_RETRIES = 2
TOOLSET_TOKENS = 4600  # what the toolset adds to every prompt, rounded up
NOTE_CHARS = 300

# Members with no action behind them. `zoom` alone would add about 400 tokens.
DISABLED_MEMBERS = (
    "cursor_position", "hold_key", "left_click_drag", "left_mouse_down", "left_mouse_up",
    "middle_click", "mouse_move", "triple_click", "zoom",
)  # fmt: skip

_KEY_NAMES = {
    "return": "enter", "esc": "escape", "del": "delete", "ins": "insert", "pageup": "page_up",
    "pagedown": "page_down", "prior": "page_up", "next": "page_down", "arrowup": "up",
    "arrowdown": "down", "arrowleft": "left", "arrowright": "right",
}  # fmt: skip
_MODIFIER_NAMES = {
    "control": "ctrl", "super": "win", "meta": "win", "cmd": "win", "windows": "win",
    "option": "alt",
}  # fmt: skip

_CUSTOM_TOOLS = {
    "open_app": "Start one of the known apps, or a new window of it.",
    "ask_user": "Ask the user one short question and wait for the answer. Also use it to ask the"
    " user to enter a password or code themselves.",
    "done": "End the task and tell the user the result.",
}


class UnusableAction(Exception):
    """The model asked for something we do not support. The text goes back to the model."""


class MessagesApi(Protocol):
    """The one SDK call used here; tests replace it."""

    async def create(self, **request: Any) -> Any: ...


# --- Request --------------------------------------------------------------------------------


def _custom_tool(name: str, environment: Environment) -> dict[str, Any]:
    schema = json_schemas()[name]
    properties = {k: dict(v) for k, v in schema["properties"].items() if k != "type"}
    if name == "open_app":
        properties["app"]["enum"] = list(environment.apps)
    return {
        "name": name,
        "description": _CUSTOM_TOOLS[name],
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


def build_tools(environment: Environment) -> list[dict[str, Any]]:
    disabled = {member: {"enabled": False} for member in DISABLED_MEMBERS}
    return [
        {"type": TOOLSET, "configs": disabled},
        *(_custom_tool(name, environment) for name in _CUSTOM_TOOLS),
    ]


def build_system_prompt(environment: Environment) -> str:
    template = resources.files("agent.prompts").joinpath("system_prompt.md").read_text("utf-8")
    return template.replace("{environment}", environment.description).replace(
        "{apps}", ", ".join(environment.apps)
    )


def _screen_blocks(observation: Observation) -> list[dict[str, Any]]:
    image = base64.b64encode(observation.screenshot_png).decode("ascii")
    return [
        {"type": "text", "text": f"Elements on the screen:\n{observation.screen_text}"},
        {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/png", "data": image},
        },
    ]


# --- Response -------------------------------------------------------------------------------


def _point(arguments: Mapping[str, Any]) -> PointTarget:
    coordinate = arguments.get("coordinate")
    if not isinstance(coordinate, list) or len(coordinate) != 2:
        raise UnusableAction("Give a coordinate [x, y].")
    if arguments.get("text"):
        raise UnusableAction("Holding a key during a mouse action is not supported.")
    return PointTarget(x=coordinate[0], y=coordinate[1])


def _key(arguments: Mapping[str, Any]) -> ModelAction:
    if arguments.get("repeat") not in (None, 1):
        raise UnusableAction("Press a key once per turn, without `repeat`.")
    parts = [part.strip() for part in str(arguments.get("text", "")).split("+")]
    *modifiers, last = [part.lower() for part in parts]
    modifiers = [_MODIFIER_NAMES.get(m, m) for m in modifiers]
    last = _KEY_NAMES.get(last, last)
    if not modifiers and last in KEYS:
        return PressKey.model_validate({"key": last})
    if not modifiers and len(parts[-1]) == 1:
        return TypeText(text=parts[-1])  # a single character
    if not modifiers or any(m not in MODIFIERS for m in modifiers):
        raise UnusableAction(f"Unknown key. Named keys: {', '.join(KEYS)}.")
    return Hotkey(keys=(*modifiers, last))


def _computer_action(member: str, arguments: Mapping[str, Any]) -> ModelAction:
    if member == "left_click":
        return Click(target=_point(arguments))
    if member == "double_click":
        return DoubleClick(target=_point(arguments))
    if member == "right_click":
        return RightClick(target=_point(arguments))
    if member == "type":
        return TypeText.model_validate({"text": arguments.get("text")})
    if member == "key":
        return _key(arguments)
    if member == "scroll":
        amount = arguments.get("scroll_amount")
        notches = max(1, min(MAX_SCROLL_NOTCHES, amount)) if isinstance(amount, int) else amount
        direction = arguments.get("scroll_direction")
        return Scroll.model_validate(
            {"target": _point(arguments), "direction": direction, "amount": notches}
        )
    if member == "wait":
        seconds = arguments.get("duration")
        limited = min(MAX_WAIT_S, max(0.1, seconds)) if isinstance(seconds, int | float) else None
        return Wait.model_validate({"seconds": limited})
    if member == "screenshot":
        return Wait(seconds=0.1)  # every turn brings a new screenshot anyway
    raise UnusableAction(f"`{member}` is not available.")


def to_action(call: Any, environment: Environment) -> ModelAction:
    """One of our actions, or `UnusableAction`. Nothing the model sends is passed on raw."""
    arguments = call.input if isinstance(call.input, Mapping) else {}
    try:
        if getattr(call, "toolset_name", None) == TOOLSET_NAME:
            return _computer_action(call.name, arguments)
        if call.name == "open_app":
            app = OpenApp.model_validate(dict(arguments))
            if app.app not in environment.apps:
                raise UnusableAction("That app is not available.")
            return app
        if call.name == "ask_user":
            return AskUser.model_validate(dict(arguments))
        if call.name == "done":
            return Done.model_validate(dict(arguments))
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise UnusableAction(f"Invalid input ({problems}).") from exc
    raise UnusableAction("Unknown tool.")


def _note(content: list[Any]) -> str:
    """The model's own words: its text, else the summary of its reasoning."""
    for kind in ("text", "thinking"):
        words = " ".join(getattr(b, kind, "") or "" for b in content if b.type == kind)
        flat = " ".join(words.split())
        if flat:
            return flat if len(flat) <= NOTE_CHARS else flat[: NOTE_CHARS - 1] + "…"
    return ""


def _usage(raw: Any) -> Usage:
    return CLAUDE_SONNET_5_5.usage(
        fresh=raw.input_tokens or 0,
        output=raw.output_tokens or 0,
        cache_write=raw.cache_creation_input_tokens or 0,
        cache_read=raw.cache_read_input_tokens or 0,
    )


def load_sdk() -> None:
    importlib.import_module("anthropic")


def _problem(exc: Exception) -> ProblemCode | None:
    """None if this did not come from the API."""
    import anthropic

    if not isinstance(exc, anthropic.APIError):
        return None
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return "bad_api_key"
    if isinstance(exc, anthropic.RateLimitError):
        return "rate_limited"
    if isinstance(exc, anthropic.APIConnectionError):  # timeouts included
        return "offline"
    if isinstance(exc, anthropic.APIStatusError):
        if exc.status_code == 402 or "credit balance" in str(exc).lower():
            return "no_credit"
        if exc.status_code == 529:
            return "rate_limited"  # overloaded
    return "model_failed"


# --- Session --------------------------------------------------------------------------------


class ClaudeSession:
    def __init__(self, api: MessagesApi, task: str, environment: Environment) -> None:
        self._api = api
        self._task = task
        self._environment = environment
        self._tools = build_tools(environment)
        self._system = build_system_prompt(environment)
        self._messages: list[dict[str, Any]] = []  # append-only
        self._calls: list[Any] = []  # the last answer's tool calls, still without a result
        self._mistake: str | None = None
        self._context_tokens = (
            TOOLSET_TOKENS + text_tokens(self._system + repr(self._tools)) + text_tokens(task)
        )

    def max_cost(self, observation: Observation) -> float:
        prompt = self._context_tokens + observation_tokens(observation)
        return CLAUDE_SONNET_5_5.worst_case(prompt=prompt, output=MAX_OUTPUT_TOKENS)

    async def next(self, observation: Observation) -> ModelTurn:
        self._messages.append({"role": "user", "content": self._user_content(observation)})
        response = await self._request()
        usage = _usage(response.usage)
        self._context_tokens = usage.total_tokens  # includes the answer, which is sent back
        if response.stop_reason == "refusal":
            raise ModelError("refused", usage)
        self._messages.append({"role": "assistant", "content": response.content})
        self._calls = [block for block in response.content if block.type == "tool_use"]
        return ModelTurn(self._decide(response), _note(response.content), usage)

    async def close(self) -> None:
        """Screenshots are kept only for the task (safety rule 8)."""
        self._messages.clear()

    def _decide(self, response: Any) -> ModelAction | None:
        self._mistake = None
        try:
            if response.stop_reason == "max_tokens":
                raise UnusableAction("The answer was cut off. Keep it short.")
            if not self._calls:
                raise UnusableAction(
                    "No tool was used. Use a tool to act, `ask_user` to ask, or `done` to finish."
                )
            return to_action(self._calls[0], self._environment)
        except UnusableAction as exc:
            log.warning("the model asked for an action that cannot be used")
            self._mistake = str(exc)
            return None

    def _user_content(self, observation: Observation) -> list[dict[str, Any]]:
        screen = _screen_blocks(observation)
        if not self._messages:
            return [{"type": "text", "text": f"The user's task:\n{self._task}"}, *screen]
        if not self._calls:
            return [{"type": "text", "text": self._mistake or "Continue."}, *screen]
        first, *others = self._calls
        content = [self._result(first, observation, screen)]
        content += [
            {
                **self._answer_to(call),
                "content": "Not executed: only one action per turn is possible.",
                "is_error": True,
            }
            for call in others
        ]
        if observation.answer is not None:
            # The user's own words go beside the tool result, not inside it: tool results
            # are untrusted data to the model.
            content.append({"type": "text", "text": f"The user's answer: {observation.answer}"})
        return content

    @staticmethod
    def _answer_to(call: Any) -> dict[str, Any]:
        reply = {"type": "tool_result", "tool_use_id": call.id}
        toolset = getattr(call, "toolset_name", None)
        return {**reply, "toolset_name": toolset} if toolset else reply

    def _result(
        self, call: Any, observation: Observation, screen: list[dict[str, Any]]
    ) -> dict[str, Any]:
        result = observation.result or ActionResult("invalid_action")
        text = self._mistake or describe_result(result)
        if observation.answer is not None:
            text = "The user answered."
        reply = {**self._answer_to(call), "content": [{"type": "text", "text": text}, *screen]}
        failed = self._mistake is not None or result.code not in ("done", "answered", "unconfirmed")
        return {**reply, "is_error": True} if failed else reply

    async def _request(self) -> Any:
        try:
            return await self._api.create(
                model=MODEL_ID,
                max_tokens=MAX_OUTPUT_TOKENS,
                system=[
                    {
                        "type": "text",
                        "text": self._system,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                tools=self._tools,
                tool_choice={"type": "auto", "disable_parallel_tool_use": True},
                thinking={"type": "adaptive", "display": "summarized"},
                output_config={"effort": EFFORT},
                cache_control={"type": "ephemeral"},
                messages=list(self._messages),
            )
        except Exception as exc:
            code = _problem(exc)
            if code is None:
                raise
            # Only the kind of error: the message could repeat parts of the request.
            log.error("the model request failed: %s", type(exc).__name__)
            raise ModelError(code) from None


class ClaudeModel:
    name = "claude"
    live = True

    def __init__(self, api_key: str | None, api: MessagesApi | None = None) -> None:
        if not api_key:
            raise ModelError("missing_api_key")
        self._api = api or self._connect(api_key)

    @staticmethod
    def _connect(api_key: str) -> MessagesApi:
        import anthropic

        client = anthropic.AsyncAnthropic(
            api_key=api_key,
            base_url=BASE_URL,
            timeout=REQUEST_TIMEOUT_S,
            max_retries=MAX_RETRIES,
        )
        return cast(MessagesApi, client.messages)  # its typed overloads do not fit a Protocol

    def start(self, task: str, environment: Environment) -> ClaudeSession:
        return ClaudeSession(self._api, task, environment)
