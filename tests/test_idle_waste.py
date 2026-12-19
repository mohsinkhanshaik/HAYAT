"""Idle work nobody can see is cut (2026-12-19): the window's polls slow down while it is minimised or hidden.

Measured on a real start of the owner's installation, idle: with the window shown the face's painting was most of
HAYAT's CPU (17-53% of a core, against 10% with the face switched off); minimised, a new polling thread started every
2-3 s (191 threads in 90 s) for panels nobody could see. The face side is tested in test_avatar.py."""
from types import SimpleNamespace

import tkinter as tk

from app.gui import HayatGUI


def window(state):
    def read():
        if isinstance(state[0], Exception):
            raise state[0]
        return state[0]
    return SimpleNamespace(root=SimpleNamespace(state=read), _next_health_check=100.0, _next_sensor_poll=100.0,
                           _next_slow_poll=100.0, POLLS_SHOWN=HayatGUI.POLLS_SHOWN, POLLS_HIDDEN=HayatGUI.POLLS_HIDDEN)


def test_polls_slow_down_while_minimised_and_read_at_once_on_restore():
    state = ["normal"]
    gui = window(state)
    assert HayatGUI._poll_intervals(gui) == (5.0, 2.0, 20.0) and gui._next_health_check == 100.0
    state[0] = "iconic"
    assert HayatGUI._poll_intervals(gui) == (15.0, 10.0, 60.0) and gui._polls_hidden
    state[0] = "withdrawn"
    assert HayatGUI._poll_intervals(gui) == (15.0, 10.0, 60.0)
    state[0] = "zoomed"  # restored, maximised: everything is read on this tick
    assert HayatGUI._poll_intervals(gui) == (5.0, 2.0, 20.0)
    assert (gui._next_health_check, gui._next_sensor_poll, gui._next_slow_poll) == (0.0, 0.0, 0.0)
    gui._next_health_check = 50.0
    HayatGUI._poll_intervals(gui)
    assert gui._next_health_check == 50.0  # only the restore itself resets them


def test_an_unreadable_window_state_keeps_the_normal_polls():
    gui = window([tk.TclError("application has been destroyed")])
    assert HayatGUI._poll_intervals(gui) == HayatGUI.POLLS_SHOWN
