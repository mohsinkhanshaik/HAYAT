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


def ours_in_front() -> bool:
    """Whether one of HAYAT's own windows is the active one, as it is whenever the owner has just typed into it."""
    import ctypes
    import os
    from ctypes import wintypes

    owner = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(ctypes.windll.user32.GetForegroundWindow(), ctypes.byref(owner))
    return int(owner.value) == os.getpid()


def behind_ours(smallest: tuple[int, int] = (240, 120)) -> tuple[int, str] | None:
    """(handle, title) of the frontmost window that is not HAYAT's: what the owner was looking at before turning to HAYAT.

    Passed over: minimised windows, Store apps that are asleep and windows of another virtual desktop (Windows calls them
    visible but keeps them "cloaked"), overlays that let clicks through, and tool windows."""
    import ctypes
    import os
    from ctypes import wintypes

    user32, dwmapi = ctypes.windll.user32, ctypes.windll.dwmapi
    for handle, title, owner in top_level_windows():
        if owner == os.getpid() or title.startswith("HAYAT") or title in {"Program Manager", "Task Switching"} or user32.IsIconic(handle):
            continue
        cloaked, frame = wintypes.DWORD(), wintypes.RECT()
        if dwmapi.DwmGetWindowAttribute(wintypes.HWND(handle), 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0 and cloaked.value:
            continue
        if user32.GetWindowLongW(handle, -20) & (0x20 | 0x80 | 0x08000000):      # lets clicks through, a tool window, or never active
            continue
        user32.GetWindowRect(handle, ctypes.byref(frame))
        if frame.right - frame.left >= smallest[0] and frame.bottom - frame.top >= smallest[1]:
            return handle, title
    return None


def window_picture(handle: int) -> Any:
    """A window as it looks, as an RGB picture, also when other windows cover it; None when it won't show itself."""
    seen = window_look(handle)
    return None if seen is None else seen[0]


def window_look(handle: int) -> tuple[Any, tuple[float, float, float]] | None:
    """A window's picture and where it lies: (left, top, scale), so that a point (x, y) of the picture is at (left + x / scale,
    top + y / scale) on the screen, counted in the screen's own pixels.

    Copied from its device context (Pillow's ImageGrab.grab(window=...)), Chrome and every app built on it came out black
    (2026-12-22), so the window is asked to draw itself, contents drawn by the graphics card included (PrintWindow with
    PW_RENDERFULLCONTENT, Windows 8.1 and later). A program that has stopped answering is not asked: the call would wait for it."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    window = wintypes.HWND(handle)
    if user32.IsHungAppWindow(window):
        return None
    aware = getattr(user32, "SetThreadDpiAwarenessContext", None)              # sizes in real pixels, also where this program is not told them
    if aware is None:
        return _drawn(window)
    aware.restype, aware.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
    before = aware(ctypes.c_void_p(-4))                                       # per monitor, version 2
    try:
        return _drawn(window)
    finally:
        aware(before)


def _drawn(window: Any) -> tuple[Any, tuple[float, float, float]] | None:
    import ctypes
    from ctypes import wintypes

    from PIL import Image

    user32, gdi32, dwmapi = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.dwmapi
    whole, seen, across, down = wintypes.RECT(), wintypes.RECT(), wintypes.UINT(), wintypes.UINT()
    if not user32.GetWindowRect(window, ctypes.byref(whole)):
        return None
    # A program that does not know about large displays draws itself small and Windows enlarges it: its own picture is the small one.
    scale = 1.0
    try:
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        if ctypes.windll.shcore.GetDpiForMonitor(wintypes.HMONITOR(user32.MonitorFromWindow(window, 2)), 0, ctypes.byref(across), ctypes.byref(down)) == 0 and across.value:
            scale = (user32.GetDpiForWindow(window) or across.value) / across.value
    except (AttributeError, OSError):
        scale = 1.0                                                           # before Windows 10
    wide, high = round((whole.right - whole.left) * scale), round((whole.bottom - whole.top) * scale)
    if wide <= 0 or high <= 0 or wide * high > 60_000_000:
        return None
    for function, answer, arguments in ((user32.GetWindowDC, wintypes.HDC, [wintypes.HWND]), (user32.ReleaseDC, ctypes.c_int, [wintypes.HWND, wintypes.HDC]), (user32.PrintWindow, wintypes.BOOL, [wintypes.HWND, wintypes.HDC, wintypes.UINT]),
                                        (gdi32.CreateCompatibleDC, wintypes.HDC, [wintypes.HDC]), (gdi32.CreateCompatibleBitmap, wintypes.HBITMAP, [wintypes.HDC, ctypes.c_int, ctypes.c_int]), (gdi32.SelectObject, wintypes.HGDIOBJ, [wintypes.HDC, wintypes.HGDIOBJ]),
                                        (gdi32.DeleteObject, wintypes.BOOL, [wintypes.HGDIOBJ]), (gdi32.DeleteDC, wintypes.BOOL, [wintypes.HDC]),
                                        (gdi32.GetDIBits, ctypes.c_int, [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT])):
        function.restype, function.argtypes = answer, arguments
    source = user32.GetWindowDC(window)
    memory = gdi32.CreateCompatibleDC(source)
    bitmap = gdi32.CreateCompatibleBitmap(source, wide, high)
    before = gdi32.SelectObject(memory, bitmap)
    try:
        if not user32.PrintWindow(window, memory, 2):
            return None
        gdi32.SelectObject(memory, before)                                    # a bitmap in use by a device context cannot be read
        header = (ctypes.c_uint32 * 10)(40, wide, ctypes.c_uint32(-high).value, 1 | 32 << 16, 0, 0, 0, 0, 0, 0)      # BITMAPINFOHEADER: 32 bits, top row first
        pixels = ctypes.create_string_buffer(wide * high * 4)
        if gdi32.GetDIBits(memory, bitmap, 0, high, pixels, header, 0) != high:
            return None
        picture = Image.frombuffer("RGB", (wide, high), pixels, "raw", "BGRX", 0, 1).copy()
    finally:
        gdi32.SelectObject(memory, before)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(window, source)
    # Without the invisible edges by which a window is dragged (they come out black).
    place = (float(whole.left), float(whole.top), scale)
    if dwmapi.DwmGetWindowAttribute(window, 9, ctypes.byref(seen), ctypes.sizeof(seen)) == 0:
        left, top = max(0, round((seen.left - whole.left) * scale)), max(0, round((seen.top - whole.top) * scale))
        right, bottom = min(wide, round((seen.right - whole.left) * scale)), min(high, round((seen.bottom - whole.top) * scale))
        if right - left > wide / 2 and bottom - top > high / 2:
            picture = picture.crop((left, top, right, bottom))
            place = (whole.left + left / scale, whole.top + top / scale, scale)
    return None if max(most - least for least, most in picture.getextrema()) < 8 else (picture, place)


def window_enabled(handle: int) -> bool:
    import ctypes

    return bool(ctypes.windll.user32.IsWindowEnabled(handle))
