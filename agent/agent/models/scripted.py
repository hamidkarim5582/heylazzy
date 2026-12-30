"""The scripted "model": replays a fixed list of actions from a YAML file, without any AI.

Everything around it is real (loop, policy, approvals, stop, pause, step log); only the
decisions come from the file. Costs are simulated with the real price list, so the budget
can be tried out too.

A step names its target by role and name, because element ids change with every capture:

    - say: Type a greeting.
      window: {program: notepad.exe, title: Untitled}
      action: {type: type_text, text: "Salam!", target: {role: [Document, Edit]}}

`window` is required for every step that acts on a window, and must be one of the windows
the rules allow (`ScriptRules`). It is checked again on the live screen before the step is
handed out, so a script can never act on anything else (safety rule 9).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from agent.actions.schema import (
    AskUser,
    Done,
    ModelAction,
    OpenApp,
    Wait,
    model_action_adapter,
)
from agent.models.base import (
    Environment,
    ModelError,
    ModelTurn,
    Observation,
    ProblemCode,
    ScreenElement,
    Usage,
)
from agent.models.pricing import CLAUDE_SONNET_5_5, observation_tokens

log = logging.getLogger("agent.scripted")

MAX_STEPS = 25
TARGET_WAITS = 3  # a window that has just been opened needs a moment; fewer than the loop's
# failure limit, so the user sees what is missing instead of "too many failures"
TARGET_WAIT_S = 1.0
RETRIED = ("user_took_over", "stale_capture", "target_gone", "target_changed", "covered")
MOVES_ON = ("done", "answered", "unconfirmed", "denied", "confirm_timeout", "blocked")

# Simulated sizes, close to what the Claude adapter really uses.
SIMULATED_FIXED_TOKENS = 6000
SIMULATED_OUTPUT_TOKENS = 250


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class WindowRule(_Strict):
    program: str
    title: str = Field(min_length=3)  # must appear in the window title

    def matches(self, program: str, title: str) -> bool:
        same = self.program.casefold() == program.casefold()
        return same and self.title.casefold() in title.casefold()


@dataclass(frozen=True)
class ScriptRules:
    """Where scripts may act. Supplied by the platform, so this file stays portable."""

    apps: tuple[str, ...]
    windows: tuple[WindowRule, ...]


class ScriptTarget(_Strict):
    role: tuple[str, ...] = Field(min_length=1)
    name: str = ""  # the element's name starts with this

    @field_validator("role", mode="before")
    @classmethod
    def _one_or_many(cls, role: Any) -> Any:
        return [role] if isinstance(role, str) else role

    def find(self, elements: Sequence[ScreenElement]) -> int | None:
        """The only match. None if there is no match, or more than one."""
        name = self.name.casefold()
        found = [
            e.id for e in elements if e.role in self.role and e.name.casefold().startswith(name)
        ]
        return found[0] if len(found) == 1 else None


class ScriptStep(_Strict):
    say: str = Field(min_length=1, max_length=300)
    action: dict[str, Any]
    window: WindowRule | None = None

    @property
    def target(self) -> ScriptTarget | None:
        target = self.action.get("target")
        return None if target is None else ScriptTarget.model_validate(target)

    def resolve(self, element: int | None) -> ModelAction:
        action = dict(self.action)
        if element is not None:
            action["target"] = {"element": element}
        return model_action_adapter.validate_python(action)


class Script(_Strict):
    title: str = Field(min_length=1, max_length=80)
    task: str = Field(min_length=1, max_length=500)
    steps: tuple[ScriptStep, ...] = Field(min_length=1, max_length=MAX_STEPS)


def _check(script: Script, rules: ScriptRules) -> None:
    for number, step in enumerate(script.steps, start=1):
        action = step.resolve(1 if step.target is not None else None)
        if isinstance(action, OpenApp):
            if action.app not in rules.apps:
                raise ValueError(f"step {number}: scripts may not open {action.app}")
        elif not isinstance(action, Wait | AskUser | Done) and step.window not in rules.windows:
            raise ValueError(f"step {number}: needs one of the allowed windows")


def load_script(path: Path, rules: ScriptRules) -> Script:
    """Raises ModelError("invalid_script"); the log says which step is wrong."""
    try:
        script = Script.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        _check(script, rules)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        reason = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        log.error("script %s cannot be used: %s", path.name, reason)
        raise ModelError("invalid_script") from exc
    return script


def list_scripts(folder: Path, rules: ScriptRules) -> dict[str, Script]:
    """Every usable script, by file name without `.yaml`. Broken ones are only logged."""
    scripts = {}
    for path in sorted(folder.glob("*.yaml")):
        try:
            scripts[path.stem] = load_script(path, rules)
        except ModelError:
            continue
    return scripts


class ScriptedSession:
    def __init__(self, script: Script) -> None:
        self._steps = script.steps
        self._position = 0
        self._handed_out = False  # the current step was tried and has a result
        self._waits = 0
        self._context_tokens = SIMULATED_FIXED_TOKENS

    def max_cost(self, observation: Observation) -> float:
        prompt = self._context_tokens + observation_tokens(observation)
        return CLAUDE_SONNET_5_5.worst_case(prompt=prompt, output=SIMULATED_OUTPUT_TOKENS)

    async def next(self, observation: Observation) -> ModelTurn:
        result = observation.result
        if self._handed_out and result is not None and result.code in MOVES_ON:
            self._position += 1  # anything else: the same step is tried again
            self._waits = 0
        self._handed_out = False
        usage = self._simulate(observation)
        if self._position >= len(self._steps):
            return ModelTurn(Done(message="The script has ended."), usage=usage)
        step = self._steps[self._position]
        ready, element = self._ready(step, observation)
        if not ready:
            self._waits += 1
            if self._waits > TARGET_WAITS:
                wrong_window = not self._in_window(step, observation)
                code: ProblemCode = (
                    "script_wrong_window" if wrong_window else "script_target_missing"
                )
                raise ModelError(code, usage)
            return ModelTurn(Wait(seconds=TARGET_WAIT_S), f"Waiting to: {step.say}", usage)
        self._handed_out = True
        return ModelTurn(step.resolve(element), step.say, usage)

    async def close(self) -> None:
        return None

    @staticmethod
    def _in_window(step: ScriptStep, observation: Observation) -> bool:
        rule = step.window
        return rule is None or rule.matches(observation.program, observation.window_title)

    def _ready(self, step: ScriptStep, observation: Observation) -> tuple[bool, int | None]:
        if not self._in_window(step, observation):
            return False, None
        if step.target is None:
            return True, None
        element = step.target.find(observation.elements)
        return element is not None, element

    def _simulate(self, observation: Observation) -> Usage:
        """What this turn would roughly have cost with Claude and a warm cache."""
        new = observation_tokens(observation)
        cached = self._context_tokens
        self._context_tokens += new + SIMULATED_OUTPUT_TOKENS
        return CLAUDE_SONNET_5_5.usage(
            output=SIMULATED_OUTPUT_TOKENS, cache_write=new, cache_read=cached
        )


class ScriptedModel:
    name = "scripted"
    live = False

    def __init__(self, script: Script) -> None:
        self._script = script

    def start(self, task: str, environment: Environment) -> ScriptedSession:
        return ScriptedSession(self._script)
