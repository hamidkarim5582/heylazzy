"""Which model a task runs with, and whether it may start at all."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from agent.config import Settings
from agent.live_account import LiveAccountGate
from agent.loop import AgentLoop, TaskListener, TaskSummary
from agent.models.base import AgentModel, ModelError, ProblemCode
from agent.models.claude import ClaudeModel, MessagesApi, load_sdk
from agent.models.scripted import Script, ScriptedModel, ScriptRules, list_scripts


@dataclass(frozen=True)
class ModelStatus:
    """What the app's command box shows before a task starts. Never contains the key."""

    name: str
    live: bool  # an AI chooses the actions
    problem: ProblemCode | None
    account: str
    account_confirmed: bool


class TaskService:
    def __init__(
        self,
        settings: Settings,
        loop: AgentLoop,
        gate: LiveAccountGate,
        scripts_folder: Path,
        script_rules: ScriptRules,
        *,
        claude_api: MessagesApi | None = None,
    ) -> None:
        self._settings = settings
        self._loop = loop
        self._gate = gate
        self._scripts_folder = scripts_folder
        self._script_rules = script_rules
        self._claude_api = claude_api  # tests only

    def warm_up(self) -> None:
        """Load what the first task will need. Slow: call it from a thread."""
        if self.status().problem is None and self._settings.agent_model == "claude":
            load_sdk()

    def scripts(self) -> dict[str, Script]:
        if self._settings.agent_model != "scripted":
            return {}
        return list_scripts(self._scripts_folder, self._script_rules)

    def status(self) -> ModelStatus:
        name = self._settings.agent_model
        problem: ProblemCode | None = None
        if name == "claude" and not self._settings.anthropic_api_key:
            problem = "missing_api_key"
        elif name not in ("claude", "scripted"):
            problem = "model_not_available"
        return ModelStatus(
            name=name,
            live=name != "scripted",
            problem=problem,
            account=self._gate.account,
            account_confirmed=self._gate.confirmed(),
        )

    def confirm_account(self, account: str) -> bool:
        return self._gate.confirm(account)

    def prepare(self, task: str, script: str | None) -> tuple[str, AgentModel]:
        """The task text and its model. Raises ModelError if the task may not start."""
        status = self.status()
        if status.problem is not None:
            raise ModelError(status.problem)
        if not status.live:
            chosen = self.scripts().get(script or "")
            if chosen is None:
                raise ModelError("unknown_script")
            return chosen.task, ScriptedModel(chosen)
        if script is not None:
            raise ModelError("unknown_script")
        if not task.strip():
            raise ModelError("empty_task")
        if not status.account_confirmed:
            raise ModelError("account_not_confirmed")
        return task.strip(), ClaudeModel(self._settings.anthropic_api_key, self._claude_api)

    async def run(self, task: str, model: AgentModel, listener: TaskListener) -> TaskSummary:
        return await self._loop.run(task, model, listener)
