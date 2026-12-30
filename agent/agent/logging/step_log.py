"""Step log: one JSON line per step, with result codes, times, tokens and cost.

By default a line holds numbers and stable codes only: no task text, typed text, names,
titles or screen content. With `DEBUG_LOGGING=true` it also gets the task, the full action,
the model's note and the element list, and the screenshots are saved next to it (safety
rule 8). Files stay on this PC, in `%LOCALAPPDATA%\\HeyLazzy\\logs`.

A log that cannot be written must never stop a task, so write errors are only reported once.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from agent.models.base import Usage

log = logging.getLogger("agent.steps")


class StepLog:
    def __init__(self, folder: Path, *, debug: bool) -> None:
        self._debug = debug
        self._broken = False
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self._base = folder / f"task-{stamp}-{time.time_ns() % 1_000_000:06d}"

    @property
    def path(self) -> Path:
        return self._base.with_suffix(".jsonl")

    def start(self, *, model: str, task: str, budget_usd: float, max_steps: int) -> None:
        private = {"task": task} if self._debug else {}
        self._write("start", {"model": model, "budget_usd": budget_usd, "max_steps": max_steps,
                              **private})  # fmt: skip

    def step(
        self,
        number: int,
        numbers: dict[str, Any],
        usage: Usage,
        *,
        content: dict[str, Any],
        screenshot_png: bytes,
    ) -> None:
        """`numbers` holds codes and measurements only; `content` is for debug logging."""
        private = content if self._debug else {}
        self._write("step", {"step": number, **numbers, **_tokens(usage), **private})
        if self._debug:
            self._save(f"-step{number:02d}.png", screenshot_png)

    def end(self, *, end: str, problem: str | None, steps: int, usage: Usage) -> None:
        self._write("end", {"end": end, "problem": problem, "steps": steps, **_tokens(usage)})
        log.info("task %s after %d steps, $%.4f", end, steps, usage.cost_usd)

    def _write(self, event: str, data: dict[str, Any]) -> None:
        line = json.dumps({"event": event, "time": round(time.time(), 3), **data},
                          ensure_ascii=False, default=str)  # fmt: skip
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as file:
                file.write(line + "\n")
        except OSError as exc:
            self._report(exc)

    def _save(self, suffix: str, data: bytes) -> None:
        try:
            self._base.with_name(self._base.name + suffix).write_bytes(data)
        except OSError as exc:
            self._report(exc)

    def _report(self, exc: OSError) -> None:
        if not self._broken:
            log.warning("the step log cannot be written: %s", type(exc).__name__)
        self._broken = True


def _tokens(usage: Usage) -> dict[str, float]:
    return {**asdict(usage), "cost_usd": round(usage.cost_usd, 6)}
