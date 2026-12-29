"""Faster UI Automation reads with cache requests (part B of the M2 perception work).

The plain adapter (`ui_tree.UiaElement`) makes about nine cross-process calls per element:
one per property, plus one per child to step through the children. Here one call per
*parent* (`FindAllBuildCache`) returns its on-screen children with every property the walk
needs already filled in; reading them is then free.

Why not one call for a whole subtree: an earlier version fetched each part of the window
(toolbar, page...) in a single call. On a long Chrome page that one call took more than
the whole time limit, could not be interrupted, and blocked the next reads (measured
2026-12-29, Wikipedia in Chrome). Per-parent calls stay small, the walk checks its deadline
between them, and leaf elements (text, links, buttons...) are never asked for children
(`ui_tree.LEAF_ROLES`), which keeps the number of calls down.

- Children are filtered by UI Automation to on-screen ones (`IsOffscreen == False`); the
  walk skips offscreen elements and everything below them anyway.
- Same view as the plain adapter otherwise: the raw view (`uiautomation` walks with
  `RawViewWalker`).
- `value` is *not* cached. It is read live, only for value roles and never for password
  fields, so a password value is never fetched from the app (safety rule 5).
- Any failure falls back to the plain adapter for that element, so a provider that
  mishandles caching still gives a tree.

The COM objects come from `uiautomation`, which already wraps `UIAutomationCore.dll`; no
extra dependency.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from agent.perception.ui_tree import VALUE_ROLES, ElementInfo, ElementSource, UiaElement

ComElement = Any  # comtypes POINTER(IUIAutomationElement); comtypes has no type hints
Fallback = Callable[[ComElement], ElementSource]

TREE_SCOPE_CHILDREN = 2
CONTROL_TYPE_PROPERTY = 30003
NAME_PROPERTY = 30005
BOUNDING_RECTANGLE_PROPERTY = 30001
IS_OFFSCREEN_PROPERTY = 30022
IS_ENABLED_PROPERTY = 30010
HAS_KEYBOARD_FOCUS_PROPERTY = 30008
IS_PASSWORD_PROPERTY = 30019
VALUE_VALUE_PROPERTY = 30045
RUNTIME_ID_PROPERTY = 30000

CACHED_PROPERTIES = (
    CONTROL_TYPE_PROPERTY,
    NAME_PROPERTY,
    BOUNDING_RECTANGLE_PROPERTY,
    IS_OFFSCREEN_PROPERTY,
    IS_ENABLED_PROPERTY,
    HAS_KEYBOARD_FOCUS_PROPERTY,
    IS_PASSWORD_PROPERTY,
    RUNTIME_ID_PROPERTY,
)


def _elements(array: Any) -> list[ComElement]:
    if not array:
        return []
    return [array.GetElement(i) for i in range(array.Length)]


class UiaBatch:
    """One cache request (the walk's properties) and the "on screen" children condition."""

    def __init__(self, automation: Any, control_type_names: dict[int, str]) -> None:
        self._request = automation.CreateCacheRequest()
        for property_id in CACHED_PROPERTIES:
            self._request.AddProperty(property_id)
        self._on_screen = automation.CreatePropertyCondition(IS_OFFSCREEN_PROPERTY, False)
        self._control_type_names = control_type_names

    @classmethod
    def create(cls) -> UiaBatch | None:
        """The live batch reader, or None if caching cannot be set up on this PC."""
        try:
            import uiautomation as auto
            from uiautomation.uiautomation import _AutomationClient

            # uiautomation's own IUIAutomation singleton (private, so not re-exported)
            automation = _AutomationClient.instance().IUIAutomation
            return cls(automation, dict(auto.ControlTypeNames))
        except Exception:
            return None

    def refresh(self, element: ComElement) -> ComElement:
        """The element itself with its properties cached (one call)."""
        return element.BuildUpdatedCache(self._request)

    def children(self, element: ComElement) -> list[ComElement]:
        """The element's on-screen children with their properties cached (one call)."""
        found = element.FindAllBuildCache(TREE_SCOPE_CHILDREN, self._on_screen, self._request)
        return _elements(found)

    def role(self, control_type: int) -> str:
        return self._control_type_names.get(control_type, "Custom").removesuffix("Control")


def cached_runtime_id(element: ComElement) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in element.GetCachedPropertyValue(RUNTIME_ID_PROPERTY))
    except Exception:  # not every provider has one
        return ()


def _plain(element: ComElement) -> ElementSource:
    import uiautomation as auto

    control = auto.Control.CreateControlFromElement(element)
    if control is None:
        raise LookupError("element has no valid control type")
    return UiaElement(control)


class CachedElement:
    """`ElementSource` over an element whose properties were fetched in a batch."""

    def __init__(self, element: ComElement, batch: UiaBatch, fallback: Fallback = _plain) -> None:
        self._element = element
        self._batch = batch
        self._fallback = fallback

    @classmethod
    def for_window(
        cls, element: ComElement, batch: UiaBatch, fallback: Fallback = _plain
    ) -> ElementSource:
        """A top-level window (one call); the plain reader if caching fails for it."""
        try:
            return cls(batch.refresh(element), batch, fallback)
        except Exception:
            return fallback(element)

    def info(self) -> ElementInfo:
        try:
            return self._cached_info()
        except Exception:
            return self._fallback(self._element).info()

    def _cached_info(self) -> ElementInfo:
        e = self._element
        r = e.CachedBoundingRectangle
        rect = (r.left, r.top, r.right, r.bottom)
        if bool(e.CachedIsOffscreen) or r.right <= r.left or r.bottom <= r.top:
            return ElementInfo("", "", None, rect, False, False, True, False)
        role = self._batch.role(e.CachedControlType)
        is_password = role == "Edit" and bool(e.CachedIsPassword)
        return ElementInfo(
            role=role,
            name=e.CachedName or "",
            value=None if is_password or role not in VALUE_ROLES else self._value(),
            rect=rect,
            enabled=bool(e.CachedIsEnabled),
            focused=bool(e.CachedHasKeyboardFocus),
            offscreen=False,
            is_password=is_password,
            runtime_id=cached_runtime_id(e),
        )

    def _value(self) -> str | None:
        try:
            raw = self._element.GetCurrentPropertyValue(VALUE_VALUE_PROPERTY)
        except Exception:
            return None
        return raw if isinstance(raw, str) and raw else None

    def children(self) -> Sequence[ElementSource]:
        try:
            found = self._batch.children(self._element)
        except Exception:
            return self._fallback(self._element).children()
        return [CachedElement(child, self._batch, self._fallback) for child in found]
