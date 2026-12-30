"""The one-time question before an AI model runs in a Windows account (safety rule 9).

During development, live AI runs belong in a separate test account, never in the
developer's own. Before the first one, the app shows the account's name and the user
confirms that it is the test account. The answer is remembered per Windows account, in its
own local app data folder, so confirming it once in the test account changes nothing in any
other account.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

log = logging.getLogger("agent.account")

FILE_NAME = "live-runs-confirmed.json"


def current_account() -> str:
    """The Windows account name, from Windows itself rather than an environment variable."""
    try:
        return os.getlogin()
    except OSError:
        return "?"


class LiveAccountGate:
    def __init__(self, folder: Path, account: str | None = None) -> None:
        self._file = folder / FILE_NAME
        self.account = current_account() if account is None else account

    def confirmed(self) -> bool:
        """Anything unclear counts as not confirmed."""
        try:
            saved = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return isinstance(saved, dict) and saved.get("account") == self.account

    def confirm(self, account: str) -> bool:
        """`account` is the name the user saw; it must still be this account."""
        if account != self.account or account == "?":
            return False
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self._file.write_text(json.dumps({"account": account}), encoding="utf-8")
        except OSError as exc:
            log.error("the confirmation cannot be saved: %s", type(exc).__name__)
            return False
        return True
