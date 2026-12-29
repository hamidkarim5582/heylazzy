"""The per-session token that every WebSocket connection must present (safety rule 6).

Normal start: the desktop app launches the agent with `--token-stdin` and writes a fresh
random token as the first line of the agent's stdin. It keeps the pipe open; when it
closes (the app quit or crashed), the agent shuts down.

Manual start (development only): set `HEYLAZZY_DEV_TOKEN` in the agent's terminal and the
app's terminal to the same long random value. Never put it in `.env` or any file: it is
read before `.env` is loaded, and removed from the environment once read.
"""

from __future__ import annotations

import hmac
import re
from collections.abc import MutableMapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, TextIO

TOKEN_STDIN_FLAG = "--token-stdin"
DEV_TOKEN_ENV = "HEYLAZZY_DEV_TOKEN"
MIN_TOKEN_LENGTH = 32
_TOKEN_CHARS = re.compile(r"^[A-Za-z0-9_-]+$")


class TokenError(ValueError):
    """No usable session token was provided."""


@dataclass(frozen=True)
class SessionToken:
    value: str = field(repr=False)
    source: Literal["stdin", "dev_env"]


def _validate(token: str, where: str) -> str:
    if len(token) < MIN_TOKEN_LENGTH or not _TOKEN_CHARS.match(token):
        raise TokenError(
            f"{where}: the token must be at least {MIN_TOKEN_LENGTH} characters of "
            "letters, digits, '-' or '_'"
        )
    return token


def resolve_token(
    argv: Sequence[str], stdin: TextIO, env: MutableMapping[str, str]
) -> SessionToken:
    """Read the token from stdin (`--token-stdin`) or, for manual runs, the dev env var."""
    if TOKEN_STDIN_FLAG in argv:
        return SessionToken(_validate(stdin.readline().strip(), "stdin"), "stdin")
    dev_token = env.pop(DEV_TOKEN_ENV, "").strip()
    if not dev_token:
        raise TokenError(
            f"no session token. Start the agent from the desktop app (npm run dev), or for "
            f"manual debugging set {DEV_TOKEN_ENV} (see README)"
        )
    return SessionToken(_validate(dev_token, DEV_TOKEN_ENV), "dev_env")


def tokens_match(given: str, expected: str) -> bool:
    """Constant-time comparison, so the token cannot be guessed byte by byte."""
    return hmac.compare_digest(given.encode(), expected.encode())
