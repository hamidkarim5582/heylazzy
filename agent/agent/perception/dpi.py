"""Per-monitor DPI awareness for the agent process.

Without it, Windows gives a process scaled ("logical") coordinates on monitors set to
125%/150%, so screenshots, UI Automation boxes and mouse clicks disagree. With
per-monitor-aware-v2, `mss`, UI Automation and the mouse all use physical pixels.

Must run before `uiautomation` is imported: that library sets an older awareness mode on
import, and Windows only accepts the first call.
"""

from __future__ import annotations

import ctypes
import sys

_PER_MONITOR_AWARE_V2 = -4
_PROCESS_PER_MONITOR_DPI_AWARE = 2


def enable_per_monitor_dpi_awareness() -> bool:
    """Returns True if the process is now per-monitor DPI aware (v2, or v1 as fallback)."""
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(_PER_MONITOR_AWARE_V2)):
        return True
    try:
        result = ctypes.windll.shcore.SetProcessDpiAwareness(_PROCESS_PER_MONITOR_DPI_AWARE)
        return bool(result == 0)
    except OSError:
        return False
