"""Business → Business model → How likely is it?: the plan played thousands of times (app/business_simulation.py).

Left, every played month by its profit after the owner's own time: the bars are counts of months, losses in red. Right, the
cash of the first year: the middle case as a line, eight years in ten inside the band. The readout under them says what the
pointer is on. Nothing is drawn that was not counted.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any, Callable

from app.business_simulation import CERTAINTY, money, report_lines, simulate
from app.gui_output import DisplayVar

SURE = {"Rough guesses (±50%)": "rough", "Fair estimates (±25%)": "fair", "Tested numbers (±10%)": "tested"}
assert set(SURE.values()) == set(CERTAINTY)


class OddsPanel:
    def __init__(self, tab: Any, parent: tk.Misc, values: Callable[[], dict[str, str]], pilot: Callable[[], dict[str, Any]]) -> None:
        self.studio, self.values, self.pilot = tab.studio, values, pilot
        p = self.p = tab.studio.palette
        self.value: dict[str, Any] | None = None
        self.frame = tk.Frame(parent, bg=p.PANEL, padx=12, pady=10, highlightthickness=1, highlightbackground=p.LINE)
        tk.Label(self.frame, text="How likely is it?", bg=p.PANEL, fg=p.GOLD_SOFT, font=("Segoe UI Semibold", 11), anchor="w").pack(fill="x")
        from app.gui_intelligence_parts import FlowRow
        row = FlowRow(self.frame, p.PANEL, height=34, gap=8)
        row.pack(fill="x", pady=(4, 4))
        self.sure = tk.StringVar(self.studio, "Fair estimates (±25%)")
        self.repeat, self.growth = tk.StringVar(self.studio, "0"), tk.StringVar(self.studio, "0")
        self.fields: dict[str, tk.Misc] = {}
        for name, words, variable, choices in (("sure", "Your numbers are", self.sure, tuple(SURE)),
                                               ("repeat", "Customers who buy again each month (%)", self.repeat, ()),
                                               ("growth", "Leads grow each month by (%)", self.growth, ())):
            cell = tk.Frame(row, bg=p.PANEL)
            tk.Label(cell, text=words, bg=p.PANEL, fg=p.MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(0, 5))
            field = (ttk.Combobox(cell, textvariable=variable, values=choices, state="readonly", width=23) if choices else
                     ttk.Entry(cell, textvariable=variable, width=5, justify="right"))
            field.pack(side="left")
            field.bind("<<ComboboxSelected>>" if choices else "<Return>", lambda _event: self.play())
            self.fields[name] = field
            row.add(cell)
        self.button = row.add(ttk.Button(row, text="Play it through", style="Hayat.TButton", command=self.play))
        charts = tk.Frame(self.frame, bg=p.PANEL)
        charts.pack(fill="x")
        self.months, self.year = (tk.Canvas(charts, bg=p.PANEL_2, highlightthickness=0, height=170) for _ in range(2))
        self.months.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.year.pack(side="left", fill="both", expand=True)
        self.readout = DisplayVar(self.studio, "")
        tk.Label(self.frame, textvariable=self.readout, bg=p.PANEL, fg=p.HOLO, anchor="w", font=("Segoe UI", 9)).pack(fill="x", pady=(4, 0))
        self.words = DisplayVar(self.studio, "")
        label = tk.Label(self.frame, textvariable=self.words, bg=p.PANEL, fg=p.WHITE, anchor="w", justify="left", wraplength=760, font=("Segoe UI", 10))
        label.pack(fill="x", pady=(4, 0))
        label.bind("<Configure>", lambda event: label.configure(wraplength=max(200, event.width - 12)))
        self.months.bind("<Motion>", self._over_month)
        self.year.bind("<Motion>", self._over_year)
        for canvas in (self.months, self.year):
            canvas.bind("<Configure>", lambda _event: self.draw(), add="+")
            canvas.bind("<Leave>", lambda _event: self.readout.set(self._summary()))
        self.months.bind("<Map>", self._first_shown, add="+")

    def _first_shown(self, _event: tk.Event) -> None:
        if self.value is None:
            self.frame.after_idle(self.play)

    def play(self) -> None:
        """The plan as it stands in the form, saved or not."""
        if not self.frame.winfo_exists():
            return
        try:
            self.value = simulate(self.values(), certainty=SURE.get(self.sure.get(), "fair"), repeat_percent=self.repeat.get(),
                                  growth_percent=self.growth.get(), pilot=self.pilot())
        except ValueError as exc:
            self.words.set(str(exc))
            return
        self.words.set("\n".join(line.replace("**", "").replace("- ", "• ", 1) if line.startswith("- ") else line for line in report_lines(self.value)))
        self.readout.set(self._summary())
        self.draw()

    def _summary(self) -> str:
        if not (self.value or {}).get("ready"):
            return ""
        return f"{self.value['covers_costs'] * 100:.0f}% of {self.value['runs']:,} months cover everything. Point at a bar or at the band to read it."

    # ------------------------------------------------------------------ drawing
    def draw(self) -> None:
        self._draw_months()
        self._draw_year()

    def _empty(self, canvas: tk.Canvas, title: str) -> tuple[int, int, bool]:
        canvas.delete("all")
        width, height = max(200, canvas.winfo_width()), max(140, canvas.winfo_height())
        canvas.create_text(10, 7, text=title, anchor="nw", fill=self.p.WHITE, font=("Segoe UI Semibold", 9))
        ready = bool((self.value or {}).get("ready"))
        if not ready:
            canvas.create_text(width / 2, height / 2, text="Fill in the price and the sales a month (or leads, conversion and hours), then play it through", width=width - 30,
                               fill=self.p.MUTED, font=("Segoe UI", 9))
        return width, height, ready

    def _draw_months(self) -> None:
        canvas, p = self.months, self.p
        width, height, ready = self._empty(canvas, "Profit of a month, after your own time")
        if not ready:
            return
        counts, edges = self.value["histogram"]["counts"], self.value["histogram"]["edges"]
        low, high = min(edges[0], 0.0), max(edges[-1], 0.0)
        span = (high - low) or 1.0
        self._x = lambda value: 14 + (width - 28) * (value - low) / span
        top, floor = max(counts) or 1, height - 24
        for index, count in enumerate(counts):
            left, right = edges[index], edges[index + 1]
            bar = (floor - 30) * count / top
            canvas.create_rectangle(self._x(left) + 1, floor - bar, max(self._x(left) + 2, self._x(right) - 1), floor, outline="",
                                    fill=p.ALERT if (left + right) / 2 < 0 else p.OLIVE_SOFT, tags=("bar", f"bar{index}"))
        for value, words, colour in ((0.0, "0", p.WHITE), (self.value["target"], "target", p.GOLD)):
            if words == "target" and not low < value < high:
                continue
            canvas.create_line(self._x(value), 26, self._x(value), floor, fill=colour, dash=(3, 3))
            canvas.create_text(self._x(value), floor + 3, text=words, anchor="n", fill=colour, font=("Segoe UI", 8))
        for value, anchor, x in ((low, "nw", 8), (high, "ne", width - 8)):
            if abs(self._x(value) - self._x(0.0)) > 60:
                canvas.create_text(x, floor + 3, text=money(value, self.value["currency"]), anchor=anchor, fill=p.MUTED, font=("Segoe UI", 8))

    def _draw_year(self) -> None:
        canvas, p = self.year, self.p
        width, height, ready = self._empty(canvas, f"Cash over {(self.value or {}).get('months', 12)} months")
        if not ready:
            return
        path = [self.value.get("start") or [0.0, 0.0, 0.0], *self.value["path"]]
        low, high = min(point[0] for point in path), max(point[2] for point in path)
        span = (high - low) or 1.0
        floor = height - 24
        x = lambda month: 14 + (width - 28) * month / (len(path) - 1)
        y = lambda value: floor - (floor - 30) * (value - low) / span
        band = [spot for month, point in enumerate(path) for spot in (x(month), y(point[2]))]
        band += [spot for month in range(len(path) - 1, -1, -1) for spot in (x(month), y(path[month][0]))]
        canvas.create_polygon(*band, fill=p.PANEL_HOVER, outline=p.HOLO, tags="band")
        canvas.create_line(*[spot for month, point in enumerate(path) for spot in (x(month), y(point[1]))], fill=p.GOLD, width=2, tags="middle")
        canvas.create_line(14, y(0.0), width - 14, y(0.0), fill=p.WHITE, dash=(3, 3))
        canvas.create_text(width - 10, 7, text=f"middle {money(path[-1][1], self.value['currency'])}", anchor="ne", fill=p.GOLD_SOFT, font=("Segoe UI", 8))
        for month in range(0, len(path), max(1, (len(path) - 1) // 6)):
            canvas.create_text(x(month), floor + 3, text="start" if month == 0 else str(month), anchor="nw" if month == 0 else "n",
                               fill=p.MUTED, font=("Segoe UI", 8))

    # ------------------------------------------------------------------ the pointer
    def _over_month(self, event: tk.Event) -> None:
        if not (self.value or {}).get("ready"):
            return
        counts, edges = self.value["histogram"]["counts"], self.value["histogram"]["edges"]
        for index, count in enumerate(counts):
            if self._x(edges[index]) <= event.x <= self._x(edges[index + 1]):
                cash = self.value["currency"]
                self.readout.set(f"{money(edges[index], cash)} to {money(edges[index + 1], cash)}: {count:,} of {self.value['runs']:,} months")
                return
        self.readout.set(self._summary())

    def _over_year(self, event: tk.Event) -> None:
        if not (self.value or {}).get("ready"):
            return
        width, months = max(200, self.year.winfo_width()), len(self.value["path"])
        month = round((event.x - 14) / max(1, width - 28) * months)
        if not 1 <= month <= months:
            self.readout.set(self._summary())
            return
        low, middle, high = (money(value, self.value["currency"]) for value in self.value["path"][month - 1])
        self.readout.set(f"After month {month}: {middle} in the middle case; eight years in ten between {low} and {high}")
