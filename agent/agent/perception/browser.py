"""Web page content for Chrome and Edge in the UI tree.

Chrome and Edge build the accessibility tree of the web page only after they detect
assistive technology. On Windows they announce themselves with a custom WinEvent and treat
a `WM_GETOBJECT` for custom object id 1, sent to the page's `Chrome_RenderWidgetHostHWND`
window, as "a screen reader is running". Without it only the toolbar is in the tree.

`PageAccessibility` sends that message:

- only when the **focused** window belongs to Chrome or Edge (nothing else is touched);
- only while a task asks for captures. The agent cannot switch it off again: the browser
  keeps building the page tree for that browser session, which costs it some CPU;
- the first time it sees a page window in the current task it waits a moment
  (`warmup_s`) so the first capture already has the page. `end_task()` forgets the pages.
- a tab switch can reuse the same page window, so the new tab looks "already seen"; the
  `Perceiver` therefore retries a browser capture whose tree has no page content yet
  (`retry_wait`: signal again, wait, capture again; at most `PAGE_RETRIES` times).

The screenshot stays the fallback for page content the tree does not show (canvas, video,
pages that block accessibility, policy `RendererAccessibilityEnabled=false`).

When HeyLazzy starts a browser itself (`open_app`, M3), `launch_arguments()` adds
`--force-renderer-accessibility` so the page tree is there from the first capture. The flag
only works when it starts a new browser process; an already-running browser ignores it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from agent.perception.windows import (
    child_windows_of_class,
    foreground_window_handle,
    send_get_object,
    window_program_name,
)

BROWSER_PROGRAMS = frozenset({"chrome.exe", "msedge.exe"})
PAGE_WINDOW_CLASS = "Chrome_RenderWidgetHostHWND"
SCREEN_READER_OBJECT_ID = 1  # Chromium's custom object id for assistive-tech detection
PAGE_ACCESSIBILITY_FLAG = "--force-renderer-accessibility"
DEFAULT_WARMUP_S = 0.3


def is_browser(program: str | None) -> bool:
    return (program or "").lower() in BROWSER_PROGRAMS


def domain_of(url: str | None) -> str | None:
    """Only the host of a page address ("example.com"), never the path, query or user."""
    text = (url or "").strip()
    if not text or any(ch.isspace() for ch in text):
        return None
    if "://" not in text:
        text = "https://" + text
    try:
        host = urlsplit(text).hostname
    except ValueError:
        return None
    return host or None


def launch_arguments(program: str) -> list[str]:
    """Extra command-line arguments when HeyLazzy itself starts `program` (M3 `open_app`)."""
    return [PAGE_ACCESSIBILITY_FLAG] if is_browser(program) else []


class PageAccessibility:
    """Asks the focused Chrome/Edge window to expose its web page to UI Automation."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        warmup_s: float = DEFAULT_WARMUP_S,
        foreground: Callable[[], int] = foreground_window_handle,
        program_of: Callable[[int], str | None] = window_program_name,
        page_windows: Callable[[int], list[int]] = (
            lambda hwnd: child_windows_of_class(hwnd, PAGE_WINDOW_CLASS)
        ),
        signal: Callable[[int], None] = (
            lambda hwnd: send_get_object(hwnd, SCREEN_READER_OBJECT_ID)
        ),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._enabled = enabled
        self._warmup_s = warmup_s
        self._foreground = foreground
        self._program_of = program_of
        self._page_windows = page_windows
        self._signal = signal
        self._sleep = sleep
        self._seen: set[int] = set()

    async def prepare(self) -> None:
        """Before a capture: signal the focused browser's page windows (if any)."""
        if not self._enabled:
            return
        new_pages = await asyncio.to_thread(self._signal_focused_browser)
        if new_pages:
            await self._sleep(self._warmup_s)

    def _signal_focused_browser(self) -> bool:
        hwnd = self._foreground()
        if not hwnd or not is_browser(self._program_of(hwnd)):
            return False
        pages = self._page_windows(hwnd)
        for page in pages:
            self._signal(page)
        new = set(pages) - self._seen
        self._seen.update(pages)
        return bool(new)

    @property
    def enabled(self) -> bool:
        return self._enabled

    async def retry_wait(self) -> None:
        """The page had no content yet (e.g. a tab just shown): signal again and wait."""
        await asyncio.to_thread(self._signal_focused_browser)
        await self._sleep(self._warmup_s)

    def end_task(self) -> None:
        """Forget the pages seen in this task (the next task waits for its pages again)."""
        self._seen.clear()
