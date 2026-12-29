"""`open_app`: exact command lines, and browsers only in the test profile. Starts nothing."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from agent.actions.apps import LaunchError, WindowsLauncher, profile_display_name
from agent.actions.schema import AppName

PROGRAMS = Path("programs")


class Started:
    def __init__(self, error: OSError | None = None) -> None:
        self.commands: list[list[str]] = []
        self.error = error

    def __call__(self, command: Sequence[str], cwd: Path) -> None:
        if self.error:
            raise self.error
        self.commands.append(list(command))


def write_profiles(local: Path, vendor: tuple[str, str], profiles: dict[str, str]) -> None:
    folder = local.joinpath(*vendor, "User Data")
    folder.mkdir(parents=True)
    cache = {name: {"name": shown} for name, shown in profiles.items()}
    state = json.dumps({"profile": {"info_cache": cache}})
    (folder / "Local State").write_text(state, encoding="utf-8")


def launcher(
    local: Path, started: Started, profiles: dict[str, str], *, installed: bool = True
) -> WindowsLauncher:
    write_profiles(local, ("Google", "Chrome"), {"Default": "Me", "Profile 3": "HeyLazzy Test"})
    write_profiles(local, ("Microsoft", "Edge"), {"Default": "Me", "Profile 1": "HeyLazzy Test"})
    return WindowsLauncher(
        profiles,
        system_root=Path("winroot"),
        local_app_data=local,
        find_program=lambda name: PROGRAMS / name if installed else None,
        start=started,
    )


def test_notepad_and_explorer_start_without_arguments(tmp_path: Path) -> None:
    started = Started()
    apps = launcher(tmp_path, started, {})
    apps.launch("notepad")
    apps.launch("explorer")
    assert started.commands == [
        [str(Path("winroot") / "System32" / "notepad.exe")],
        [str(Path("winroot") / "explorer.exe")],
    ]


@pytest.mark.parametrize(
    ("app", "program", "folder"),
    [("chrome", "chrome.exe", "Profile 3"), ("edge", "msedge.exe", "Profile 1")],
)
def test_browsers_start_in_the_test_profile_with_page_accessibility(
    tmp_path: Path, app: AppName, program: str, folder: str
) -> None:
    started = Started()
    launcher(tmp_path, started, {app: folder}).launch(app)
    assert started.commands == [
        [str(PROGRAMS / program), f"--profile-directory={folder}",
         "--force-renderer-accessibility"]
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("profiles", "code"),
    [
        ({}, "browser_profile_not_set"),
        ({"edge": "Profile 1"}, "browser_profile_not_set"),
        ({"chrome": "Default"}, "browser_profile_mismatch"),  # the normal profile
        ({"chrome": "Profile 9"}, "browser_profile_mismatch"),  # would create a new one
    ],
)
def test_browsers_never_start_in_another_profile(
    tmp_path: Path, profiles: dict[str, str], code: str
) -> None:
    started = Started()
    with pytest.raises(LaunchError, match=code):
        launcher(tmp_path, started, profiles).launch("chrome")
    assert started.commands == []


def test_missing_programs(tmp_path: Path) -> None:
    apps = launcher(tmp_path, Started(), {"chrome": "Profile 3"}, installed=False)
    with pytest.raises(LaunchError, match="app_not_found"):
        apps.launch("chrome")
    gone = WindowsLauncher({}, start=Started(FileNotFoundError()))
    with pytest.raises(LaunchError, match="app_not_found"):
        gone.launch("notepad")


@pytest.mark.parametrize("content", [None, "not json", "{}", '{"profile": []}'])
def test_an_unreadable_profile_list_means_no_browser(tmp_path: Path, content: str | None) -> None:
    if content is not None:
        (tmp_path / "Local State").write_text(content, encoding="utf-8")
    assert profile_display_name(tmp_path, "Profile 3") is None
