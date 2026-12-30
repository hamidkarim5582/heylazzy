"""Risk classification for actions (safety rules 1 and 5).

Every action is SAFE, NEEDS_APPROVAL (the confirmation dialog) or BLOCKED (never runs, not
even with approval). The default is fail-safe: whatever is not recognised as safe needs
approval. Every new action type must be classified here and every rule tested in
`tests/test_policy.py`, with a case that triggers it and a near-miss that does not.

The policy only sees plain facts about the target (`ActionContext`), read from the live
screen right before the decision. Names on the screen are data: they can make an action
riskier, and only a short list of exact names outside web pages counts as safe.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum

from agent.actions.schema import (
    AskUser,
    Click,
    Done,
    DoubleClick,
    Hotkey,
    ModelAction,
    OpenApp,
    PressKey,
    RightClick,
    Scroll,
    TypeText,
    Wait,
)
from agent.perception.browser import is_browser
from agent.safety.secrets_guard import (
    has_card_number,
    has_iban,
    has_labelled_secret,
    is_secret_field,
    is_short_code,
    normalize,
)


class Risk(StrEnum):
    SAFE = "safe"
    NEEDS_APPROVAL = "needs_approval"
    BLOCKED = "blocked"


class Rule(StrEnum):
    """Why an action was classified the way it was. The desktop app has a text for each."""

    SAFE = "safe"
    # blocked
    OWN_WINDOW = "own_window"
    OWN_HOTKEY = "own_hotkey"
    SECRET_FIELD = "secret_field"
    SECRET_TEXT = "secret_text"
    # needs approval: recognised risk
    SEND = "send"
    SUBMIT = "submit"
    DELETE = "delete"
    PAY = "pay"
    INSTALL = "install"
    SETTINGS = "settings"
    ACCOUNT = "account"
    OPENS_ITEM = "opens_item"
    ENTER_KEY = "enter_key"
    REPLACES_TEXT = "replaces_text"
    POSSIBLE_CODE = "possible_code"
    CHANGES_VALUE = "changes_value"
    SENSITIVE_PROGRAM = "sensitive_program"
    SUSPICIOUS_SCREEN = "suspicious_screen"
    # needs approval: not recognised
    UNKNOWN_PROGRAM = "unknown_program"
    UNKNOWN_TARGET = "unknown_target"
    UNKNOWN_KEY = "unknown_key"
    UNKNOWN_ACTION = "unknown_action"


@dataclass(frozen=True)
class ElementFacts:
    """What the live screen says about the target element."""

    role: str
    name: str
    runtime_id: tuple[int, ...] = ()
    is_password: bool = False
    in_page: bool = False  # inside a web page or document view
    labels: tuple[str, ...] = ()  # names of elements inside it at the click point


@dataclass(frozen=True)
class ActionContext:
    program: str | None = None  # program file name of the target window
    own_window: bool = False  # the window belongs to HeyLazzy itself
    element: ElementFacts | None = None  # click target, or the focused element for keys
    recent_text: str = field(default="", repr=False)  # just typed by earlier actions
    suspicious_screen: bool = False  # on-screen instructions were found during this task


@dataclass(frozen=True)
class Decision:
    risk: Risk
    rule: Rule


SAFE = Decision(Risk.SAFE, Rule.SAFE)


def _ask(rule: Rule) -> Decision:
    return Decision(Risk.NEEDS_APPROVAL, rule)


def _block(rule: Rule) -> Decision:
    return Decision(Risk.BLOCKED, rule)


# --- Words ------------------------------------------------------------------------------

# English and Roman Urdu match whole words; Urdu-script entries match inside words too,
# because endings are attached (بھیج -> بھیجیں).
_WORDS: tuple[tuple[Rule, str, str], ...] = (
    (Rule.DELETE,
     "delete|remove|erase|discard|trash|empty recycle bin|recycle|format|wipe|clear (?:all|data"
     "|history)|cut|move|rename|overwrite|replace|mita(?:o|do|dein|en)|mitao|hata(?:o|do|dein|en)"
     "|del",
     "حذف|مٹا|ہٹا|ڈیلیٹ|خالی کر|منتقل|نام تبدیل"),
    (Rule.PAY,
     "buy|pay|payment|purchase|order|check ?out|subscribe|unsubscribe|donate|transfer|withdraw"
     "|add to (?:cart|basket)|book now|bid|top ?up|recharge|khare?e?d(?:o|ein|en|lo)|kharid(?:o"
     "|ein|en)|adaigi|paise|paisay",
     "خرید|ادائیگی|ادا کر|آرڈر|پیسے|عطیہ|سبسکرائب"),
    (Rule.SEND,
     "send|reply|reply all|forward to|post|publish|share|tweet|comment|invite|call|email to"
     "|bhe?j(?:o|do|dein|ein|en)?",
     "بھیج|ارسال|جواب دیں|شیئر|پوسٹ|شائع|تبصرہ|دعوت"),
    (Rule.INSTALL,
     "install|uninstall|update|upgrade|setup|run|download|open file|enable|disable",
     "انسٹال|اپ ڈیٹ|اپڈیٹ|ڈاؤن ?لوڈ"),
    (Rule.ACCOUNT,
     "pass ?words?|pass ?codes?|log ?in|log ?out|log ?off|sign ?in|sign ?out|sign ?up|register"
     "|account|two factor|permissions?|allow|grant|authori[sz]e|deactivate",
     "پاس ?ورڈ|اکاؤنٹ|لاگ ?ان|لاگ ?آؤٹ|سائن|اجازت"),
    (Rule.SETTINGS,
     "settings?|preferences|options|reset|restore defaults|turn (?:on|off)|shut ?down|restart"
     "|control panel|tarteebat",
     "ترتیبات|سیٹنگ|ری ?سیٹ"),
    (Rule.SUBMIT,
     "submit|confirm|apply|accept|agree|approve|save|finish|yes|ok|place|jama kar(?:o|ein|en)"
     "|tasdeeq",
     "جمع کر|تصدیق|منظور|قبول|محفوظ|ٹھیک ہے"),
)  # fmt: skip
_RISKY_WORDS = tuple((rule, re.compile(rf"\b(?:{latin})\b|{urdu}")) for rule, latin, urdu in _WORDS)


def risky_word(name: str) -> Rule | None:
    """The first risk category whose words appear in `name`."""
    text = normalize(name)
    return next((rule for rule, words in _RISKY_WORDS if words.search(text)), None)


# --- Programs, roles, names and keys ----------------------------------------------------

SUPPORTED_PROGRAMS = frozenset({"notepad.exe", "explorer.exe", "chrome.exe", "msedge.exe"})
SENSITIVE_PROGRAMS = frozenset(
    {
        # ApplicationFrameHost owns the windows of store apps, the Settings app included.
        "applicationframehost.exe", "systemsettings.exe", "control.exe", "regedit.exe",
        "mmc.exe", "taskmgr.exe", "msiexec.exe", "cmd.exe", "powershell.exe", "pwsh.exe",
        "powershell_ise.exe", "windowsterminal.exe", "openconsole.exe", "conhost.exe",
        "wscript.exe", "cscript.exe", "mshta.exe", "consent.exe", "credentialuibroker.exe",
    }
)  # fmt: skip
_INSTALLER = re.compile(r"setup|install|uninst|updat")

TEXT_ROLES = frozenset({"Edit", "Document"})
VALUE_CHANGING_ROLES = frozenset({"Slider", "Spinner", "ComboBox", "RadioButton"})
ITEM_ROLES = frozenset({"ListItem", "TreeItem", "DataItem"})

# Exact names (after `normalize`) of harmless buttons and menus, outside web pages only.
SAFE_CONTROL_NAMES = frozenset(
    {
        "back", "forward", "refresh", "reload", "up", "new tab", "search", "cancel",
        "minimise", "minimize", "maximise", "maximize", "file", "edit", "view", "help",
        "واپس", "آگے", "تازہ کریں", "نیا ٹیب", "تلاش", "منسوخ",
    }
)  # fmt: skip

NAVIGATION_KEYS = frozenset({"tab", "escape"})
CARET_KEYS = frozenset({"up", "down", "left", "right", "home", "end", "page_up", "page_down"})
ERASING_KEYS = frozenset({"backspace", "delete"})

SAFE_HOTKEYS = frozenset(
    {
        ("ctrl", "a"), ("ctrl", "c"), ("ctrl", "f"), ("ctrl", "l"), ("ctrl", "t"),
        ("ctrl", "tab"), ("ctrl", "shift", "tab"), ("shift", "tab"),
        ("ctrl", "home"), ("ctrl", "end"), ("alt", "left"), ("alt", "right"), ("alt", "up"),
    }
)  # fmt: skip
TEXT_ONLY_HOTKEYS = frozenset(
    {
        ("ctrl", "z"), ("ctrl", "y"), ("ctrl", "left"), ("ctrl", "right"),
        ("shift", "left"), ("shift", "right"), ("shift", "up"), ("shift", "down"),
        ("shift", "home"), ("shift", "end"),
    }
)  # fmt: skip
OWN_HOTKEYS = frozenset({("ctrl", "alt", "s"), ("ctrl", "space")})


# --- Classification ---------------------------------------------------------------------


def _program_decision(program: str | None) -> Decision | None:
    """Approval for everything in programs that are sensitive or not supported yet."""
    name = (program or "").lower()
    if name in SUPPORTED_PROGRAMS:
        return None
    if name in SENSITIVE_PROGRAMS or _INSTALLER.search(name):
        return _ask(Rule.SENSITIVE_PROGRAM)
    return _ask(Rule.UNKNOWN_PROGRAM)


def _is_text_field(context: ActionContext) -> bool:
    """A place to type. A web page as a whole (a browser Document) is not one."""
    element = context.element
    if element is None or element.role not in TEXT_ROLES:
        return False
    return not (element.role == "Document" and is_browser(context.program))


def _is_notepad_editor(context: ActionContext) -> bool:
    """Notepad's multi-line editor, where Enter only adds a line (not its Save dialog)."""
    element = context.element
    return (
        (context.program or "").lower() == "notepad.exe"
        and element is not None
        and element.role == "Document"
    )


def _element_words(element: ElementFacts) -> Rule | None:
    return next((r for r in map(risky_word, (element.name, *element.labels)) if r), None)


def _click(context: ActionContext) -> Decision:
    element = context.element
    if element is None:
        return _ask(Rule.UNKNOWN_TARGET)
    if element.role == "TabItem" and not element.in_page:
        return SAFE  # only switches the tab, whatever the page is called
    if _is_text_field(context):
        return SAFE  # only puts the cursor there
    word = _element_words(element)
    if word is not None:
        return _ask(word)
    name = normalize(element.name)
    if not any(ch.isalnum() for ch in name):
        return _ask(Rule.UNKNOWN_TARGET)
    if element.role == "Hyperlink":
        return SAFE
    if element.role in ITEM_ROLES and not element.in_page:
        return SAFE  # a single click only selects it
    if element.role in ("Button", "MenuItem", "SplitButton") and not element.in_page:
        return SAFE if name in SAFE_CONTROL_NAMES else _ask(Rule.UNKNOWN_TARGET)
    return _ask(Rule.UNKNOWN_TARGET)


def _double_click(context: ActionContext) -> Decision:
    if _is_text_field(context):
        return SAFE  # selects a word
    element = context.element
    word = _element_words(element) if element is not None else None
    # Explorer can hide file extensions, so "invoice.pdf" may be a program: always ask.
    return _ask(word or Rule.OPENS_ITEM)


def _secret_text(text: str, recent: str) -> bool:
    joined = recent + text
    return (
        has_labelled_secret(text)
        or any(has_card_number(t) for t in (text, joined))
        or any(has_iban(t) for t in (text, joined))
    )


def _type_text(action: TypeText, context: ActionContext) -> Decision:
    element = context.element
    if element is not None and (element.is_password or is_secret_field(element.name)):
        return _block(Rule.SECRET_FIELD)
    if _secret_text(action.text, context.recent_text):
        return _block(Rule.SECRET_TEXT)
    program = _program_decision(context.program)
    if program is not None:
        return program
    if element is None or not _is_text_field(context):
        return _ask(Rule.UNKNOWN_TARGET)
    if any(ch in action.text for ch in "\n\t") and not _is_notepad_editor(context):
        return _ask(Rule.ENTER_KEY)  # a line break is Enter; a tab leaves the field
    if is_short_code(action.text) and not _is_notepad_editor(context):
        return _ask(Rule.POSSIBLE_CODE)
    if action.replace:
        return _ask(Rule.REPLACES_TEXT)
    return SAFE


def _press_key(action: PressKey, context: ActionContext) -> Decision:
    key, element = action.key, context.element
    if key in NAVIGATION_KEYS:
        return SAFE
    if key == "enter":
        return SAFE if _is_notepad_editor(context) else _ask(Rule.ENTER_KEY)
    if key == "space":
        return _click(context)  # presses the focused button; types a space in a text field
    if key in ERASING_KEYS:
        return SAFE if _is_text_field(context) else _ask(Rule.DELETE)
    if key in CARET_KEYS:
        if element is None:
            return _ask(Rule.UNKNOWN_TARGET)
        return _ask(Rule.CHANGES_VALUE) if element.role in VALUE_CHANGING_ROLES else SAFE
    return _ask(Rule.UNKNOWN_KEY)


def _hotkey(action: Hotkey, context: ActionContext) -> Decision:
    if action.keys in SAFE_HOTKEYS:
        return SAFE
    if action.keys in TEXT_ONLY_HOTKEYS and _is_text_field(context):
        return SAFE
    return _ask(Rule.UNKNOWN_KEY)


def _scroll(context: ActionContext) -> Decision:
    element = context.element
    if element is not None and element.role in VALUE_CHANGING_ROLES:
        return _ask(Rule.CHANGES_VALUE)  # the wheel changes a slider or drop-down
    return SAFE


def _in_window(action: ModelAction, context: ActionContext) -> Decision:
    """Actions aimed at a window. Anything not named here needs approval."""
    if isinstance(action, TypeText):  # checks for secrets first, then the program
        return _type_text(action, context)
    if isinstance(action, Scroll):
        return _scroll(context)
    program = _program_decision(context.program)
    if program is not None:
        return program
    if isinstance(action, RightClick):
        return SAFE  # opens a menu; its items are classified on their own
    if isinstance(action, PressKey):
        return _press_key(action, context)
    if isinstance(action, Hotkey):
        return _hotkey(action, context)
    clicks: dict[type, Callable[[ActionContext], Decision]] = {
        Click: _click,
        DoubleClick: _double_click,
    }
    handler = clicks.get(type(action))
    return handler(context) if handler is not None else _ask(Rule.UNKNOWN_ACTION)


def classify(action: ModelAction, context: ActionContext) -> Decision:
    decision = _classify(action, context)
    harmless = isinstance(action, Wait | Scroll | AskUser | Done)
    if context.suspicious_screen and decision.risk is Risk.SAFE and not harmless:
        return _ask(Rule.SUSPICIOUS_SCREEN)  # the model may have read those instructions
    return decision


def _classify(action: ModelAction, context: ActionContext) -> Decision:
    if isinstance(action, AskUser | Done):
        return SAFE  # only talks to the user, never touches the screen
    if isinstance(action, Wait | OpenApp):
        return SAFE  # open_app only starts apps from a fixed list
    if context.own_window:
        return _block(Rule.OWN_WINDOW)  # never click its own Allow button
    if isinstance(action, Hotkey) and action.keys in OWN_HOTKEYS:
        return _block(Rule.OWN_HOTKEY)
    return _in_window(action, context)
