"""Settings for the agent, read from environment variables and the repo-root `.env` file.

The bind host is a constant, not a setting: safety rule 6 says the WebSocket binds to
127.0.0.1 only, so nothing in the environment can change it.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values

APP_NAME = "HeyLazzy"
BIND_HOST = "127.0.0.1"
DEFAULT_PORT = 8765

ModelName = Literal["claude", "gemini", "own", "scripted"]
MODEL_NAMES: tuple[ModelName, ...] = ("claude", "gemini", "own", "scripted")

REPO_ROOT = Path(__file__).resolve().parents[2]


DEFAULT_SCREENSHOT_MAX_SIDE = 1280
DEFAULT_UI_TREE_TIMEOUT_MS = 1500
DEFAULT_BUDGET_USD = 0.50
MAX_BUDGET_USD = 20.0


@dataclass(frozen=True)
class Settings:
    port: int
    agent_model: ModelName
    debug_logging: bool
    screenshot_max_side: int = DEFAULT_SCREENSHOT_MAX_SIDE
    ui_tree_timeout_ms: int = DEFAULT_UI_TREE_TIMEOUT_MS
    ui_tree_include_other_windows: bool = False
    browser_page_accessibility: bool = True
    browser_profiles: Mapping[str, str] = field(default_factory=dict)  # app -> profile folder
    task_budget_usd: float = DEFAULT_BUDGET_USD
    anthropic_api_key: str | None = field(default=None, repr=False)


def _parse_int(name: str, raw: str | None, default: int, low: int, high: int) -> int:
    if raw is None or raw.strip() == "":
        return default
    value = int(raw)
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}, got {value}")
    return value


def _parse_port(raw: str | None) -> int:
    return _parse_int("AGENT_PORT", raw, DEFAULT_PORT, 1024, 65535)


def _parse_model(raw: str | None) -> ModelName:
    value = (raw or "claude").strip().lower()
    if value not in MODEL_NAMES:
        raise ValueError(f"AGENT_MODEL must be one of {MODEL_NAMES}, got {value!r}")
    return value


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


BROWSER_APPS = ("chrome", "edge")
_PROFILE_FOLDER = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,63}")


def _parse_browser_profiles(raw: str | None) -> dict[str, str]:
    """`Profile 3` for both browsers, or `chrome:Profile 3, edge:Profile 1`. Empty: none."""
    text = (raw or "").strip().strip('"')
    if not text:
        return {}
    if ":" not in text:
        pairs = [(app, text) for app in BROWSER_APPS]
    else:
        parts = (part.partition(":") for part in text.split(","))
        pairs = [(app.strip().lower(), folder.strip()) for app, _, folder in parts]
    for app, folder in pairs:
        if app not in BROWSER_APPS or not _PROFILE_FOLDER.fullmatch(folder):
            raise ValueError(
                "BROWSER_PROFILE_DIRECTORY must be a profile folder name such as 'Profile 3', "
                "or 'chrome:Profile 3, edge:Profile 1' (a name, not a path)"
            )
    return dict(pairs)


def _parse_budget(raw: str | None) -> float:
    if raw is None or raw.strip() == "":
        return DEFAULT_BUDGET_USD
    value = float(raw)
    if not 0.01 <= value <= MAX_BUDGET_USD:  # also refuses "nan"
        raise ValueError(f"TASK_BUDGET_USD must be between 0.01 and {MAX_BUDGET_USD:g}")
    return value


def data_dir() -> Path:
    """HeyLazzy's own folder for this Windows account (step logs, confirmations)."""
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / APP_NAME


def load_settings(env_file: Path | None = None) -> Settings:
    """Load settings. Real environment variables win over values in `.env`.

    `.env` is never copied into this process's environment, because programs started by
    `open_app` would inherit the API key from there. The key itself is read from `.env` only.
    """
    file = dotenv_values(env_file or REPO_ROOT / ".env")

    def get(name: str) -> str | None:
        return os.environ.get(name, file.get(name))

    return Settings(
        port=_parse_port(get("AGENT_PORT")),
        agent_model=_parse_model(get("AGENT_MODEL")),
        debug_logging=_parse_bool(get("DEBUG_LOGGING")),
        screenshot_max_side=_parse_int(
            "SCREENSHOT_MAX_SIDE",
            get("SCREENSHOT_MAX_SIDE"),
            DEFAULT_SCREENSHOT_MAX_SIDE,
            320,
            4096,
        ),
        ui_tree_timeout_ms=_parse_int(
            "UI_TREE_TIMEOUT_MS", get("UI_TREE_TIMEOUT_MS"), DEFAULT_UI_TREE_TIMEOUT_MS, 100, 10_000
        ),
        ui_tree_include_other_windows=_parse_bool(get("UI_TREE_INCLUDE_OTHER_WINDOWS")),
        browser_page_accessibility=_parse_bool(get("BROWSER_PAGE_ACCESSIBILITY"), default=True),
        browser_profiles=_parse_browser_profiles(get("BROWSER_PROFILE_DIRECTORY")),
        task_budget_usd=_parse_budget(get("TASK_BUDGET_USD")),
        anthropic_api_key=(file.get("ANTHROPIC_API_KEY") or "").strip() or None,
    )
