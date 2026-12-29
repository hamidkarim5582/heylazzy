"""Perceiver: picks the monitor with the focused window and combines screenshot + tree."""

import contextlib
import subprocess
import sys
from pathlib import Path

from fakes import FakeElement, element, load_windows
from PIL import Image

from agent.perception.browser import PageAccessibility
from agent.perception.capture import LOW_PAGE_ELEMENTS, PAGE_RETRIES, Perceiver
from agent.perception.geometry import Monitor
from agent.perception.screenshot import Screenshot, encode_screenshot
from agent.perception.tokens import estimate_tokens
from agent.perception.ui_tree import DesktopWindows, TreeReader, TreeResult

PRIMARY = Monitor(0, 0, 1920, 1080)
LEFT = Monitor(-1920, 0, 1920, 1080)


def fake_grab(monitor: Monitor, max_side: int) -> Screenshot:
    return encode_screenshot(Image.new("RGB", (monitor.width, monitor.height)), monitor, max_side)


def make_perceiver(fixture: str, foreground: tuple[int, int, int, int] | None) -> Perceiver:
    windows = load_windows(fixture)
    return Perceiver(
        max_side=1280,
        tree_reader=TreeReader(2.0, windows=lambda: windows, thread_context=contextlib.nullcontext),
        monitors=lambda: [PRIMARY, LEFT],
        foreground=lambda: foreground,
        grab=fake_grab,
    )


async def test_captures_the_monitor_with_the_focused_window() -> None:
    capture = await make_perceiver("notepad_like.json", (-1920, 0, 0, 1080)).capture()
    assert capture.geometry.monitor == LEFT
    assert 'Window "Untitled - Notepad"' in capture.tree.text
    assert capture.screenshot_ms >= 0 and capture.tree_ms >= 0
    assert capture.tree_tokens_estimate == estimate_tokens(capture.tree.text)


async def test_defaults_to_primary_monitor_without_focused_window() -> None:
    capture = await make_perceiver("explorer_like.json", None).capture()
    assert capture.geometry.monitor == PRIMARY
    assert capture.tree.element_count == 11  # focused window only


def test_token_estimate() -> None:
    assert estimate_tokens("") == 0
    assert estimate_tokens("abcd") == 2  # 1 token + 10% margin, rounded up
    assert estimate_tokens("x" * 400) == 110


def test_importing_the_server_does_not_import_uiautomation() -> None:
    """uiautomation sets DPI awareness on import; main() must set ours first."""
    code = "import sys, agent.main; print('uiautomation' in sys.modules)"
    agent_dir = Path(__file__).resolve().parents[1]
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=agent_dir, capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "False"


async def test_browser_page_is_prepared_before_the_tree_is_read() -> None:
    order: list[str] = []
    windows = load_windows("browser_login_like.json")

    def read_windows() -> DesktopWindows:
        order.append("tree")
        return windows

    async def no_wait(_seconds: float) -> None:
        order.append("warm-up")

    pages = PageAccessibility(
        foreground=lambda: 1,
        program_of=lambda _hwnd: "chrome.exe",
        page_windows=lambda _hwnd: [2],
        signal=lambda _hwnd: order.append("signal"),
        sleep=no_wait,
    )
    perceiver = Perceiver(
        max_side=1280,
        tree_reader=TreeReader(2.0, windows=read_windows, thread_context=contextlib.nullcontext),
        monitors=lambda: [PRIMARY],
        foreground=lambda: (0, 0, 100, 100),
        grab=fake_grab,
        page_accessibility=pages,
    )
    await perceiver.capture()
    assert order == ["signal", "warm-up", "tree"]


def _browser(page_ready: bool) -> DesktopWindows:
    content = [element("Text", "Example Domain", (10, 110, 300, 140))] if page_ready else []
    page = element("Document", "Example", (0, 100, 1000, 700), children=content)
    window = element("Window", "Example", (0, 0, 1000, 700), children=[page])
    return DesktopWindows(focused=FakeElement(window), focused_program="msedge.exe")


def _retrying_perceiver(
    ready_from_read: int, *, enabled: bool = True, program: str = "msedge.exe"
) -> tuple[Perceiver, list[str]]:
    events: list[str] = []
    reads = 0

    def read_windows() -> DesktopWindows:
        nonlocal reads
        reads += 1
        events.append("tree")
        windows = _browser(page_ready=reads >= ready_from_read)
        return DesktopWindows(windows.focused, focused_program=program)

    async def wait(_seconds: float) -> None:
        events.append("wait")

    pages = PageAccessibility(
        enabled=enabled,
        foreground=lambda: 1,
        program_of=lambda _hwnd: program,
        page_windows=lambda _hwnd: [2],  # the same page window after a tab switch
        signal=lambda _hwnd: events.append("signal"),
        sleep=wait,
    )
    perceiver = Perceiver(
        max_side=1280,
        tree_reader=TreeReader(2.0, windows=read_windows, thread_context=contextlib.nullcontext),
        monitors=lambda: [PRIMARY],
        foreground=lambda: (0, 0, 100, 100),
        grab=fake_grab,
        page_accessibility=pages,
    )
    return perceiver, events


async def test_browser_capture_without_page_content_is_retried() -> None:
    perceiver, events = _retrying_perceiver(ready_from_read=2)
    capture = await perceiver.capture()
    assert capture.page_retries == 1
    assert capture.tree.page_elements == 1
    assert events == ["signal", "wait", "tree", "signal", "wait", "tree"]


async def test_retries_stop_after_the_limit() -> None:
    perceiver, events = _retrying_perceiver(ready_from_read=99)
    capture = await perceiver.capture()
    assert capture.page_retries == PAGE_RETRIES
    assert events.count("tree") == PAGE_RETRIES + 1
    assert "use the screenshot" in capture.tree.text


async def test_no_retry_when_the_page_is_ready_or_not_a_browser_or_turned_off() -> None:
    for perceiver, _ in (
        _retrying_perceiver(ready_from_read=1),
        _retrying_perceiver(ready_from_read=99, program="notepad.exe"),
        _retrying_perceiver(ready_from_read=99, enabled=False),
    ):
        assert (await perceiver.capture()).page_retries == 0


class ScriptedReader:
    """Returns prepared tree results in order (stands in for TreeReader)."""

    def __init__(self, results: list[TreeResult]) -> None:
        self.results = results
        self.reads = 0

    async def read(self, _geometry: object) -> TreeResult:
        self.reads += 1
        return self.results[min(self.reads, len(self.results)) - 1]


def _tree(status: str, page: int) -> TreeResult:
    return TreeResult(text="# t", element_count=page, status=status, page_elements=page,
                      browser=True)  # type: ignore[arg-type]  # fmt: skip


def _scripted(results: list[TreeResult]) -> tuple[Perceiver, ScriptedReader]:
    reader = ScriptedReader(results)

    async def no_wait(_seconds: float) -> None:
        return None

    pages = PageAccessibility(
        foreground=lambda: 1,
        program_of=lambda _hwnd: "msedge.exe",
        page_windows=lambda _hwnd: [2],
        signal=lambda _hwnd: None,
        sleep=no_wait,
    )
    perceiver = Perceiver(
        max_side=1280,
        tree_reader=reader,  # type: ignore[arg-type]
        monitors=lambda: [PRIMARY],
        foreground=lambda: (0, 0, 100, 100),
        grab=fake_grab,
        page_accessibility=pages,
    )
    return perceiver, reader


async def test_timed_out_page_with_few_elements_is_retried_once() -> None:
    perceiver, reader = _scripted([_tree("timeout", 25), _tree("limit", 110)])
    capture = await perceiver.capture()
    assert (capture.page_retries, reader.reads, capture.tree.page_elements) == (1, 2, 110)


async def test_only_one_retry_for_timeouts() -> None:
    perceiver, reader = _scripted([_tree("timeout", 25), _tree("timeout", 30)])
    capture = await perceiver.capture()
    assert (capture.page_retries, reader.reads) == (1, 2)


async def test_empty_then_timed_out_uses_both_retries() -> None:
    perceiver, reader = _scripted([_tree("complete", 0), _tree("timeout", 10), _tree("limit", 90)])
    capture = await perceiver.capture()
    assert (capture.page_retries, reader.reads) == (2, 3)


async def test_timed_out_page_with_enough_elements_is_not_retried() -> None:
    perceiver, reader = _scripted([_tree("timeout", LOW_PAGE_ELEMENTS)])
    assert (await perceiver.capture()).page_retries == 0
    assert reader.reads == 1
