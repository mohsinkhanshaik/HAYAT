"""The Security window's everyday pages: is this computer protected, is this message a scam, is this password known to thieves, and
what to do when it has already happened.

The same checks answer in chat (app/computer_safety.py, app/message_check.py, app/after_a_scam.py). Passwords are the exception: a
chat is saved, so they are only looked at here (app/leak_check.py), and nothing on this page is written anywhere."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any

from app.computer_safety import verdict
from app.gui_intelligence_parts import FlowRow
from app.gui_output import DisplayVar
from app.gui_panels import ScrollableColumn
from app.gui_rich import insert_markdown, style_markdown
from app.gui_theme import DarkScrolledText

#: How a point of the computer check is shown: its colour and its word (never the colour alone).
LEVELS = {"act": ("ALERT", "Needs you"), "look": ("GOLD", "Worth a look"), "good": ("OLIVE_SOFT", "Fine"), "unknown": ("MUTED", "Not known")}
#: A copied password leaves the clipboard after this many seconds, if it is still there.
CLIPBOARD_SECONDS = 60


class SafetyPages:
    """``studio`` is the Security window: it gives the frames, the worker threads and the look."""

    def __init__(self, studio: Any) -> None:
        self.studio, self.gui, self.p = studio, studio.gui, studio.palette
        from app.perception.clipboard import ClipboardManager

        self.clipboard = ClipboardManager()
        self._computer_page()
        self._message_page()
        self._password_page()
        self._scam_page()

    # ------------------------------------------------------------------ shared
    def _tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """A tool's output, through the same registry the chat uses: its rules and its record apply here too."""
        registry = self.gui.runtime.registry
        if name not in registry.names():
            raise RuntimeError("This check isn't available in this copy of HAYAT.")
        result = registry.execute(name, arguments)
        if not result.success:
            raise RuntimeError(str(result.error or "The check did not finish."))
        return result.output

    def _follow(self, address: str) -> None:
        self.gui._follow_link(address)

    def _text_result(self, parent: tk.Misc) -> tk.Text:
        box = DarkScrolledText(parent, wrap="word", bg=self.p.BLACK, fg=self.p.WHITE, font=("Segoe UI", 10), padx=14, pady=12, relief="flat", state="disabled", spacing3=3)
        style_markdown(box, self.p, 10)
        return box

    def _show(self, box: tk.Text, text: str) -> None:
        box.configure(state="normal")
        box.delete("1.0", "end")
        insert_markdown(box, text, follow=self._follow)
        box.configure(state="disabled")
        box.yview_moveto(0)

    def _line(self, parent: tk.Misc, variable: tk.Variable | None = None, text: str = "", *, strong: bool = False, colour: str = "") -> tk.Label:
        label = tk.Label(parent, textvariable=variable, text=text, bd=0, padx=0, bg=parent.cget("bg"), fg=colour or (self.p.WHITE if strong else self.p.MUTED),
                         font=("Segoe UI Semibold", 12) if strong else ("Segoe UI", 10), anchor="w", justify="left", wraplength=600)
        label.bind("<Configure>", lambda event: label.configure(wraplength=max(200, event.width - 6)), add="+")
        return label

    # ------------------------------------------------------------------ this computer
    def _computer_page(self) -> None:
        page, p = self.studio._tab("This computer"), self.p
        top = tk.Frame(page, bg=p.PANEL)
        top.pack(fill="x", pady=(0, 6))
        buttons = tk.Frame(top, bg=p.PANEL)
        buttons.pack(side="right", anchor="n")
        self.recheck_button = ttk.Button(buttons, text="Check again", style="Hayat.TButton", command=self.check_computer)
        self.recheck_button.pack(side="right")
        self.virus_button = ttk.Button(buttons, text="Scan for viruses", style="Hayat.TButton", command=self.scan_for_viruses)
        self.virus_button.pack(side="right", padx=(0, 6))
        self.computer_head = DisplayVar(self.studio, "Asking Windows about its protection…")
        self._line(top, self.computer_head, strong=True).pack(side="left", fill="x", expand=True)
        self.scan_note = DisplayVar(self.studio, "")
        self.scan_line = self._line(page, self.scan_note, colour=p.GOLD_SOFT)
        self.points = ScrollableColumn(page, p, width=400)
        self.points.pack(fill="both", expand=True)
        self.limits = self._line(page, text="HAYAT reads this from Windows and changes nothing. An intruder who hides from Windows hides from this check too.")
        self.limits.pack(fill="x", side="bottom", pady=(6, 0), before=self.points)
        self.point_rows: list[tk.Frame] = []

    def check_computer(self) -> None:
        self.recheck_button.configure(state="disabled")
        self.studio._work("computer", lambda: self._tool("computer_safety_check", {"about": "all"}), "Asking Windows about its protection", self._show_computer, self._computer_failed)

    def _computer_failed(self, error: Exception) -> None:
        self.recheck_button.configure(state="normal")
        self.computer_head.set(f"I could not check this computer: {error}")

    def _show_computer(self, found: dict[str, Any]) -> None:
        self.recheck_button.configure(state="normal")
        for row in self.point_rows:
            row.destroy()
        self.point_rows = [self._point(point) for point in found["points"]]
        self.computer_head.set(verdict(found["points"]))
        self.points.canvas.yview_moveto(0)

    def _point(self, point: dict[str, str]) -> tk.Frame:
        p = self.p
        tone, word = LEVELS[point["level"]]
        row = tk.Frame(self.points.body, bg=p.PANEL)
        row.pack(fill="x", pady=(0, 6), padx=(0, 6))
        tk.Frame(row, bg=getattr(p, tone), width=4).pack(side="left", fill="y")
        words = tk.Frame(row, bg=p.PANEL, padx=12, pady=8)
        if point["page"]:
            opener = ttk.Button(row, text="Open in Windows", style="Hayat.TButton", command=lambda: self._follow("hayat:" + point["page"]))
            opener.pack(side="right", padx=10)
        words.pack(side="left", fill="both", expand=True)
        tk.Label(words, text=word, bg=p.PANEL, fg=getattr(p, tone), font=("Segoe UI Semibold", 9), anchor="w").pack(fill="x")
        says = self._line(words, text=point["says"], colour=p.WHITE)
        says.pack(fill="x")
        if point["do"]:
            self._line(words, text=point["do"]).pack(fill="x")
        return row

    def scan_for_viruses(self) -> None:
        self.virus_button.configure(state="disabled")
        self.studio._work("viruses", lambda: self._tool("virus_scan_start", {}), "Starting Windows' virus scan", self._scan_started, self._scan_failed)

    def _say_scan(self, text: str) -> None:
        self.virus_button.configure(state="normal")
        self.scan_note.set(text)
        if not self.scan_line.winfo_manager():
            self.scan_line.pack(fill="x", pady=(0, 6), before=self.points)

    def _scan_started(self, found: dict[str, Any]) -> None:
        self._say_scan(("Windows' quick scan is running. It usually takes a few minutes; you can go on working. " if found.get("started") else "The quick scan I started before is still running. ")
                       + "Windows locks away what it finds; “Check again” shows the result.")

    def _scan_failed(self, error: Exception) -> None:
        self._say_scan(str(error))

    # ------------------------------------------------------------------ links and messages
    def _message_page(self) -> None:
        page, p = self.studio._tab("Links & messages"), self.p
        self._line(page, text="Is this a scam?", strong=True).pack(fill="x")
        self._line(page, text="Paste a message, an e-mail or a link, with the sender's address or number if you have it. Nothing in it is opened.").pack(fill="x", pady=(0, 6))
        self.message = tk.Text(page, height=7, wrap="word", undo=True, bg=p.BLACK, fg=p.WHITE, insertbackground=p.WHITE, font=("Segoe UI", 10), padx=10, pady=8, relief="flat",
                               highlightthickness=1, highlightbackground=p.EDGE, highlightcolor=p.ROYAL_SOFT)
        self.message.pack(fill="x")
        self.message.bind("<Control-Return>", lambda _event: (self.check_message(), "break")[1])
        row = tk.Frame(page, bg=p.PANEL)
        row.pack(fill="x", pady=8)
        self.message_button = ttk.Button(row, text="Check it", style="HayatAccent.TButton", command=self.check_message)
        self.message_button.pack(side="left")
        ttk.Button(row, text="Clear", style="Hayat.TButton", command=self.clear_message).pack(side="left", padx=6)
        self.message_result = self._text_result(page)
        self.message_result.pack(fill="both", expand=True)

    def clear_message(self) -> None:
        self.message.delete("1.0", "end")
        self._show(self.message_result, "")
        self.message.focus_set()

    def check_message(self) -> None:
        text = self.message.get("1.0", "end").strip()
        if not text:
            self._show(self.message_result, "Paste a message or a link first.")
            self.message.focus_set()
            return
        self.message_button.configure(state="disabled")
        self._show(self.message_result, "Reading it…")
        self.studio._work("message", lambda: self._judged(text), "Reading the message for signs of a scam", self._message_done, self._message_failed)

    def _judged(self, text: str) -> str:
        from app.link_check import links_in
        from app.message_check import MOST, report

        links = links_in(text)
        alone = len(links) == 1 and len(text.split()) == 1
        name, arguments = ("link_check", {"link": links[0]}) if alone else ("message_check", {"message": text[:MOST]})
        output = self._tool(name, arguments)
        return report([{"tool": name, "result": {"success": True, "output": output}, "verification": {"passed": True}}]) or "I found nothing to say about this."

    def _message_done(self, text: str) -> None:
        self.message_button.configure(state="normal")
        self._show(self.message_result, text)

    def _message_failed(self, error: Exception) -> None:
        self.message_button.configure(state="normal")
        self._show(self.message_result, f"I could not check this: {error}")

    # ------------------------------------------------------------------ passwords
    def _password_page(self) -> None:
        page, p = self.studio._tab("Passwords"), self.p
        column = ScrollableColumn(page, p, width=400)
        column.pack(fill="both", expand=True)
        body = column.body

        def card(title: str, text: str) -> tk.Frame:
            frame = tk.Frame(body, bg=p.PANEL, padx=14, pady=12)
            frame.pack(fill="x", pady=(0, 8), padx=(0, 6))
            self._line(frame, text=title, strong=True).pack(fill="x")
            self._line(frame, text=text).pack(fill="x", pady=(2, 8))
            return frame

        known = card("Is my password known to thieves?",
                     "Your password stays on this computer: only the first five characters of a check value go to Have I Been Pwned's list of leaked passwords. Nothing is kept.")
        row = tk.Frame(known, bg=p.PANEL)
        row.pack(fill="x")
        self.password = tk.StringVar(self.studio, "")
        self.password_entry = ttk.Entry(row, textvariable=self.password, show="•", font=("Segoe UI", 11))
        self.password_button = ttk.Button(row, text="Check it", style="HayatAccent.TButton", command=self.check_password)
        self.password_button.pack(side="right", padx=(8, 0))
        self.shown = tk.BooleanVar(self.studio, False)
        ttk.Checkbutton(row, text="Show", variable=self.shown,
                        command=lambda: self.password_entry.configure(show="" if self.shown.get() else "•")).pack(side="right", padx=(8, 0))
        self.password_entry.pack(side="left", fill="x", expand=True)
        self.password_entry.bind("<Return>", lambda _event: self.check_password())
        self.password_said = DisplayVar(self.studio, "")
        self.password_line = self._line(known, self.password_said, colour=p.WHITE)
        self.password_line.pack(fill="x", pady=(8, 0))

        new = card("A new one that nobody can guess", "From Windows' random numbers: about 1,000,000,000,000,000,000,000 are possible. Put it in your password manager, and use it for one account only.")
        row = tk.Frame(new, bg=p.PANEL)
        row.pack(fill="x")
        self.made = tk.StringVar(self.studio, "")
        self.make_button = ttk.Button(row, text="Make one", style="Hayat.TButton", command=self.make_one)
        self.make_button.pack(side="left")
        self.copy_button = ttk.Button(row, text="Copy", style="Hayat.TButton", command=self.copy_made, state="disabled")
        self.copy_button.pack(side="right")
        self.made_entry = ttk.Entry(row, textvariable=self.made, state="readonly", font=("Cascadia Mono", 12), justify="center")
        self.made_entry.pack(side="left", fill="x", expand=True, padx=8)
        self.made_note = DisplayVar(self.studio, "")
        self._line(new, self.made_note).pack(fill="x", pady=(6, 0))

        address = card("Was my e-mail address in a leak?", "The site that knows lets people look, not programs. It is free, and it is run by a security researcher together with several countries' police.")
        ttk.Button(address, text="Open haveibeenpwned.com", style="Hayat.TButton", command=self.open_site).pack(anchor="w")

    def open_site(self) -> None:
        from app.leak_check import SITE

        self.gui._open_source(SITE)

    def check_password(self) -> None:
        value = self.password.get()
        self.password.set("")                       # off the screen at once; the worker has the only copy
        if not value:
            self._password_answer("look", "Type a password first.")
            self.password_entry.focus_set()
            return
        self.password_button.configure(state="disabled")
        self._password_answer("unknown", "Looking…")

        def look() -> tuple[str, str]:
            from app.leak_check import LeakCheck, said
            from app.research.fetcher import PublicFetcher

            return said(LeakCheck(PublicFetcher("HAYAT-LeakCheck/1.0", timeout=12)).password(value))

        self.studio._work("password", look, "Looking in the list of leaked passwords", lambda found: self._password_answer(*found), lambda error: self._password_answer("unknown", str(error)))

    def _password_answer(self, level: str, text: str) -> None:
        self.password_button.configure(state="disabled" if text == "Looking…" else "normal")
        self.password_line.configure(fg=getattr(self.p, LEVELS[level][0]))
        self.password_said.set(text)

    def make_one(self) -> None:
        from app.leak_check import make_password

        self.made.set(make_password())
        self.copy_button.configure(state="normal")
        self.made_note.set("")

    def copy_made(self) -> None:
        value = self.made.get()
        if not value:
            return
        done = self.clipboard.write(value, private=True)
        self.made_note.set(f"Copied, and kept out of Windows' clipboard history. In {CLIPBOARD_SECONDS} seconds I take it off the clipboard again." if done.get("verified") else
                           "Another program is using the clipboard. Try again in a moment.")
        self.gui.root.after(CLIPBOARD_SECONDS * 1000, lambda: self._forget(value))

    def _forget(self, value: str) -> None:
        """Take a copied password off the clipboard, unless something else was copied since."""
        if self.clipboard.read(even_if_private=True).get("content") == value:
            self.clipboard.write("")
            if not self.studio._closed:
                self.made_note.set("It is off the clipboard again.")

    # ------------------------------------------------------------------ after a scam
    def _scam_page(self) -> None:
        from app.after_a_scam import CHOICES

        page, p = self.studio._tab("After a scam"), self.p
        self._line(page, text="What did they get?", strong=True).pack(fill="x")
        self._line(page, text="Choose everything that fits. The steps come in the order that counts; nothing is sent anywhere.").pack(fill="x", pady=(0, 4))
        choices = FlowRow(page, p.PANEL, gap=6, height=40)
        choices.pack(fill="x", pady=(0, 6))
        self.happened: dict[str, tk.BooleanVar] = {}
        for name, words in CHOICES.items():
            chosen = self.happened[name] = tk.BooleanVar(self.studio, False)
            choices.add(ttk.Checkbutton(choices, text=words, variable=chosen, command=self.show_steps))
        self.steps = self._text_result(page)
        self.steps.pack(fill="both", expand=True)
        self.show_steps()

    def show_steps(self) -> None:
        from app import after_a_scam

        chosen = [name for name in after_a_scam.CASES if name in self.happened and self.happened[name].get()]
        self._show(self.steps, after_a_scam.reply(chosen, most=len(chosen)) if chosen else
                   "Nothing chosen yet. If money or card details are gone, call your bank first and come back here afterwards.")
