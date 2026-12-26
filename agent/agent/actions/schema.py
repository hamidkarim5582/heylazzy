"""Action types and their JSON schemas.

Built in M3. Action types: click, double_click, right_click, type_text, press_key, hotkey,
scroll, open_app, wait, ask_user, done. Every type needs a schema here, an executor case,
a classification in `safety/policy.py` and a unit test.
"""
