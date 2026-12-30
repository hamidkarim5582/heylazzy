"""Choosing the model, the test-account question and what must stay out of the model layer."""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import agent
from agent.config import Settings, data_dir, load_settings
from agent.live_account import LiveAccountGate
from agent.main import SCRIPTS_FOLDER
from agent.models.base import ModelError
from agent.models.claude import ClaudeModel
from agent.models.scripted import ScriptedModel
from agent.platform_windows import SCRIPT_RULES
from agent.screen_text import WITHHELD
from agent.tasks import TaskService

KEY = "test-key-not-real"
PACKAGE = Path(agent.__file__).parent


def service(folder: Path, **settings: Any) -> TaskService:
    gate = LiveAccountGate(folder, "lazzytest")
    loop: Any = None  # `prepare` never uses it
    values = {"port": 1, "agent_model": "claude", "debug_logging": False, **settings}
    return TaskService(Settings(**values), loop, gate, SCRIPTS_FOLDER, SCRIPT_RULES)


def problem(tasks: TaskService, task: str = "x", script: str | None = None) -> str:
    with pytest.raises(ModelError) as info:
        tasks.prepare(task, script)
    return info.value.code


def test_claude_needs_a_key_and_a_confirmed_test_account(tmp_path: Path) -> None:
    assert problem(service(tmp_path)) == "missing_api_key"
    tasks = service(tmp_path, anthropic_api_key=KEY)
    status = tasks.status()
    assert (status.problem, status.live, status.account_confirmed) == (None, True, False)
    assert KEY not in repr(status) and KEY not in repr(tasks._settings)
    assert problem(tasks) == "account_not_confirmed"
    assert not tasks.confirm_account("someone-else") and problem(tasks) == "account_not_confirmed"
    assert tasks.confirm_account("lazzytest")
    task, model = tasks.prepare(" write a note ", None)
    assert task == "write a note" and isinstance(model, ClaudeModel)
    assert problem(tasks, "   ") == "empty_task"
    assert problem(tasks, "x", "notepad-hello") == "unknown_script"


def test_the_confirmation_counts_for_one_account_only(tmp_path: Path) -> None:
    assert LiveAccountGate(tmp_path, "lazzytest").confirm("lazzytest")
    assert LiveAccountGate(tmp_path, "lazzytest").confirmed()
    assert not LiveAccountGate(tmp_path, "newmoon").confirmed()
    (tmp_path / "live-runs-confirmed.json").write_text("[1]")
    assert not LiveAccountGate(tmp_path, "lazzytest").confirmed()
    assert not LiveAccountGate(tmp_path, "?").confirm("?")


def test_scripted_needs_no_key_and_no_confirmation(tmp_path: Path) -> None:
    tasks = service(tmp_path, agent_model="scripted")
    assert tasks.status().problem is None and not tasks.status().live
    task, model = tasks.prepare("typed text is ignored", "notepad-hello")
    assert isinstance(model, ScriptedModel) and task.startswith("Open Notepad")
    assert problem(tasks, "x", None) == "unknown_script"
    assert problem(tasks, "x", "../secrets") == "unknown_script"


@pytest.mark.parametrize("name", ["gemini", "own"])
def test_models_that_do_not_exist_yet(tmp_path: Path, name: Any) -> None:
    assert problem(service(tmp_path, agent_model=name)) == "model_not_available"


# --- the key and the environment ---


def test_the_key_comes_only_from_the_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-the-environment")
    assert load_settings(tmp_path / "missing.env").anthropic_api_key is None
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    env_file = tmp_path / ".env"
    env_file.write_text("ANTHROPIC_API_KEY=" + KEY + "\nTASK_BUDGET_USD=0.25\n")
    settings = load_settings(env_file)
    assert (settings.anthropic_api_key, settings.task_budget_usd) == (KEY, 0.25)
    assert KEY not in os.environ.values()  # `open_app` would pass it on to other programs


@pytest.mark.parametrize("raw", ["0", "-1", "nan", "21", "lots"])
def test_a_senseless_budget_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("TASK_BUDGET_USD", raw)
    with pytest.raises(ValueError):
        load_settings(tmp_path / "missing.env")


def test_the_budget_is_half_a_dollar_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TASK_BUDGET_USD", raising=False)
    assert load_settings(tmp_path / "missing.env").task_budget_usd == 0.5
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert data_dir() == tmp_path / "HeyLazzy"


# --- layering ---


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_provider_sdks_are_used_only_in_the_model_layer() -> None:
    for path in PACKAGE.rglob("*.py"):
        if path.parent.name != "models":
            assert not {i.split(".")[0] for i in _imports(path)} & {"anthropic", "google"}, path


def test_the_slow_sdk_is_not_imported_at_startup() -> None:
    code = "import sys, agent.main; sys.exit('anthropic' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


def test_the_model_layer_and_prompt_know_nothing_about_windows() -> None:
    allowed = {"agent.actions.schema", "agent.models.base", "agent.models.pricing"}
    for path in (PACKAGE / "models").glob("*.py"):
        assert {i for i in _imports(path) if i.startswith("agent.")} <= allowed, path
    prompt = (PACKAGE / "prompts" / "system_prompt.md").read_text(encoding="utf-8")
    assert not re.search(r"\b(windows (pc|10|11)|explorer|notepad)\b", prompt, re.IGNORECASE)


def test_the_prompt_explains_withheld_text() -> None:
    prompt = (PACKAGE / "prompts" / "system_prompt.md").read_text(encoding="utf-8")
    assert WITHHELD.split(":")[0].strip("<") in prompt
