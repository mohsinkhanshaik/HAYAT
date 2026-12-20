"""Window titles are read without sending the window a message (2026-12-20).

In the v1.5.0 public build's full run, get_agent_state, metacognition_status and sensory_fusion_status waited past
20 s in the local-read tool run, while alone they answered in under a second. All three ask DisplayManager for the
active window, which read its title with GetWindowText. For a window of this process, GetWindowText sends WM_GETTEXT
and waits for the window's own thread to answer, and that thread was the main one, sitting in join() waiting for the
very worker doing the read. Any test window in front was enough; in HAYAT, the same read from a worker thread waited
on a busy GUI thread. Each test here reads from a worker while the main thread waits without pumping messages, as
tests/test_local_tools_run.py's does.
"""
from __future__ import annotations

import threading

import pytest

pytestmark = pytest.mark.skipif(__import__("os").name != "nt", reason="Windows window titles")


def _from_worker(call, seconds: float = 3.0):
    box = {}

    def work():
        box["value"] = call()

    worker = threading.Thread(target=work, name="title-read", daemon=True)
    worker.start()
    worker.join(seconds)
    return worker.is_alive(), box.get("value")


class _InFront:
    """user32 with one window reported in front, everything else real."""

    def __init__(self, user32, handle: int) -> None:
        self._user32, self._handle = user32, handle

    def GetForegroundWindow(self) -> int:  # noqa: N802 - the Win32 name
        return self._handle

    def __getattr__(self, name: str):
        return getattr(self._user32, name)


@pytest.fixture
def own_window(shared_tk):
    import tkinter as tk

    window = tk.Toplevel(shared_tk)
    window.title("HAYAT title probe")
    window.geometry("220x80+40+40")
    window.update()
    try:
        yield int(window.wm_frame(), 16)
    finally:
        window.destroy()


def test_a_window_of_this_process_is_read_from_a_worker_while_its_thread_waits(own_window):
    from app.windows.top_windows import top_level_windows, window_title

    waiting, title = _from_worker(lambda: window_title(own_window))
    assert not waiting, "the title read waited for the window's thread"
    assert title == "HAYAT title probe"

    waiting, listed = _from_worker(top_level_windows)
    assert not waiting, "listing the windows waited for this process's window"
    assert (own_window, "HAYAT title probe") in [(handle, title) for handle, title, _pid in listed]


def test_the_active_window_answers_with_hayats_own_window_in_front(own_window):
    from app.perception.displays import DisplayManager

    displays = DisplayManager()
    displays.user32 = _InFront(displays.user32, own_window)
    waiting, active = _from_worker(displays.active_window)
    assert not waiting, "DisplayManager.active_window waited for HAYAT's own window"
    assert active["available"] and active["handle"] == own_window and active["title"] == "HAYAT title probe"

    waiting, status = _from_worker(displays.status)
    assert not waiting and status["active_window"]["title"] == "HAYAT title probe"


def test_the_screen_context_leaves_hayats_own_window_to_its_gui_thread(own_window, monkeypatch):
    import win32gui

    from app.tools.vision import VisionTools

    monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: own_window)
    waiting, context = _from_worker(VisionTools._windows_context)
    assert not waiting, "UI Automation was asked about HAYAT's own window from a worker thread"
    assert context["hayat_window"] is True and context["title"] == "HAYAT title probe"
    assert context["controls"] == []


def test_another_processs_window_keeps_its_title():
    import ctypes

    from app.windows.top_windows import window_title

    shell = ctypes.windll.user32.GetShellWindow()  # Explorer's desktop window, "Program Manager"
    if not shell:
        pytest.skip("no shell window in this session")
    assert window_title(shell) == "Program Manager"
