"""A fake desktop for action tests: windows, elements, focus, mouse and keyboard.

Nothing here touches the real screen or sends real input.
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

from agent.actions.apps import LaunchError, LaunchProblem
from agent.actions.schema import AppName
from agent.actions.screen import LiveElement, Located, WindowFacts
from agent.actions.targets import CaptureSnapshot
from agent.actions.user_input import HookError, InputFilter
from agent.perception.geometry import Monitor, Rect, ScreenGeometry
from agent.perception.ui_tree import DesktopWindows, ElementInfo, walk_windows

# Half-size screenshot: mapping mistakes show up as wrong positions.
GEOMETRY = ScreenGeometry.for_monitor(Monitor(0, 0, 1600, 900), 800)
NOTEPAD, EXPLORER, CHROME, OWN, OTHER = 10, 20, 30, 40, 50
APP_PID = 4000


class Node:
    """A live element. Tests change its fields to simulate a changing screen."""

    def __init__(
        self,
        role: str,
        name: str,
        rect: Rect,
        *children: Node,
        value: str | None = None,
        password: bool = False,
        invokable: bool = False,
        settable: bool = False,
    ) -> None:
        self.role, self.name, self.rect = role, name, rect
        self.kids = list(children)
        self.parent: Node | None = None
        self.value, self.password = value, password
        self.invokable, self.settable = invokable, settable
        self.focusable = role in ("Edit", "Document")
        self.enabled = True
        self.offscreen = False
        self.id: tuple[int, ...] = ()
        self.desktop: FakeScreen | None = None
        self.invoked = 0
        self.on_invoke: Callable[[], None] = lambda: None
        for child in self.kids:
            child.parent = self

    def walk(self) -> Iterator[Node]:
        yield self
        for child in self.kids:
            yield from child.walk()

    # LiveElement
    def runtime_id(self) -> tuple[int, ...]:
        return self.id

    def info(self) -> ElementInfo:
        focused = self.desktop is not None and self.desktop.focus is self
        return ElementInfo(
            self.role, self.name, None if self.password else self.value, self.rect,
            self.enabled, focused, self.offscreen, self.password, self.id,
        )  # fmt: skip

    def children(self) -> Sequence[Any]:
        return self.kids

    def invoke(self) -> bool:
        if not self.invokable:
            return False
        self.on_invoke()
        self.invoked += 1
        return True

    def set_value(self, text: str, *, replace: bool) -> bool:
        if not self.settable or (self.value and not replace):
            return False
        self.value = text
        return True

    def focus(self) -> None:
        if not self.focusable:
            raise OSError("cannot be focused")
        assert self.desktop is not None
        self.desktop.focus = self


@dataclass
class FakeWindow:
    handle: int
    root: Node
    program: str
    pid: int
    elevated: bool = False


class FakeScreen:
    def __init__(self) -> None:
        self.windows: dict[int, FakeWindow] = {}
        self.z_order: list[int] = []  # front first
        self.focus: Node | None = None
        self.can_activate = True
        self.coarse = False  # like Chrome's toolbar: a point only gives the window
        self._next_id = 1

    def add(self, handle: int, root: Node, program: str, *, pid: int | None = None) -> None:
        for node in root.walk():
            node.id, node.desktop = (handle, self._next_id), self
            self._next_id += 1
        self.windows[handle] = FakeWindow(handle, root, program, pid or handle + 1000)
        self.z_order.insert(0, handle)

    def node(self, name: str) -> Node:
        """The innermost-last element with this name."""
        return next(n for w in self.windows.values() for n in w.root.walk() if n.name == name)

    def snapshot(self, handle: int, capture_id: int = 1) -> CaptureSnapshot:
        """What a real capture of this window would have kept."""
        window = self.windows[handle]
        windows = DesktopWindows(window.root, (), window.program, handle)
        tree = walk_windows(windows, GEOMETRY)
        return CaptureSnapshot(capture_id, GEOMETRY, handle, tree.elements, True)

    # Screen
    def thread_context(self) -> contextlib.AbstractContextManager[None]:
        return contextlib.nullcontext()

    def foreground(self) -> int:
        return self.z_order[0]

    def activate(self, handle: int) -> bool:
        if self.foreground() != handle and self.can_activate:
            self.z_order.remove(handle)
            self.z_order.insert(0, handle)
        return self.foreground() == handle

    def window(self, handle: int) -> WindowFacts | None:
        w = self.windows.get(handle)
        return None if w is None else WindowFacts(w.handle, w.pid, w.program, w.elevated)

    def _top(self, x: int, y: int) -> FakeWindow | None:
        order = (self.windows[h] for h in self.z_order if h in self.windows)
        return next((w for w in order if _inside(w.root.rect, x, y)), None)

    def window_at(self, x: int, y: int) -> tuple[int, int]:
        top = self._top(x, y)
        return (0, 0) if top is None else (top.handle, top.handle)

    def deepest(self, x: int, y: int) -> Node | None:
        top = self._top(x, y)
        node = top.root if top else None
        while node is not None:
            hit = [k for k in node.kids if not k.offscreen and _inside(k.rect, x, y)]
            if not hit:
                return node
            node = hit[-1]
        return None

    def chain_at(self, x: int, y: int) -> Sequence[LiveElement]:
        top = self._top(x, y)
        if self.coarse and top is not None:
            return [top.root]
        return _chain(self.deepest(x, y))

    def focused_chain(self) -> Sequence[LiveElement]:
        return _chain(self.focus)

    def find(self, handle: int, runtime_id: tuple[int, ...], limit_s: float) -> Located | None:
        for node in self.windows[handle].root.walk():
            if node.id == runtime_id and not node.offscreen:
                return Located(node, tuple(reversed([n.id for n in _chain(node)[1:]])))
        return None


def _inside(rect: Rect, x: int, y: int) -> bool:
    return rect[0] <= x < rect[2] and rect[1] <= y < rect[3]


def _chain(node: Node | None) -> list[Node]:
    chain = []
    while node is not None:
        chain.append(node)
        node = node.parent
    return chain


class FakeDevice:
    """Records input and applies it to the fake desktop."""

    def __init__(self, screen: FakeScreen) -> None:
        self.screen = screen
        self.events: list[tuple[Any, ...]] = []
        self.position = (0, 0)
        self.on_event: Callable[[tuple[Any, ...]], None] = lambda event: None

    def _record(self, *event: Any) -> None:
        self.events.append(event)
        self.on_event(event)

    def move(self, x: int, y: int) -> None:
        self.position = (x, y)
        self._record("move", x, y)

    def click(self, button: str, count: int) -> None:
        node = self.screen.deepest(*self.position)
        while node is not None and not node.focusable:
            node = node.parent
        if node is not None:
            self.screen.focus = node
        self._record("click", button, count)

    def scroll(self, direction: str, notches: int) -> None:
        self._record("scroll", direction, notches)

    def keys(self, names: Sequence[str]) -> None:
        focus = self.screen.focus
        if focus is not None and tuple(names) == ("delete",):
            focus.value = ""
        if focus is not None and tuple(names) == ("enter",):
            focus.value = (focus.value or "") + "\r\n"
        self._record("keys", *names)

    def character(self, char: str) -> None:
        if self.screen.focus is not None:
            self.screen.focus.value = (self.screen.focus.value or "") + char
        self._record("char", char)

    @property
    def typed(self) -> str:
        return "".join(e[1] for e in self.events if e[0] == "char")


@dataclass
class FakeLauncher:
    problem: LaunchProblem | None = None
    launched: list[str] = field(default_factory=list)

    def launch(self, app: AppName) -> None:
        if self.problem:
            raise LaunchError(self.problem)
        self.launched.append(app)


class FakeHooks:
    """Stands in for the Windows hooks: tests call `user_moves` / `user_types`."""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.events: InputFilter | None = None
        self.running = False

    def __call__(self, events: InputFilter) -> FakeHooks:
        self.events = events
        return self

    def start(self) -> None:
        if self.fail:
            raise HookError("refused")
        self.running = True

    def stop(self) -> None:
        self.running = False

    def user_moves(self) -> None:
        assert self.events is not None
        for x in range(500, 540, 10):
            self.events.mouse_move(x, 500, injected=False)

    def user_types(self) -> None:
        assert self.events is not None
        self.events.key(injected=False)


def notepad() -> Node:
    return Node(
        "Window", "Untitled - Notepad", (0, 0, 1000, 800),
        Node("MenuBar", "Application", (0, 30, 1000, 60),
             Node("MenuItem", "File", (0, 30, 60, 60)),
             Node("MenuItem", "Format", (60, 30, 140, 60))),
        Node("Document", "Text Editor", (0, 60, 1000, 780)),
    )  # fmt: skip


def explorer() -> Node:
    return Node(
        "Window", "heylazzy-test", (0, 0, 1000, 800),
        Node("ToolBar", "Navigation", (0, 0, 1000, 40),
             Node("Button", "Back", (0, 0, 40, 40), invokable=True),
             Node("Button", "Delete", (100, 0, 180, 40), invokable=True)),
        Node("Edit", "Search heylazzy-test", (700, 40, 1000, 80), settable=True),
        Node("List", "Items View", (0, 100, 1000, 800),
             Node("ListItem", "notes.txt", (0, 100, 1000, 140), invokable=True),
             Node("ListItem", "old.txt", (0, 140, 1000, 180), invokable=True)),
    )  # fmt: skip


def web_page() -> Node:
    return Node(
        "Window", "Shop - Test", (0, 0, 1000, 800),
        Node("ToolBar", "", (0, 0, 1000, 40),
             Node("Button", "Reload", (0, 0, 40, 40), invokable=True),
             Node("Edit", "Address and search bar", (100, 0, 900, 40), value="shop.test")),
        Node("Document", "Shop", (0, 40, 1000, 800),
             Node("Hyperlink", "About us", (0, 50, 200, 80), invokable=True),
             Node("Button", "Buy now", (0, 100, 200, 140),
                  Node("Text", "Buy now", (20, 110, 180, 130)), invokable=True),
             Node("Edit", "Your name", (0, 200, 400, 240), settable=True),
             Node("Edit", "Password", (0, 260, 400, 300), password=True, settable=True),
             Node("Text", "Just some words", (0, 320, 400, 350))),
    )  # fmt: skip


def desktop() -> FakeScreen:
    screen = FakeScreen()
    screen.add(CHROME, web_page(), "chrome.exe")
    screen.add(EXPLORER, explorer(), "explorer.exe")
    screen.add(NOTEPAD, notepad(), "notepad.exe")
    screen.focus = screen.node("Text Editor")
    return screen


def wait_until(condition: Callable[[], bool], limit_s: float = 2.0) -> None:
    deadline = time.monotonic() + limit_s
    while not condition():
        assert time.monotonic() < deadline, "condition not reached in time"
        time.sleep(0.005)
