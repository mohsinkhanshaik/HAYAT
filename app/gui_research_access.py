"""Studios → Research access: the owner's research choices, and why pages refused HAYAT (2026-11-21).

Until then every choice was chat-only. This window shows and changes the research contact, whether research may use
the GitHub sign-in, the robots.txt choice (turning it off asks the approval broker, exactly as in chat), the rules for
single sites, and the recent refusals. "Check an address" runs the same check as "why can't you read …?" in a worker
thread, so the window never waits on the network.
"""
from __future__ import annotations

import queue
import tkinter as tk
from tkinter import ttk
from typing import Any

from app.gui_fonts import DISPLAY
from app.gui_resources import BooleanVar, StringVar
from app.gui_theme import DarkScrolledText
from app.research import access_routes
from app import concurrency

INTRO = ("What HAYAT's research may read and how it identifies itself. Pages that refuse are explained, and the "
         "publisher's own API or feed is read instead where one exists; HAYAT never gets around a refusal.")
ROBOTS = (("obey", "Obey robots.txt for every read (the default)"),
          ("skip_for_owner", "Let research I ask for read pages robots.txt closes (HAYAT's own unattended work and "
                             "link-following crawls keep obeying it; turning this on asks for your approval)"))


class ResearchAccessWindow(tk.Toplevel):
    def __init__(self, gui: Any) -> None:
        super().__init__(gui.root)
        self.withdraw()
        self.gui, self.p = gui, type(gui)
        p = self.p
        self.title("HAYAT · Research access")
        self.configure(bg=p.BLACK)
        self.minsize(760, 560)
        self.bind("<Escape>", lambda _event: self.destroy())
        self._results: queue.Queue = queue.Queue()   # check results from the worker, shown by the UI thread
        tk.Label(self, text="Research access", bg=p.BLACK, fg=p.WHITE, font=(DISPLAY, 16), anchor="w").pack(
            fill="x", padx=16, pady=(14, 2))
        tk.Label(self, text=INTRO, bg=p.BLACK, fg=p.MUTED, wraplength=820, justify="left", anchor="w").pack(fill="x", padx=16)
        self.status = StringVar(self, "")
        body = tk.Frame(self, bg=p.BLACK)
        body.pack(fill="both", expand=True, padx=16, pady=8)

        identity = self._panel(body, "Research contact")
        tk.Label(identity, text="A web address or e-mail added to the User-Agent of every research request, through Tor "
                                "too. Wikimedia and the SEC refuse readers without one.", bg=p.PANEL, fg=p.MUTED,
                 wraplength=760, justify="left", anchor="w").pack(fill="x")
        row = tk.Frame(identity, bg=p.PANEL)
        row.pack(fill="x", pady=(4, 0))
        self.contact = StringVar(self, "")
        ttk.Entry(row, textvariable=self.contact, width=48).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Save", style="Compact.Hayat.TButton", command=self.save_contact).pack(side="left", padx=6)
        ttk.Button(row, text="Remove", style="Compact.Hayat.TButton", command=self.remove_contact).pack(side="left")

        choices = self._panel(body, "robots.txt and sign-ins")
        self.robots = StringVar(self, "obey")
        for value, label in ROBOTS:
            ttk.Radiobutton(choices, text=label, value=value, variable=self.robots,
                            command=self.choose_robots).pack(fill="x", anchor="w")
        self.github = BooleanVar(self, False)
        ttk.Checkbutton(choices, text="Research may read through my GitHub sign-in (5,000 instead of 60 requests an "
                                      "hour; reads only, api.github.com only)", variable=self.github,
                        command=self.toggle_github).pack(fill="x", anchor="w", pady=(4, 0))

        rules = self._panel(body, "Site rules")
        row = tk.Frame(rules, bg=p.PANEL)
        row.pack(fill="x")
        self.domain, self.delay, self.skip = StringVar(self, ""), StringVar(self, ""), BooleanVar(self, False)
        tk.Label(row, text="Site", bg=p.PANEL, fg=p.MUTED).pack(side="left")
        ttk.Entry(row, textvariable=self.domain, width=26).pack(side="left", padx=(4, 8))
        tk.Label(row, text="Seconds between requests", bg=p.PANEL, fg=p.MUTED).pack(side="left")
        ttk.Entry(row, textvariable=self.delay, width=6).pack(side="left", padx=(4, 8))
        ttk.Checkbutton(row, text="Never read it", variable=self.skip).pack(side="left")
        ttk.Button(row, text="Add / change", style="Compact.Hayat.TButton", command=self.add_rule).pack(side="left", padx=6)
        ttk.Button(row, text="Remove", style="Compact.Hayat.TButton", command=self.remove_rule).pack(side="left")
        self.rules = DarkScrolledText(rules, height=3, wrap="word", bg=p.BLACK, fg=p.WHITE, font=("Segoe UI", 9),
                                      state="disabled")
        self.rules.pack(fill="x", pady=(4, 0))

        check = self._panel(body, "Check an address, and recent refusals")
        row = tk.Frame(check, bg=p.PANEL)
        row.pack(fill="x")
        self.address = StringVar(self, "")
        ttk.Entry(row, textvariable=self.address, width=56).pack(side="left", fill="x", expand=True)
        self.check_button = ttk.Button(row, text="Check", style="HayatAccent.TButton", command=self.check)
        self.check_button.pack(side="left", padx=6)
        self.report = DarkScrolledText(check, height=8, wrap="word", bg=p.BLACK, fg=p.WHITE, font=("Segoe UI", 9),
                                       state="disabled")
        self.report.pack(fill="both", expand=True, pady=(4, 0))
        tk.Label(self, textvariable=self.status, bg=p.BLACK, fg=p.GOLD, anchor="w", justify="left",
                 wraplength=820).pack(fill="x", padx=16, pady=(0, 10))
        self.refresh()
        from app.gui_icons import apply_icons
        from app.gui_windows import place_over
        apply_icons(self, p)
        place_over(self, gui.root, (880, 760))
        self.deiconify()

    # ------------------------------------------------------------------ layout
    def _panel(self, parent: tk.Widget, title: str) -> tk.Frame:
        p = self.p
        tk.Label(parent, text=title.upper(), bg=p.BLACK, fg=p.GOLD, font=("Segoe UI Semibold", 9), anchor="w").pack(
            fill="x", pady=(8, 2))
        frame = tk.Frame(parent, bg=p.PANEL, padx=10, pady=8)
        frame.pack(fill="x")
        return frame

    @staticmethod
    def _write(widget: tk.Text, text: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", text)
        widget.configure(state="disabled")

    # ------------------------------------------------------------------ state
    @property
    def research(self) -> Any:
        return self.gui.runtime.research

    def refresh(self) -> None:
        settings = access_routes.owner_settings()
        self.contact.set(settings.get("contact", ""))
        self.robots.set(settings.get("robots", "obey"))
        self.github.set("github" in settings.get("accounts", []))
        rules = settings.get("domains") or {}
        self._write(self.rules, "\n".join(f"{name}: " + ", ".join(f"{key} {value}" for key, value in rule.items())
                                          for name, rule in sorted(rules.items())) or "No site rules.")
        try:
            history = access_routes.access_report_lines(access_routes.access_history(self.research, "", 8))
        except Exception as exc:   # an unreadable knowledge store must not keep the window from opening
            history = [f"Recent refusals could not be read ({type(exc).__name__})."]
        self._write(self.report, "Recent refusals:\n" + "\n".join(history))

    def _apply(self, **changes: Any) -> bool:
        approvals = getattr(getattr(self.gui.runtime, "registry", None), "approvals", None)
        try:
            value = access_routes.apply_settings(self.research, approvals=approvals, **changes)
        except (ValueError, PermissionError) as exc:
            self.status.set(str(exc))
            self.refresh()
            return False
        self.status.set("Done: " + "; ".join(value["changes"]) + "." if value.get("changes") else "Nothing changed.")
        self.refresh()
        return True

    # ------------------------------------------------------------------ actions
    def save_contact(self) -> bool:
        return self._apply(contact=self.contact.get())

    def remove_contact(self) -> bool:
        return self._apply(contact="")

    def choose_robots(self) -> bool:
        return self._apply(robots=self.robots.get())

    def toggle_github(self) -> bool:
        return self._apply(**({"allow_account": "github"} if self.github.get() else {"disallow_account": "github"}))

    def add_rule(self) -> bool:
        changes: dict[str, Any] = {"domain": self.domain.get().strip(), "skip": bool(self.skip.get())}
        if self.delay.get().strip():
            try:
                changes["min_delay"] = float(self.delay.get())
            except ValueError:
                self.status.set("Give the seconds between requests as a number, such as 5.")
                return False
        return self._apply(**changes)

    def remove_rule(self) -> bool:
        return self._apply(domain=self.domain.get().strip(), clear_domain=True)

    def check(self) -> None:
        url = self.address.get().strip()
        if not url:
            self.status.set("Give a full address starting with https://.")
            return
        self.check_button.state(["disabled"])
        self.status.set(f"Checking {url} through the active privacy route…")
        research = self.research

        def work() -> None:
            try:
                lines = access_routes.access_report_lines(access_routes.check_access(research, url))
                self._results.put(("\n".join(lines), ""))
            except Exception as exc:   # shown to the owner; the window stays usable
                self._results.put(("", f"{type(exc).__name__}: {exc}"[:300]))

        concurrency.thread(target=work, name="hayat-research-access-check", daemon=True, context=concurrency.FRESH).start()
        self.after(100, self._collect)

    def _collect(self) -> None:
        try:
            text, error = self._results.get_nowait()
        except queue.Empty:
            if self.winfo_exists():
                self.after(100, self._collect)
            return
        self.check_button.state(["!disabled"])
        if error:
            self.status.set(f"The check could not run: {error}")
            return
        self._write(self.report, text)
        self.status.set("Checked just now.")
