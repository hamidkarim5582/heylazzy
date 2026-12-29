"""Checks that this PC allows the input hooks used for "pause when the user takes over".

    python -m agent.actions.hook_check

Counts mouse and keyboard events for a few seconds and prints the counts only: never which
key. It sends no input. Exit code 1 means Windows or security software refused the hooks.
"""

from __future__ import annotations

import argparse
import sys
import time

from agent.actions.control import PauseReason
from agent.actions.user_input import HookError, HookThread, InputFilter


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the user-input hooks (counts only).")
    parser.add_argument("--seconds", type=float, default=5.0)
    seconds = min(30.0, max(0.1, parser.parse_args().seconds))
    counts: dict[PauseReason, int] = {"mouse": 0, "keyboard": 0}

    def count(reason: PauseReason) -> None:
        counts[reason] += 1

    events = InputFilter(count)
    hooks = HookThread(events)
    try:
        hooks.start()
    except HookError:
        print("FAILED: the input hooks were refused. See 'Antivirus and the input hook' in README.")
        return 1
    events.arm()
    print(f"Hooks installed. Move the mouse and press a few keys ({seconds:g} s)...")
    time.sleep(seconds)
    hooks.stop()
    print(f"mouse events: {counts['mouse']} | key events: {counts['keyboard']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
