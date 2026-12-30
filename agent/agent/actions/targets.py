"""Finds an action's target on the live screen, right before acting.

The capture says what was there; this module checks that it still is:

- an element id is looked up again by its UI Automation runtime id (first at its old place,
  then by walking the window) and must have the same role and name, be enabled and visible;
- a point is mapped back with `ScreenGeometry` (outside the screenshot is refused) and the
  element under it is what gets classified;
- for the mouse, the target must really be under the pointer: another window or a pop-up on
  top of it means `covered`.

Chrome's own toolbar answers a point lookup with just "the browser window". A hit on an
ancestor of the target is therefore accepted; a hit on something unrelated is not.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from agent.actions.schema import ElementTarget, PointTarget, Target
from agent.actions.screen import LiveElement, Located, Screen, WindowFacts
from agent.perception.browser import is_browser
from agent.perception.geometry import OutOfScreenError, Rect, ScreenGeometry
from agent.perception.tree_select import INTERACTIVE_ROLES
from agent.perception.ui_tree import ElementInfo, TreeElement
from agent.safety.policy import TEXT_ROLES, ElementFacts

if TYPE_CHECKING:
    from agent.perception.capture import Capture

FIND_LIMIT_S = 1.5
CLICKABLE_ROLES = INTERACTIVE_ROLES | {"ListItem", "TreeItem", "DataItem", "Document"}
# Nothing else clickable is expected inside these (a drop-down has its own field and button).
SOLID_ROLES = INTERACTIVE_ROLES - {"ComboBox", "Spinner"} | {"Document"}

FailureCode = Literal[
    "no_capture", "stale_capture", "unknown_element", "out_of_bounds", "target_gone",
    "target_changed", "target_disabled", "covered", "window_gone", "window_not_focused",
    "elevated_window", "focus_failed", "focus_changed", "app_not_found",
    "browser_profile_not_set", "browser_profile_mismatch", "action_failed", "fail_safe",
    "timeout", "input_monitor_failed",
]  # fmt: skip


class ActionError(Exception):
    """The action was not (fully) done. `code` is stable; the desktop app has the text."""

    def __init__(self, code: FailureCode) -> None:
        super().__init__(code)
        self.code: FailureCode = code


@dataclass(frozen=True)
class CaptureSnapshot:
    """The part of a capture that actions need."""

    capture_id: int
    geometry: ScreenGeometry
    window: int
    elements: tuple[TreeElement, ...]
    complete: bool  # the element list was not cut short

    @classmethod
    def of(cls, capture_id: int, capture: Capture) -> CaptureSnapshot:
        return cls(
            capture_id=capture_id,
            geometry=capture.geometry,
            window=capture.tree.window,
            elements=capture.tree.elements,
            complete=capture.tree.status == "complete",
        )


@dataclass(frozen=True)
class LiveTarget:
    element: LiveElement
    facts: ElementFacts
    point: tuple[int, int]  # physical screen pixels
    window: WindowFacts


def _contains(rect: Rect, x: float, y: float) -> bool:
    return rect[0] <= x < rect[2] and rect[1] <= y < rect[3]


def _centre(rect: Rect) -> tuple[int, int]:
    return (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2


def _area(rect: Rect) -> int:
    return (rect[2] - rect[0]) * (rect[3] - rect[1])


def _read(element: LiveElement) -> ElementInfo:
    try:
        return element.info()
    except Exception as exc:
        raise ActionError("target_gone") from exc


def facts_of(
    info: ElementInfo, *, in_page: bool, labels: Sequence[str] = (), runtime_id: tuple[int, ...]
) -> ElementFacts:
    return ElementFacts(
        role=info.role,
        name=info.name,
        runtime_id=runtime_id,
        is_password=info.is_password,
        in_page=in_page,
        # Inside a text field there is only the user's own text, not a label.
        labels=() if info.role in TEXT_ROLES else tuple(n for n in labels if n.strip()),
    )


class TargetFinder:
    def __init__(self, screen: Screen, snapshot: CaptureSnapshot) -> None:
        self._screen = screen
        self._snapshot = snapshot
        self._anything_inside = False

    # --- windows ---

    def window(self, handle: int | None = None) -> WindowFacts:
        """The captured window (or `handle`), checked but not yet brought to the front."""
        facts = self._screen.window(self._snapshot.window if handle is None else handle)
        if facts is None:
            raise ActionError("window_gone")
        return facts

    def activate(self, window: WindowFacts) -> None:
        if window.elevated:
            raise ActionError("elevated_window")
        if not self._screen.activate(window.handle):
            raise ActionError("window_not_focused")

    # --- mouse targets ---

    def locate(self, target: Target, *, anything_inside: bool = False) -> LiveTarget:
        """`anything_inside`: a link in the middle of the target is fine (scrolling)."""
        self._anything_inside = anything_inside
        if isinstance(target, ElementTarget):
            return self._element(self._listed(target.element), None)
        return self._point(target)

    def window_of(self, target: Target) -> WindowFacts:
        if isinstance(target, ElementTarget):
            return self.window(self._listed(target.element).window)
        return self.window()

    def _listed(self, element_id: int) -> TreeElement:
        found = next((e for e in self._snapshot.elements if e.id == element_id), None)
        if found is None:
            raise ActionError("unknown_element")
        return found

    def _find(self, listed: TreeElement, at: tuple[int, int]) -> Located:
        """At its old place if possible (fast), else anywhere in the window."""
        if not listed.runtime_id:
            raise ActionError("target_gone")
        chain = list(self._screen.chain_at(*at))
        ids = [element.runtime_id() for element in chain]
        if listed.runtime_id in ids:
            index = ids.index(listed.runtime_id)
            return Located(chain[index], tuple(reversed(ids[index + 1 :])))
        located = self._screen.find(listed.window, listed.runtime_id, FIND_LIMIT_S)
        if located is None:
            raise ActionError("target_gone")
        return located

    def _element(self, listed: TreeElement, point: tuple[int, int] | None) -> LiveTarget:
        located = self._find(listed, point or _centre(listed.rect))
        info = _read(located.element)
        if info.offscreen:
            raise ActionError("target_gone")
        # A document is named after its page or file, which may change (e.g. "*Untitled").
        renamed = info.name != listed.name and info.role not in ("Document", "Window")
        if info.role != listed.role or renamed:
            raise ActionError("target_changed")
        if not info.enabled:
            raise ActionError("target_disabled")
        at = point or self._visible_centre(info.rect)
        if not _contains(info.rect, *at):
            raise ActionError("target_changed")
        window = self.window(listed.window)
        labels = self._labels_under_pointer(located, info, window, at)
        facts = facts_of(info, in_page=listed.in_page, labels=labels, runtime_id=listed.runtime_id)
        return LiveTarget(located.element, facts, at, window)

    def _visible_centre(self, rect: Rect) -> tuple[int, int]:
        """Centre of the part on the captured monitor (a long page reaches far below it)."""
        m = self._snapshot.geometry.monitor
        clipped = (
            max(rect[0], m.left), max(rect[1], m.top),
            min(rect[2], m.right), min(rect[3], m.bottom),
        )  # fmt: skip
        if clipped[2] <= clipped[0] or clipped[3] <= clipped[1]:
            raise ActionError("target_gone")
        return _centre(clipped)

    def _check_window_at(self, window: WindowFacts, at: tuple[int, int]) -> None:
        if window.handle not in self._screen.window_at(*at):
            raise ActionError("covered")

    def _labels_under_pointer(
        self, located: Located, info: ElementInfo, window: WindowFacts, at: tuple[int, int]
    ) -> list[str]:
        """Names between the pointer and the target; `covered` if something else is on top."""
        self._check_window_at(window, at)
        chain = list(self._screen.chain_at(*at))
        ids = [element.runtime_id() for element in chain]
        own = located.element.runtime_id()
        if own in ids:
            inside = [_read(element) for element in chain[: ids.index(own)]]
            nested = any(i.role in CLICKABLE_ROLES for i in inside)
            if nested and info.role in SOLID_ROLES and not self._anything_inside:
                raise ActionError("covered")  # e.g. a close button in the middle of a tab
            return [i.name for i in inside]
        if ids and ids[0] and ids[0] in located.ancestors:
            return []  # a coarse answer, e.g. Chrome's toolbar
        raise ActionError("covered")

    def _expected_at(self, x: float, y: float) -> TreeElement | None:
        """The smallest clickable listed element at a screenshot point."""
        hits = [
            e
            for e in self._snapshot.elements
            if e.role in CLICKABLE_ROLES and e.runtime_id and _contains(e.box, x, y)
        ]
        return min(hits, key=lambda e: _area(e.box), default=None)

    def _point(self, target: PointTarget) -> LiveTarget:
        try:
            at = self._snapshot.geometry.to_screen(target.x, target.y)
        except OutOfScreenError as exc:
            raise ActionError("out_of_bounds") from exc
        window = self.window()
        self._check_window_at(window, at)
        expected = self._expected_at(target.x, target.y)
        chain = list(self._screen.chain_at(*at))
        if not chain:
            raise ActionError("target_gone")
        infos: list[ElementInfo] = []
        for element in chain:
            infos.append(_read(element))
            if infos[-1].role in CLICKABLE_ROLES:
                break
        index = len(infos) - 1
        if infos[index].role not in CLICKABLE_ROLES:
            if expected is not None:  # a coarse answer: use the element the capture showed
                return self._element(expected, at)
            index = 0  # nothing clickable is known here; the policy will ask
        info, runtime_id = infos[index], chain[index].runtime_id()
        known = {e.runtime_id for e in self._snapshot.elements}
        if expected is not None and self._snapshot.complete and runtime_id not in known:
            raise ActionError("target_changed")
        if not info.enabled:
            raise ActionError("target_disabled")
        facts = facts_of(
            info,
            in_page=self._in_page(chain[index + 1 :], window),
            labels=[i.name for i in infos[:index]],
            runtime_id=runtime_id,
        )
        return LiveTarget(chain[index], facts, at, window)

    # --- keyboard target ---

    def focused(self, window: WindowFacts) -> LiveTarget | None:
        return self.read_focused(self._screen, window)

    @classmethod
    def read_focused(cls, screen: Screen, window: WindowFacts) -> LiveTarget | None:
        """The element with keyboard focus, or None if it cannot be read."""
        chain = list(screen.focused_chain())
        if not chain:
            return None
        info = _read(chain[0])
        if not info.role:
            return None
        facts = facts_of(
            info,
            in_page=cls._in_page(chain[1:], window),
            runtime_id=chain[0].runtime_id(),
        )
        return LiveTarget(chain[0], facts, _centre(info.rect), window)

    @staticmethod
    def _in_page(ancestors: Sequence[LiveElement], window: WindowFacts) -> bool:
        if not is_browser(window.program):
            return False
        return any(_read(element).role == "Document" for element in ancestors)
