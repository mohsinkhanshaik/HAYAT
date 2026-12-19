"""The visible top-level windows, listed through Win32.

UI Automation asked to list every window from a worker thread also asks this process's own windows, which only the
GUI thread can answer: while it is busy, the list came back empty after 20-50 s, and "open the calculator and work out
1234 times 5678" failed with "No open window matches 'calculator'" with Calculator open in front (live, 2026-12-16).
Listed here, a window is opened through UI Automation only once it has been chosen. No pywinauto import: this module
may be imported before the GUI thread declares its COM apartment (app/windows/com_apartment.py).
"""
from __future__ import annotations

from typing import Any


def top_level_windows() -> list[tuple[int, str, int]]:
    """(handle, title, process id) of the visible top-level windows with a title, front to back."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[tuple[int, str, int]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle: Any, _parameter: Any) -> bool:
        if user32.IsWindowVisible(handle):
            length = user32.GetWindowTextLengthW(handle)
            if length:
                title = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(handle, title, length + 1)
                owner = wintypes.DWORD()
                user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
                found.append((int(handle), title.value, int(owner.value)))
        return True

    user32.EnumWindows(visit, 0)
    return found


def window_enabled(handle: int) -> bool:
    import ctypes

    return bool(ctypes.windll.user32.IsWindowEnabled(handle))
