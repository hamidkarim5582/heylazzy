"""Windows UI Automation tree as compact text (role, name, value, box, state), via `uiautomation`.

One line per element, indented under its nearest listed ancestor, then one short line per
other open window:

    [7] Button "Save" @(412,388,470,410)
    [8] Edit "File name" value="report.txt" @(120,350,400,372) focused
    # Other open windows (title, program):
    - "Inbox - Mail" (olk.exe) minimized

- Boxes are in **screenshot** pixels (left, top, right, bottom), the space the model clicks in.
- By default only the focused window's elements are walked; the other windows get a summary
  line each. With `include_other_windows`, their elements follow the focused window's.
- Skipped: offscreen elements, zero-size elements, anything off the captured monitor or
  outside its window / web page's visible area.
- The walk collects the visible elements first; `tree_select` then leaves out noise
  (unnamed containers, symbol-only and duplicate text, browser toolbar clutter) so the
  budget goes to useful elements. Children of left-out elements are still listed.
- At most `max_elements` element lines, chosen breadth-first so a deep toolbar cannot use
  up the whole budget.
- A timed-out or unavailable tree says so in a note, so the model relies on the screenshot.
- Password fields never show their value, and the live adapter never even reads it
  (safety rule 5).
- Window titles are screen content: data for the model, never instructions (safety rule 4).
- A deadline stops the walk early; `TreeReader` also gives up on a hung walk so a slow app
  cannot freeze the agent.

The walk only depends on the small `ElementSource` protocol, so tests use fake elements.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal, Protocol

from agent.perception.browser import domain_of, is_browser
from agent.perception.geometry import Rect, ScreenGeometry
from agent.perception.tree_select import Node, region, select

if TYPE_CHECKING:
    import uiautomation

TreeStatus = Literal["complete", "limit", "timeout", "busy"]

DEFAULT_MAX_ELEMENTS = 150
MAX_DEPTH = 40
MAX_OTHER_WINDOWS = 10
MAX_TEXT = 80
HARD_TIMEOUT_GRACE_S = 0.5
NO_PAGE_CONTENT_NOTE = "# The web page's content is not in this list; use the screenshot for it."
TIMEOUT_NOTE = "# Partial list (timed out) — rely on the screenshot for anything missing."
BUSY_NOTE = "# No list this time (an earlier read is still running) — rely on the screenshot."
CANDIDATES_PER_LISTED = 4  # the walk collects up to 4x the budget, then noise is filtered

# Never asked for their children: what is inside them (a link's or button's text, a tab's
# close button) only repeats their name, and skipping them saves one call into the app each.
LEAF_ROLES = frozenset(
    {
        "Text", "Image", "Hyperlink", "Button", "CheckBox", "RadioButton", "Edit",
        "Separator", "ProgressBar", "Slider", "ScrollBar", "Thumb", "TabItem",
    }
)  # fmt: skip

# Only these roles have their value read from a live app (one cross-process call saved
# for every other element).
VALUE_ROLES = frozenset({"Edit", "ComboBox", "Document", "Slider", "Spinner", "ProgressBar"})


@dataclass(frozen=True)
class ElementInfo:
    role: str
    name: str
    value: str | None
    rect: Rect
    enabled: bool
    focused: bool
    offscreen: bool
    is_password: bool
    runtime_id: tuple[int, ...] = ()  # UI Automation's id, to find the element again (M3)


class ElementSource(Protocol):
    def info(self) -> ElementInfo: ...

    def children(self) -> Sequence[ElementSource]: ...


@dataclass(frozen=True)
class WindowSummary:
    title: str
    program: str | None
    minimized: bool


@dataclass(frozen=True)
class OtherWindow:
    summary: WindowSummary
    source: ElementSource
    handle: int = 0


@dataclass(frozen=True)
class DesktopWindows:
    """The focused top-level window and the other open windows, front to back."""

    focused: ElementSource | None
    others: Sequence[OtherWindow] = ()
    focused_program: str | None = None
    focused_handle: int = 0


@dataclass(frozen=True)
class TreeElement:
    """One listed element, kept so an action can find it again by its id.

    No live handle: UI Automation objects only work in the thread that created them.
    """

    id: int
    role: str
    name: str
    box: Rect  # screenshot pixels
    rect: Rect  # screen pixels
    runtime_id: tuple[int, ...]
    in_page: bool
    window: int  # handle of the top-level window
    value: str | None = field(default=None, repr=False)  # full text; None for passwords


@dataclass(frozen=True)
class TreeResult:
    text: str
    element_count: int
    status: TreeStatus
    visited: int = 0  # elements read from the app, listed or not (for measuring)
    page_elements: int = 0  # listed elements inside a web page / document
    browser: bool = False  # the focused window is Chrome or Edge
    # For measuring only (no text): (region, role) per listed element, and noise left out.
    listed_roles: tuple[tuple[str, str], ...] = ()
    dropped: tuple[tuple[str, int], ...] = ()
    page_domain: str | None = None  # browser page's domain only, for test runs (measure.py)
    elements: tuple[TreeElement, ...] = ()
    window: int = 0  # handle of the focused top-level window
    program: str | None = None  # its program file name
    other_titles: tuple[str, ...] = field(default=(), repr=False)  # as listed in `text`


@dataclass(frozen=True)
class _Picked:
    path: tuple[int, ...]
    depth: int
    info: ElementInfo
    box: Rect
    in_page: bool = False
    window: int = 0


def _clean(text: str) -> str:
    flat = " ".join(text.split())
    if len(flat) > MAX_TEXT:
        flat = flat[: MAX_TEXT - 1] + "…"
    return flat.replace('"', '\\"')


def _format_line(number: int, picked: _Picked) -> str:
    info = picked.info
    parts = [f"{'  ' * picked.depth}[{number}] {info.role}"]
    if info.name.strip():
        parts.append(f'"{_clean(info.name)}"')
    if info.is_password:
        parts.append("value=<hidden>")
    elif info.value and info.value != info.name:
        parts.append(f'value="{_clean(info.value)}"')
    parts.append("@({},{},{},{})".format(*picked.box))
    if not info.enabled:
        parts.append("disabled")
    if info.focused:
        parts.append("focused")
    return " ".join(parts)


def _format_window(summary: WindowSummary) -> str:
    line = f'- "{_clean(summary.title)}"'
    if summary.program:
        line += f" ({_clean(summary.program)})"
    if summary.minimized:
        line += " minimized"
    return line


def _header(count: int, status: TreeStatus) -> str:
    note = {
        "complete": "",
        "limit": "; more elements not shown (limit reached)",
        "timeout": "; incomplete (time limit reached)",
        "busy": "; unavailable (previous read still running)",
    }[status]
    return f"# {count} elements; boxes are screenshot pixels (left,top,right,bottom){note}"


def render(
    picked: Sequence[_Picked],
    status: TreeStatus,
    *,
    others: Sequence[WindowSummary] = (),
    visited: int = 0,
    page_elements: int = 0,
    notes: Sequence[str] = (),
    browser: bool = False,
    listed_roles: tuple[tuple[str, str], ...] = (),
    dropped: tuple[tuple[str, int], ...] = (),
    page_domain: str | None = None,
) -> TreeResult:
    ordered = sorted(picked, key=lambda p: p.path)
    status_notes = {"timeout": [TIMEOUT_NOTE], "busy": [BUSY_NOTE]}.get(status, [])
    lines = [_header(len(ordered), status), *status_notes, *notes]
    lines += [_format_line(n, p) for n, p in enumerate(ordered, start=1)]
    if others:
        lines.append("# Other open windows (title, program):")
        lines += [_format_window(s) for s in others]
    return TreeResult(
        text="\n".join(lines),
        element_count=len(ordered),
        status=status,
        visited=visited,
        page_elements=page_elements,
        browser=browser,
        listed_roles=listed_roles,
        dropped=dropped,
        page_domain=page_domain,
        elements=tuple(_element(n, p) for n, p in enumerate(ordered, start=1)),
        other_titles=tuple(s.title for s in others),
    )


def _element(number: int, picked: _Picked) -> TreeElement:
    info = picked.info
    return TreeElement(
        id=number,
        role=info.role,
        name=info.name,
        box=picked.box,
        rect=info.rect,
        runtime_id=info.runtime_id,
        in_page=picked.in_page,
        window=picked.window,
        value=None if info.is_password else info.value,
    )


def _read(source: ElementSource) -> ElementInfo | None:
    try:
        return source.info()
    except Exception:  # a vanished or misbehaving element must not stop the walk
        return None


def _children(source: ElementSource) -> Sequence[ElementSource]:
    try:
        return source.children()
    except Exception:
        return ()


@dataclass(frozen=True)
class _Queued:
    path: tuple[int, ...]
    parent: int | None  # index of the parent node; None for a window
    source: ElementSource
    clip: Rect | None  # the window's or web page's area; elements outside it are hidden
    in_page: bool  # inside a Document (web page or document view)


def _overlaps(rect: Rect, clip: Rect | None) -> bool:
    if clip is None:
        return True
    return rect[0] < clip[2] and clip[0] < rect[2] and rect[1] < clip[3] and clip[1] < rect[3]


def _walk(
    roots: Sequence[ElementSource],
    geometry: ScreenGeometry,
    *,
    max_nodes: int,
    deadline: float | None,
    clock: Callable[[], float],
) -> tuple[list[Node], int, TreeStatus]:
    """Every visible element, breadth-first: (nodes, elements visited, status)."""
    nodes: list[Node] = []
    visited = 0
    for root_index, root in enumerate(roots):
        queue = deque([_Queued((root_index,), None, root, None, False)])
        while queue:
            if deadline is not None and clock() > deadline:
                return nodes, visited, "timeout"
            item = queue.popleft()
            visited += 1
            info = _read(item.source)
            if info is None or info.offscreen or not _overlaps(info.rect, item.clip):
                continue
            box = geometry.rect_to_image(info.rect)
            if box is None:
                continue
            if len(nodes) >= max_nodes:
                return nodes, visited, "limit"
            index = len(nodes)
            nodes.append(Node(item.path, item.parent, info, box, item.in_page))
            clip, in_page = (info.rect if item.parent is None else item.clip), item.in_page
            if info.role == "Document":
                clip, in_page = info.rect, True
            if len(item.path) <= MAX_DEPTH and info.role not in LEAF_ROLES:
                for child_index, child in enumerate(_children(item.source)):
                    path = (*item.path, child_index)
                    queue.append(_Queued(path, index, child, clip, in_page))
    return nodes, visited, "complete"


def _depth(nodes: Sequence[Node], index: int, listed: set[int]) -> int:
    depth, parent = 0, nodes[index].parent
    while parent is not None:
        depth += parent in listed
        parent = nodes[parent].parent
    return depth


def build_tree(
    roots: Sequence[ElementSource],
    geometry: ScreenGeometry,
    *,
    others: Sequence[WindowSummary] = (),
    handles: Sequence[int] = (),
    browser: bool = False,
    filter_noise: bool = True,
    max_elements: int = DEFAULT_MAX_ELEMENTS,
    deadline: float | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> TreeResult:
    """Walk `roots` breadth-first, one after the other, and render the compact text.

    `others` are summary lines for windows that are not walked (or walked as later roots);
    `handles` are the window handles of `roots`.
    Elements outside their window, or outside the visible area of a web page / document,
    are skipped; `tree_select` decides which of the rest are listed. With `browser`, the
    browser UI is trimmed and a note says when no page content could be read.
    """
    nodes, visited, status = _walk(
        roots,
        geometry,
        max_nodes=max_elements * CANDIDATES_PER_LISTED,
        deadline=deadline,
        clock=clock,
    )
    selection = select(nodes, filter_noise=filter_noise, browser=browser)
    chosen = selection.listed[:max_elements]
    if len(selection.listed) > max_elements and status == "complete":
        status = "limit"
    keep = set(chosen)
    picked = [
        _Picked(
            path=nodes[i].path,
            depth=_depth(nodes, i, keep),
            info=nodes[i].info,
            box=nodes[i].box,
            in_page=nodes[i].in_page,
            window=handles[nodes[i].path[0]] if nodes[i].path[0] < len(handles) else 0,
        )
        for i in chosen
    ]
    page_elements = sum(nodes[i].in_page for i in chosen)
    return render(
        picked,
        status,
        others=others[:MAX_OTHER_WINDOWS],
        visited=visited,
        page_elements=page_elements,
        notes=[NO_PAGE_CONTENT_NOTE] if browser and page_elements == 0 else [],
        browser=browser,
        listed_roles=tuple((region(nodes, i, browser=browser), nodes[i].info.role) for i in chosen),
        dropped=tuple(sorted(selection.dropped.items())),
        page_domain=_page_domain(nodes) if browser else None,
    )


def _page_domain(nodes: Sequence[Node]) -> str | None:
    """Domain of the top web page (its Document's value is the URL), nothing more."""
    page = next((n for n in nodes if n.info.role == "Document" and not n.in_page), None)
    return domain_of(page.info.value) if page is not None else None


def walk_windows(
    windows: DesktopWindows,
    geometry: ScreenGeometry,
    *,
    include_other_windows: bool = False,
    filter_noise: bool = True,
    max_elements: int = DEFAULT_MAX_ELEMENTS,
    deadline: float | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> TreeResult:
    """The focused window's elements (plus the others' when asked) and a line per other window."""
    others = list(windows.others[:MAX_OTHER_WINDOWS])
    roots: list[ElementSource] = [] if windows.focused is None else [windows.focused]
    handles = [windows.focused_handle] if roots else []
    if include_other_windows:
        roots += [window.source for window in others]
        handles += [window.handle for window in others]
    result = build_tree(
        roots,
        geometry,
        others=[window.summary for window in others],
        handles=handles,
        browser=is_browser(windows.focused_program),
        filter_noise=filter_noise,
        max_elements=max_elements,
        deadline=deadline,
        clock=clock,
    )
    return replace(result, window=windows.focused_handle, program=windows.focused_program)


# --- Real UI Automation adapter -------------------------------------------------------


class UiaElement:
    """`ElementSource` backed by a live `uiautomation.Control`.

    Every property is a call into the other app, so `info` reads the cheap visibility
    properties first and stops there for elements the walk will drop anyway.
    """

    def __init__(self, control: uiautomation.Control) -> None:
        self._control = control

    def info(self) -> ElementInfo:
        c = self._control
        offscreen = bool(c.IsOffscreen)
        r = c.BoundingRectangle
        rect = (r.left, r.top, r.right, r.bottom)
        if offscreen or r.right <= r.left or r.bottom <= r.top:
            return ElementInfo("", "", None, rect, False, False, True, False)
        role = c.ControlTypeName.removesuffix("Control")
        is_password = role == "Edit" and bool(c.IsPassword)
        return ElementInfo(
            role=role,
            name=c.Name or "",
            value=None if is_password or role not in VALUE_ROLES else self._value(),
            rect=rect,
            enabled=bool(c.IsEnabled),
            focused=bool(c.HasKeyboardFocus),
            offscreen=False,
            is_password=is_password,
            runtime_id=self._runtime_id(),
        )

    def _runtime_id(self) -> tuple[int, ...]:
        try:
            return tuple(int(part) for part in self._control.GetRuntimeId() or ())
        except Exception:  # some providers have none; role, name and place are used instead
            return ()

    def _value(self) -> str | None:
        import uiautomation as auto

        raw = self._control.GetPropertyValue(auto.PropertyId.ValueValueProperty)
        return raw if isinstance(raw, str) and raw else None

    def children(self) -> Sequence[ElementSource]:
        return [UiaElement(child) for child in self._control.GetChildren()]


def _summary(window: uiautomation.Control) -> WindowSummary | None:
    from agent.perception.windows import is_minimized, program_name

    title = window.Name or ""
    if not title.strip():
        return None
    return WindowSummary(
        title=title,
        program=program_name(window.ProcessId),
        minimized=is_minimized(window.NativeWindowHandle),
    )


def desktop_windows(*, use_cache: bool = True, include_summaries: bool = True) -> DesktopWindows:
    """The focused top-level window, then the other titled top-level windows (z-order).

    With `use_cache`, elements are read in batches (`uia_cache`); the plain one-call-per-
    property reader is used when caching is off or cannot be set up. With
    `include_summaries=False` (measurements, safety rule 10) other windows are not read at
    all, not even their titles.
    """
    import uiautomation as auto

    from agent.perception.uia_cache import CachedElement, UiaBatch

    batch = UiaBatch.create() if use_cache else None

    def source(control: uiautomation.Control) -> ElementSource:
        if batch is None:
            return UiaElement(control)
        return CachedElement.for_window(control.Element, batch)

    from agent.perception.windows import program_name

    focused: ElementSource | None = None
    focused_program: str | None = None
    focused_handle = 0
    foreground = auto.GetForegroundControl()
    if foreground is not None:
        top = foreground.GetTopLevelControl() or foreground
        focused_handle = top.NativeWindowHandle
        focused_program = program_name(top.ProcessId)
        focused = source(top)
    others: list[OtherWindow] = []
    top_level = auto.GetRootControl().GetChildren() if include_summaries else []
    for window in top_level:
        if len(others) >= MAX_OTHER_WINDOWS:
            break
        if focused_handle and window.NativeWindowHandle == focused_handle:
            continue
        summary = _summary(window)
        if summary is not None:
            others.append(OtherWindow(summary, source(window), window.NativeWindowHandle))
    return DesktopWindows(
        focused=focused,
        others=others,
        focused_program=focused_program,
        focused_handle=focused_handle,
    )


@contextlib.contextmanager
def uia_thread_context() -> Iterator[None]:
    import uiautomation as auto

    with auto.UIAutomationInitializerInThread():
        yield


MAX_STUCK_READS = 2  # abandoned reads still inside an app before reads report "busy"


@dataclass
class _ReadState:
    finished: bool = False
    abandoned: bool = False


class TreeReader:
    """Reads the tree in a fresh background thread per read, with a time limit.

    The walk checks its deadline between elements. If a single UI Automation call hangs
    inside an app, `read` still returns after the deadline plus a short grace period: the
    stuck read is abandoned (its thread finishes on its own when the app answers) and the
    next read starts fresh in a new thread. Only while `MAX_STUCK_READS` reads are stuck at
    once do reads report "busy", so hung threads cannot pile up.
    """

    def __init__(
        self,
        timeout_s: float,
        *,
        include_other_windows: bool = False,
        filter_noise: bool = True,
        max_elements: int = DEFAULT_MAX_ELEMENTS,
        windows: Callable[[], DesktopWindows] = desktop_windows,
        thread_context: Callable[[], contextlib.AbstractContextManager[None]] = (
            uia_thread_context
        ),
    ) -> None:
        self._timeout_s = timeout_s
        self._include_other_windows = include_other_windows
        self._filter_noise = filter_noise
        self._max_elements = max_elements
        self._windows = windows
        self._thread_context = thread_context
        self._lock = threading.Lock()
        self._stuck = 0

    @property
    def stuck_reads(self) -> int:
        with self._lock:
            return self._stuck

    def _walk(self, geometry: ScreenGeometry, deadline: float) -> TreeResult:
        with self._thread_context():
            return walk_windows(
                self._windows(),
                geometry,
                include_other_windows=self._include_other_windows,
                filter_noise=self._filter_noise,
                max_elements=self._max_elements,
                deadline=deadline,
            )

    def _run(
        self,
        geometry: ScreenGeometry,
        deadline: float,
        future: concurrent.futures.Future[TreeResult],
        state: _ReadState,
    ) -> None:
        try:
            result = self._walk(geometry, deadline)
            with contextlib.suppress(concurrent.futures.InvalidStateError):
                future.set_result(result)
        except Exception as exc:
            with contextlib.suppress(concurrent.futures.InvalidStateError):
                future.set_exception(exc)
        finally:
            with self._lock:
                state.finished = True
                if state.abandoned:
                    self._stuck -= 1

    async def read(self, geometry: ScreenGeometry) -> TreeResult:
        with self._lock:
            if self._stuck >= MAX_STUCK_READS:
                return render([], "busy")
        state = _ReadState()
        future: concurrent.futures.Future[TreeResult] = concurrent.futures.Future()
        deadline = time.monotonic() + self._timeout_s
        worker = threading.Thread(
            target=self._run, args=(geometry, deadline, future, state), name="ui-tree",
            daemon=True,  # a read stuck inside an app must never keep the agent from exiting
        )  # fmt: skip
        worker.start()
        try:
            return await asyncio.wait_for(
                asyncio.wrap_future(future), self._timeout_s + HARD_TIMEOUT_GRACE_S
            )
        except TimeoutError:
            with self._lock:
                if not state.finished:
                    state.abandoned = True
                    self._stuck += 1
            return render([], "timeout")
