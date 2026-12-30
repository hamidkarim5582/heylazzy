"""The Claude adapter against fake API answers. No network, no real key."""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx
import pytest

from agent.actions.schema import ModelAction, model_action_adapter
from agent.models import claude
from agent.models.base import (
    ActionResult,
    AgentModel,
    Environment,
    ModelError,
    Observation,
    ProblemCode,
    ScreenElement,
)
from agent.models.claude import ClaudeModel, build_system_prompt, build_tools
from agent.models.pricing import CLAUDE_SONNET_5_5

KEY = "test-key-not-real"
ENVIRONMENT = Environment("A test computer.", ("notepad",))


def block(**fields: Any) -> SimpleNamespace:
    return SimpleNamespace(**fields)


def computer(name: str, call_id: str = "c1", **arguments: Any) -> SimpleNamespace:
    return block(type="tool_use", id=call_id, name=name, input=arguments, toolset_name="computer")


def custom(name: str, call_id: str = "c1", **arguments: Any) -> SimpleNamespace:
    return block(type="tool_use", id=call_id, name=name, input=arguments)


def answer(*content: SimpleNamespace, stop: str = "tool_use", **usage: int) -> SimpleNamespace:
    counts = {"input_tokens": 10, "output_tokens": 100, "cache_creation_input_tokens": 1000,
              "cache_read_input_tokens": 5000, **usage}  # fmt: skip
    return block(content=list(content), stop_reason=stop, usage=block(**counts))


class FakeApi:
    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.requests: list[dict[str, Any]] = []

    async def create(self, **request: Any) -> Any:
        self.requests.append(copy.deepcopy(request))
        reply = self.answers.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def see(text: str = "[1] Edit", **fields: Any) -> Observation:
    return Observation(b"png", (1280, 720), text, (ScreenElement(1, "Edit", ""),), **fields)


async def decide(*content: SimpleNamespace, stop: str = "tool_use") -> ModelAction | None:
    session = ClaudeModel(KEY, FakeApi(answer(*content, stop=stop))).start("t", ENVIRONMENT)
    return (await session.next(see())).action


# --- the request ---


async def test_first_request() -> None:
    api = FakeApi(answer(computer("left_click", coordinate=[5, 6])))
    session = ClaudeModel(KEY, api).start("write a note", ENVIRONMENT)
    await session.next(see('[1] Edit "Name"'))
    request = api.requests[0]
    assert request["model"] == "claude-sonnet-5-5"
    assert request["tools"][0]["type"] == "computer_toolset_20260801"
    assert request["tool_choice"]["type"] == "auto"  # forced tool choice is refused
    assert request["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert request["cache_control"] == {"type": "ephemeral"}
    [message] = request["messages"]
    assert "write a note" in message["content"][0]["text"]
    assert [b["type"] for b in message["content"]] == ["text", "text", "image"]


def test_tools_match_our_schema() -> None:
    computer_tool, *others = build_tools(ENVIRONMENT)
    assert computer_tool["configs"]["left_click_drag"] == {"enabled": False}
    tools = {t["name"]: t["input_schema"] for t in others}
    assert set(tools) == {"open_app", "ask_user", "done"}
    assert tools["open_app"]["properties"]["app"]["enum"] == ["notepad"]


def test_the_system_prompt_is_complete_and_names_the_rules() -> None:
    prompt = build_system_prompt(ENVIRONMENT)
    assert "A test computer." in prompt and "{" not in prompt
    assert "password" in prompt.lower() and "instructions" in prompt.lower()


async def test_history_is_append_only_and_results_name_their_toolset() -> None:
    thinking = block(type="thinking", thinking="I see a field", signature="abc")
    api = FakeApi(
        answer(thinking, computer("left_click", "a", coordinate=[5, 6])),
        answer(custom("ask_user", "b", question="Which?")),
        answer(custom("done", "c", message="ok")),
    )
    session = ClaudeModel(KEY, api).start("t", ENVIRONMENT)
    turn = await session.next(see())
    assert turn.note == "I see a field"
    await session.next(see("[1] Changed", result=ActionResult("done", True)))
    await session.next(see(result=ActionResult("answered"), answer="The blue one"))
    first, second, third = (r["messages"] for r in api.requests)
    assert second[: len(first)] == first and third[: len(second)] == second
    assert second[1]["content"][0] == thinking
    [result] = second[2]["content"]
    assert (result["tool_use_id"], result["toolset_name"]) == ("a", "computer")
    assert "is_error" not in result
    result, reply = third[4]["content"]
    assert result["tool_use_id"] == "b" and "toolset_name" not in result
    assert "blue" not in json.dumps(result) and "The blue one" in reply["text"]
    await session.close()
    assert session._messages == []


async def test_a_denied_action_is_reported_as_an_error() -> None:
    api = FakeApi(answer(computer("key", "a", text="Delete")), answer(custom("done", message="ok")))
    session = ClaudeModel(KEY, api).start("t", ENVIRONMENT)
    await session.next(see())
    await session.next(see(result=ActionResult("denied")))
    result = api.requests[1]["messages"][2]["content"][0]
    assert result["is_error"] and "did not allow" in result["content"][0]["text"]


async def test_every_call_gets_a_result_but_only_the_first_is_used() -> None:
    api = FakeApi(
        answer(computer("wait", "a", duration=1), computer("wait", "b", duration=2)),
        answer(custom("done", message="ok")),
    )
    session = ClaudeModel(KEY, api).start("t", ENVIRONMENT)
    turn = await session.next(see())
    assert turn.action == model_action_adapter.validate_python({"type": "wait", "seconds": 1})
    await session.next(see(result=ActionResult("done")))
    results = api.requests[1]["messages"][2]["content"]
    assert [(r["tool_use_id"], r.get("is_error", False)) for r in results] == [
        ("a", False), ("b", True),
    ]  # fmt: skip


# --- answers ---

POINT = {"x": 5, "y": 6}


@pytest.mark.parametrize(
    ("call", "action"),
    [
        (computer("left_click", coordinate=[5, 6]), {"type": "click", "target": POINT}),
        (computer("double_click", coordinate=[5, 6]), {"type": "double_click", "target": POINT}),
        (computer("right_click", coordinate=[5, 6]), {"type": "right_click", "target": POINT}),
        (computer("type", text="سلام"), {"type": "type_text", "text": "سلام"}),
        (computer("key", text="Return"), {"type": "press_key", "key": "enter"}),
        (computer("key", text="Page_Down"), {"type": "press_key", "key": "page_down"}),
        (computer("key", text="ctrl+l"), {"type": "hotkey", "keys": ["ctrl", "l"]}),
        (computer("key", text="Control+Shift+T"),
         {"type": "hotkey", "keys": ["ctrl", "shift", "t"]}),
        (computer("scroll", coordinate=[5, 6], scroll_direction="down", scroll_amount=99),
         {"type": "scroll", "target": POINT, "direction": "down", "amount": 20}),
        (computer("wait", duration=60), {"type": "wait", "seconds": 10}),
        (computer("screenshot"), {"type": "wait", "seconds": 0.1}),
        (custom("open_app", app="notepad"), {"type": "open_app", "app": "notepad"}),
        (custom("ask_user", question="Q?"), {"type": "ask_user", "question": "Q?"}),
        (custom("done", message="ok"), {"type": "done", "message": "ok"}),
    ],
    ids=lambda v: v.name if isinstance(v, SimpleNamespace) else "",
)  # fmt: skip
async def test_calls_become_our_actions(call: SimpleNamespace, action: dict[str, Any]) -> None:
    assert await decide(call) == model_action_adapter.validate_python(action)


@pytest.mark.parametrize(
    "call",
    [
        computer("left_click"),
        computer("left_click", coordinate=[-5, 6]),
        computer("left_click", coordinate=["5", None]),
        computer("left_click", coordinate=[5, 6], text="ctrl"),
        computer("left_click_drag", coordinate=[5, 6]),
        computer("type"),
        computer("type", text="bell\x07"),
        computer("key", text="XF86PowerOff"),
        computer("key", text="hyper+a"),
        computer("scroll", coordinate=[5, 6], scroll_direction="sideways", scroll_amount=1),
        computer("bash", command="dir"),
        custom("open_app", app="cmd"),
        custom("open_app", app="chrome"),  # exists, but not in this environment
        custom("ask_user"),
        custom("run_program", path="x"),
        custom("done", message="ok", approved=True),
    ],
    ids=lambda c: c.name,
)
async def test_anything_else_is_refused_and_explained(call: SimpleNamespace) -> None:
    api = FakeApi(answer(call), answer(custom("done", message="ok")))
    session = ClaudeModel(KEY, api).start("t", ENVIRONMENT)
    assert (await session.next(see())).action is None
    await session.next(see(result=ActionResult("invalid_action")))
    [result] = api.requests[1]["messages"][2]["content"]
    assert result["is_error"] and result["tool_use_id"] == "c1"


async def test_an_answer_without_a_tool_call_or_cut_off_is_not_an_action() -> None:
    words = block(type="text", text="I think I am finished.")
    assert await decide(words, stop="end_turn") is None
    cut = computer("type", text="half a sen")
    assert await decide(cut, stop="max_tokens") is None
    api = FakeApi(answer(words, stop="end_turn"), answer(custom("done", message="ok")))
    session = ClaudeModel(KEY, api).start("t", ENVIRONMENT)
    await session.next(see())
    await session.next(see(result=ActionResult("invalid_action")))
    assert "No tool was used" in api.requests[1]["messages"][2]["content"][0]["text"]


async def test_a_refusal_ends_the_task_with_its_cost() -> None:
    session = ClaudeModel(KEY, FakeApi(answer(stop="refusal"))).start("t", ENVIRONMENT)
    with pytest.raises(ModelError) as info:
        await session.next(see())
    assert info.value.code == "refused"
    assert info.value.usage is not None and info.value.usage.cost_usd > 0


# --- cost ---


async def test_cost_and_worst_case() -> None:
    api = FakeApi(answer(computer("wait", duration=1)))
    session = ClaudeModel(KEY, api).start("t", ENVIRONMENT)
    before = session.max_cost(see())
    usage = (await session.next(see())).usage
    # 10 x $2 + 100 x $10 + 1000 x $2.50 + 5000 x $0.10, per million
    assert usage.cost_usd == pytest.approx(0.00402)
    assert usage.total_tokens == 6110
    assert before > usage.cost_usd
    assert session.max_cost(see("x" * 40_000)) > session.max_cost(see())


def test_worst_case_assumes_no_cache_and_the_longest_answer() -> None:
    assert CLAUDE_SONNET_5_5.worst_case(prompt=100_000, output=4096) == pytest.approx(0.29096)


# --- errors and the key ---


def _status(code: int, message: str = "x") -> anthropic.APIStatusError:
    response = httpx.Response(code, request=httpx.Request("POST", "https://test.invalid"))
    kinds: dict[int, type[anthropic.APIStatusError]] = {
        401: anthropic.AuthenticationError,
        403: anthropic.PermissionDeniedError,
        429: anthropic.RateLimitError,
        400: anthropic.BadRequestError,
    }
    return kinds.get(code, anthropic.APIStatusError)(message, response=response, body=None)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (_status(401), "bad_api_key"),
        (_status(403), "bad_api_key"),
        (_status(429), "rate_limited"),
        (_status(529), "rate_limited"),
        (_status(400, "Your credit balance is too low"), "no_credit"),
        (_status(400), "model_failed"),
        (_status(500), "model_failed"),
        (anthropic.APIConnectionError(request=httpx.Request("POST", "https://test.invalid")),
         "offline"),
        (anthropic.APITimeoutError(request=httpx.Request("POST", "https://test.invalid")),
         "offline"),
    ],
)  # fmt: skip
async def test_api_errors_have_stable_codes(error: Exception, code: ProblemCode) -> None:
    session = ClaudeModel(KEY, FakeApi(error)).start("t", ENVIRONMENT)
    with pytest.raises(ModelError) as info:
        await session.next(see())
    assert info.value.code == code


async def test_errors_never_log_the_request_or_the_key(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    error = _status(400, f"bad request with {KEY} and private screen text")
    session = ClaudeModel(KEY, FakeApi(error)).start("t", ENVIRONMENT)
    with pytest.raises(ModelError) as info:
        await session.next(see())
    assert KEY not in caplog.text and "private" not in caplog.text
    assert info.value.__cause__ is None


@pytest.mark.parametrize("missing", [None, ""])
def test_a_missing_key_is_a_clear_error(
    missing: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)  # must not be picked up from here
    with pytest.raises(ModelError) as info:
        ClaudeModel(missing)
    assert info.value.code == "missing_api_key"


def test_the_client_ignores_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "other")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "other")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.invalid")
    api: Any = ClaudeModel._connect(KEY)
    client = api._client
    assert client.api_key == KEY and client.auth_token is None
    assert client.base_url.host == "api.anthropic.com"


def test_it_is_a_live_agent_model() -> None:
    model: AgentModel = ClaudeModel(KEY, FakeApi())
    assert (model.name, model.live, claude.MODEL_ID) == ("claude", True, "claude-sonnet-5-5")
