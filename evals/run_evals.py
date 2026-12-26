"""Runs the eval task suite and reports success rate, average steps and cost per task.

Built in M6. Tasks are YAML files in `evals/tasks/`. Evals must run inside a test VM or a
test user account, never on the developer's real files (safety rule 9).
"""

from __future__ import annotations

import sys
from pathlib import Path

TASKS_DIR = Path(__file__).resolve().parent / "tasks"


def main() -> int:
    tasks = sorted(TASKS_DIR.glob("*.yaml"))
    print(f"Found {len(tasks)} eval tasks in {TASKS_DIR}. The runner is built in M6.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
