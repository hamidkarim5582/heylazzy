"""Telling the user's input from the agent's own (no real hooks installed)."""

from __future__ import annotations

from agent.actions.user_input import InputFilter


class Clock:
    now = 100.0

    def __call__(self) -> float:
        return self.now


def make() -> tuple[InputFilter, list[str], Clock]:
    seen: list[str] = []
    clock = Clock()
    events = InputFilter(seen.append, clock)
    events.arm()
    return events, seen, clock


def test_keys_and_buttons_count_at_once() -> None:
    events, seen, _ = make()
    events.key(injected=False)
    events.mouse_button(injected=False)
    assert seen == ["keyboard", "mouse"]


def test_the_agents_own_input_never_counts() -> None:
    events, seen, _ = make()
    events.key(injected=True)
    events.mouse_button(injected=True)
    events.mouse_move(900, 900, injected=True)
    events.own_move(300, 300)
    events.mouse_move(300, 300, injected=False)
    assert seen == []


def test_a_tiny_nudge_is_ignored_and_a_real_move_is_not() -> None:
    events, seen, _ = make()
    events.mouse_move(100, 100, injected=False)
    events.mouse_move(103, 102, injected=False)
    assert seen == []
    events.mouse_move(110, 100, injected=False)
    assert seen == ["mouse"]


def test_moves_after_the_agents_own_move_are_measured_from_there() -> None:
    events, seen, _ = make()
    events.mouse_move(10, 10, injected=False)
    events.own_move(500, 500)
    events.mouse_move(501, 500, injected=False)
    assert seen == []
    events.mouse_move(520, 500, injected=False)
    assert seen == ["mouse"]


def test_slow_drift_over_a_long_time_is_ignored() -> None:
    events, seen, clock = make()
    for step in range(10):
        events.mouse_move(100 + 3 * step, 100, injected=False)
        clock.now += 2
    assert seen == []


def test_disarmed_input_is_not_reported_but_still_counts_as_activity() -> None:
    events, seen, clock = make()
    events.disarm()
    clock.now += 5
    events.key(injected=False)
    assert seen == [] and events.quiet_for() == 0
    clock.now += 1
    assert events.quiet_for() == 1


def test_a_new_run_starts_out_not_quiet() -> None:
    events, _, _ = make()
    assert events.quiet_for() == 0
