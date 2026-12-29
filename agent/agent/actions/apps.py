"""Starts the known apps for `open_app`: Notepad, File Explorer, Chrome and Edge.

Browsers only ever open in the test profile named by `BROWSER_PROFILE_DIRECTORY`. The
folder name alone ("Profile 3") does not say whose profile it is, and an unknown folder
name would make the browser create a new profile. So the profile's display name is checked
in the browser's own `Local State` file first: unless it is "HeyLazzy Test", nothing
starts. Other profiles' names are never logged or returned.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from agent.actions.schema import AppName
from agent.perception.browser import launch_arguments

TEST_PROFILE_NAME = "HeyLazzy Test"
LaunchProblem = Literal[
    "app_not_found", "browser_profile_not_set", "browser_profile_mismatch", "action_failed"
]


class LaunchError(Exception):
    def __init__(self, code: LaunchProblem) -> None:
        super().__init__(code)
        self.code: LaunchProblem = code


class AppLauncher(Protocol):
    def launch(self, app: AppName) -> None: ...


@dataclass(frozen=True)
class _Browser:
    program: str
    user_data: tuple[str, ...]  # below the local app data folder


BROWSERS: dict[str, _Browser] = {
    "chrome": _Browser("chrome.exe", ("Google", "Chrome", "User Data")),
    "edge": _Browser("msedge.exe", ("Microsoft", "Edge", "User Data")),
}
WINDOWS_APPS: dict[str, tuple[str, ...]] = {
    "notepad": ("System32", "notepad.exe"),
    "explorer": ("explorer.exe",),
}


def registered_path(program: str) -> Path | None:
    """Install path from the "App Paths" registry key."""
    if sys.platform != "win32":
        return None
    import winreg

    key = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{program}"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        with contextlib.suppress(OSError):
            path = Path(winreg.QueryValue(root, key).strip('"'))
            if path.is_file():
                return path
    return None


def start_detached(command: Sequence[str], cwd: Path) -> None:
    """No shell and no inherited pipes (our stdin carried the session token)."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        list(command), cwd=cwd, creationflags=flags, close_fds=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip


def profile_display_name(user_data: Path, folder: str) -> str | None:
    """The name shown in the browser for one profile folder, or None if there is none."""
    try:
        state = json.loads((user_data / "Local State").read_text(encoding="utf-8"))
        name = state["profile"]["info_cache"][folder]["name"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return name if isinstance(name, str) else None


class WindowsLauncher:
    def __init__(
        self,
        browser_profiles: Mapping[str, str],
        *,
        system_root: Path | None = None,
        local_app_data: Path | None = None,
        find_program: Callable[[str], Path | None] = registered_path,
        start: Callable[[Sequence[str], Path], None] = start_detached,
    ) -> None:
        self._profiles = browser_profiles
        self._system_root = system_root or Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
        self._local = local_app_data or Path(os.environ.get("LOCALAPPDATA", ""))
        self._find_program = find_program
        self._start = start

    def launch(self, app: AppName) -> None:
        browser = BROWSERS.get(app)
        command = (
            [str(self._system_root.joinpath(*WINDOWS_APPS[app]))]
            if browser is None
            else self._browser_command(app, browser)
        )
        try:
            self._start(command, self._system_root)
        except FileNotFoundError as exc:
            raise LaunchError("app_not_found") from exc
        except OSError as exc:
            raise LaunchError("action_failed") from exc

    def _browser_command(self, app: str, browser: _Browser) -> list[str]:
        folder = self._profiles.get(app, "")
        if not folder:
            raise LaunchError("browser_profile_not_set")
        user_data = self._local.joinpath(*browser.user_data)
        if profile_display_name(user_data, folder) != TEST_PROFILE_NAME:
            raise LaunchError("browser_profile_mismatch")
        program = self._find_program(browser.program)
        if program is None:
            raise LaunchError("app_not_found")
        return [
            str(program),
            f"--profile-directory={folder}",
            *launch_arguments(browser.program),
        ]
