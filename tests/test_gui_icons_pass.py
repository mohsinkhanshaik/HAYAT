"""The whole-window icon pass skips buttons that already show the right icon, and never leaves one stale."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk


class Palette:
    BLACK, ALERT, OLIVE_SOFT, HOLO, GOLD_SOFT, ROYAL_SOFT = "#000000", "#ff4444", "#88aa44", "#44ddee", "#ddbb55", "#5577ee"


def test_unchanged_buttons_are_left_alone_and_changes_are_reapplied(shared_tk, monkeypatch):
    from app import gui_icons

    top = tk.Toplevel(shared_tk)
    try:
        button = ttk.Button(top, text="Help")
        button.pack()
        made = []
        real = gui_icons.icon_image
        monkeypatch.setattr(gui_icons, "icon_image", lambda item, kind, colour, *a: made.append((kind, colour)) or real(item, kind, colour, *a))
        gui_icons.apply_icons(top, Palette)
        assert made == [("help", Palette.ROYAL_SOFT)] and str(button.cget("image"))
        gui_icons.apply_icons(top, Palette)
        assert len(made) == 1                                    # nothing changed: not configured again

        class Night(Palette):
            ROYAL_SOFT = "#7799ff"

        gui_icons.apply_icons(top, Night)                        # a theme switch recolours it
        assert made[-1] == ("help", Night.ROYAL_SOFT)
        button.configure(text="Search the web")                  # new words, maybe a new icon
        gui_icons.apply_icons(top, Night)
        assert made[-1][0] == gui_icons.icon_kind("Search the web", fallback="")
        count = len(made)
        button.configure(image="")                               # something else took the icon away
        gui_icons.apply_icons(top, Night)
        assert len(made) == count + 1 and str(button.cget("image"))
    finally:
        top.destroy()
