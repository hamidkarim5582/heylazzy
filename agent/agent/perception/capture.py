"""One perception snapshot: screenshot + UI tree of the monitor with the focused window.

The screenshot and the tree are read at the same time, each with its own timer. If the
focused window is Chrome or Edge, its web page is asked to expose its content first
(`browser.PageAccessibility`). Nothing is
written to disk (safety rule 8).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import TypeVar

from agent.perception.browser import PageAccessibility
from agent.perception.geometry import Monitor, Rect, ScreenGeometry, pick_monitor
from agent.perception.screenshot import Screenshot, capture_monitor, list_monitors
from agent.perception.tokens import estimate_tokens
from agent.perception.ui_tree import TreeReader, TreeResult
from agent.perception.windows import foreground_window_rect


@dataclass(frozen=True)
class Capture:
    screenshot: Screenshot
    tree: TreeResult
    screenshot_ms: float
    tree_ms: float
    tree_tokens_estimate: int
    page_retries: int = 0  # browser captures retried because the page was not ready yet

    @property
    def geometry(self) -> ScreenGeometry:
        return self.screenshot.geometry


T = TypeVar("T")

PAGE_RETRIES = 2  # at most ~0.6 s extra wait plus two captures
LOW_PAGE_ELEMENTS = 40  # a timed-out browser tree with fewer page elements is retried once


def _retry_reason(tree: TreeResult) -> str | None:
    if not tree.browser:
        return None
    if tree.status in ("complete", "limit") and tree.page_elements == 0:
        return "empty"
    if tree.status == "timeout" and tree.page_elements < LOW_PAGE_ELEMENTS:
        return "timeout"
    return None


async def _timed(work: Awaitable[T]) -> tuple[T, float]:
    start = time.perf_counter()
    result = await work
    return result, (time.perf_counter() - start) * 1000


class Perceiver:
    def __init__(
        self,
        *,
        max_side: int,
        tree_reader: TreeReader,
        monitors: Callable[[], list[Monitor]] = list_monitors,
        foreground: Callable[[], Rect | None] = foreground_window_rect,
        grab: Callable[[Monitor, int], Screenshot] = capture_monitor,
        page_accessibility: PageAccessibility | None = None,
    ) -> None:
        self._max_side = max_side
        self._tree_reader = tree_reader
        self._monitors = monitors
        self._foreground = foreground
        self._grab = grab
        self._pages = page_accessibility

    async def capture(self) -> Capture:
        """Screenshot + tree. A browser page that is not ready yet is captured again.

        Retried (wait 300 ms each time, at most `PAGE_RETRIES` in all): a browser tree with
        no page content, or one that timed out with fewer than `LOW_PAGE_ELEMENTS` page
        elements (a page still loading after a tab switch; at most one such retry).
        """
        pages = self._pages
        if pages is not None:
            await pages.prepare()  # focused Chrome/Edge only: expose the web page
        capture = await self._capture_once()
        retries = timeout_retries = 0
        while pages is not None and pages.enabled and retries < PAGE_RETRIES:
            reason = _retry_reason(capture.tree)
            if reason is None or (reason == "timeout" and timeout_retries >= 1):
                break
            retries += 1
            timeout_retries += reason == "timeout"
            await pages.retry_wait()
            capture = await self._capture_once()
        return replace(capture, page_retries=retries)

    def end_task(self) -> None:
        """Call when a task is over: the next one waits for its web pages again."""
        if self._pages is not None:
            self._pages.end_task()

    async def _capture_once(self) -> Capture:
        monitor = pick_monitor(await asyncio.to_thread(self._monitors), self._foreground())
        geometry = ScreenGeometry.for_monitor(monitor, self._max_side)
        (screenshot, shot_ms), (tree, tree_ms) = await asyncio.gather(
            _timed(asyncio.to_thread(self._grab, monitor, self._max_side)),
            _timed(self._tree_reader.read(geometry)),
        )
        return Capture(
            screenshot=screenshot,
            tree=tree,
            screenshot_ms=shot_ms,
            tree_ms=tree_ms,
            tree_tokens_estimate=estimate_tokens(tree.text),
        )
