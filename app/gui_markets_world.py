"""Trade Center "World prices" view: metals, energy, farm goods, currencies and share indexes in one table, each with its chart.

The table comes from app/world_prices.py. A row says how far its price is from yesterday, last week, last month and last year;
choosing one draws its line. Farm goods and industrial metals are monthly averages, so they have no daily or weekly change.
"""
from __future__ import annotations

import tkinter as tk
from datetime import date
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any, Callable

from app.gui_depth import blend
from app.gui_fonts import DISPLAY
from app.gui_resources import StringVar
from app.money_rates import CURRENCIES, figure, rate_figure, spelled
from app.world_prices import CHANGES, SPANS, history

COLUMNS = (("price", "Price", 100, "e"), ("unit", "Unit", 112, "w"), ("day", "1 day", 70, "e"), ("week", "1 week", 72, "e"),
           ("month", "1 month", 74, "e"), ("year", "1 year", 74, "e"), ("at", "As of", 96, "w"))
#: Under this many pixels the table leaves out the unit and the week.
NARROW = 660
#: From this width on the chart stands beside the table: below it, eight rows were in view and a name stood 900 pixels from its price.
WIDE, TABLE = 1180, 800
FIRST = "metal:gold"


def change_text(value: float | None) -> str:
    """"▲ 1.2%": the sign is told by shape, not by colour alone."""
    if value is None:
        return "—"
    return "0.0%" if abs(value) < .05 else f"{'▲' if value > 0 else '▼'} {abs(value):.1f}%"


def day_text(day: str, monthly: bool = False) -> str:
    found = date.fromisoformat(day[:10])
    return f"avg {found:%b %Y}" if monthly else f"{found.day} {found:%b %Y}"


def writer(key: str) -> Callable[[float], str]:
    """How a figure of this row is written."""
    kind, _, name = key.partition(":")
    if kind == "money":
        return lambda value: f"{rate_figure(value)} {name}"
    return (lambda value: f"{value:,.2f}") if kind == "index" else lambda value: f"${figure(value)}"


def alert_name(key: str) -> str:
    """The name a price alert on this row is kept under (app/money_rates.py ``alert_key``); "" when it can't have one."""
    kind, _, name = key.partition(":")
    return name if kind in ("metal", "oil") else f"USD/{name}" if kind == "money" else ""


def row_of(alert: str) -> str:
    """The row an alert's name belongs to: "gold@AED/gram" → "metal:gold", "USD/INR" → "money:INR"."""
    base, _, target = alert.partition("/")
    if base == "USD" and target in CURRENCIES:
        return f"money:{target}"
    kind = alert.partition("@")[0].partition("/")[0]
    return f"oil:{kind}" if kind in ("brent", "wti") else f"metal:{kind}" if kind.islower() else ""


def question(row: dict[str, Any], line: dict[str, Any] | None) -> str:
    """What the owner would ask about this row, ready to send."""
    kind, _, name = row["key"].partition(":")
    change, over = (line or {}).get("change_pct"), (line or {}).get("over") or "the last 12 months"
    thing = f"the US dollar against the {spelled(name, 1)}" if kind == "money" else f"the {name}" if kind == "index" and name != "VIX" else name if kind == "index" else f"the price of {row['name'][:1].lower() + row['name'][1:] if kind != 'oil' else row['name']}"
    if change is None or abs(change) < 1:
        return f"What moves {thing}?"
    way = "risen" if change > 0 else "fallen"
    if kind == "money":
        return f"Why has the US dollar {way} against the {spelled(name, 1)} over {over}?"
    return f"Why has {thing} {way} over {over}?"


class LineChart(tk.Canvas):
    """One line over time: thin grid, the newest figure named at its end, and the pointer reads any other day."""

    def __init__(self, parent: tk.Misc, palette: Any, height: int = 180) -> None:
        self.palette = p = palette
        self.surface = blend(p.PANEL, p.BLACK, .5)
        super().__init__(parent, bg=self.surface, highlightthickness=0, height=height)
        from app.charts import _DARK, _LIGHT

        red, green, blue = (int(self.surface[at:at + 2], 16) for at in (1, 3, 5))
        self.colour = (_LIGHT if .2126 * red + .7152 * green + .0722 * blue > 128 else _DARK)[0]
        self.points: list[tuple[int, float]] = []
        self.placed: list[tuple[float, float]] = []
        self.written: Callable[[float], str] = lambda value: f"{value:,.2f}"
        self.message = ""
        self.small = tkfont.Font(self, family="Segoe UI", size=8)
        self.bold = tkfont.Font(self, family="Segoe UI Semibold", size=9)
        self.bind("<Configure>", lambda _event: self.draw())
        self.bind("<Motion>", self.hover)
        self.bind("<Leave>", lambda _event: self.delete("hover"))

    def show(self, points: list[tuple[str, float]], written: Callable[[float], str]) -> None:
        self.points = [(date.fromisoformat(day[:10]).toordinal(), float(value)) for day, value in points]
        self.written, self.message = written, ""
        self.draw()

    def clear(self, message: str = "") -> None:
        self.points, self.placed, self.message = [], [], message
        self.draw()

    def draw(self) -> None:
        self.delete("all")
        p, width, height = self.palette, self.winfo_width(), self.winfo_height()
        if len(self.points) < 2 or width < 160 or height < 70:
            self.placed = []
            if self.message:
                self.create_text(width / 2, height / 2, text=self.message, fill=p.MUTED, font=self.small, width=max(120, width - 40), justify="center")
            return
        from app.charts import ticks

        values = [value for _day, value in self.points]
        low, high = min(values), max(values)
        room = (high - low) * .06 or abs(high) * .01 or 1.0
        marks = [mark for mark in ticks(low - room, high + room) if low - room <= mark <= high + room]
        left = max((self.small.measure(self.written(mark)) for mark in marks), default=30) + 14
        right, top, bottom = width - self.bold.measure(self.written(values[-1])) - 18, 10, height - 22
        first, last = self.points[0][0], self.points[-1][0]
        across = lambda day: left + (day - first) / max(1, last - first) * (right - left)
        down = lambda value: bottom - (value - low + room) / (high - low + 2 * room) * (bottom - top)
        hairline = blend(p.MUTED, self.surface, .8)
        for mark in marks:
            self.create_line(left, down(mark), right, down(mark), fill=hairline)
            self.create_text(left - 8, down(mark), text=self.written(mark), fill=p.MUTED, font=self.small, anchor="e")
        form = "%b %Y" if last - first > 200 else "%d %b"
        for part, anchor in ((0, "w"), (1 / 3, "n"), (2 / 3, "n"), (1, "e")):
            day = first + round((last - first) * part)
            self.create_text(across(day), bottom + (12 if anchor != "n" else 5), text=f"{date.fromordinal(day):{form}}".lstrip("0"), fill=p.MUTED, font=self.small, anchor=anchor)
        self.placed = [(across(day), down(value)) for day, value in self.points]
        self.create_line(*[number for place in self.placed for number in place], fill=self.colour, width=2, joinstyle="round", capstyle="round")
        x, y = self.placed[-1]
        self.create_oval(x - 6, y - 6, x + 6, y + 6, fill=self.surface, outline="")
        self.create_oval(x - 4, y - 4, x + 4, y + 4, fill=self.colour, outline="")
        self.create_text(x + 10, y, text=self.written(values[-1]), fill=p.WHITE, font=self.bold, anchor="w")

    def hover(self, event: Any) -> None:
        self.delete("hover")
        if not self.placed:
            return
        p = self.palette
        at = min(range(len(self.placed)), key=lambda number: abs(self.placed[number][0] - event.x))
        (x, y), (day, value) = self.placed[at], self.points[at]
        found = date.fromordinal(day)
        words = f"{found.day} {found:%b %Y}  {self.written(value)}"
        self.create_line(x, 6, x, self.winfo_height() - 22, fill=p.MUTED, dash=(2, 3), tags="hover")
        self.create_oval(x - 4, y - 4, x + 4, y + 4, fill=self.colour, outline=self.surface, width=2, tags="hover")
        wide = self.bold.measure(words) + 16
        start = min(max(4, x - wide / 2), self.winfo_width() - wide - 4)
        self.create_rectangle(start, 4, start + wide, 26, fill=p.PANEL_2, outline=p.LINE, tags="hover")
        self.create_text(start + 8, 15, text=words, fill=p.WHITE, font=self.bold, anchor="w", tags="hover")


class WorldPricesPanel:
    """``submit(kind, call)`` runs a reading off the window's thread; its answer comes back through show() and show_history()."""

    def __init__(self, parent: tk.Misc, palette: Any, submit: Callable[[str, Callable[[], Any]], None], rates: Callable[[], Any],
                 on_alert: Callable[[str, float, str], Any], on_ask: Callable[[str], Any]) -> None:
        p = self.palette = palette
        self.submit, self.rates, self.on_alert, self.on_ask = submit, rates, on_alert, on_ask
        self.rows: dict[str, dict[str, Any]] = {}
        self.current, self.line = FIRST, None
        self.span = StringVar(parent, "year")
        self.frame = tk.Frame(parent, bg=p.PANEL, padx=14)
        head = tk.Frame(self.frame, bg=p.PANEL)
        head.pack(fill="x", pady=(10, 0))
        tk.Label(head, text="World prices", bg=p.PANEL, fg=p.WHITE, font=(DISPLAY, 16), anchor="w").pack(side="left")
        self.ask_button = ttk.Button(head, text="Ask why it moved", style="Compact.Hayat.TButton", command=self.ask)
        self.ask_button.pack(side="right")
        self.alert_button = ttk.Button(head, text="Price alert…", style="Compact.Hayat.TButton", command=self.alert)
        self.alert_button.pack(side="right", padx=4)
        self.head = tk.Label(self.frame, text="Reading metals, oil, currencies, farm goods and share indexes…", bg=p.PANEL, fg=p.MUTED, font=("Segoe UI", 9),
                             anchor="w", justify="left")
        self.head.pack(fill="x", pady=(2, 6))
        self.head.bind("<Configure>", lambda event: self.head.configure(wraplength=max(200, event.width - 4)))
        side = self.side = tk.Frame(self.frame, bg=p.PANEL)
        under = tk.Frame(side, bg=p.PANEL)
        under.pack(fill="x", pady=(8, 4))
        self.chart = LineChart(side, p)
        self.chart.pack(fill="both", expand=True, pady=(0, 10))
        # The periods stand under the words: beside them they covered "Gold, the last 12 months: down 18.7%" and the lowest price (on screen, 2026-12-24).
        words = tk.Frame(under, bg=p.PANEL)
        words.pack(fill="x")
        buttons = tk.Frame(under, bg=p.PANEL)
        buttons.pack(anchor="w", pady=(6, 0))
        for label, value in SPANS:
            ttk.Radiobutton(buttons, text=label, value=value, variable=self.span, style="Small.Segment.Toolbutton", command=self.load).pack(side="left", padx=(0, 3))
        self.title = tk.Label(words, text="", bg=p.PANEL, fg=p.WHITE, font=("Segoe UI Semibold", 11), anchor="w", justify="left")
        self.title.pack(fill="x")
        self.facts = tk.Label(words, text="", bg=p.PANEL, fg=p.MUTED, font=("Segoe UI", 9), anchor="w", justify="left")
        self.facts.pack(fill="x")
        words.bind("<Configure>", lambda event: [label.configure(wraplength=max(180, event.width - 8)) for label in (self.title, self.facts)])
        table = self.table = tk.Frame(self.frame, bg=p.PANEL, width=TABLE)
        self.tree = ttk.Treeview(table, columns=[column[0] for column in COLUMNS], selectmode="browse", style="Markets.Treeview", height=8)
        self.tree.heading("#0", text="Name", anchor="w")
        self.tree.column("#0", width=170, minwidth=120, stretch=True)
        for key, label, width, anchor in COLUMNS:
            self.tree.heading(key, text=label, anchor=anchor)
            self.tree.column(key, width=width, minwidth=50, anchor=anchor, stretch=False)
        self.tree.tag_configure("group", foreground=p.GOLD_SOFT, font=("Segoe UI Semibold", 9))
        bar = ttk.Scrollbar(table, command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.chosen)
        self.tree.bind("<Configure>", lambda event: self.fit(event.width))
        self.fit(NARROW)
        self.wide: bool | None = None
        self.arrange(0)
        self.frame.bind("<Configure>", lambda event: self.arrange(event.width))

    def arrange(self, width: int) -> None:
        """The chart beside the table on a wide page, under it on a narrow one."""
        if (wide := width >= WIDE) == self.wide:
            return
        self.wide = wide
        for part in (self.side, self.table):
            part.pack_forget()
        self.table.pack_propagate(not wide)
        self.chart.configure(height=180 if wide else 150)   # in a low window the row of periods had taken its room from the table
        if wide:
            self.table.pack(side="left", fill="y", pady=(0, 10))
            self.side.pack(side="left", fill="both", expand=True, padx=(14, 0))
        else:                                          # the chart first: on a low screen the table gets shorter and the chart stays
            self.side.pack(side="bottom", fill="x")
            self.table.pack(fill="both", expand=True)

    def fit(self, width: int) -> None:
        wanted = [column[0] for column in COLUMNS if width >= NARROW or column[0] not in ("unit", "week")]
        if tuple(self.tree.cget("displaycolumns")) != tuple(wanted):
            self.tree.configure(displaycolumns=wanted)
        if self.tree.exists(self.current):             # a smaller table had its chosen row out of sight
            self.tree.after_idle(lambda: self.tree.exists(self.current) and self.tree.see(self.current))

    # ------------------------------------------------------------------ the table
    def show(self, value: dict[str, Any]) -> None:
        self.rows = {row["key"]: row for group in value["groups"] for row in group["rows"]}
        for group in value["groups"]:
            parent = f"group:{group['title']}"
            if not self.tree.exists(parent):
                self.tree.insert("", "end", iid=parent, text=group["title"], open=True, tags=("group",))
            for number, row in enumerate(group["rows"]):
                cells = (row["shown"], row["unit"], *(change_text(row["changes"][span]) for span in CHANGES), day_text(row["at"], row["monthly"]) if row["at"] else "")
                if self.tree.exists(row["key"]):
                    self.tree.item(row["key"], text=row["name"], values=cells)
                    self.tree.move(row["key"], parent, number)
                else:
                    self.tree.insert(parent, number, iid=row["key"], text=row["name"], values=cells)
        for parent in self.tree.get_children(""):
            for key in self.tree.get_children(parent):
                if key not in self.rows:
                    self.tree.delete(key)
            if not self.tree.get_children(parent):
                self.tree.delete(parent)
        missing = value["missing"]
        self.head.configure(text=f"{len(self.rows)} prices. Choose one for its chart. “avg” marks a monthly average." + (
            f" Not available right now: {', '.join(missing[:6])}{' and more' if len(missing) > 6 else ''}." if missing else ""))
        if self.current not in self.rows:
            self.current = next(iter(self.rows))
        if self.tree.selection() != (self.current,):
            self.select(self.current)
        elif self.line is None:
            self.load()

    def select(self, key: str) -> None:
        """Choose a row; its chart follows. Before the table has arrived the choice waits for it."""
        self.current = key
        if self.tree.exists(key):
            self.tree.selection_set(key)
            self.tree.focus(key)
            self.tree.see(key)

    def chosen(self, _event: Any = None) -> None:
        picked = next(iter(self.tree.selection()), "")
        if picked in self.rows:
            self.current, self.line = picked, None
            self.alert_button.configure(state="normal" if alert_name(picked) else "disabled")
            self.load()

    # ------------------------------------------------------------------ the chart of a row
    def choose_span(self, number: int) -> None:
        """The keys 1 to 5: month, 3 months, year, 5 years, 10 years."""
        self.span.set(SPANS[number - 1][1])
        self.load()

    def load(self) -> None:
        row, rates, key, span = self.rows.get(self.current), self.rates(), self.current, self.span.get()
        if row is None or rates is None:
            return
        self.title.configure(text=row["name"])
        self.facts.configure(text="Reading its earlier figures…")
        self.submit("world_history", lambda: history(rates, key, span))

    def show_history(self, value: dict[str, Any]) -> None:
        row = self.rows.get(value["key"])
        if row is None or value["key"] != self.current:
            return
        self.line, written, change = value, writer(value["key"]), value["change_pct"]
        moved = "" if change is None else "unchanged" if abs(change) < .05 else f"{'up' if change > 0 else 'down'} {abs(change):.1f}%"
        self.title.configure(text=f"{row['name']}, {value['over']}" + (f": {moved}" if moved else ""))
        monthly = row["monthly"] or row["key"] == "metal:copper"
        self.facts.configure(text=f"Highest {written(value['high'][1])} ({day_text(value['high'][0], monthly)}) · lowest {written(value['low'][1])} ({day_text(value['low'][0], monthly)})")
        self.chart.show(value["points"], written)

    def say(self, message: str) -> None:
        """A reading failed: said where its result would stand."""
        if not self.rows:
            self.head.configure(text=message)
        else:
            self.facts.configure(text=message)
            self.chart.clear(message)

    # ------------------------------------------------------------------ buttons
    def alert(self) -> bool:
        """Ask for the price to wait for; False for a row that can't have an alert."""
        row, name = self.rows.get(self.current), alert_name(self.current)
        if row and name:
            self.on_alert(name, row["price"], f"{row['shown']} {row['unit']}")
        return bool(row and name)

    def ask(self) -> None:
        if row := self.rows.get(self.current):
            self.on_ask(question(row, self.line))
