"""Tests for the repo guards outside the agent package: the Git secrets check and the
Claude Code shell guard. They are loaded by file path because they are standalone scripts.
"""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parents[2]
PROJECT = str(REPO)


def _load(relative: str) -> ModuleType:
    path = REPO / relative
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


secrets = _load("scripts/check_secrets.py")
guard = _load(".claude/hooks/guard_shell.py")

# Built by concatenation so this file never contains a real-looking key itself.
FAKE_ANTHROPIC = "sk-" + "ant-" + "a1B2" * 10
FAKE_GOOGLE = "AI" + "za" + "x" * 35


@pytest.mark.parametrize("path", [".env", "agent/.env", ".env.local", "apps/desktop/.env.prod"])
def test_env_files_are_blocked(path: str) -> None:
    assert secrets.is_blocked_filename(path)


@pytest.mark.parametrize("path", [".env.example", "agent/config.py", "docs/env.md"])
def test_other_files_are_allowed(path: str) -> None:
    assert not secrets.is_blocked_filename(path)


@pytest.mark.parametrize(
    "line",
    [
        f"ANTHROPIC_API_KEY={FAKE_ANTHROPIC}",
        f'key = "{FAKE_GOOGLE}"',
        "DEEPGRAM_API_KEY=" + "0123456789abcdef" * 2,
        "-----BEGIN RSA " + "PRIVATE KEY-----",
    ],
)
def test_secret_lines_are_found(line: str) -> None:
    assert secrets.find_secrets([line])


@pytest.mark.parametrize(
    "line",
    [
        "ANTHROPIC_API_KEY=",
        "AGENT_PORT=8765",
        "token = load_settings().port",
        "def find_secrets():",
    ],
)
def test_normal_lines_pass(line: str) -> None:
    assert secrets.find_secrets([line]) == []


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf node_modules",
        "rm -r -f build",
        "Remove-Item -Recurse -Force out",
        "Remove-Item out -r",
        "rmdir /s /q dist",
        "rd /S build",
        "del /s *.log",
        "git clean -fdx",
        "python -c \"import shutil; shutil.rmtree('x')\"",
    ],
)
def test_recursive_deletes_are_blocked(command: str) -> None:
    assert guard.check(command, PROJECT, PROJECT) is not None


@pytest.mark.parametrize(
    "command",
    [
        r"type C:\Windows\System32\drivers\etc\hosts",
        "cat /etc/passwd",
        "ls /c/Users",
        "cd ..",
        r"copy x ..\..\other",
        "Get-ChildItem $env:USERPROFILE",
        "ls ~/Documents",
        r"dir \\server\share\file",
        '"C:\\Program Files\\x.exe" --flag',
    ],
)
def test_paths_outside_project_are_blocked(command: str) -> None:
    assert guard.check(command, PROJECT, PROJECT) is not None


@pytest.mark.parametrize(
    "command",
    [
        "git status",
        "npm run lint",
        "pytest -q",
        "rm build.log",
        "Remove-Item out\\main.js",
        "git log main..HEAD",
        "git diff HEAD~1",
        "cmd /c dir",
        "npm install -D @types/node",
        "curl https://example.com/api/v1",
        f'Get-Content "{PROJECT}\\agent\\pyproject.toml"',
        r"Get-Content agent\..\README.md",
    ],
)
def test_normal_commands_pass(command: str) -> None:
    assert guard.check(command, PROJECT, PROJECT) is None
