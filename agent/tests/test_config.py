from pathlib import Path

import pytest

from agent.config import DEFAULT_PORT, load_settings

ENV_NAMES = (
    "AGENT_PORT",
    "AGENT_MODEL",
    "DEBUG_LOGGING",
    "SCREENSHOT_MAX_SIDE",
    "UI_TREE_TIMEOUT_MS",
    "UI_TREE_INCLUDE_OTHER_WINDOWS",
    "BROWSER_PAGE_ACCESSIBILITY",
    "BROWSER_PROFILE_DIRECTORY",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_defaults(tmp_path: Path) -> None:
    settings = load_settings(env_file=tmp_path / "missing.env")
    assert settings.port == DEFAULT_PORT
    assert settings.agent_model == "claude"
    assert settings.debug_logging is False


def test_reads_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("AGENT_PORT=9001\nAGENT_MODEL=gemini\nDEBUG_LOGGING=true\n")
    settings = load_settings(env_file=env_file)
    assert (settings.port, settings.agent_model, settings.debug_logging) == (9001, "gemini", True)


def test_rejects_unknown_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_MODEL", "gpt")
    with pytest.raises(ValueError):
        load_settings(env_file=tmp_path / "missing.env")


def test_perception_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    defaults = load_settings(env_file=tmp_path / "missing.env")
    assert (defaults.screenshot_max_side, defaults.ui_tree_timeout_ms) == (1280, 1500)
    monkeypatch.setenv("SCREENSHOT_MAX_SIDE", "1600")
    monkeypatch.setenv("UI_TREE_TIMEOUT_MS", "800")
    custom = load_settings(env_file=tmp_path / "missing.env")
    assert (custom.screenshot_max_side, custom.ui_tree_timeout_ms) == (1600, 800)


@pytest.mark.parametrize(("name", "value"), [("SCREENSHOT_MAX_SIDE", "100"),
                                             ("UI_TREE_TIMEOUT_MS", "60000")])  # fmt: skip
def test_rejects_out_of_range_perception_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        load_settings(env_file=tmp_path / "missing.env")


def test_rejects_privileged_port(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_PORT", "80")
    with pytest.raises(ValueError):
        load_settings(env_file=tmp_path / "missing.env")


def test_other_windows_are_left_out_of_the_tree_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert load_settings(env_file=tmp_path / "missing.env").ui_tree_include_other_windows is False
    monkeypatch.setenv("UI_TREE_INCLUDE_OTHER_WINDOWS", "true")
    assert load_settings(env_file=tmp_path / "missing.env").ui_tree_include_other_windows is True


def test_browser_page_accessibility_is_on_unless_turned_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert load_settings(env_file=tmp_path / "missing.env").browser_page_accessibility is True
    monkeypatch.setenv("BROWSER_PAGE_ACCESSIBILITY", "false")
    assert load_settings(env_file=tmp_path / "missing.env").browser_page_accessibility is False


@pytest.mark.parametrize(
    ("raw", "profiles"),
    [
        ("", {}),
        ("Profile 3", {"chrome": "Profile 3", "edge": "Profile 3"}),
        ('"Profile 3"', {"chrome": "Profile 3", "edge": "Profile 3"}),
        ("chrome:Profile 3, Edge: Profile 1", {"chrome": "Profile 3", "edge": "Profile 1"}),
        ("edge:Profile 1", {"edge": "Profile 1"}),
    ],
)
def test_browser_profile_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw: str, profiles: dict[str, str]
) -> None:
    monkeypatch.setenv("BROWSER_PROFILE_DIRECTORY", raw)
    assert load_settings(env_file=tmp_path / "missing.env").browser_profiles == profiles


@pytest.mark.parametrize(
    "raw", ["../Default", "a/b", "Profile 3 --load-extension=x", "opera:Profile 1", "chrome:"]
)
def test_rejects_a_browser_profile_that_is_not_a_folder_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("BROWSER_PROFILE_DIRECTORY", raw)
    with pytest.raises(ValueError, match="BROWSER_PROFILE_DIRECTORY"):
        load_settings(env_file=tmp_path / "missing.env")
