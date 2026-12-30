"""Performs one action on the live screen, in a worker thread.

Two steps, each finding the target afresh:

1. `inspect` finds the target and lets `safety/policy.py` classify the action;
2. `perform` runs after the policy cleared it or the user approved it. It repeats step 1
   and refuses to act if the target is no longer the one that was classified.

UI Automation patterns are used when an element id was given (Invoke for buttons, links and
menu items; Value for an empty field), the mouse and keyboard otherwise. List and tree items
are never invoked: in File Explorer Invoke *opens* the item, while a click selects it.

All input goes through `Phase.act`, which refuses it after a stop and during a pause.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from agent.actions.apps import AppLauncher, LaunchError
from agent.actions.control import PauseRequested, Phase
from agent.actions.input import InputDevice
from agent.actions.schema import (
    Action,
    Click,
    DoubleClick,
    ElementTarget,
    Hotkey,
    MouseAction,
    OpenApp,
    PointTarget,
    PressKey,
    RightClick,
    Scroll,
    TypeText,
    Wait,
)
from agent.actions.screen import RuntimeId, Screen, WindowFacts
from agent.actions.targets import ActionError, CaptureSnapshot, LiveTarget, TargetFinder
from agent.perception.browser import is_browser
from agent.safety.policy import ActionContext, Decision, ElementFacts, Risk, classify

INVOKE_ROLES = frozenset({"Button", "Hyperlink", "MenuItem", "SplitButton"})
CHARACTER_DELAY_S = 0.008
FOCUS_WAIT_S = 0.4
SETTLE_S = 0.1
FOCUS_CHECK_EVERY = 25  # characters


@dataclass(frozen=True)
class RunFacts:
    """What earlier steps of the run mean for the policy."""

    recent_text: str = field(default="", repr=False)
    suspicious_screen: bool = False


@dataclass(frozen=True)
class Inspection:
    """What `inspect` found. Plain data only, so it can leave the worker thread."""

    decision: Decision
    program: str | None = None
    element: ElementFacts | None = None

    @property
    def identity(self) -> tuple[object, ...]:
        e = self.element
        if e is None:
            return (self.program,)
        name = "" if e.role == "Document" else e.name  # a document's title may change
        return (self.program, e.runtime_id, e.role, name, e.labels)


@dataclass
class _Typing:
    """Progress of one `type_text`, kept across a pause."""

    done: int = 0
    cleared: bool = False
    field: RuntimeId | None = None

    @property
    def started(self) -> bool:
        return self.done > 0 or self.cleared


class Executor:
    def __init__(
        self,
        screen: Screen,
        device: InputDevice,
        launcher: AppLauncher,
        *,
        character_delay_s: float = CHARACTER_DELAY_S,
        settle_s: float = SETTLE_S,
    ) -> None:
        self._screen = screen
        self._device = device
        self._launcher = launcher
        self._character_delay_s = character_delay_s
        self._settle_s = settle_s
        self.app_pid = 0  # HeyLazzy's desktop app; set when it connects
        self.on_move: Callable[[int, int], None] = lambda x, y: None

    # --- step 1: find and classify ---

    def inspect(
        self, phase: Phase, action: Action, snapshot: CaptureSnapshot | None, facts: RunFacts
    ) -> Inspection:
        while True:
            try:
                with self._screen.thread_context():
                    return self._look(phase, action, snapshot, facts)[0]
            except PauseRequested:
                phase.wait_for_resume()

    def _look(
        self, phase: Phase, action: Action, snapshot: CaptureSnapshot | None, facts: RunFacts
    ) -> tuple[Inspection, LiveTarget | None]:
        phase.check()
        if isinstance(action, Wait | OpenApp):
            context = ActionContext(suspicious_screen=facts.suspicious_screen)
            return Inspection(classify(action, context)), None
        if snapshot is None:
            raise ActionError("no_capture")
        finder = TargetFinder(self._screen, snapshot)
        target = None if isinstance(action, PressKey | Hotkey) else action.target
        window = finder.window() if target is None else finder.window_of(target)
        if self._is_own(window):  # decided before touching anything
            return self._classified(action, window, None, facts), None
        finder.activate(window)
        if target is None:
            found = finder.focused(window)
        else:
            found = finder.locate(target, anything_inside=isinstance(action, Scroll))
        return self._classified(action, window, found, facts), found

    def _is_own(self, window: WindowFacts) -> bool:
        return window.pid == self.app_pid

    def _classified(
        self, action: Action, window: WindowFacts, found: LiveTarget | None, facts: RunFacts
    ) -> Inspection:
        element = found.facts if found is not None else None
        context = ActionContext(
            window.program,
            self._is_own(window),
            element,
            facts.recent_text,
            facts.suspicious_screen,
        )
        return Inspection(classify(action, context), window.program, element)

    # --- step 2: check again and act ---

    def perform(
        self,
        phase: Phase,
        action: Action,
        snapshot: CaptureSnapshot | None,
        facts: RunFacts,
        cleared: Inspection,
    ) -> bool | None:
        """Returns whether the result could be verified (None: nothing to check here)."""
        typing = _Typing()
        while True:
            try:
                with self._screen.thread_context():
                    now, found = self._look(phase, action, snapshot, facts)
                    if now.identity != cleared.identity or now.decision != cleared.decision:
                        raise ActionError("target_changed")
                    if isinstance(action, TypeText):
                        return self._type(phase, action, found, facts, cleared, typing)
                    self._act(phase, action, found)
                    return None
            except PauseRequested:
                phase.wait_for_resume()

    def _act(self, phase: Phase, action: Action, found: LiveTarget | None) -> None:
        if isinstance(action, Wait):
            phase.sleep(action.seconds)
        elif isinstance(action, OpenApp):
            self._open(phase, action)
        elif isinstance(action, PressKey | Hotkey):
            keys = (action.key,) if isinstance(action, PressKey) else action.keys
            self._emit(phase, lambda: self._device.keys(keys))
            phase.sleep(self._settle_s)
        elif isinstance(action, MouseAction) and found is not None:
            self._mouse(phase, action, found)
            phase.sleep(self._settle_s)
        else:
            raise ActionError("target_gone")

    def _open(self, phase: Phase, action: OpenApp) -> None:
        try:
            phase.act(lambda: self._launcher.launch(action.app))
        except LaunchError as exc:
            raise ActionError(exc.code) from exc

    def _emit(self, phase: Phase, send: Callable[[], None]) -> None:
        try:
            phase.act(send)
        except OSError as exc:
            raise ActionError("action_failed") from exc

    def _move(self, phase: Phase, at: tuple[int, int]) -> None:
        self.on_move(*at)  # so our own move is not mistaken for the user's
        self._emit(phase, lambda: self._device.move(*at))

    def _mouse(self, phase: Phase, action: MouseAction, found: LiveTarget) -> None:
        by_id = isinstance(action.target, ElementTarget)
        if isinstance(action, Click) and by_id and self._invoke(phase, found):
            return
        self._move(phase, found.point)
        if isinstance(action, Scroll):
            self._emit(phase, lambda: self._device.scroll(action.direction, action.amount))
        elif isinstance(action, RightClick):
            self._emit(phase, lambda: self._device.click("right", 1))
        else:
            count = 2 if isinstance(action, DoubleClick) else 1
            self._emit(phase, lambda: self._device.click("left", count))

    def _invoke(self, phase: Phase, found: LiveTarget) -> bool:
        if found.facts.role not in INVOKE_ROLES:
            return False
        phase.check()
        phase.acted = True  # may block while the app shows a dialog: then "unconfirmed"
        try:
            invoked = found.element.invoke()
        except Exception as exc:
            # It may have worked before it failed, so do not click as well.
            raise ActionError("action_failed") from exc
        phase.acted = invoked
        return invoked

    # --- typing ---

    def _type(
        self,
        phase: Phase,
        action: TypeText,
        found: LiveTarget | None,
        facts: RunFacts,
        cleared: Inspection,
        typing: _Typing,
    ) -> bool | None:
        if found is None:
            raise ActionError("focus_failed")
        if action.target is not None:
            self._focus(phase, action, found, typing)
        field = self._check_focused_field(action, found, facts, cleared)
        if typing.field is not None and field != typing.field:
            raise ActionError("focus_changed")
        typing.field = field
        if not self._set_value(phase, action, found, typing):
            if action.replace and not typing.cleared:
                self._emit(phase, lambda: self._device.keys(("ctrl", "a")))
                self._emit(phase, lambda: self._device.keys(("delete",)))
                typing.cleared = True
            self._type_characters(phase, action.text, found.window, typing)
        phase.sleep(self._settle_s)
        return _shows(found, action.text)

    def _focus_ids(self) -> list[RuntimeId]:
        return [element.runtime_id() for element in self._screen.focused_chain()]

    def _has_focus(self, found: LiveTarget) -> bool:
        if not found.facts.runtime_id:
            return False
        deadline = time.monotonic() + FOCUS_WAIT_S
        while found.facts.runtime_id not in self._focus_ids():
            if time.monotonic() > deadline:
                return False
            time.sleep(0.02)
        return True

    def _focus(self, phase: Phase, action: TypeText, found: LiveTarget, typing: _Typing) -> None:
        if typing.started:  # after a pause: a click would move the cursor in the text
            if not self._has_focus(found):
                raise ActionError("focus_changed")
            return
        if not isinstance(action.target, PointTarget):
            phase.check()
            try:
                found.element.focus()
            except Exception:  # not every element can be focused this way: click instead
                pass
            else:
                if self._has_focus(found):
                    return
        self._move(phase, found.point)
        self._emit(phase, lambda: self._device.click("left", 1))
        if not self._has_focus(found):
            raise ActionError("focus_failed")

    def _check_focused_field(
        self, action: TypeText, found: LiveTarget, facts: RunFacts, cleared: Inspection
    ) -> RuntimeId:
        """The element that really gets the keys must pass the policy too."""
        focused = TargetFinder.read_focused(self._screen, found.window)
        if focused is None:
            raise ActionError("focus_failed")
        decision = self._classified(action, found.window, focused, facts).decision
        worse = decision.risk is not Risk.SAFE and cleared.decision.risk is Risk.SAFE
        if decision.risk is Risk.BLOCKED or worse:
            raise ActionError("target_changed")
        return focused.facts.runtime_id

    def _set_value(
        self, phase: Phase, action: TypeText, found: LiveTarget, typing: _Typing
    ) -> bool:
        """Set the text in one go through the Value pattern, when that is safe to do.

        Not in web pages (scripts there often miss it), and not for text with line breaks.
        """
        web = found.facts.in_page and is_browser(found.window.program)
        by_id = isinstance(action.target, ElementTarget)
        if typing.started or web or not by_id or any(ch in action.text for ch in "\n\t"):
            return False
        phase.check()
        try:
            done = found.element.set_value(action.text, replace=action.replace)
        except Exception as exc:
            raise ActionError("action_failed") from exc
        phase.acted = phase.acted or done
        return done

    def _type_characters(
        self, phase: Phase, text: str, window: WindowFacts, typing: _Typing
    ) -> None:
        special = {"\n": ("enter",), "\t": ("tab",)}
        while typing.done < len(text):
            char = text[typing.done]
            phase.check()
            if self._screen.foreground() != window.handle:
                raise ActionError("focus_changed")
            keys = special.get(char)
            if keys is not None:
                self._emit(phase, lambda k=keys: self._device.keys(k))  # type: ignore[misc]
            else:
                self._emit(phase, lambda c=char: self._device.character(c))  # type: ignore[misc]
            typing.done += 1
            time.sleep(self._character_delay_s)
            check_now = keys is not None or typing.done % FOCUS_CHECK_EVERY == 0
            if check_now and typing.done < len(text) and typing.field not in self._focus_ids()[:1]:
                raise ActionError("focus_changed")  # never type on into another field


def _shows(found: LiveTarget, text: str) -> bool | None:
    """Whether the field now contains the text; None if its value cannot be read."""
    try:
        value = found.element.info().value
    except Exception:
        return None
    if value is None:
        return None
    return text in value.replace("\r\n", "\n").replace("\r", "\n")
