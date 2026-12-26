"""Safety policy tests. Every safety rule in `safety/policy.py` needs a test here."""

from agent.safety.policy import Risk, classify_action_type


def test_unknown_action_type_needs_approval() -> None:
    assert classify_action_type("format_hard_drive") is Risk.NEEDS_APPROVAL


def test_empty_action_type_needs_approval() -> None:
    assert classify_action_type("") is Risk.NEEDS_APPROVAL
