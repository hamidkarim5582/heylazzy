"""Screenshot capture with `mss`, downscaled with Pillow before it goes to the model.

Captures one monitor (the one showing the focused window), shrinks it so the longest side
is at most `max_side`, and returns PNG bytes plus the `ScreenGeometry` needed to map model
coordinates back to real pixels. Screenshots live in memory only (safety rule 8).
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import mss
from PIL import Image

from agent.perception.geometry import Monitor, ScreenGeometry


@dataclass(frozen=True)
class Screenshot:
    png: bytes
    geometry: ScreenGeometry


def list_monitors() -> list[Monitor]:
    """Physical monitors; the primary monitor comes first (mss order)."""
    with mss.mss() as sct:
        return [
            Monitor(left=m["left"], top=m["top"], width=m["width"], height=m["height"])
            for m in sct.monitors[1:]
        ]


def encode_screenshot(image: Image.Image, monitor: Monitor, max_side: int) -> Screenshot:
    """Downscale a full-resolution monitor image and encode it as PNG."""
    if image.size != (monitor.width, monitor.height):
        raise ValueError(f"image size {image.size} does not match monitor {monitor}")
    geometry = ScreenGeometry.for_monitor(monitor, max_side)
    target = (geometry.image_width, geometry.image_height)
    if image.size != target:
        image = image.resize(target, Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=False, compress_level=6)
    return Screenshot(png=buffer.getvalue(), geometry=geometry)


def capture_monitor(monitor: Monitor, max_side: int) -> Screenshot:
    """Grab one monitor from the real screen (blocking; run it in a thread)."""
    region = {
        "left": monitor.left,
        "top": monitor.top,
        "width": monitor.width,
        "height": monitor.height,
    }
    with mss.mss() as sct:
        shot = sct.grab(region)
    image = Image.frombytes("RGB", shot.size, bytes(shot.raw), "raw", "BGRX")
    return encode_screenshot(image, monitor, max_side)
