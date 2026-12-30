"""Finding targets and performing actions, on a fake desktop (no real input)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from action_fakes import (
    APP_PID,
    CHROME,
    EXPLORER,
    NOTEPAD,
    OTHER,
    OWN,
    FakeDevice,
    FakeLauncher,
    FakeScreen,
    Node,
    desktop,
)  # fmt: skip

from agent.actions.control import Phase, RunControl, Stopped
from agent.actions.executor import Executor, Inspection, RunFacts
from agent.actions.schema import action_adapter
from agent.actions.targets import ActionError, CaptureSnapshot
from agent.safety.policy import Risk, Rule


class Bench:
    def __init__(self, window: int = NOTEPAD) -> None:
        self.screen = desktop()
        self.screen.activate(window)
        self.device = FakeDevice(self.screen)
        self.launcher = FakeLauncher()
        self.executor = Executor(
            self.screen, self.device, self.launcher, character_delay_s=0, settle_s=0
        )
        self.executor.app_pid = APP_PID
        self.snapshot: CaptureSnapshot | None = self.screen.snapshot(window)
        self.control = RunControl()

    def target(self, name: str) -> dict[str, Any]:
        assert self.snapshot is not None
        return {"element": next(e.id for e in self.snapshot.elements if e.name == name)}

    def inspect(self, action: dict[str, Any], recent: str = "") -> Inspection:
        parsed = action_adapter.validate_python(action)
        return self.executor.inspect(Phase(self.control), parsed, self.snapshot, RunFacts(recent))

    def perform(self, action: dict[str, Any], cleared: Inspection) -> bool | None:
        parsed = action_adapter.validate_python(action)
        return self.executor.perform(
            Phase(self.control), parsed, self.snapshot, RunFacts(), cleared
        )

    def run(self, action: dict[str, Any]) -> bool | None:
        """Inspect and perform as if approved."""
        return self.perform(action, self.inspect(action))

    def fails(self, action: dict[str, Any]) -> str:
        with pytest.raises(ActionError) as info:
            self.run(action)
        assert self.device.events == []
        return info.value.code


@pytest.fixture
def bench() -> Bench:
    return Bench()


def click(target: dict[str, Any], kind: str = "click") -> dict[str, Any]:
    return {"type": kind, "target": target}


# --- clicking ---


def test_a_button_given_by_id_is_invoked_without_the_mouse() -> None:
    bench = Bench(EXPLORER)
    bench.run(click(bench.target("Back")))
    assert bench.screen.node("Back").invoked == 1
    assert bench.device.events == []


def test_a_button_without_invoke_is_clicked_at_its_centre(bench: Bench) -> None:
    bench.run(click(bench.target("File")))
    assert bench.device.events == [("move", 30, 45), ("click", "left", 1)]


def test_a_file_is_clicked_not_invoked_because_invoke_would_open_it() -> None:
    bench = Bench(EXPLORER)
    bench.run(click(bench.target("notes.txt")))
    assert bench.screen.node("notes.txt").invoked == 0
    assert bench.device.events == [("move", 500, 120), ("click", "left", 1)]


def test_double_and_right_click_always_use_the_mouse() -> None:
    bench = Bench(EXPLORER)
    bench.run(click(bench.target("Back"), "double_click"))
    bench.run(click(bench.target("Back"), "right_click"))
    assert [e for e in bench.device.events if e[0] == "click"] == [
        ("click", "left", 2), ("click", "right", 1),
    ]  # fmt: skip


def test_a_failing_invoke_is_not_followed_by_a_click() -> None:
    bench = Bench(EXPLORER)

    def fail() -> None:
        raise OSError("the app said no")

    bench.screen.node("Back").on_invoke = fail
    assert bench.fails(click(bench.target("Back"))) == "action_failed"


def test_screenshot_points_are_mapped_back_to_the_screen(bench: Bench) -> None:
    bench.run(click({"x": 15, "y": 22}))  # screenshot is half the screen's size
    assert bench.device.events[0] == ("move", 31, 45)


@pytest.mark.parametrize("point", [(800, 10), (10, 450), (5000, 5000)])
def test_points_outside_the_screenshot_are_refused(bench: Bench, point: tuple[int, int]) -> None:
    assert bench.fails(click({"x": point[0], "y": point[1]})) == "out_of_bounds"


def test_scroll(bench: Bench) -> None:
    action = {"type": "scroll", "target": bench.target("Text Editor"), "direction": "down"}
    bench.run(action)
    assert bench.device.events == [("move", 500, 420), ("scroll", "down", 3)]


def test_scrolling_a_page_with_a_link_in_its_middle_works() -> None:
    bench = Bench(CHROME)
    bench.screen.node("About us").rect = (0, 50, 1000, 800)
    page = bench.target("Shop")
    bench.run({"type": "scroll", "target": page, "direction": "down"})
    assert bench.device.events[-1] == ("scroll", "down", 3)
    with pytest.raises(ActionError, match="covered"):
        bench.run(click(page))


# --- the target must still be there ---


def test_no_capture(bench: Bench) -> None:
    bench.snapshot = None
    assert bench.fails(click({"element": 1})) == "no_capture"


def test_unknown_element_id(bench: Bench) -> None:
    assert bench.fails(click({"element": 999})) == "unknown_element"


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [("name", "Delete all", "target_changed"), ("role", "CheckBox", "target_changed"),
     ("enabled", False, "target_disabled"), ("offscreen", True, "target_gone"),
     ("id", (9, 9), "target_gone")],
)  # fmt: skip
def test_a_changed_target_is_refused(field: str, value: Any, code: str) -> None:
    bench = Bench(EXPLORER)
    target = bench.target("Back")
    setattr(bench.screen.node("Back"), field, value)
    assert bench.fails(click(target)) == code
    assert all(n.invoked == 0 for w in bench.screen.windows.values() for n in w.root.walk())


def test_a_moved_target_is_found_at_its_new_place(bench: Bench) -> None:
    target = bench.target("Format")
    bench.screen.node("Format").rect = (400, 30, 480, 60)
    bench.run(click(target))
    assert bench.device.events[0] == ("move", 440, 45)


def test_a_target_under_a_popup_is_refused(bench: Bench) -> None:
    target = bench.target("File")
    root = bench.screen.windows[NOTEPAD].root
    popup = Node("Button", "Surprise", (0, 0, 300, 300))
    popup.parent, popup.id, popup.desktop = root, (1, 1), bench.screen
    root.kids.append(popup)
    assert bench.fails(click(target)) == "covered"


def test_a_target_under_another_window_is_refused(bench: Bench) -> None:
    target = bench.target("File")
    bench.screen.add(OTHER, Node("Window", "On top", (0, 0, 500, 500)), "other.exe")
    bench.screen.activate(NOTEPAD)
    bench.screen.window_at = lambda x, y: (OTHER, OTHER)  # type: ignore[method-assign]
    assert bench.fails(click(target)) == "covered"


def test_a_coarse_point_answer_is_accepted_for_an_element_found_by_id() -> None:
    bench = Bench(CHROME)
    bench.screen.coarse = True  # Chrome's toolbar answers with just the window
    bench.run(click(bench.target("Reload")))
    assert bench.screen.node("Reload").invoked == 1


def test_a_coarse_point_uses_the_element_the_capture_showed() -> None:
    bench = Bench(CHROME)
    bench.screen.coarse = True
    found = bench.inspect(click({"x": 10, "y": 10}))
    assert found.element is not None and found.element.name == "Reload"
    assert found.decision.risk is Risk.SAFE


def test_a_point_on_something_new_is_refused(bench: Bench) -> None:
    root = bench.screen.windows[NOTEPAD].root
    popup = Node("Button", "Surprise", (0, 0, 300, 300))
    popup.parent, popup.id, popup.desktop = root, (1, 1), bench.screen
    root.kids.append(popup)
    assert bench.fails(click({"x": 15, "y": 22})) == "target_changed"


def test_a_point_on_text_inside_a_button_is_judged_as_the_button() -> None:
    bench = Bench(CHROME)
    found = bench.inspect(click({"x": 50, "y": 60}))
    assert found.element is not None and found.element.role == "Button"
    assert found.decision.rule is Rule.PAY


def test_a_point_on_plain_page_text_asks() -> None:
    found = Bench(CHROME).inspect(click({"x": 50, "y": 165}))
    assert found.decision.risk is Risk.NEEDS_APPROVAL


def test_closed_unfocusable_and_elevated_windows(bench: Bench) -> None:
    target = click(bench.target("File"))
    bench.screen.windows[NOTEPAD].elevated = True
    assert bench.fails(target) == "elevated_window"
    bench.screen.windows[NOTEPAD].elevated = False
    bench.screen.activate(EXPLORER)
    bench.screen.can_activate = False
    assert bench.fails(target) == "window_not_focused"
    del bench.screen.windows[NOTEPAD]
    assert bench.fails(target) == "window_gone"


def test_heylazzys_own_window_is_blocked_before_it_is_touched() -> None:
    bench = Bench()
    allow = Node("Button", "Allow", (0, 0, 100, 100), invokable=True)
    bench.screen.add(OWN, Node("Window", "HeyLazzy", (0, 0, 600, 600), allow), "electron.exe",
                     pid=APP_PID)  # fmt: skip
    bench.snapshot = bench.screen.snapshot(OWN)
    bench.screen.activate(NOTEPAD)
    decision = bench.inspect(click(bench.target("Allow"))).decision
    assert (decision.risk, decision.rule) == (Risk.BLOCKED, Rule.OWN_WINDOW)
    assert bench.screen.foreground() == NOTEPAD and allow.invoked == 0


# --- approval is for one exact target ---


def test_approval_does_not_carry_over_to_a_changed_screen(bench: Bench) -> None:
    action = {"type": "press_key", "key": "enter"}
    cleared = bench.inspect(action)
    bench.screen.focus = bench.screen.node("File")
    with pytest.raises(ActionError, match="target_changed"):
        bench.perform(action, cleared)
    assert bench.device.events == []


def test_a_different_verdict_is_refused(bench: Bench) -> None:
    action = click(bench.target("File"))
    cleared = bench.inspect(action)
    other = replace(cleared, decision=replace(cleared.decision, rule=Rule.SEND))
    with pytest.raises(ActionError, match="target_changed"):
        bench.perform(action, other)


# --- typing ---


def test_urdu_and_line_breaks_are_typed_and_verified(bench: Bench) -> None:
    text = "سلام 👋\nduniya"
    action = {"type": "type_text", "text": text, "target": bench.target("Text Editor")}
    assert bench.run(action) is True
    assert bench.device.typed == text.replace("\n", "")
    assert ("keys", "enter") in bench.device.events


def test_an_empty_field_is_set_through_the_value_pattern() -> None:
    bench = Bench(EXPLORER)
    name = "Search heylazzy-test"
    assert bench.run({"type": "type_text", "text": "notes", "target": bench.target(name)}) is True
    assert bench.screen.node(name).value == "notes"
    assert bench.device.typed == ""


def test_existing_text_is_never_overwritten_without_replace() -> None:
    bench = Bench(EXPLORER)
    field = bench.screen.node("Search heylazzy-test")
    field.value = "old "
    bench.run({"type": "type_text", "text": "new", "target": bench.target(field.name)})
    assert field.value == "old new" and bench.device.typed == "new"


def test_replace_clears_the_field_first(bench: Bench) -> None:
    editor = bench.screen.node("Text Editor")
    editor.value = "old"
    bench.run({"type": "type_text", "text": "new", "replace": True})
    assert bench.device.events[:2] == [("keys", "ctrl", "a"), ("keys", "delete")]
    assert editor.value == "new"


def test_web_page_fields_are_typed_into_not_set() -> None:
    bench = Bench(CHROME)
    bench.run({"type": "type_text", "text": "Ali", "target": bench.target("Your name")})
    assert bench.device.typed == "Ali"


def test_a_password_field_is_blocked_by_id_by_point_and_by_focus() -> None:
    bench = Bench(CHROME)
    typing: dict[str, Any] = {"type": "type_text", "text": "hello"}
    for target in (bench.target("Password"), {"x": 50, "y": 140}):
        assert bench.inspect({**typing, "target": target}).decision.rule is Rule.SECRET_FIELD
    bench.screen.focus = bench.screen.node("Password")
    assert bench.inspect(typing).decision.rule is Rule.SECRET_FIELD


def test_focus_landing_in_a_password_field_types_nothing() -> None:
    bench = Bench(CHROME)
    inner = Node("Edit", "", (10, 205, 390, 235), password=True)
    field = bench.screen.node("Your name")
    inner.parent, inner.id, inner.desktop = field, (7, 7), bench.screen

    def focus() -> None:
        bench.screen.focus = inner

    field.focus = focus  # type: ignore[method-assign]
    action = {"type": "type_text", "text": "Ali", "target": bench.target("Your name")}
    assert bench.fails(action) == "target_changed"


def test_typing_stops_when_a_tab_moves_the_focus() -> None:
    bench = Bench(CHROME)

    def on_event(event: tuple[Any, ...]) -> None:
        if event == ("keys", "tab"):
            bench.screen.focus = bench.screen.node("Password")

    bench.device.on_event = on_event
    action = {"type": "type_text", "text": "ali\tsecret", "target": bench.target("Your name")}
    with pytest.raises(ActionError, match="focus_changed"):
        bench.run(action)
    assert bench.device.typed == "ali"


def test_typing_stops_when_another_window_comes_to_the_front(bench: Bench) -> None:
    def on_event(event: tuple[Any, ...]) -> None:
        if bench.device.typed == "he":
            bench.screen.activate(EXPLORER)

    bench.device.on_event = on_event
    with pytest.raises(ActionError, match="focus_changed"):
        bench.run({"type": "type_text", "text": "hello"})
    assert bench.device.typed == "he"


def test_a_field_that_cannot_take_focus_fails() -> None:
    bench = Bench(CHROME)
    bench.screen.node("Your name").focusable = False
    bench.screen.focus = None
    action = {"type": "type_text", "text": "Ali", "target": bench.target("Your name")}
    with pytest.raises(ActionError, match="focus_failed"):
        bench.run(action)
    assert bench.device.typed == ""


# --- keys, apps, stop ---


def test_keys_go_to_the_captured_window(bench: Bench) -> None:
    bench.screen.activate(EXPLORER)
    bench.run({"type": "hotkey", "keys": ["ctrl", "a"]})
    assert bench.screen.foreground() == NOTEPAD
    assert bench.device.events == [("keys", "ctrl", "a")]


def test_open_app_needs_no_capture(bench: Bench) -> None:
    bench.snapshot = None
    bench.run({"type": "open_app", "app": "notepad"})
    assert bench.launcher.launched == ["notepad"]
    bench.launcher.problem = "browser_profile_not_set"
    with pytest.raises(ActionError, match="browser_profile_not_set"):
        bench.run({"type": "open_app", "app": "chrome"})


def test_nothing_is_sent_after_a_stop(bench: Bench) -> None:
    action = click(bench.target("File"))
    cleared = bench.inspect(action)
    bench.control.stop()
    with pytest.raises(Stopped):
        bench.perform(action, cleared)
    assert bench.device.events == []


def test_the_fake_desktop_is_not_the_real_one() -> None:
    assert isinstance(Bench().screen, FakeScreen)
