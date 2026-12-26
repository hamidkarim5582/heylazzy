"""Risk classification for actions (safety rule 1).

M1 stub. The full rules come in M3. The default is fail-safe: any action type that is not
explicitly listed as safe is risky and needs the user's approval in the confirmation dialog.
Every new action type must be classified here and tested in `tests/test_policy.py`.
"""

from __future__ import annotations

from enum import StrEnum


class Risk(StrEnum):
    SAFE = "safe"
    NEEDS_APPROVAL = "needs_approval"


SAFE_ACTION_TYPES: frozenset[str] = frozenset()


def classify_action_type(action_type: str) -> Risk:
    if action_type in SAFE_ACTION_TYPES:
        return Risk.SAFE
    return Risk.NEEDS_APPROVAL
