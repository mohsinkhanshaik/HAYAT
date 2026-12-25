"""Studios → Portfolio & net worth → How much could it move?: today's holdings over their own daily prices.

Top: how far the portfolio stood under its highest point, day by day (0 at the top is "at the high"). Middle: each
holding's share of the value beside its share of the ups and downs. Below: the reading in words. Every point is a day in
the record (app/portfolio_risk.py); the readout says the day and the figure under the pointer.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any

from app.gui_fonts import DISPLAY
from app.gui_output import DisplayVar
from app.portfolio import usd
from app.portfolio_risk import report_lines


class RiskWindow(tk.Toplevel):
    def __init__(self, owner: Any, value: dict[str, Any]) -> None:
        super().__init__(owner)
        self.withdraw()
        p = self.p = owner.p
        self.title("HAYAT · How much could it move?")
        self.configure(bg=p.BLACK)
        self.minsize(720, 520)
        self.bind("<Escape>", lambda _event: self.destroy())
        head = tk.Frame(self, bg=p.BLACK)
        head.pack(fill="x", padx=16, pady=(12, 4))
        tk.Label(head, text="How much could it move?", bg=p.BLACK, fg=p.WHITE, font=(DISPLAY, 15), anchor="w").pack(side="left")
        ttk.Button(head, text="Close", style="Hayat.TButton", command=self.destroy).pack(side="right")
        self.falls = tk.Canvas(self, bg=p.PANEL_2, highlightthickness=0, height=170)
        self.falls.pack(fill="x", padx=16)
        self.shares = tk.Canvas(self, bg=p.PANEL_2, highlightthickness=0, height=130)
        self.shares.pack(fill="x", padx=16, pady=(8, 0))
        self.readout = DisplayVar(self, "")
        tk.Label(self, textvariable=self.readout, bg=p.BLACK, fg=p.HOLO, font=("Segoe UI", 9), anchor="w").pack(fill="x", padx=16, pady=(4, 0))
        from app.gui_theme import DarkScrolledText
        self.words = DarkScrolledText(self, wrap="word", bg=p.PANEL, fg=p.WHITE, font=("Segoe UI", 10), padx=12, pady=8, relief="flat", height=10)
        self.words.pack(fill="both", expand=True, padx=16, pady=(4, 14))
        for canvas in (self.falls, self.shares):
            canvas.bind("<Configure>", lambda _event: self.draw())
        self.falls.bind("<Motion>", self._over_day)
        self.falls.bind("<Leave>", lambda _event: self.readout.set(self._hint()))
        from app.gui_icons import apply_icons
        from app.gui_windows import place_over
        apply_icons(self, p)
        place_over(self, owner, (900, 700))
        self.deiconify()
        self.show(value)

    def show(self, value: dict[str, Any]) -> None:
        self.value = value
        self.words.configure(state="normal")
        self.words.delete("1.0", "end")
        self.words.insert("1.0", "\n".join(line.replace("**", "").replace("- ", "• ", 1) if line.startswith("- ") else line for line in report_lines(value)))
        self.words.configure(state="disabled")
        self.readout.set(self._hint())
        self.draw()

    def _hint(self) -> str:
        return "Point at the curve to read a day." if self.value.get("ready") else ""

    def draw(self) -> None:
        self._draw_falls()
        self._draw_shares()

    def _empty(self, canvas: tk.Canvas, title: str) -> tuple[int, int]:
        canvas.delete("all")
        width, height = max(300, canvas.winfo_width()), max(100, canvas.winfo_height())
        canvas.create_text(12, 8, text=title, anchor="nw", fill=self.p.WHITE, font=("Segoe UI Semibold", 9))
        if not self.value.get("ready"):
            canvas.create_text(width / 2, height / 2, text="Not enough daily prices for what is recorded", fill=self.p.MUTED, font=("Segoe UI", 9))
        return width, height

    def _draw_falls(self) -> None:
        canvas, p = self.falls, self.p
        width, height = self._empty(canvas, "Under its highest point, day by day")
        if not self.value.get("ready"):
            return
        path = self.value["fall_path"]
        lowest = min(fall for _day, fall in path) or -1.0
        self._left, self._right, top, floor = 14, width - 60, 30, height - 20
        x = lambda index: self._left + (self._right - self._left) * index / max(1, len(path) - 1)
        y = lambda fall: top + (floor - top) * fall / lowest
        spots = [spot for index, (_day, fall) in enumerate(path) for spot in (x(index), y(fall))]
        canvas.create_polygon(self._left, top, *spots, self._right, top, fill=p.PANEL_HOVER, outline="", tags="fall")
        canvas.create_line(*spots, fill=p.ALERT, width=1.5, tags="edge")
        canvas.create_line(self._left, top, self._right, top, fill=p.MUTED, dash=(3, 3))
        canvas.create_text(self._right + 6, top, text="0%", anchor="w", fill=p.MUTED, font=("Segoe UI", 8))
        canvas.create_text(self._right + 6, floor, text=f"{lowest:.0f}%".replace("-", "−"), anchor="w", fill=p.ALERT, font=("Segoe UI", 8))
        canvas.create_text(self._left, height - 4, text=path[0][0], anchor="sw", fill=p.MUTED, font=("Segoe UI", 8))
        canvas.create_text(self._right, height - 4, text=path[-1][0], anchor="se", fill=p.MUTED, font=("Segoe UI", 8))

    def _draw_shares(self) -> None:
        canvas, p = self.shares, self.p
        width, _height = self._empty(canvas, "Share of the value, and share of the ups and downs")
        if not self.value.get("ready"):
            return
        for offset, (words, colour) in enumerate((("value", p.HOLO), ("ups and downs", p.ALERT))):
            left = width - 170 + offset * 60
            canvas.create_rectangle(left, 11, left + 9, 20, fill=colour, outline="")
            canvas.create_text(left + 13, 8, text=words, anchor="nw", fill=p.MUTED, font=("Segoe UI", 8))
        rows = self.value["holdings"][:4]
        for index, row in enumerate(rows):
            top = 30 + index * 24
            canvas.create_text(14, top + 8, text=row["symbol"], anchor="w", fill=p.WHITE, font=("Segoe UI Semibold", 9))
            for shift, share, colour in ((0, row["share_of_value"], p.HOLO), (9, row["share_of_moves"], p.ALERT)):
                right = 74 + (width - 140) * max(0.0, min(100.0, share)) / 100
                canvas.create_rectangle(74, top + shift, max(76, right), top + shift + 7, fill=colour, outline="", tags="share")
                canvas.create_text(max(76, right) + 5, top + shift + 3, text=f"{share:.0f}%".replace("-", "−"), anchor="w", fill=p.MUTED, font=("Segoe UI", 7))

    def _over_day(self, event: tk.Event) -> None:
        if not self.value.get("ready"):
            return
        path = self.value["fall_path"]
        index = round((event.x - self._left) / max(1, self._right - self._left) * (len(path) - 1))
        if 0 <= index < len(path):
            day, fall = path[index]
            self.readout.set(f"{day}: at its highest point so far" if fall >= -0.005 else
                             f"{day}: {fall:.1f}% under its highest point; the same fall from today's value is {usd(abs(self.value['value_usd'] * fall / 100))}".replace(" -", " −"))
