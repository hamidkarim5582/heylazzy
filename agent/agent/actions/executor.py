"""Performs approved actions with the mouse and keyboard (`pyautogui`).

Built in M3. Uses UI Automation `Invoke` when the target element is known. Only ever runs
actions that `safety/policy.py` has cleared or the user has approved.
"""
