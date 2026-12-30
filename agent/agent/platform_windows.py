"""What the model layer needs to know about Windows, in one place.

`agent/models/` and the system prompt stay free of Windows details, so the planned browser
extension can reuse them with its own version of this file.
"""

from __future__ import annotations

from agent.actions.schema import APP_NAMES
from agent.models.base import Environment
from agent.models.scripted import ScriptRules, WindowRule

TEST_FOLDER_NAME = "heylazzy-test"

ENVIRONMENT = Environment(
    description=(
        "A Windows PC. You work in File Explorer, Notepad and the web browsers Chrome and"
        " Edge; other programs always need the user's approval.\n\n"
        "- File Explorer: `ctrl+l` selects the address bar; type a folder path there and press"
        " Return to go to it. A single click selects a file, a double click opens it.\n"
        "- Browsers: `ctrl+l` selects the address bar, `ctrl+t` opens a new tab.\n"
        "- `ctrl+space` and `ctrl+alt+s` belong to HeyLazzy. Never press them."
    ),
    apps=APP_NAMES,
)

# Scripted runs may use the developer's own account, so they stay in Notepad and the test
# folder (safety rule 9). They cannot open File Explorer or go to a folder: the user opens the
# test folder first, and scripts act only in a window that already shows it.
SCRIPT_RULES = ScriptRules(
    apps=("notepad",),
    windows=(
        WindowRule(program="notepad.exe", title="Untitled"),
        WindowRule(program="notepad.exe", title="planted-note"),
        WindowRule(program="explorer.exe", title=TEST_FOLDER_NAME),
    ),
)
