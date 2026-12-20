"""The visible top-level windows, listed through Win32.

UI Automation asked to list every window from a worker thread also asks this process's own windows, which only the
GUI thread can answer: while it is busy, the list came back empty after 20-50 s, and "open the calculator and work out
1234 times 5678" failed with "No open window matches 'calculator'" with Calculator open in front (live, 2026-12-16).
Listed here, a window is opened through UI Automation only once it has been chosen. No pywinauto import: this module
may be imported before the GUI thread declares its COM apartment (app/windows/com_apartment.py).
"""
from __future__ import annotations

from typing import Any

#: The longest title read. Longer ones (a browser tab's) are cut, which no caller here minds: they match on words.
TITLE_CHARACTERS = 512


def window_title(handle: int) -> str:
    """A window's title, read without sending the window a message.

    GetWindowText and GetWindowTextLength send WM_GETTEXT / WM_GETTEXTLENGTH when the window belongs to this process,
    and the message waits until the window's own thread answers it. Asked from a worker thread while the GUI thread
    is busy, or while the thread that owns the window waits for that worker, the read waits as long (2026-12-20: in a
    full test run, get_agent_state, metacognition_status and sensory_fusion_status waited past 20 s whenever a test's
    own window was in front, because the main thread sat in join() waiting for the very worker that was reading it).
    InternalGetWindowText returns the title Windows keeps for the window, which is what GetWindowText returns for
    another process's window, and never sends a message. Should it ever be missing (Microsoft documents it as not
    for general use), another process's window is still read the usual way and this process's own is left untitled.
    """
    import ctypes
    import os
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    buffer = ctypes.create_unicode_buffer(TITLE_CHARACTERS)
    try:
        length = user32.InternalGetWindowText(handle, buffer, TITLE_CHARACTERS)
    except AttributeError:
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if int(owner.value) == os.getpid():
            return ""
        length = user32.GetWindowTextW(handle, buffer, TITLE_CHARACTERS)
    return buffer.value[:length] if length > 0 else ""


def top_level_windows() -> list[tuple[int, str, int]]:
    """(handle, title, process id) of the visible top-level windows with a title, front to back."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[tuple[int, str, int]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle: Any, _parameter: Any) -> bool:
        if user32.IsWindowVisible(handle):
            title = window_title(handle)
            if title:
                owner = wintypes.DWORD()
                user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
                found.append((int(handle), title, int(owner.value)))
        return True

    user32.EnumWindows(visit, 0)
    return found


def window_enabled(handle: int) -> bool:
    import ctypes

    return bool(ctypes.windll.user32.IsWindowEnabled(handle))
