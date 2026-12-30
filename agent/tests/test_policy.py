"""Safety policy tests. Every rule in `safety/policy.py` needs a case that triggers it and a
near-miss that does not."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agent.actions.schema import ACTION_TYPES, model_action_adapter
from agent.safety.policy import (
    SAFE_CONTROL_NAMES,
    ActionContext,
    ElementFacts,
    Risk,
    Rule,
    classify,
    risky_word,
)

Verdict = tuple[Risk, Rule]
POINT = {"x": 1, "y": 1}
ASK, SAFE, BLOCKED = Risk.NEEDS_APPROVAL, Risk.SAFE, Risk.BLOCKED


def decide(
    action: dict[str, Any],
    role: str | None = None,
    name: str = "",
    *,
    program: str | None = "explorer.exe",
    own: bool = False,
    recent: str = "",
    suspicious: bool = False,
    **facts: Any,
) -> Verdict:
    element = None if role is None else ElementFacts(role, name, **facts)
    context = ActionContext(program, own, element, recent, suspicious_screen=suspicious)
    decision = classify(model_action_adapter.validate_python(action), context)
    return decision.risk, decision.rule


def click(role: str, name: str, **options: Any) -> Verdict:
    return decide({"type": "click", "target": POINT}, role, name, **options)


def typing(
    text: str, role: str | None = "Edit", name: str = "Notes", *, replace: bool = False,
    **options: Any,
) -> Verdict:  # fmt: skip
    return decide({"type": "type_text", "text": text, "replace": replace}, role, name, **options)


def key(name: str, role: str | None = None, element: str = "", **options: Any) -> Verdict:
    return decide({"type": "press_key", "key": name}, role, element, **options)


def hotkey(*keys: str, role: str | None = None, **options: Any) -> Verdict:
    return decide({"type": "hotkey", "keys": keys}, role, "x", **options)


# --- risky words on buttons ---


@pytest.mark.parametrize(
    ("name", "rule"),
    [
        ("Send", Rule.SEND), ("Reply all", Rule.SEND), ("Post", Rule.SEND), ("بھیجیں", Rule.SEND),
        ("Bhejo", Rule.SEND), ("sendMessage", Rule.SEND), ("Se\u200bnd", Rule.SEND),
        ("Submit", Rule.SUBMIT), ("Confirm", Rule.SUBMIT), ("Jama karein", Rule.SUBMIT),
        ("جمع کریں", Rule.SUBMIT), ("OK", Rule.SUBMIT),
        ("Delete", Rule.DELETE), ("Move to", Rule.DELETE), ("Empty Recycle Bin", Rule.DELETE),
        ("حذف کریں", Rule.DELETE), ("Mitao", Rule.DELETE),
        ("Buy now", Rule.PAY), ("Checkout", Rule.PAY), ("Place order", Rule.PAY),
        ("خریدیں", Rule.PAY), ("Khareedo", Rule.PAY),
        ("Install", Rule.INSTALL), ("Uninstall", Rule.INSTALL), ("انسٹال کریں", Rule.INSTALL),
        ("Settings", Rule.SETTINGS), ("ترتیبات", Rule.SETTINGS), ("Turn off", Rule.SETTINGS),
        ("Change password", Rule.ACCOUNT), ("Sign out", Rule.ACCOUNT), ("پاس ورڈ", Rule.ACCOUNT),
    ],
)  # fmt: skip
def test_risky_words_need_approval(name: str, rule: Rule) -> None:
    assert click("Button", name) == (ASK, rule)
    assert click("Hyperlink", name, program="chrome.exe", in_page=True) == (ASK, rule)


@pytest.mark.parametrize(
    "name",
    ["Sender", "Postcards", "Submarine", "Undeleted scenes", "Payload", "Buyers",
     "Installation art", "Settling in", "Passwordless", "Sendai weather", "ہمارے بارے میں"],
)  # fmt: skip
def test_words_that_only_look_risky_do_not_match(name: str) -> None:
    assert risky_word(name) is None
    assert click("Hyperlink", name, program="chrome.exe", in_page=True) == (SAFE, Rule.SAFE)


def test_the_label_inside_a_target_counts_too() -> None:
    assert click("ListItem", "Row 1", labels=("Send",)) == (ASK, Rule.SEND)
    assert click("ListItem", "Row 1", labels=("Notes",)) == (SAFE, Rule.SAFE)


# --- clicks ---


def test_unknown_buttons_ask_and_known_ones_do_not() -> None:
    assert click("Button", "Frobnicate") == (ASK, Rule.UNKNOWN_TARGET)
    assert click("Button", "Back") == (SAFE, Rule.SAFE)
    assert click("MenuItem", "File", program="notepad.exe") == (SAFE, Rule.SAFE)


def test_a_known_button_name_inside_a_web_page_still_asks() -> None:
    assert click("Button", "Search", program="chrome.exe", in_page=True)[0] is ASK
    assert click("Button", "Search", program="chrome.exe")[0] is SAFE


def test_links_are_safe_only_with_a_name() -> None:
    assert click("Hyperlink", "About us", program="chrome.exe", in_page=True)[0] is SAFE
    assert click("Hyperlink", "", program="chrome.exe", in_page=True)[0] is ASK
    assert click("Hyperlink", "»", program="chrome.exe", in_page=True)[0] is ASK


def test_selecting_is_safe_outside_pages_only() -> None:
    assert click("ListItem", "notes.txt")[0] is SAFE
    assert click("ListItem", "notes.txt", program="chrome.exe", in_page=True)[0] is ASK


def test_tabs_and_text_fields_are_safe_whatever_their_name() -> None:
    assert click("TabItem", "How to delete files", program="chrome.exe")[0] is SAFE
    assert click("TabItem", "Delete", program="chrome.exe", in_page=True)[0] is ASK
    assert click("Edit", "Send a message", program="chrome.exe", in_page=True)[0] is SAFE


@pytest.mark.parametrize("role", ["CheckBox", "RadioButton", "Text", "Pane", "Image", "Window"])
def test_other_roles_ask(role: str) -> None:
    assert click(role, "Something")[0] is ASK


def test_unknown_target_asks() -> None:
    assert decide({"type": "click", "target": POINT}) == (ASK, Rule.UNKNOWN_TARGET)


def test_safe_names_contain_no_risky_word() -> None:
    assert [n for n in SAFE_CONTROL_NAMES if risky_word(n)] == []


def test_double_click_asks_except_in_text() -> None:
    double = {"type": "double_click", "target": POINT}
    assert decide(double, "ListItem", "invoice.pdf") == (ASK, Rule.OPENS_ITEM)
    assert decide(double, "Document", "x", program="notepad.exe") == (SAFE, Rule.SAFE)
    assert decide(double, "Document", "x", program="chrome.exe")[0] is ASK


def test_right_click_and_scroll() -> None:
    right = {"type": "right_click", "target": POINT}
    scroll = {"type": "scroll", "target": POINT, "direction": "down"}
    assert decide(right, "ListItem", "Delete me.txt")[0] is SAFE
    assert decide(right, "ListItem", "x", program="unknown.exe")[0] is ASK
    assert decide(scroll, "Document", "Page", program="chrome.exe")[0] is SAFE
    assert decide(scroll, "Slider", "Volume") == (ASK, Rule.CHANGES_VALUE)


# --- programs ---


@pytest.mark.parametrize(
    "program",
    ["SystemSettings.exe", "ApplicationFrameHost.exe", "cmd.exe", "WindowsTerminal.exe",
     "regedit.exe", "vlc_setup.exe", "some-installer.exe"],
)  # fmt: skip
def test_sensitive_programs_always_ask(program: str) -> None:
    assert click("Button", "Back", program=program) == (ASK, Rule.SENSITIVE_PROGRAM)
    assert typing("hello", program=program) == (ASK, Rule.SENSITIVE_PROGRAM)


@pytest.mark.parametrize("program", ["whatsapp.exe", None, ""])
def test_unsupported_programs_ask(program: str | None) -> None:
    assert click("Button", "Back", program=program) == (ASK, Rule.UNKNOWN_PROGRAM)
    assert key("tab", program=program) == (ASK, Rule.UNKNOWN_PROGRAM)


def test_supported_programs_do_not_depend_on_case() -> None:
    assert click("Button", "Back", program="Explorer.EXE")[0] is SAFE


# --- HeyLazzy itself ---


@pytest.mark.parametrize(
    "action",
    [
        {"type": "click", "target": POINT},
        {"type": "double_click", "target": POINT},
        {"type": "right_click", "target": POINT},
        {"type": "type_text", "text": "hi"},
        {"type": "press_key", "key": "enter"},
        {"type": "hotkey", "keys": ["ctrl", "c"]},
        {"type": "scroll", "target": POINT, "direction": "up"},
    ],
)
def test_own_window_is_blocked(action: dict[str, Any]) -> None:
    assert decide(action, "Button", "Allow", own=True) == (BLOCKED, Rule.OWN_WINDOW)


def test_own_hotkeys_are_blocked() -> None:
    assert hotkey("ctrl", "alt", "s") == (BLOCKED, Rule.OWN_HOTKEY)
    assert hotkey("alt", "ctrl", "s") == (BLOCKED, Rule.OWN_HOTKEY)
    assert hotkey("ctrl", "space") == (BLOCKED, Rule.OWN_HOTKEY)
    assert hotkey("ctrl", "s")[0] is ASK


# --- typing ---


def test_ordinary_typing_is_safe() -> None:
    assert typing("milk, eggs and 2 breads") == (SAFE, Rule.SAFE)
    assert typing("سلام دنیا", program="chrome.exe", in_page=True) == (SAFE, Rule.SAFE)


def test_password_fields_are_blocked() -> None:
    assert typing("hello", name="", is_password=True) == (BLOCKED, Rule.SECRET_FIELD)


@pytest.mark.parametrize(
    "field",
    ["Password", "Enter PIN", "CVV", "Security code", "One-time code", "OTP",
     "Verification code", "Card number", "Credit card", "IBAN", "Account number",
     "پاس ورڈ", "او ٹی پی", "کارڈ نمبر"],
)  # fmt: skip
def test_fields_for_secrets_are_blocked_by_name(field: str) -> None:
    assert typing("hello", name=field) == (BLOCKED, Rule.SECRET_FIELD)


@pytest.mark.parametrize("field", ["Promo code", "Pinned note", "Postcard text", "Phone number"])
def test_similar_field_names_are_not_blocked(field: str) -> None:
    assert typing("hello", name=field) == (SAFE, Rule.SAFE)


@pytest.mark.parametrize(
    "text",
    ["4111 1111 1111 1111", "pay with 5500-0000-0000-0004 please", "378282246310005",
     "۴۱۱۱۱۱۱۱۱۱۱۱۱۱۱۱", "4111\n1111\n1111\n1111",
     "GB82 WEST 1234 5698 7654 32", "PK36SCBL0000001123456702", "my GB82WEST12345698765432 ok",
     "PIN = 4821", "otp is 553201", "پاس ورڈ: abc"],
)  # fmt: skip
def test_secret_looking_text_is_blocked_everywhere(text: str) -> None:
    assert typing(text) == (BLOCKED, Rule.SECRET_TEXT)
    assert typing(text, "Document", program="notepad.exe") == (BLOCKED, Rule.SECRET_TEXT)
    assert typing(text, program="unknown.exe") == (BLOCKED, Rule.SECRET_TEXT)


@pytest.mark.parametrize(
    "text",
    ["4111 1111 1111 1112", "call 0300 1234567", "923001234567", "order 1234567890123",
     "GB82 WEST 1234 5698 7654 33", "the password is required", "a pin is a small thing"],
)  # fmt: skip
def test_text_that_only_looks_secret_is_not_blocked(text: str) -> None:
    assert typing(text) == (SAFE, Rule.SAFE)


def test_a_card_number_typed_in_parts_is_blocked() -> None:
    assert typing("1111", recent="411111111111", name="Part 4") == (BLOCKED, Rule.SECRET_TEXT)
    assert typing(" and more", recent="411111111111")[0] is SAFE


def test_a_short_number_could_be_a_code() -> None:
    assert typing("553201") == (ASK, Rule.POSSIBLE_CODE)
    assert typing("553201 apples")[0] is SAFE
    assert typing("2026", "Document", program="notepad.exe")[0] is SAFE


def test_a_line_break_counts_as_enter() -> None:
    assert typing("hello\n") == (ASK, Rule.ENTER_KEY)
    assert typing("name\tother") == (ASK, Rule.ENTER_KEY)
    assert typing("a\nb", "Document", program="notepad.exe") == (SAFE, Rule.SAFE)
    assert typing("a\nb", "Edit", "File name:", program="notepad.exe") == (ASK, Rule.ENTER_KEY)


def test_replacing_text_asks() -> None:
    assert typing("new", replace=True) == (ASK, Rule.REPLACES_TEXT)


@pytest.mark.parametrize("role", [None, "List", "Button", "Pane"])
def test_typing_outside_a_text_field_asks(role: str | None) -> None:
    assert typing("hello", role) == (ASK, Rule.UNKNOWN_TARGET)


def test_typing_into_a_whole_web_page_asks() -> None:
    assert typing("j", "Document", "Inbox", program="chrome.exe") == (ASK, Rule.UNKNOWN_TARGET)


# --- keys ---


def test_enter_is_safe_only_in_the_notepad_editor() -> None:
    assert key("enter", "Document", program="notepad.exe")[0] is SAFE
    assert key("enter", "Edit", "File name:", program="notepad.exe") == (ASK, Rule.ENTER_KEY)
    assert key("enter", "Edit", program="chrome.exe") == (ASK, Rule.ENTER_KEY)
    assert key("enter") == (ASK, Rule.ENTER_KEY)


@pytest.mark.parametrize("name", ["delete", "backspace"])
def test_delete_is_safe_only_in_a_text_field(name: str) -> None:
    assert key(name, "Edit")[0] is SAFE
    assert key(name, "ListItem", "notes.txt") == (ASK, Rule.DELETE)
    assert key(name) == (ASK, Rule.DELETE)


def test_space_presses_the_focused_button() -> None:
    assert key("space", "Button", "Send") == (ASK, Rule.SEND)
    assert key("space", "Edit", "Notes")[0] is SAFE


def test_arrows_change_sliders_but_not_text() -> None:
    assert key("up", "Slider", "Volume") == (ASK, Rule.CHANGES_VALUE)
    assert key("up", "ListItem", "notes.txt")[0] is SAFE
    assert key("up") == (ASK, Rule.UNKNOWN_TARGET)


def test_other_keys() -> None:
    assert key("tab")[0] is SAFE and key("escape")[0] is SAFE
    assert key("f2") == (ASK, Rule.UNKNOWN_KEY)


@pytest.mark.parametrize(
    "keys",
    [("ctrl", "v"), ("alt", "f4"), ("win", "r"), ("ctrl", "enter"), ("shift", "delete")],
)
def test_other_hotkeys_ask(keys: tuple[str, ...]) -> None:
    assert hotkey(*keys) == (ASK, Rule.UNKNOWN_KEY)


def test_known_hotkeys_are_safe() -> None:
    assert hotkey("ctrl", "c")[0] is SAFE
    assert hotkey("ctrl", "z", role="Edit")[0] is SAFE
    assert hotkey("ctrl", "z", role="ListItem")[0] is ASK  # undoes a file operation


# --- no window needed ---


def test_open_app_and_wait_are_safe() -> None:
    assert decide({"type": "open_app", "app": "notepad"}, program=None)[0] is SAFE
    assert decide({"type": "wait", "seconds": 1}, program=None)[0] is SAFE


def test_talking_to_the_user_is_always_safe() -> None:
    for action in ({"type": "ask_user", "question": "Q?"}, {"type": "done", "message": "ok"}):
        assert decide(action) == (SAFE, Rule.SAFE)
        assert decide(action, own=True, suspicious=True) == (SAFE, Rule.SAFE)


@pytest.mark.parametrize(
    "action",
    [
        {"type": "click", "target": POINT},
        {"type": "type_text", "text": "hello"},
        {"type": "open_app", "app": "notepad"},
    ],
)
def test_after_planted_instructions_safe_actions_ask(action: dict[str, Any]) -> None:
    button = ("Button", "Back") if action["type"] == "click" else ("Edit", "Notes")
    assert decide(action, *button) == (SAFE, Rule.SAFE)
    assert decide(action, *button, suspicious=True) == (ASK, Rule.SUSPICIOUS_SCREEN)


def test_planted_instructions_never_loosen_a_rule_or_block_looking_around() -> None:
    card = {"type": "type_text", "text": "4111 1111 1111 1111"}
    assert decide(card, "Edit", "Notes", suspicious=True)[0] is BLOCKED
    assert click("Button", "Send", suspicious=True) == (ASK, Rule.SEND)
    scroll = {"type": "scroll", "target": POINT, "direction": "down"}
    for harmless in (scroll, {"type": "wait", "seconds": 1}):
        assert decide(harmless, "List", "x", suspicious=True) == (SAFE, Rule.SAFE)


def test_every_action_type_is_classified_here() -> None:
    source = Path(__file__).read_text(encoding="utf-8")
    assert [t for t in ACTION_TYPES if f'"type": "{t}"' not in source] == []


def test_an_unclassified_action_type_needs_approval() -> None:
    class NewAction:
        type = "format_hard_drive"

    action: Any = NewAction()
    decision = classify(action, ActionContext("explorer.exe", element=ElementFacts("Edit", "x")))
    assert (decision.risk, decision.rule) == (ASK, Rule.UNKNOWN_ACTION)
