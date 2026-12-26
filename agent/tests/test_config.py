from pathlib import Path

import pytest

from agent.config import DEFAULT_PORT, load_settings

ENV_NAMES = ("AGENT_PORT", "AGENT_MODEL", "DEBUG_LOGGING")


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


def test_rejects_privileged_port(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_PORT", "80")
    with pytest.raises(ValueError):
        load_settings(env_file=tmp_path / "missing.env")
