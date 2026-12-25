"""Real Tk interactions: resize, scroll, local checks and closing during work."""
import os
import threading
import time
from types import SimpleNamespace

import pytest


@pytest.fixture
def security_gui(monkeypatch):
    from tests.test_gui import _build_window, _release

    monkeypatch.setattr("app.safety.watch.summary", lambda: "Local scan fixture; no camera or microphone use observed.")
    gui = _build_window()
    gui.root.geometry("1100x800+20+20")
    gui.root.deiconify()
    try:
        yield gui
    finally:
        _release(gui)


def wait(gui, condition, seconds=10):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        gui.root.update()
        if condition():
            return
        time.sleep(.01)
    raise AssertionError("security GUI did not reach the expected condition")


def test_security_studio_checks_scroll_resize_unban_and_activity(security_gui):
    from app.security.intrusion import IntrusionShield

    gui = security_gui
    shield = IntrusionShield()
    for index in range(30):
        shield.inspect(f"203.0.113.{index + 1}", "GET", "/.env")
    shield.decoy_response("203.0.113.1", "GET", "/.env")
    gui._remote_access = SimpleNamespace(server=SimpleNamespace(shield=shield))
    gui._open_security()
    studio = gui._security_studio
    try:
        wait(gui, lambda: not studio.busy)
        assert len(studio.bans.get_children()) == 30
        assert "Live remote shield" in studio.overview.get()
        assert "1 decoy response in" in studio.overview.get()
        assert studio.bans.item("203.0.113.1", "values")[-1] == "Sent"
        assert [studio.tabs.tab(tab, "text") for tab in studio.tabs.tabs()] == ["This computer", "Links & messages", "Passwords", "After a scam", "Remote defense", "Machine scan", "Poisoning & decoys"]
        studio.tabs.select(4)
        gui.root.update()
        studio.bans.yview_moveto(1.0)
        gui.root.update()
        old_view = studio.bans.yview()
        studio.refresh_bans()
        wait(gui, lambda: not studio.busy)
        assert studio.bans.yview() == old_view
        studio.bans.selection_set("203.0.113.30")
        studio.bans.event_generate("<<TreeviewSelect>>")
        gui.root.update()
        assert "secret_probe" in studio.ban_detail.get()
        studio.unban_button.invoke()
        wait(gui, lambda: not studio.busy and len(studio.bans.get_children()) == 29)
        assert shield.banned_for("203.0.113.30") == 0
        if os.environ.get("HAYAT_SHOTS") == "1":
            from tests.test_gui_screenshots import _grab

            _grab(gui, "74-security-live-defense", studio)
        studio.check_button.invoke()
        wait(gui, lambda: not studio.busy)
        assert studio.tabs.nametowidget(studio.tabs.select()) is studio.checks_page
        assert "10/10 local checks passed" in studio.check_text.get("1.0", "end")
        assert "example.invalid" in studio.check_text.get("1.0", "end")
        assert len(shield.status()["banned"]) == 29  # diagnostics did not change owner bans
        studio.geometry("640x480+40+40")
        gui.root.update()
        assert studio.check_button.winfo_ismapped() and studio.check_text.winfo_height() > 80
        if os.environ.get("HAYAT_SHOTS") == "1":
            from tests.test_gui_screenshots import _grab

            _grab(gui, "75-security-local-checks-compact", studio)
        studio.tabs.select(studio.scan_page)
        gui.root.update()
        assert studio.scan_text.winfo_height() > 100
        assert "Snapshot taken at" in studio.scan_text.get("1.0", "end")
    finally:
        studio.destroy()


def test_slow_scan_does_not_block_controls_or_close(security_gui, monkeypatch, tmp_path):
    from app.gui_security import SecurityStudio

    gui = security_gui
    release, started, done = threading.Event(), threading.Event(), threading.Event()

    def slow_scan():
        started.set()
        release.wait(10)
        done.set()
        return "Scan finished after the window closed."

    monkeypatch.setattr("app.gui_security._ban_store", lambda: tmp_path / "empty.json")
    monkeypatch.setattr("app.safety.watch.summary", slow_scan)
    errors = []
    monkeypatch.setattr(gui.root, "report_callback_exception", lambda *args: errors.append(args))
    gui._open_security()
    studio = gui._security_studio
    try:
        wait(gui, started.is_set)
        wait(gui, lambda: "bans" not in studio._pending)
        assert "not an attack history" in studio.ban_note.get()
        assert "remote shield not running" in studio.overview.get()
        studio.check_button.invoke()
        wait(gui, lambda: "checks" not in studio._pending)
        assert "10/10" in studio.check_text.get("1.0", "end")
        assert studio.busy  # the independent slow scan is still running
        timer = studio._poll_id
        studio.destroy()
        assert studio._poll_id is None
        assert str(timer) not in gui.root.tk.call("after", "info")
        release.set()
        wait(gui, done.is_set)
        gui.root.update()
        assert not errors
        # A second window has no stale result from the closed first window.
        monkeypatch.setattr("app.safety.watch.summary", lambda: "Fresh scan")
        replacement = SecurityStudio(gui)
        wait(gui, lambda: not replacement.busy)
        assert "Fresh scan" in replacement.scan_text.get("1.0", "end")
        assert "after the window closed" not in replacement.scan_text.get("1.0", "end")
        replacement.destroy()
    finally:
        release.set()
        studio.destroy()


# ---------------------------------------------------------------------- the everyday pages (app/gui_security_pages.py, 2026-12-22)
FOUND = {"about": "all", "checked_at": "2026-12-22T10:00:00+00:00", "limits": "An intruder who hides from Windows hides from this check too.", "points": [
    {"key": "firewall", "level": "act", "says": "The Windows firewall is off on every kind of network.", "do": "Turn it on.", "page": "Windows Security → Firewall & network protection"},
    {"key": "updates", "level": "look", "says": "The last Windows update was 50 days ago.", "do": "", "page": "Windows Settings → Windows Update"},
    {"key": "antivirus", "level": "good", "says": "Microsoft Defender is on.", "do": "", "page": ""}]}


@pytest.fixture
def pages(security_gui, monkeypatch):
    """The Security window with given answers in place of this computer's, and its own clipboard."""
    from app.tools.registry import ToolResult

    gui, asked = security_gui, []
    answers = {"computer_safety_check": FOUND, "virus_scan_start": {"started": True},
               "message_check": {"verdict": "scam"}, "link_check": {"verdict": "fine"}}
    real = gui.runtime.registry.execute

    def execute(name, arguments, *args, **options):
        if name not in answers:
            return real(name, arguments, *args, **options)
        asked.append((name, arguments))
        found = answers[name]
        return ToolResult(name, False, error=found) if isinstance(found, str) else ToolResult(name, True, found)

    monkeypatch.setattr(gui.runtime.registry, "execute", execute)
    monkeypatch.setattr("app.message_check.report", lambda history: f"**A scam.** I read it with {history[0]['tool']}.")
    gui._open_security()
    studio = gui._security_studio
    held = []
    studio.pages.clipboard = SimpleNamespace(write=lambda text, private=False: held.append((text, private)) or {"verified": True}, read=lambda even_if_private=False: {"content": held[-1][0] if held else ""})
    yield SimpleNamespace(gui=gui, studio=studio, pages=studio.pages, asked=asked, answers=answers, held=held)
    studio.destroy()


def said(box):
    return box.get("1.0", "end").strip()


def words_in(widget):
    import tkinter as tk

    return " ".join([str(widget.cget("text"))] if isinstance(widget, tk.Label) else []) + " ".join(words_in(child) for child in widget.winfo_children())


def test_this_computer_shows_what_needs_the_owner_first(pages, monkeypatch):
    gui, page = pages.gui, pages.pages
    wait(gui, lambda: page.computer_head.get() == "One thing needs you.")
    assert pages.studio.tabs.tab(pages.studio.tabs.select(), "text") == "This computer"
    assert ("computer_safety_check", {"about": "all"}) in pages.asked
    rows = [words_in(row) for row in page.point_rows]
    assert "Needs you" in rows[0] and "off on every kind of network" in rows[0] and "Worth a look" in rows[1] and "Fine" in rows[2]
    followed = []
    monkeypatch.setattr(gui, "_follow_link", followed.append)
    from tkinter import ttk

    buttons = [[child for child in row.winfo_children() if isinstance(child, ttk.Button)] for row in page.point_rows]
    assert [len(found) for found in buttons] == [1, 1, 0]
    buttons[0][0].invoke()
    assert followed == ["hayat:Windows Security → Firewall & network protection"]
    pages.answers["computer_safety_check"] = {**FOUND, "points": FOUND["points"][2:]}
    page.recheck_button.invoke()
    wait(gui, lambda: page.computer_head.get() == "This computer is protected.")
    pages.answers["computer_safety_check"] = "Windows did not answer."
    page.recheck_button.invoke()
    wait(gui, lambda: "could not check this computer: Windows did not answer." in page.computer_head.get())
    assert str(page.recheck_button.cget("state")) == "normal"


def test_a_scan_is_started_from_the_page(pages):
    page = pages.pages
    page.virus_button.invoke()
    wait(pages.gui, lambda: "quick scan is running" in page.scan_note.get())
    assert page.scan_line.winfo_manager() and pages.asked[-1] == ("virus_scan_start", {})
    pages.answers["virus_scan_start"] = "Another antivirus protects this computer."
    page.virus_button.invoke()
    wait(pages.gui, lambda: page.scan_note.get() == "Another antivirus protects this computer.")


def test_a_message_and_a_link_are_checked(pages):
    page = pages.pages
    page.message_button.invoke()
    assert said(page.message_result) == "Paste a message or a link first."
    page.message.insert("1.0", "Your parcel is held. Pay 1.45 at https://royalmail-fee.top/pay")
    page.message_button.invoke()
    assert str(page.message_button.cget("state")) == "disabled"
    wait(pages.gui, lambda: "A scam. I read it with message_check." in said(page.message_result))
    assert pages.asked[-1] == ("message_check", {"message": "Your parcel is held. Pay 1.45 at https://royalmail-fee.top/pay"})
    page.clear_message()
    page.message.insert("1.0", "https://royalmail-fee.top/pay")
    page.message_button.invoke()
    wait(pages.gui, lambda: "link_check" in said(page.message_result))
    assert pages.asked[-1] == ("link_check", {"link": "https://royalmail-fee.top/pay"})


def test_a_password_is_checked_and_leaves_the_window_at_once(pages, monkeypatch):
    from app import leak_check

    looked = []
    monkeypatch.setattr(leak_check.LeakCheck, "password", lambda self, value: looked.append(value) or {"times": 4218, "weak": [], "checked_at": "now"})
    page = pages.pages
    assert page.password_entry.cget("show") == "•"
    page.password.set("Summer2024")
    page.password_button.invoke()
    assert page.password.get() == "" and page.password_said.get() == "Looking…"
    wait(pages.gui, lambda: "4,218 times" in page.password_said.get())
    assert looked == ["Summer2024"] and "Summer2024" not in page.password_said.get()
    assert not [arguments for _name, arguments in pages.asked if "Summer2024" in str(arguments)]        # no tool, so no record of it
    page.password_button.invoke()
    assert page.password_said.get() == "Type a password first."


def test_a_new_password_is_copied_privately_and_forgotten(pages, monkeypatch):
    page = pages.pages
    assert str(page.copy_button.cget("state")) == "disabled"
    page.make_button.invoke()
    made = page.made.get()
    assert len(made) == 20 and str(page.copy_button.cget("state")) == "normal"
    later = []
    monkeypatch.setattr(pages.gui.root, "after", lambda wait_for, action=None, *args: later.append((wait_for, action)) or "after#test")
    page.copy_button.invoke()
    monkeypatch.undo()
    assert pages.held == [(made, True)] and "60 seconds" in page.made_note.get()
    forget = next(action for wait_for, action in later if wait_for == 60_000)
    forget()
    assert pages.held[-1] == ("", False) and page.made_note.get() == "It is off the clipboard again."
    pages.held.append(("something the owner copied since", False))
    forget()
    assert pages.held[-1][0] == "something the owner copied since"


def test_the_steps_after_a_scam_follow_what_is_chosen(pages):
    from app.after_a_scam import CHOICES

    page = pages.pages
    assert set(page.happened) == set(CHOICES) and "Nothing chosen yet" in said(page.steps)
    page.happened["card"].set(True)
    page.happened["remote"].set(True)
    page.show_steps()
    steps = said(page.steps)
    assert 0 <= steps.index("off the internet") < steps.index("card")
    page.happened["leaked"].set(True)
    page.show_steps()
    links = [page.steps.get(*page.steps.tag_nextrange(tag, "1.0")) for tag in page.steps.tag_names() if tag.startswith("link_") and page.steps.tag_nextrange(tag, "1.0")]
    assert "Studios → Security → Passwords" in links and "haveibeenpwned.com" in links       # the places named in the steps can be clicked
    page.happened["leaked"].set(False)
    page.happened["card"].set(False)
    page.happened["remote"].set(False)
    page.show_steps()
    assert "Nothing chosen yet" in said(page.steps)


def test_every_page_fits_a_small_window(pages):
    studio = pages.studio
    studio.geometry("700x520+40+40")
    for tab in studio.tabs.tabs():
        studio.tabs.select(tab)
        pages.gui.root.update()
        page = studio.tabs.nametowidget(tab)
        assert page.winfo_ismapped() and page.winfo_height() > 200
    studio.tabs.select(1)
    pages.gui.root.update()
    assert pages.pages.message_button.winfo_ismapped() and pages.pages.message_result.winfo_height() > 60
