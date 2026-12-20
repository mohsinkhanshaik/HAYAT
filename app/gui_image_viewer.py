"""HAYAT's own viewer for the pictures in a conversation (2026-12-19).

A picture in the chat used to open in the Windows viewer, one at a time, with no way back to the others. Here it
opens over HAYAT at the size of the window, and Previous / Next (or the arrow keys) step through every picture this
conversation has shown, in the order they appeared. Fit or actual size (F or Space), Open in Photos (the system
viewer), Show in folder, and Close (Escape). Each picture is read through ``app.image_preview.thumbnail`` and keeps
its limits: a picture that is missing, too large or not an image says so in place, and the others still open.
"""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Any

#: The largest picture shown at actual size, per side; bigger ones are shown at this size and say so.
ACTUAL_MAX = 4096


class ImageViewer(tk.Toplevel):
    def __init__(self, gui: Any, paths: list[Path], index: int = 0) -> None:
        super().__init__(gui.root)
        self.withdraw()
        self.gui, self.p = gui, type(gui)
        p = self.p
        self.paths: list[Path] = []
        self.index = 0
        self.fit = True
        self._photo: Any = None
        self._resize_job: str | None = None
        self.title("HAYAT · Pictures")
        self.configure(bg=p.BLACK)
        self.minsize(520, 380)
        top = tk.Frame(self, bg=p.BLACK)
        top.pack(fill="x", padx=12, pady=(10, 6))
        self.caption = tk.Label(top, bg=p.BLACK, fg=p.WHITE, anchor="w", font=("Segoe UI Semibold", 11))
        self.caption.pack(side="left", fill="x", expand=True)
        self.position = tk.Label(top, bg=p.BLACK, fg=p.MUTED, font=("Segoe UI", 9))
        self.position.pack(side="right")
        holder = tk.Frame(self, bg=p.PANEL)
        holder.pack(fill="both", expand=True, padx=12)
        self.canvas = tk.Canvas(holder, bg=p.PANEL, highlightthickness=0)
        across = ttk.Scrollbar(holder, orient="horizontal", command=self.canvas.xview)
        down = ttk.Scrollbar(holder, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=across.set, yscrollcommand=down.set)
        down.pack(side="right", fill="y")
        across.pack(side="bottom", fill="x")
        self.canvas.pack(fill="both", expand=True)
        self.detail = tk.Label(self, bg=p.BLACK, fg=p.MUTED, anchor="w", font=("Segoe UI", 9))
        self.detail.pack(fill="x", padx=12, pady=(6, 0))
        actions = tk.Frame(self, bg=p.BLACK)
        actions.pack(fill="x", padx=12, pady=10)
        self.buttons: dict[str, ttk.Button] = {}
        # Icons only where they mean something (app/gui_icons.py): none on Previous, Next or the size switch.
        for key, text, command, icon in (("previous", "‹ Previous", self.previous, ""),
                                         ("next", "Next ›", self.next, ""),
                                         ("size", "Actual size", self.toggle_size, ""),
                                         ("open", "Open in Photos", self.open_system, "gallery"),
                                         ("folder", "Show in folder", self.show_folder, "file"),
                                         ("close", "Close", self.destroy, "stop")):
            button = ttk.Button(actions, text=text, style="Compact.Hayat.TButton", command=command)
            if icon:
                button._hayat_icon = icon
            button.pack(side="right" if key == "close" else "left", padx=(0, 6))
            self.buttons[key] = button
        for sequence, handler in (("<Left>", self.previous), ("<Right>", self.next), ("<Escape>", self.destroy),
                                  ("<space>", self.toggle_size), ("f", self.toggle_size), ("F", self.toggle_size)):
            self.bind(sequence, lambda _event, act=handler: (act(), "break")[1])
        self.canvas.bind("<Configure>", self._resized)
        from app.gui_icons import apply_icons
        apply_icons(self, p)
        from app.gui_windows import place_over
        width, height = gui.root.winfo_width(), gui.root.winfo_height()
        place_over(self, gui.root, (max(640, min(1180, width - 80)), max(480, min(820, height - 80))))
        self.show_pictures(paths, index)
        self.deiconify()
        self.focus_set()

    # ------------------------------------------------------------------ pictures
    def show_pictures(self, paths: list[Path], index: int) -> None:
        """Show the conversation's pictures, starting at ``index`` (the one clicked)."""
        self.paths = [Path(path) for path in paths] or []
        self.index = max(0, min(index, len(self.paths) - 1)) if self.paths else 0
        self.fit = True
        self._render()

    def previous(self) -> None:
        if len(self.paths) > 1:
            self.index = (self.index - 1) % len(self.paths)
            self._render()

    def next(self) -> None:
        if len(self.paths) > 1:
            self.index = (self.index + 1) % len(self.paths)
            self._render()

    def toggle_size(self) -> None:
        self.fit = not self.fit
        self._render()

    def current(self) -> Path | None:
        return self.paths[self.index] if self.paths else None

    def open_system(self) -> None:
        path = self.current()
        if path is not None:
            self.gui._open_file(path)

    def show_folder(self) -> None:
        path = self.current()
        if path is not None:
            self.gui._open_file(path.parent)

    # ------------------------------------------------------------------ drawing
    def _resized(self, _event: Any = None) -> None:
        if not self.fit:
            return
        if self._resize_job is not None:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(120, self._render)

    def _render(self) -> None:
        self._resize_job = None
        path = self.current()
        many = len(self.paths) > 1
        for key in ("previous", "next"):
            self.buttons[key].state(["!disabled"] if many else ["disabled"])
        self.buttons["size"].configure(text="Actual size" if self.fit else "Fit to window")
        self.canvas.delete("all")
        self._photo = None
        if path is None:
            self.caption.configure(text="No pictures in this conversation yet")
            self.position.configure(text="")
            self.detail.configure(text="")
            return
        self.caption.configure(text=path.name)
        self.position.configure(text=f"{self.index + 1} of {len(self.paths)}")
        width, height = max(1, self.canvas.winfo_width()), max(1, self.canvas.winfo_height())
        if width < 50 or height < 50:
            width, height = 1000, 680  # not laid out yet: a first guess, corrected by the next <Configure>
        try:
            from PIL import Image, ImageTk

            from app.image_preview import thumbnail

            box = (width - 8, height - 8) if self.fit else (ACTUAL_MAX, ACTUAL_MAX)
            image, (full_width, full_height), size = thumbnail(path, box)
            if not self.fit and image.size != (full_width, full_height) and max(full_width, full_height) <= ACTUAL_MAX:
                image = image.resize((full_width, full_height), Image.Resampling.LANCZOS)
            self._photo = ImageTk.PhotoImage(image, master=self.canvas)
        except Exception as exc:
            reason = ("the file is no longer there" if isinstance(exc, FileNotFoundError) else
                      str(exc) if str(exc) else type(exc).__name__)
            self.canvas.create_text(width // 2, height // 2, text=f"This picture can't be shown: {reason}",
                                    fill=self.p.MUTED, width=max(200, width - 60))
            self.canvas.configure(scrollregion=(0, 0, width, height))
            self.detail.configure(text=str(path))
            return
        shown_width, shown_height = self._photo.width(), self._photo.height()
        x, y = max(shown_width, width) // 2, max(shown_height, height) // 2
        self.canvas.create_image(x, y, image=self._photo, anchor="center")
        self.canvas.configure(scrollregion=(0, 0, max(shown_width, width), max(shown_height, height)))
        scale = round(100 * shown_width / full_width) if full_width else 100
        capped = "" if self.fit or max(full_width, full_height) <= ACTUAL_MAX else f", shown at most {ACTUAL_MAX} px a side"
        self.detail.configure(text=f"{full_width} × {full_height} px · {size // 1024:,} KB · shown at {scale} %{capped} · {path}")


def open_viewer(gui: Any, paths: list[Path], clicked: Path) -> ImageViewer:
    """Open (or bring back) the conversation's viewer at the picture clicked."""
    paths = [Path(path) for path in paths]
    clicked = Path(clicked)
    index = next((number for number, path in enumerate(paths) if path == clicked), None)
    if index is None:
        paths, index = paths + [clicked], len(paths)
    viewer = getattr(gui, "_image_viewer", None)
    if viewer is not None:
        try:
            if viewer.winfo_exists():
                viewer.show_pictures(paths, index)
                viewer.deiconify()
                viewer.lift()
                viewer.focus_set()
                return viewer
        except tk.TclError:
            pass
    gui._image_viewer = ImageViewer(gui, paths, index)
    return gui._image_viewer
