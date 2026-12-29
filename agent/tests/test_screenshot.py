"""Screenshot downscaling and PNG encoding, using generated images (no live screen)."""

import io

import pytest
from PIL import Image, ImageDraw

from agent.perception.geometry import Monitor
from agent.perception.screenshot import encode_screenshot


def _image_with_marker(width: int, height: int, marker: tuple[int, int, int, int]) -> Image.Image:
    image = Image.new("RGB", (width, height), "white")
    ImageDraw.Draw(image).rectangle(marker, fill="red")
    return image


def _decode(png: bytes) -> Image.Image:
    return Image.open(io.BytesIO(png)).convert("RGB")


def test_downscales_to_max_side_and_records_geometry() -> None:
    monitor = Monitor(0, 0, 1920, 1080)
    shot = encode_screenshot(_image_with_marker(1920, 1080, (900, 500, 1020, 580)), monitor, 1280)
    assert shot.png.startswith(b"\x89PNG")
    assert _decode(shot.png).size == (1280, 720)
    assert (shot.geometry.image_width, shot.geometry.image_height) == (1280, 720)
    assert shot.geometry.monitor == monitor


def test_marker_lands_where_the_geometry_says() -> None:
    monitor = Monitor(-1920, 0, 1920, 1080)
    shot = encode_screenshot(_image_with_marker(1920, 1080, (900, 500, 1020, 580)), monitor, 1280)
    centre_on_screen = (monitor.left + 960, 540)
    x, y = shot.geometry.to_image(*centre_on_screen)
    assert _decode(shot.png).getpixel((x, y)) == pytest.approx((255, 0, 0), abs=10)


def test_small_screens_are_not_enlarged() -> None:
    monitor = Monitor(0, 0, 1024, 768)
    shot = encode_screenshot(Image.new("RGB", (1024, 768)), monitor, 1280)
    assert _decode(shot.png).size == (1024, 768)
    assert shot.geometry.scale_x == 1.0


def test_rejects_image_that_does_not_match_the_monitor() -> None:
    with pytest.raises(ValueError):
        encode_screenshot(Image.new("RGB", (800, 600)), Monitor(0, 0, 1920, 1080), 1280)
