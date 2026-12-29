"""UI tree walk and text format, using fake elements from tests/fixtures (no live screen)."""

import asyncio
import contextlib
import threading
import time
from types import SimpleNamespace
from typing import Any

import pytest
from fakes import FakeElement, element, load_roots, load_windows, windows_from

from agent.perception.geometry import Monitor, ScreenGeometry
from agent.perception.ui_tree import (
    BUSY_NOTE,
    MAX_OTHER_WINDOWS,
    MAX_STUCK_READS,
    TIMEOUT_NOTE,
    DesktopWindows,
    ElementInfo,
    TreeReader,
    UiaElement,
    build_tree,
    render,
    walk_windows,
)

PRIMARY = ScreenGeometry.for_monitor(Monitor(0, 0, 1920, 1080), 1280)
LEFT = ScreenGeometry.for_monitor(Monitor(-1920, 0, 1920, 1080), 1280)


def lines(text: str) -> list[str]:
    return text.splitlines()


def test_explorer_like_tree() -> None:
    result = build_tree(load_roots("explorer_like.json"), PRIMARY)
    assert result.status == "complete"
    assert result.element_count == 13
    out = lines(result.text)
    assert out[0].startswith("# 13 elements; boxes are screenshot pixels")
    assert out[1] == '[1] Window "Documents - File Explorer" @(0,0,1280,693)'
    assert out[2] == '  [2] Button "Back" @(6,33,27,53)'
    assert out[3] == '  [3] Button "Forward" @(30,33,50,53) disabled'
    assert out[4] == (
        '  [4] Edit "Address" value="C:\\Users\\Test\\Documents" @(200,33,800,53) focused'
    )
    assert out[5] == "  [5] Button @(806,33,827,53)"  # unnamed but actionable
    assert out[6] == '  [6] Tree "Navigation Pane" @(0,80,200,693)'
    assert out[7] == '    [7] TreeItem "Desktop" @(6,86,193,107)'


def test_focused_window_comes_first_and_other_windows_follow() -> None:
    text = build_tree(load_roots("explorer_like.json"), PRIMARY).text
    assert text.index("File Explorer") < text.index('Window "Taskbar"')
    assert '[13] Button "Start"' in text


@pytest.mark.parametrize(
    "hidden",
    ["Hidden far below", "zero size", "on another monitor", "vanished", "Minimized app",
     "should not appear"],
)  # fmt: skip
def test_invisible_or_irrelevant_elements_are_skipped(hidden: str) -> None:
    assert hidden not in build_tree(load_roots("explorer_like.json"), PRIMARY).text


def test_unnamed_layout_panes_are_not_listed() -> None:
    text = build_tree(load_roots("explorer_like.json"), PRIMARY).text
    assert "] Pane" not in text


def test_password_value_is_never_included() -> None:
    text = build_tree(load_roots("browser_login_like.json"), PRIMARY).text
    assert "hunter2" not in text
    assert 'Edit "Password" value=<hidden>' in text
    assert 'value="test@example.test"' in text


def test_text_is_flattened_escaped_and_truncated() -> None:
    text = build_tree(load_roots("browser_login_like.json"), PRIMARY).text
    assert 'Text "Line one line \\"two\\" with tabs"' in text
    link = next(line for line in lines(text) if "Hyperlink" in line)
    name = link.split('"')[1]
    assert len(name) == 80 and name.endswith("…")


def test_secondary_monitor_with_negative_coordinates() -> None:
    result = build_tree(load_roots("notepad_like.json"), LEFT)
    assert '[1] Window "Untitled - Notepad" @(0,0,1280,720)' in result.text
    assert 'Document "Text editor" value="Shopping list" @(6,46,1273,693) focused' in result.text


def test_elements_on_another_monitor_are_dropped() -> None:
    result = build_tree(load_roots("notepad_like.json"), PRIMARY)
    assert result.element_count == 0


def test_limit_caps_elements_and_says_so() -> None:
    buttons = [element("Button", f"b{i}", (10, 10 + i, 50, 11 + i)) for i in range(400)]
    window = element("Window", "Big", (0, 0, 1920, 1080), children=buttons)
    result = build_tree([FakeElement(window)], PRIMARY, max_elements=150)
    assert result.element_count == 150
    assert result.status == "limit"
    assert "limit reached" in lines(result.text)[0]


def test_breadth_first_keeps_siblings_of_a_deep_branch() -> None:
    deep = element("Group", "level0", (0, 0, 500, 500))
    node = deep
    for depth in range(1, 300):
        child = element("Group", f"level{depth}", (0, 0, 500, 500))
        node["children"] = [child]
        node = child
    window = element(
        "Window", "W", (0, 0, 1920, 1080),
        children=[deep, element("Button", "Important OK", (600, 600, 700, 640))],
    )  # fmt: skip
    text = build_tree([FakeElement(window)], PRIMARY, max_elements=20).text
    assert '"Important OK"' in text


def test_deadline_stops_the_walk_with_partial_result() -> None:
    ticks = iter(range(1000))
    buttons = [element("Button", f"b{i}", (10, 10, 50, 40)) for i in range(50)]
    window = element("Window", "W", (0, 0, 1920, 1080), children=buttons)
    result = build_tree(
        [FakeElement(window)], PRIMARY, deadline=10, clock=lambda: float(next(ticks))
    )
    assert result.status == "timeout"
    assert 0 < result.element_count < 51
    assert "time limit reached" in lines(result.text)[0]


def _reader(windows: DesktopWindows, timeout_s: float, **options: Any) -> TreeReader:
    return TreeReader(
        timeout_s, windows=lambda: windows, thread_context=contextlib.nullcontext, **options
    )


async def test_reader_returns_focused_window_tree_with_other_window_lines() -> None:
    result = await _reader(load_windows("explorer_like.json"), 2.0).read(PRIMARY)
    assert result.status == "complete" and result.element_count == 11
    assert '- "Taskbar" (explorer.exe)' in result.text
    assert '"Start"' not in result.text


async def test_reader_can_include_other_windows() -> None:
    windows = load_windows("explorer_like.json")
    result = await _reader(windows, 2.0, include_other_windows=True).read(PRIMARY)
    assert result.element_count == 13
    assert '[13] Button "Start"' in result.text


class HangsForever(FakeElement):
    """An element whose read never returns until the test releases it."""

    def __init__(self, release: threading.Event) -> None:
        super().__init__(element("Window", "Hung", (0, 0, 100, 100)))
        self.release = release

    def info(self) -> ElementInfo:
        self.release.wait()
        return super().info()


async def test_a_read_stuck_forever_does_not_block_the_next_reads() -> None:
    release = threading.Event()
    windows = iter([windows_from([HangsForever(release)])])
    healthy = load_windows("explorer_like.json")
    reader = TreeReader(0.1, windows=lambda: next(windows, healthy),
                        thread_context=contextlib.nullcontext)  # fmt: skip
    try:
        start = time.monotonic()
        first = await reader.read(PRIMARY)
        assert time.monotonic() - start < 0.9  # gave up after timeout + grace
        assert first.status == "timeout" and TIMEOUT_NOTE in first.text
        assert reader.stuck_reads == 1
        second = await reader.read(PRIMARY)  # a fresh thread, not "busy"
        assert second.status == "complete" and second.element_count == 11
    finally:
        release.set()
    assert await _stuck_reads_drain(reader)  # the abandoned read finished on its own


async def _stuck_reads_drain(reader: TreeReader, limit_s: float = 2.0) -> bool:
    """Released threads finish on their own; allow for a slow, busy test machine."""
    for _ in range(int(limit_s / 0.02)):
        if reader.stuck_reads == 0:
            return True
        await asyncio.sleep(0.02)
    return reader.stuck_reads == 0


async def test_reads_report_busy_only_while_too_many_are_stuck() -> None:
    release = threading.Event()
    reader = TreeReader(0.05, windows=lambda: windows_from([HangsForever(release)]),
                        thread_context=contextlib.nullcontext)  # fmt: skip
    try:
        for _ in range(MAX_STUCK_READS):
            assert (await reader.read(PRIMARY)).status == "timeout"
        busy = await reader.read(PRIMARY)
        assert busy.status == "busy" and BUSY_NOTE in busy.text
    finally:
        release.set()
    assert await _stuck_reads_drain(reader)


# --- Focused window only, with a summary line per other window -------------------------


def test_only_the_focused_window_is_walked_by_default() -> None:
    result = walk_windows(load_windows("explorer_like.json"), PRIMARY)
    out = lines(result.text)
    assert result.element_count == 11
    assert out[0].startswith("# 11 elements")
    assert '] Window "Taskbar"' not in result.text and '"Start"' not in result.text
    assert out[-3:] == [
        "# Other open windows (title, program):",
        '- "Taskbar" (explorer.exe)',
        '- "Minimized app" (app.exe) minimized',
    ]


def test_include_other_windows_walks_them_after_the_focused_one() -> None:
    text = walk_windows(
        load_windows("explorer_like.json"), PRIMARY, include_other_windows=True
    ).text
    assert text.index("File Explorer") < text.index('[13] Button "Start"')
    assert text.index('[13] Button "Start"') < text.index("# Other open windows")
    assert '- "Taskbar" (explorer.exe)' in text


def test_a_small_focused_window_is_not_padded_with_other_windows() -> None:
    editor = element("Document", "Text editor", (5, 60, 1900, 1000))
    notepad = element(
        "Window", "Notepad", (0, 0, 1920, 1080), program="notepad.exe", children=[editor]
    )
    busy = [element("Button", f"b{i}", (10, 10, 50, 40)) for i in range(300)]
    browser = element("Window", "Big page", (0, 0, 1920, 1080), program="chrome.exe", children=busy)
    result = walk_windows(windows_from([FakeElement(notepad), FakeElement(browser)]), PRIMARY)
    assert result.status == "complete"
    assert result.element_count == 2
    assert result.visited == 2
    assert '- "Big page" (chrome.exe)' in result.text


def test_window_lines_are_cleaned_and_capped() -> None:
    focused = FakeElement(element("Window", "Main", (0, 0, 1920, 1080)))
    odd = [
        element("Window", 'Say "hi"\n  there', (0, 0, 10, 10), program="a.exe"),
        element("Window", "x" * 200, (0, 0, 10, 10)),
    ]
    filler = [element("Window", f"w{i}", (0, 0, 10, 10)) for i in range(20)]
    result = walk_windows(windows_from([focused, *(FakeElement(s) for s in odd + filler)]), PRIMARY)
    window_lines = [line for line in lines(result.text) if line.startswith("- ")]
    assert len(window_lines) == MAX_OTHER_WINDOWS
    assert window_lines[0] == '- "Say \\"hi\\" there" (a.exe)'
    assert window_lines[1] == f'- "{"x" * 79}…"'  # no program known: no brackets


def test_no_focused_window_still_lists_the_others() -> None:
    other = FakeElement(element("Window", "Somewhere", (0, 0, 10, 10), program="b.exe"))
    result = walk_windows(DesktopWindows(focused=None, others=windows_from([other, other]).others),
                          PRIMARY)  # fmt: skip
    assert result.element_count == 0
    assert '- "Somewhere" (b.exe)' in result.text


def test_visited_counts_elements_read_but_not_listed() -> None:
    window = element("Window", "W", (0, 0, 1920, 1080), children=[
        element("Pane", "", (0, 0, 100, 100), children=[element("Button", "OK", (1, 1, 20, 20))]),
        element("Button", "Gone", (0, 0, 10, 10), offscreen=True),
    ])  # fmt: skip
    result = build_tree([FakeElement(window)], PRIMARY)
    assert result.element_count == 2
    assert result.visited == 4


# --- Live adapter reads as little as possible (fake control, no live app) -------------


class FakeControl:
    """Duck-typed `uiautomation.Control` that records which properties were read."""

    def __init__(self, role: str, *, offscreen: bool = False, rect: tuple[int, ...] = (0, 0, 9, 9),
                 password: bool = False) -> None:  # fmt: skip
        self.read: list[str] = []
        self._values: dict[str, Any] = {
            "IsOffscreen": offscreen,
            "BoundingRectangle": SimpleNamespace(
                left=rect[0], top=rect[1], right=rect[2], bottom=rect[3]
            ),
            "ControlTypeName": f"{role}Control",
            "Name": "n",
            "IsEnabled": True,
            "HasKeyboardFocus": False,
            "IsPassword": password,
        }

    def __getattr__(self, name: str) -> Any:
        if name in self._values:
            self.read.append(name)
            return self._values[name]
        if name == "GetPropertyValue":
            self.read.append("Value")
            return lambda _prop: "secret"
        raise AttributeError(name)


def test_offscreen_or_empty_elements_read_only_visibility() -> None:
    for control in (
        FakeControl("Button", offscreen=True),
        FakeControl("Button", rect=(5, 5, 5, 9)),
    ):
        info = UiaElement(control).info()  # type: ignore[arg-type]
        assert info.offscreen
        assert control.read == ["IsOffscreen", "BoundingRectangle"]


def test_value_is_read_only_for_value_roles() -> None:
    button = FakeControl("Button")
    assert UiaElement(button).info().value is None  # type: ignore[arg-type]
    assert "Value" not in button.read and "IsPassword" not in button.read


def test_password_field_value_is_never_read() -> None:
    field = FakeControl("Edit", password=True)
    info = UiaElement(field).info()  # type: ignore[arg-type]
    assert info.is_password and info.value is None
    assert "Value" not in field.read


def test_value_role_reads_value() -> None:
    pytest.importorskip("uiautomation")
    edit = FakeControl("Edit")
    assert UiaElement(edit).info().value == "secret"  # type: ignore[arg-type]


# --- Only what is visible in the window / web page ------------------------------------


def _browser_window(page_children: list[dict[str, Any]]) -> FakeElement:
    page = element("Document", "Example Domain", (0, 100, 1000, 700), children=page_children)
    toolbar = element("ToolBar", "", (0, 0, 1000, 100),
                      children=[element("Button", "Reload", (5, 5, 30, 30))])  # fmt: skip
    return FakeElement(element("Window", "Example", (0, 0, 1000, 700), children=[toolbar, page]))


def test_page_elements_outside_the_visible_page_are_left_out() -> None:
    window = _browser_window([
        element("Text", "Example Domain", (10, 110, 300, 140)),
        element("Hyperlink", "More information...", (10, 200, 200, 220)),
        element("Text", "Footer far below the fold", (10, 2000, 300, 2030)),
        element("Button", "Right of the window", (1200, 300, 1300, 330)),
    ])  # fmt: skip
    result = walk_windows(DesktopWindows(focused=window, focused_program="chrome.exe"), PRIMARY)
    assert '"More information..."' in result.text
    assert "Footer" not in result.text and "Right of the window" not in result.text
    assert result.page_elements == 2
    assert "use the screenshot" not in result.text


def test_browser_without_page_content_says_to_use_the_screenshot() -> None:
    windows = DesktopWindows(focused=_browser_window([]), focused_program="msedge.exe")
    out = lines(walk_windows(windows, PRIMARY).text)
    assert out[1] == "# The web page's content is not in this list; use the screenshot for it."


def test_no_page_note_for_other_programs() -> None:
    windows = DesktopWindows(focused=_browser_window([]), focused_program="notepad.exe")
    assert "use the screenshot" not in walk_windows(windows, PRIMARY).text


def test_elements_outside_their_window_are_left_out() -> None:
    window = element("Window", "Small", (100, 100, 500, 400), children=[
        element("Button", "Inside", (120, 120, 200, 150)),
        element("Button", "Outside", (800, 800, 900, 850)),
    ])  # fmt: skip
    text = build_tree([FakeElement(window)], PRIMARY).text
    assert '"Inside"' in text and "Outside" not in text


def test_timed_out_and_busy_trees_say_to_rely_on_the_screenshot() -> None:
    ticks = iter(range(1000))
    buttons = [element("Button", f"b{i}", (10, 10, 50, 40)) for i in range(50)]
    window = element("Window", "W", (0, 0, 1920, 1080), children=buttons)
    timed_out = build_tree([FakeElement(window)], PRIMARY, deadline=10,
                           clock=lambda: float(next(ticks)))  # fmt: skip
    assert lines(timed_out.text)[1] == TIMEOUT_NOTE
    assert TIMEOUT_NOTE.startswith("# Partial list (timed out)")
    assert lines(render([], "busy").text)[1] == BUSY_NOTE
    assert TIMEOUT_NOTE not in build_tree([FakeElement(window)], PRIMARY).text
