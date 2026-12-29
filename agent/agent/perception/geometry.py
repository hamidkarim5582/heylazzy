"""Screen geometry: which monitor was captured and how screenshot pixels map to screen pixels.

All screen coordinates here are *physical* pixels on the Windows virtual desktop (the agent
enables per-monitor DPI awareness at startup, see `dpi.py`). A monitor left of or above the
primary one has negative `left` / `top`.

The model sees a downscaled screenshot. It answers in screenshot ("image") coordinates;
`ScreenGeometry.to_screen` turns those back into real pixels for the mouse.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

Rect = tuple[int, int, int, int]
"""(left, top, right, bottom); right/bottom are exclusive."""

_EPSILON = 1e-6


def _floor(value: float) -> int:
    """Floor that tolerates float error (1.9999999 counts as 2)."""
    return math.floor(value + _EPSILON)


class OutOfScreenError(ValueError):
    """A coordinate lies outside the captured screenshot."""


@dataclass(frozen=True)
class Monitor:
    left: int
    top: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom

    def distance_to(self, x: int, y: int) -> int:
        dx = max(self.left - x, 0, x - (self.right - 1))
        dy = max(self.top - y, 0, y - (self.bottom - 1))
        return dx * dx + dy * dy


def fit_size(width: int, height: int, max_side: int) -> tuple[int, int]:
    """Size of the downscaled image: longest side at most `max_side`, never enlarged."""
    if width <= 0 or height <= 0 or max_side <= 0:
        raise ValueError("sizes must be positive")
    longest = max(width, height)
    if longest <= max_side:
        return width, height
    factor = max_side / longest
    return max(1, round(width * factor)), max(1, round(height * factor))


@dataclass(frozen=True)
class ScreenGeometry:
    monitor: Monitor
    image_width: int
    image_height: int

    @classmethod
    def for_monitor(cls, monitor: Monitor, max_side: int) -> ScreenGeometry:
        width, height = fit_size(monitor.width, monitor.height, max_side)
        return cls(monitor=monitor, image_width=width, image_height=height)

    @property
    def scale_x(self) -> float:
        """Image pixels per screen pixel, horizontally (1.0 = not downscaled)."""
        return self.image_width / self.monitor.width

    @property
    def scale_y(self) -> float:
        return self.image_height / self.monitor.height

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        """Map a point in the screenshot to physical screen pixels (centre of its block)."""
        if not (0 <= x < self.image_width and 0 <= y < self.image_height):
            raise OutOfScreenError(
                f"({x}, {y}) is outside the {self.image_width}x{self.image_height} screenshot"
            )
        sx = min(self.monitor.width - 1, _floor((x + 0.5) / self.scale_x))
        sy = min(self.monitor.height - 1, _floor((y + 0.5) / self.scale_y))
        return self.monitor.left + sx, self.monitor.top + sy

    def to_image(self, x: int, y: int) -> tuple[int, int]:
        """Map a physical screen point to screenshot coordinates."""
        if not self.monitor.contains(x, y):
            raise OutOfScreenError(f"({x}, {y}) is not on the captured monitor")
        ix = _floor((x - self.monitor.left) * self.scale_x)
        iy = _floor((y - self.monitor.top) * self.scale_y)
        return min(ix, self.image_width - 1), min(iy, self.image_height - 1)

    def rect_to_image(self, rect: Rect) -> Rect | None:
        """Clip a screen rectangle to the monitor and map it to the screenshot.

        Returns None when nothing of the rectangle is visible on the captured monitor.
        """
        left, top, right, bottom = rect
        m = self.monitor
        left, top = max(left, m.left), max(top, m.top)
        right, bottom = min(right, m.right), min(bottom, m.bottom)
        if right <= left or bottom <= top:
            return None
        image_left = _floor((left - m.left) * self.scale_x)
        image_top = _floor((top - m.top) * self.scale_y)
        return (
            image_left,
            image_top,
            max(image_left + 1, round((right - m.left) * self.scale_x)),
            max(image_top + 1, round((bottom - m.top) * self.scale_y)),
        )


def pick_monitor(monitors: Sequence[Monitor], window: Rect | None) -> Monitor:
    """The monitor showing the centre of `window`; the first (primary) one if unknown."""
    if not monitors:
        raise ValueError("no monitors")
    if window is None:
        return monitors[0]
    left, top, right, bottom = window
    cx, cy = (left + right) // 2, (top + bottom) // 2
    for monitor in monitors:
        if monitor.contains(cx, cy):
            return monitor
    return min(monitors, key=lambda m: m.distance_to(cx, cy))
