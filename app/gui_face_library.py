"""HAYAT's expression library: every face in her reference sheet's categories, tried live on her real face.

Left: her live face (the same animation everyone sees, app/gui_face.py), how strongly to show an entry, and the
switches for each autonomous behaviour. Right: the library by category (app/avatar/library.py), each entry with a
still rendered from the built face, searchable. Clicking an expression holds it until "Back to automatic"; clicking a
gesture plays it once. Every view of her face follows the same choice (app/avatar/director.py).

The faces are displays chosen by the owner or by what HAYAT is doing and saying, not evidence of feelings.
"""
from __future__ import annotations

import logging
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk
from typing import Any

from app.logging import log_swallowed
from app import concurrency

_log = logging.getLogger(__name__)
THUMB = (112, 128)


class FaceLibraryWindow(tk.Toplevel):
    def __init__(self, gui: Any, director=None) -> None:
        super().__init__(gui.root)
        self.withdraw()
        from app.avatar.director import DIRECTOR

        self.gui, self.palette, self.director = gui, type(gui), director or DIRECTOR
        self.title("HAYAT · expression library")
        self.configure(bg=gui.BLACK)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _event: (self.close(), "break")[1])
        self.thumbs: "queue.Queue[tuple[str, Any]]" = queue.Queue()
        self.images: dict[str, Any] = {}
        self.tiles: dict[str, tk.Button] = {}
        self.sections: dict[str, tuple[tk.Frame, tk.Frame]] = {}
        self._closed = threading.Event()
        self._build()
        try:
            from app.gui_icons import apply_icons
            from app.gui_windows import place_over

            apply_icons(self, self.palette)
            place_over(self, gui.root, (1180, 780))
        except Exception:
            log_swallowed(_log, "placing the expression library")
        self.deiconify()
        self.lift()
        self._start_thumbnails()
        self.after(120, self._poll)

    # ------------------------------------------------------------------ layout

    def _build(self) -> None:
        from app.avatar.director import BEHAVIOURS
        from app.avatar.library import CATEGORIES, PRESETS
        from app.gui_face import FaceView
        from app.gui_panels import ScrollableColumn

        p = self.palette
        top = tk.Frame(self, bg=p.BLACK, padx=12, pady=8)
        top.pack(fill="x")
        tk.Label(top, text="Expression library", bg=p.BLACK, fg=p.WHITE, font=("Segoe UI Semibold", 15)).pack(side="left")
        self.search = tk.StringVar(self)
        entry = ttk.Entry(top, textvariable=self.search, width=28)
        entry.pack(side="left", padx=(16, 6))
        entry.bind("<Return>", lambda _event: self._apply_first())
        self.search.trace_add("write", lambda *_args: self._filter())
        tk.Label(top, text="Search (try: smile, tongue, sleepy)", bg=p.BLACK, fg=p.MUTED, font=("Segoe UI", 9)).pack(side="left")
        ttk.Button(top, text="Back to automatic", style="Hayat.TButton", command=self.automatic).pack(side="right")

        body = tk.Frame(self, bg=p.BLACK)
        body.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        left = tk.Frame(body, bg=p.PANEL, padx=10, pady=10)
        left.pack(side="left", fill="y")
        self.view = FaceView(left, p, self.gui, size=(400, 440), face_share=0.5)
        self.view.pack()
        self.status = tk.Label(left, text="Automatic: her mood, what she is saying, and idle life", bg=p.PANEL,
                               fg=p.GOLD_SOFT, font=("Segoe UI", 9), anchor="w", wraplength=400, justify="left")
        self.status.pack(fill="x", pady=(6, 2))
        row = tk.Frame(left, bg=p.PANEL)
        row.pack(fill="x", pady=(2, 6))
        tk.Label(row, text="Strength", bg=p.PANEL, fg=p.WHITE, font=("Segoe UI", 9)).pack(side="left")
        self.intensity = tk.DoubleVar(self, value=100.0)
        ttk.Scale(row, from_=20, to=150, variable=self.intensity, orient="horizontal").pack(side="left", fill="x",
                                                                                        expand=True, padx=8)
        self.intensity_label = tk.Label(row, text="100%", bg=p.PANEL, fg=p.MUTED, font=("Segoe UI", 9), width=5)
        self.intensity_label.pack(side="left")
        self.intensity.trace_add("write", lambda *_args: self._intensity_changed())
        tk.Label(left, text="Her own behaviour", bg=p.PANEL, fg=p.WHITE, font=("Segoe UI Semibold", 10),
                 anchor="w").pack(fill="x", pady=(4, 2))
        self.switches: dict[str, tk.BooleanVar] = {}
        for key, label in BEHAVIOURS.items():
            var = tk.BooleanVar(self, value=bool(self.director.settings.get(key, True)))
            ttk.Checkbutton(left, text=label, variable=var,
                            command=lambda key=key, var=var: self.director.set(key, var.get())).pack(anchor="w")
            self.switches[key] = var
        smooth = tk.Frame(left, bg=p.PANEL)
        smooth.pack(fill="x", pady=(6, 0))
        tk.Label(smooth, text="Smoothness", bg=p.PANEL, fg=p.WHITE, font=("Segoe UI", 9)).pack(side="left")
        self.fps = tk.IntVar(self, value=int(self.director.settings.get("fps", 30)))
        for value in (30, 60):
            ttk.Radiobutton(smooth, text=f"{value} fps", value=value, variable=self.fps,
                            command=lambda: self.director.set("fps", self.fps.get())).pack(side="left", padx=4)

        rail = ScrollableColumn(body, p, width=720)
        rail.pack(side="left", fill="both", expand=True, padx=(10, 0))
        self.rail = rail
        for category in CATEGORIES:
            frame = tk.Frame(rail.body, bg=p.PANEL, padx=8, pady=6)
            frame.pack(fill="x", pady=(0, 8))
            tk.Label(frame, text=category, bg=p.PANEL, fg=p.WHITE, font=("Segoe UI Semibold", 11), anchor="w").pack(fill="x")
            grid = tk.Frame(frame, bg=p.PANEL)
            grid.pack(fill="x", pady=(4, 0))
            self.sections[category] = (frame, grid)
            presets = [preset for preset in PRESETS if preset.category == category]
            for i, preset in enumerate(presets):
                text = preset.name + (" ▶" if preset.kind == "gesture" else "")
                tile = tk.Button(grid, text=text, compound="top", width=13, wraplength=110, bg=p.PANEL_2, fg=p.WHITE,
                                 activebackground=p.ROYAL, activeforeground=p.WHITE, relief="flat", bd=0, padx=2, pady=2,
                                 font=("Segoe UI", 8), cursor="hand2",
                                 command=lambda name=preset.name: self.express(name))
                tile.grid(row=i // 6, column=i % 6, padx=3, pady=3, sticky="n")
                tile._library_index = i
                self.tiles[preset.name] = tile

    # ------------------------------------------------------------------ actions

    def express(self, name: str) -> str:
        amount = max(0.2, min(1.5, float(self.intensity.get()) / 100.0))
        how = self.director.express(name, amount)
        self.status.configure(text=(f"Holding: {name} at {amount:.0%}. Back to automatic lets her own face return."
                                    if how == "held" else f"Played once: {name} at {amount:.0%}."))
        self._held_name = name if how == "held" else getattr(self, "_held_name", None)
        return how

    def automatic(self) -> None:
        self.director.release()
        self._held_name = None
        self.status.configure(text="Automatic: her mood, what she is saying, and idle life")

    def _intensity_changed(self) -> None:
        value = float(self.intensity.get())
        self.intensity_label.configure(text=f"{value:.0f}%")
        held = getattr(self, "_held_name", None)
        if held:
            self.director.hold(held, max(0.2, min(1.5, value / 100.0)))

    def _apply_first(self) -> None:
        from app.avatar.library import find

        found = find(self.search.get())
        if found:
            self.express(found[0].name)

    def _filter(self) -> None:
        from app.avatar.library import PRESETS, find

        shown = {preset.name for preset in find(self.search.get())}
        for category, (frame, grid) in self.sections.items():
            names = [preset.name for preset in PRESETS if preset.category == category]
            visible = [name for name in names if name in shown]
            for name in names:
                self.tiles[name].grid_remove()
            for i, name in enumerate(visible):
                self.tiles[name].grid(row=i // 6, column=i % 6)
            if visible and not frame.winfo_manager():
                frame.pack(fill="x", pady=(0, 8))
            elif not visible:
                frame.pack_forget()
        if not self.search.get().strip():                       # restore the category order
            for frame, _grid in self.sections.values():
                frame.pack_forget()
                frame.pack(fill="x", pady=(0, 8))

    # ------------------------------------------------------------------ stills of every entry

    def _start_thumbnails(self) -> None:
        if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("HAYAT_FACE_IN_TESTS") != "1":
            return
        concurrency.thread(target=self._render_thumbnails, name="ai-face-thumbs", daemon=True, context=concurrency.FRESH).start()

    def _render_thumbnails(self) -> None:
        try:
            from app.avatar.asset import FaceAsset, available
            from app.avatar.library import PRESETS
            from app.avatar.preview import preview_pose
            from app.avatar.renderer import FaceRenderer, face_crop

            if not available():
                return
            face = FaceAsset.load()
            renderer = FaceRenderer(face, THUMB, crop=face_crop(face, THUMB, 0.62))
            try:
                for preset in PRESETS:
                    if self._closed.is_set():
                        break
                    self.thumbs.put((preset.name, renderer.frame(preview_pose(face.channel_names, preset)).copy()))
            finally:
                renderer.close()
        except Exception:
            log_swallowed(_log, "drawing the expression library's stills", level=logging.WARNING)

    def _poll(self) -> None:
        if self._closed.is_set():
            return
        try:
            from PIL import ImageTk

            for _ in range(24):
                name, image = self.thumbs.get_nowait()
                photo = ImageTk.PhotoImage(image, master=self)
                self.images[name] = photo
                tile = self.tiles.get(name)
                if tile is not None:
                    tile.configure(image=photo, width=THUMB[0] + 4)
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self.after(60, self._poll)

    def close(self) -> None:
        self._closed.set()
        self.view.close()
        self.destroy()
