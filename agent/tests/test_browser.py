"""Chrome/Edge page accessibility signal, with fake windows (nothing is sent to real apps)."""

from __future__ import annotations

import pytest
from fakes import FakeElement, element

from agent.perception.browser import (
    PAGE_ACCESSIBILITY_FLAG,
    PageAccessibility,
    domain_of,
    is_browser,
    launch_arguments,
)
from agent.perception.geometry import Monitor, ScreenGeometry
from agent.perception.ui_tree import build_tree

CHROME, NOTEPAD = 100, 200


class FakeDesktop:
    def __init__(self) -> None:
        self.focused = CHROME
        self.pages = {CHROME: [101], NOTEPAD: []}
        self.programs = {CHROME: "chrome.exe", NOTEPAD: "notepad.exe"}
        self.signalled: list[int] = []
        self.waits: list[float] = []

    def pages_of(self, hwnd: int) -> list[int]:
        return list(self.pages[hwnd])

    async def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)


def make(desktop: FakeDesktop, *, enabled: bool = True) -> PageAccessibility:
    return PageAccessibility(
        enabled=enabled,
        warmup_s=0.3,
        foreground=lambda: desktop.focused,
        program_of=desktop.programs.get,
        page_windows=desktop.pages_of,
        signal=desktop.signalled.append,
        sleep=desktop.sleep,
    )


async def test_focused_browser_page_is_signalled_and_first_capture_waits() -> None:
    desktop = FakeDesktop()
    pages = make(desktop)
    await pages.prepare()
    assert desktop.signalled == [101]
    assert desktop.waits == [0.3]
    await pages.prepare()  # same page again: signalled, no extra wait
    assert desktop.signalled == [101, 101]
    assert desktop.waits == [0.3]


async def test_a_new_tab_waits_again() -> None:
    desktop = FakeDesktop()
    pages = make(desktop)
    await pages.prepare()
    desktop.pages[CHROME] = [101, 102]
    await pages.prepare()
    assert desktop.waits == [0.3, 0.3]


async def test_other_programs_are_never_touched() -> None:
    desktop = FakeDesktop()
    desktop.focused = NOTEPAD
    await make(desktop).prepare()
    assert desktop.signalled == [] and desktop.waits == []


async def test_no_focused_window_does_nothing() -> None:
    desktop = FakeDesktop()
    desktop.focused = 0
    await make(desktop).prepare()
    assert desktop.signalled == []


async def test_turned_off_sends_nothing() -> None:
    desktop = FakeDesktop()
    await make(desktop, enabled=False).prepare()
    assert desktop.signalled == [] and desktop.waits == []


async def test_end_task_forgets_the_pages() -> None:
    desktop = FakeDesktop()
    pages = make(desktop)
    await pages.prepare()
    pages.end_task()
    await pages.prepare()
    assert desktop.waits == [0.3, 0.3]


def test_browsers_are_recognised_by_program_name() -> None:
    assert is_browser("chrome.exe") and is_browser("MSEDGE.EXE")
    assert not is_browser("notepad.exe") and not is_browser(None)


def test_launch_flag_only_for_browsers() -> None:
    assert launch_arguments("chrome.exe") == [PAGE_ACCESSIBILITY_FLAG]
    assert launch_arguments("msedge.exe") == ["--force-renderer-accessibility"]
    assert launch_arguments("notepad.exe") == []


@pytest.mark.parametrize(
    ("address", "domain"),
    [
        ("https://example.com/", "example.com"),
        ("example.com", "example.com"),
        ("https://en.wikipedia.org/wiki/Some_article?x=1#part", "en.wikipedia.org"),
        ("https://user:secret@Mail.Example.COM:8443/inbox", "mail.example.com"),
        ("", None),
        (None, None),
        ("not a url at all", None),
    ],
)
def test_only_the_domain_of_an_address_is_kept(address: str | None, domain: str | None) -> None:
    assert domain_of(address) == domain


def test_capture_knows_the_page_domain_only_for_browsers() -> None:
    page = element("Document", "T", (0, 100, 1000, 700),
                   value="https://example.com/private/path?q=1")  # fmt: skip
    window = FakeElement(element("Window", "T", (0, 0, 1000, 700), children=[page]))
    geometry = ScreenGeometry.for_monitor(Monitor(0, 0, 1920, 1080), 1280)
    assert build_tree([window], geometry, browser=True).page_domain == "example.com"
    assert build_tree([window], geometry, browser=False).page_domain is None
