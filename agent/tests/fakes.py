"""Fake UI Automation elements and helpers for perception tests (no live screen needed)."""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from agent.perception.ui_tree import (
    DesktopWindows,
    ElementInfo,
    ElementSource,
    OtherWindow,
    WindowSummary,
)

FIXTURES = Path(__file__).parent / "fixtures"


class FakeElement:
    def __init__(self, spec: dict[str, Any], *, info_delay_s: float = 0.0) -> None:
        self.spec = spec
        self.info_delay_s = info_delay_s
        self.kids = [FakeElement(c, info_delay_s=info_delay_s) for c in spec.get("children", [])]

    def info(self) -> ElementInfo:
        if self.spec.get("raises"):
            raise RuntimeError("element vanished")
        if self.info_delay_s:
            time.sleep(self.info_delay_s)
        left, top, right, bottom = self.spec["rect"]
        return ElementInfo(
            role=self.spec["role"],
            name=self.spec.get("name", ""),
            value=self.spec.get("value"),
            rect=(left, top, right, bottom),
            enabled=self.spec.get("enabled", True),
            focused=self.spec.get("focused", False),
            offscreen=self.spec.get("offscreen", False),
            is_password=self.spec.get("is_password", False),
            runtime_id=tuple(self.spec.get("runtime_id", ())),
        )

    def children(self) -> Sequence[ElementSource]:
        return self.kids

    def summary(self) -> WindowSummary:
        return WindowSummary(
            title=self.spec.get("name", ""),
            program=self.spec.get("program"),
            minimized=self.spec.get("minimized", False),
        )


def load_roots(name: str) -> list[ElementSource]:
    specs = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return [FakeElement(spec) for spec in specs]


def windows_from(elements: Sequence[FakeElement]) -> DesktopWindows:
    """The first element is the focused window; the rest are the other open windows."""
    if not elements:
        return DesktopWindows(focused=None)
    others = [OtherWindow(summary=e.summary(), source=e) for e in elements[1:]]
    return DesktopWindows(focused=elements[0], others=others)


def load_windows(name: str) -> DesktopWindows:
    specs = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return windows_from([FakeElement(spec) for spec in specs])


def element(role: str, name: str, rect: tuple[int, int, int, int], **extra: Any) -> dict[str, Any]:
    return {"role": role, "name": name, "rect": list(rect), **extra}
