"""Session token: how the agent gets it, and constant-time comparison (safety rule 6)."""

import io

import pytest

from agent.session import (
    DEV_TOKEN_ENV,
    TOKEN_STDIN_FLAG,
    TokenError,
    resolve_token,
    tokens_match,
)

GOOD = "a1B2-c3D4_" * 4


def test_token_from_stdin() -> None:
    token = resolve_token([TOKEN_STDIN_FLAG], io.StringIO(GOOD + "\nrest"), {})
    assert (token.value, token.source) == (GOOD, "stdin")


def test_stdin_wins_over_dev_env() -> None:
    env = {DEV_TOKEN_ENV: "z" * 40}
    token = resolve_token([TOKEN_STDIN_FLAG], io.StringIO(GOOD + "\n"), env)
    assert token.value == GOOD


def test_dev_token_from_env_is_removed_after_reading() -> None:
    env = {DEV_TOKEN_ENV: GOOD}
    token = resolve_token([], io.StringIO(""), env)
    assert (token.value, token.source) == (GOOD, "dev_env")
    assert DEV_TOKEN_ENV not in env


def test_no_token_refuses_to_start() -> None:
    with pytest.raises(TokenError):
        resolve_token([], io.StringIO(""), {})


@pytest.mark.parametrize("bad", ["", "short", "x" * 31, "has spaces " * 4, "ü" * 40])
def test_weak_or_malformed_tokens_are_rejected(bad: str) -> None:
    with pytest.raises(TokenError):
        resolve_token([TOKEN_STDIN_FLAG], io.StringIO(bad + "\n"), {})
    with pytest.raises(TokenError):
        resolve_token([], io.StringIO(""), {DEV_TOKEN_ENV: bad})


def test_token_is_not_in_repr() -> None:
    token = resolve_token([TOKEN_STDIN_FLAG], io.StringIO(GOOD), {})
    assert GOOD not in repr(token)


def test_tokens_match() -> None:
    assert tokens_match(GOOD, GOOD)
    assert not tokens_match(GOOD, GOOD[:-1] + "X")
    assert not tokens_match("", GOOD)
