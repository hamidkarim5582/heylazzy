"""The agent loop: perceive -> decide -> safety check -> act -> verify -> repeat.

Built in M4. Enforces max steps and retry limits, checks the stop flag before and after
every action (safety rule 2) and pauses when the user moves the mouse or types (rule 3).
"""
