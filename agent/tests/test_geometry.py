"""Coordinate maths: screenshot pixels <-> physical screen pixels, incl. multi-monitor.

Windows display scaling (125%/150%) does not appear here on purpose: the agent is
per-monitor DPI aware, so every number is a physical pixel. These tests use the physical
resolutions such monitors really have.
"""

import itertools

import pytest

from agent.perception.geometry import (
    Monitor,
    OutOfScreenError,
    ScreenGeometry,
    fit_size,
    pick_monitor,
)

PRIMARY_1080P = Monitor(0, 0, 1920, 1080)
LEFT_1080P = Monitor(-1920, 0, 1920, 1080)
MONITOR_4K = Monitor(0, 0, 3840, 2160)  # typically 150% scaling
QHD_ABOVE = Monitor(0, -1440, 2560, 1440)  # typically 125% scaling
PORTRAIT = Monitor(1920, -400, 1080, 1920)


@pytest.mark.parametrize(
    ("size", "max_side", "expected"),
    [
        ((1920, 1080), 1280, (1280, 720)),
        ((3840, 2160), 1280, (1280, 720)),
        ((2560, 1440), 1280, (1280, 720)),
        ((1366, 768), 1280, (1280, 720)),
        ((1080, 1920), 1280, (720, 1280)),
        ((1024, 768), 1280, (1024, 768)),  # never enlarged
        ((1920, 1080), 1920, (1920, 1080)),
        ((1920, 1080), 960, (960, 540)),
    ],
)
def test_fit_size(size: tuple[int, int], max_side: int, expected: tuple[int, int]) -> None:
    assert fit_size(*size, max_side) == expected


def test_fit_size_rejects_bad_input() -> None:
    with pytest.raises(ValueError):
        fit_size(0, 1080, 1280)


def test_scale_factors() -> None:
    geometry = ScreenGeometry.for_monitor(MONITOR_4K, 1280)
    assert geometry.scale_x == pytest.approx(1 / 3)
    assert geometry.scale_y == pytest.approx(1 / 3)


@pytest.mark.parametrize(
    ("monitor", "image_point", "screen_point"),
    [
        (PRIMARY_1080P, (0, 0), (0, 0)),
        (PRIMARY_1080P, (640, 360), (960, 540)),
        (PRIMARY_1080P, (1279, 719), (1919, 1079)),
        (MONITOR_4K, (640, 360), (1921, 1081)),
        (LEFT_1080P, (0, 0), (-1920, 0)),
        (LEFT_1080P, (640, 360), (-960, 540)),
        (QHD_ABOVE, (640, 360), (1281, -719)),  # centre of the 2x2 block
        (PORTRAIT, (360, 640), (1920 + 540, -400 + 960)),
    ],
)
def test_to_screen(
    monitor: Monitor, image_point: tuple[int, int], screen_point: tuple[int, int]
) -> None:
    geometry = ScreenGeometry.for_monitor(monitor, 1280)
    assert geometry.to_screen(*image_point) == screen_point


@pytest.mark.parametrize("monitor", [PRIMARY_1080P, LEFT_1080P, MONITOR_4K, QHD_ABOVE, PORTRAIT])
def test_model_point_round_trips_exactly(monitor: Monitor) -> None:
    geometry = ScreenGeometry.for_monitor(monitor, 1280)
    xs = range(0, geometry.image_width, 37)
    ys = range(0, geometry.image_height, 29)
    for x, y in itertools.product(xs, ys):
        screen = geometry.to_screen(x, y)
        assert monitor.contains(*screen)
        assert geometry.to_image(*screen) == (x, y)


@pytest.mark.parametrize("point", [(-1, 0), (0, -1), (1280, 0), (0, 720), (5000, 5000)])
def test_to_screen_rejects_points_outside_the_screenshot(point: tuple[int, int]) -> None:
    geometry = ScreenGeometry.for_monitor(PRIMARY_1080P, 1280)
    with pytest.raises(OutOfScreenError):
        geometry.to_screen(*point)


def test_to_image_rejects_points_on_other_monitors() -> None:
    geometry = ScreenGeometry.for_monitor(PRIMARY_1080P, 1280)
    with pytest.raises(OutOfScreenError):
        geometry.to_image(-5, 10)


def test_rect_to_image_scales_clips_and_drops() -> None:
    geometry = ScreenGeometry.for_monitor(PRIMARY_1080P, 1280)
    assert geometry.rect_to_image((300, 150, 360, 180)) == (200, 100, 240, 120)
    assert geometry.rect_to_image((1800, 1000, 2500, 1300)) == (1200, 666, 1280, 720)
    assert geometry.rect_to_image((2000, 0, 2100, 50)) is None
    assert geometry.rect_to_image((400, 400, 400, 400)) is None


def test_rect_to_image_keeps_tiny_elements_visible() -> None:
    geometry = ScreenGeometry.for_monitor(MONITOR_4K, 1280)
    left, top, right, bottom = geometry.rect_to_image((100, 100, 101, 101)) or (0, 0, 0, 0)
    assert right > left and bottom > top


def test_rect_on_negative_monitor() -> None:
    geometry = ScreenGeometry.for_monitor(LEFT_1080P, 1280)
    assert geometry.rect_to_image((-1920, 0, -960, 540)) == (0, 0, 640, 360)


def test_pick_monitor_uses_window_centre() -> None:
    monitors = [PRIMARY_1080P, LEFT_1080P]
    assert pick_monitor(monitors, (-1500, 100, -500, 900)) == LEFT_1080P
    assert pick_monitor(monitors, (100, 100, 900, 900)) == PRIMARY_1080P
    # Window straddling both monitors: the centre decides.
    assert pick_monitor(monitors, (-300, 0, 100, 500)) == LEFT_1080P


def test_pick_monitor_falls_back() -> None:
    monitors = [PRIMARY_1080P, LEFT_1080P]
    assert pick_monitor(monitors, None) == PRIMARY_1080P
    assert pick_monitor(monitors, (5000, 100, 5100, 200)) == PRIMARY_1080P
    assert pick_monitor(monitors, (-9000, 100, -8900, 200)) == LEFT_1080P
    with pytest.raises(ValueError):
        pick_monitor([], None)
