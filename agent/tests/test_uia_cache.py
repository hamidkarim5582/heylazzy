"""Cached UI Automation reader, with fake COM objects built from the fixtures (no live app)."""

from __future__ import annotations

import json
from collections import Counter
from types import SimpleNamespace
from typing import Any

import pytest
from fakes import FIXTURES, FakeElement, load_roots

from agent.perception.geometry import Monitor, ScreenGeometry
from agent.perception.ui_tree import LEAF_ROLES, ElementSource, build_tree
from agent.perception.uia_cache import (
    CACHED_PROPERTIES,
    IS_OFFSCREEN_PROPERTY,
    RUNTIME_ID_PROPERTY,
    TREE_SCOPE_CHILDREN,
    VALUE_VALUE_PROPERTY,
    CachedElement,
    UiaBatch,
)

PRIMARY = ScreenGeometry.for_monitor(Monitor(0, 0, 1920, 1080), 1280)
ROLES = ["Window", "Pane", "Button", "Edit", "Tree", "TreeItem", "List", "ListItem", "Text",
         "Hyperlink", "Document", "MenuBar", "MenuItem", "ToolBar", "Group", "Custom", "TitleBar",
         "Tab", "TabItem"]  # fmt: skip
CONTROL_TYPE_NAMES = {50000 + i: f"{role}Control" for i, role in enumerate(ROLES)}
CONTROL_TYPE_IDS = {name.removesuffix("Control"): i for i, name in CONTROL_TYPE_NAMES.items()}
ON_SCREEN = (IS_OFFSCREEN_PROPERTY, False)


class Calls(Counter[str]):
    pass


class FakeArray:
    def __init__(self, items: list[FakeCom]) -> None:
        self.items = items
        self.Length = len(items)

    def GetElement(self, index: int) -> FakeCom:
        return self.items[index]


class FakeCom:
    """Duck-typed IUIAutomationElement over a fixture spec; counts calls into the 'app'."""

    def __init__(self, spec: dict[str, Any], calls: Calls, *, fail: str = "") -> None:
        self.spec = spec
        self.calls = calls
        self.fail = fail
        self.kids = [FakeCom(c, calls, fail=fail) for c in spec.get("children", [])]
        if spec.get("raises"):
            return  # a vanished element: no cached data, every read fails
        left, top, right, bottom = spec["rect"]
        self.CachedBoundingRectangle = SimpleNamespace(left=left, top=top, right=right,
                                                       bottom=bottom)  # fmt: skip
        self.CachedIsOffscreen = spec.get("offscreen", False)
        self.CachedControlType = CONTROL_TYPE_IDS[spec["role"]]
        self.CachedName = spec.get("name", "")
        self.CachedIsEnabled = spec.get("enabled", True)
        self.CachedHasKeyboardFocus = spec.get("focused", False)
        self.CachedIsPassword = spec.get("is_password", False)

    def GetCachedPropertyValue(self, property_id: int) -> object:
        assert property_id == RUNTIME_ID_PROPERTY
        return self.spec.get("runtime_id")  # None: this provider has no ids

    def _call(self, name: str) -> None:
        self.calls[name] += 1
        if self.fail == name or self.spec.get("raises"):
            raise OSError(f"COM call {name} failed")

    def BuildUpdatedCache(self, request: FakeRequest) -> FakeCom:
        self._call("refresh")
        return self

    def FindAllBuildCache(self, scope: int, condition: object, request: FakeRequest) -> FakeArray:
        assert scope == TREE_SCOPE_CHILDREN
        self._call("children")
        kids = self.kids
        if condition == ON_SCREEN:  # UI Automation filters offscreen children out
            kids = [k for k in kids if not k.spec.get("offscreen")]
        return FakeArray(kids)

    def GetCurrentPropertyValue(self, property_id: int) -> object:
        assert property_id == VALUE_VALUE_PROPERTY
        self._call("value")
        return self.spec.get("value")


class FakeRequest:
    def __init__(self) -> None:
        self.properties: list[int] = []
        self.TreeScope = 1

    def AddProperty(self, property_id: int) -> None:
        self.properties.append(property_id)


class FakeAutomation:
    def __init__(self) -> None:
        self.requests: list[FakeRequest] = []

    def CreateCacheRequest(self) -> FakeRequest:
        self.requests.append(FakeRequest())
        return self.requests[-1]

    def CreatePropertyCondition(self, property_id: int, value: object) -> object:
        return (property_id, value)


def plain(element: FakeCom) -> ElementSource:
    element.calls["fallback"] += 1
    return FakeElement(element.spec)


def cached_roots(fixture: str, calls: Calls, *, fail: str = "") -> list[ElementSource]:
    specs = json.loads((FIXTURES / fixture).read_text(encoding="utf-8"))
    batch = UiaBatch(FakeAutomation(), CONTROL_TYPE_NAMES)
    return [CachedElement.for_window(FakeCom(s, calls, fail=fail), batch, plain) for s in specs]


@pytest.mark.parametrize("fixture", ["explorer_like.json", "browser_login_like.json",
                                     "chrome_like.json"])  # fmt: skip
def test_cached_reader_gives_the_same_tree_as_the_plain_reader(fixture: str) -> None:
    expected = build_tree(load_roots(fixture), PRIMARY).text
    assert build_tree(cached_roots(fixture, Calls()), PRIMARY).text == expected


def test_one_call_per_parent_and_none_for_leaves() -> None:
    calls = Calls()
    roots = cached_roots("chrome_like.json", calls)
    result = build_tree(roots, PRIMARY, browser=True)
    specs = json.loads((FIXTURES / "chrome_like.json").read_text(encoding="utf-8"))

    def parents(spec: dict[str, Any]) -> int:
        own = spec["role"] not in LEAF_ROLES and not spec.get("offscreen")
        return own + sum(parents(c) for c in spec.get("children", []))

    assert calls["refresh"] == 1  # the window itself
    assert calls["children"] == sum(parents(s) for s in specs)  # one per non-leaf element
    assert calls["children"] < result.visited / 2
    assert calls["fallback"] == 0


def test_requests_cache_the_walk_properties_but_never_the_value() -> None:
    automation = FakeAutomation()
    UiaBatch(automation, CONTROL_TYPE_NAMES)
    (request,) = automation.requests
    assert request.properties == list(CACHED_PROPERTIES)
    assert VALUE_VALUE_PROPERTY not in request.properties
    assert request.TreeScope == 1  # never a whole-subtree request (see module docstring)


def test_password_value_is_never_fetched() -> None:
    calls = Calls()
    text = build_tree(cached_roots("browser_login_like.json", calls), PRIMARY).text
    assert 'Edit "Password" value=<hidden>' in text and "hunter2" not in text
    values_read = calls["value"]
    assert values_read >= 1  # the e-mail field's value is read live...
    edits = text.count("] Edit ")
    assert values_read < edits + text.count("] Document ")  # ...the password field's is not


def test_falls_back_to_the_plain_reader_when_a_batch_call_fails() -> None:
    calls = Calls()
    result = build_tree(cached_roots("explorer_like.json", calls, fail="children"), PRIMARY)
    assert calls["fallback"] >= 1
    assert result.text == build_tree(load_roots("explorer_like.json"), PRIMARY).text


def test_window_falls_back_when_its_own_cache_cannot_be_built() -> None:
    calls = Calls()
    roots = cached_roots("notepad_like.json", calls, fail="refresh")
    assert isinstance(roots[0], FakeElement)
    assert calls["fallback"] == 1


def test_listed_elements_keep_what_an_action_needs_to_find_them_again() -> None:
    calls, automation = Calls(), FakeAutomation()
    button = {"role": "Button", "name": "Go", "rect": [0, 0, 100, 50], "runtime_id": [42, 7]}
    window = {"role": "Window", "name": "W", "rect": [0, 0, 500, 500], "children": [button]}
    batch = UiaBatch(automation, CONTROL_TYPE_NAMES)
    root = CachedElement.for_window(FakeCom(window, calls), batch, plain)
    listed = build_tree([root], PRIMARY, handles=[99]).elements
    assert [(e.id, e.name, e.runtime_id, e.rect, e.window) for e in listed] == [
        (1, "W", (), (0, 0, 500, 500), 99), (2, "Go", (42, 7), (0, 0, 100, 50), 99),
    ]  # fmt: skip


def test_unknown_control_type_is_listed_as_custom() -> None:
    batch = UiaBatch(FakeAutomation(), CONTROL_TYPE_NAMES)
    assert batch.role(123) == "Custom"
    assert batch.role(CONTROL_TYPE_IDS["Button"]) == "Button"
