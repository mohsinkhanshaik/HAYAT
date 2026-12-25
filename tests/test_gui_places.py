"""Where things are (app/gui_places.py): the names of windows in HAYAT's replies are links, and the Studios menu has sections."""

from __future__ import annotations

import ast
import os
from pathlib import Path
import re

import pytest

from app import gui_places
from app.gui_places import SCHEME, STUDIOS, WINDOWS, places_in, target, with_places
from app.gui_rich import markdown_segments
from tests.test_gui import _window as _window, gui as gui


def linked(text: str) -> list[tuple[str, str]]:
    return [(segment.text, segment.href) for segment in with_places(markdown_segments(text)) if segment.href]


@pytest.mark.parametrize("text, name, where", [
    ("Enter the key in Studios → Keys → Jobs, then ask again.", "Studios → Keys → Jobs", ("_open_keys", "Jobs")),
    ("Test it in Studios → Security → Passwords.", "Studios → Security → Passwords", ("_open_security", "Passwords")),
    ("Open Studios → Global intelligence and choose a layer.", "Studios → Global intelligence", ("_open_intelligence", "")),
    ("Switch it on under Studios > HAYAT's face", "Studios > HAYAT's face", ("_open_face_window", "")),
    ("Write the product in Business → Products first.", "Business → Products", ("_open_business", "Products")),
    ("Put your address in Business → My details.", "Business → My details", ("_open_business", "My details")),
    ("See Studios → Jobs → Invoices.", "Studios → Jobs", ("_open_jobs", "")),                                     # Jobs has no such page: the link leads to the window
    ("Studios → Mind: topics, growth", "Studios → Mind", ("_open_mind", "")),
    ("You find it here: Windows Security → Firewall & network protection.", "Windows Security → Firewall & network protection", ("windowsdefender://network", "")),
    ("Windows Settings → Privacy & security → Location decides that.", "Windows Settings → Privacy & security → Location", ("ms-settings:privacy-location", "")),
])
def test_a_place_in_a_reply_is_a_link(text, name, where):
    start, end = places_in(text)[0]
    assert text[start:end] == name and target(name) == where
    assert linked(text) == [(name, SCHEME + name)]
    assert "".join(segment.text for segment in with_places(markdown_segments(text))) == "".join(segment.text for segment in markdown_segments(text))


@pytest.mark.parametrize("text", ["In Word, click File → Save.", "Settings → Apps → Default apps", "The security of the business", "Trade Center", "Paris → Lyon → Marseille", "Your business → more money", "Business → Growth", "Jobs → Invoices", "windows are open", "Studios in Hollywood"])
def test_other_arrows_are_no_places(text):
    assert places_in(text) == [] and linked(text) == []


def test_program_text_and_web_links_stay_as_they_are():
    assert linked("`Studios → Keys`") == []
    assert linked("```\nStudios → Keys\n```") == []
    assert linked("[Studios → Keys](https://example.org/x)") == [("Studios → Keys", "https://example.org/x")]


def test_only_known_places_open(monkeypatch):
    opened = []
    monkeypatch.setattr(os, "startfile", opened.append, raising=False)
    for name in ("Studios → Nonsense", r"C:\Windows\System32\calc.exe", "ms-settings:reset", "windowsdefender://reboot", "https://example.org", ""):
        assert gui_places.open_place(None, SCHEME + name) is False
    assert opened == []
    assert gui_places.open_place(None, SCHEME + "Windows Settings → Windows Update") and opened == ["ms-settings:windowsupdate"]
    assert all(re.fullmatch(r"(?:ms-settings:[a-z-]+|windowsdefender:(?://(?:threat|history|network))?)", address) for address in WINDOWS.values())


def places_of_hayats_texts() -> dict[str, str]:
    """Every name of a place in the strings of the program (comments and descriptions of functions aside), and where it stands."""
    found = {}
    for path in sorted(Path(gui_places.__file__).parent.rglob("*.py")):
        if "avatar_web" in str(path):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        told = {id(node.body[0].value) for node in ast.walk(tree) if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body
                and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in told and path.name != "gui_places.py":
                for start, end in places_in(node.value):
                    found[node.value[start:end]] = f"{path.name}:{node.lineno}"
                for name in re.findall(r"Studios\s*(?:→|›|>)[^.;:(\n]*", node.value):
                    assert places_in(name), f"{path.name}:{node.lineno} names a window that does not exist: {name}"
    return found


def test_every_place_in_hayats_texts_leads_somewhere():
    """A reply that says "Business → Products" must lead there, and "Business → profile" named a page that did not exist."""
    places = places_of_hayats_texts()
    pages = {target(name) for name in places if target(name)[1]}
    assert len(places) > 25 and {("_open_security", "Passwords"), ("_open_business", "Products"), ("_open_business", "My details"), ("_open_searches", "Onion pages")} <= pages


@pytest.mark.parametrize("method", sorted(gui_places.PAGES))
def test_every_page_exists(gui, method):
    gui.root.deiconify()
    before = set(gui.root.winfo_children())
    getattr(gui, method)()
    gui.root.update()
    window = gui_places._windows_opened(gui, before)[0]
    try:
        if method == "_open_keys":
            assert {page.casefold() for page in gui_places.PAGES[method]} == set(window.groups)
            return
        for page in gui_places.PAGES[method]:
            assert gui_places.show_page(window, page), f"{type(window).__name__} has no page called {page}"
        assert not gui_places.show_page(window, "Delete everything")
    finally:
        window.destroy()
        gui.root.update()


def _on_view(window, page: str) -> bool:
    """Whether a page of that name is really seen: its notebook, or its button in a row of choices, is on the screen."""
    from tkinter import Toplevel, ttk

    waiting = [window]
    while waiting:
        widget = waiting.pop()
        waiting.extend(child for child in widget.winfo_children() if not isinstance(child, Toplevel))
        if isinstance(widget, ttk.Notebook) and widget.tabs() and widget.tab(widget.select(), "text") == page:
            return bool(widget.winfo_viewable())
        if isinstance(widget, ttk.Radiobutton) and "Segment" in str(widget.cget("style")) and str(widget.cget("text")) == page:
            return bool(widget.winfo_viewable())
    return False


@pytest.mark.parametrize("width", [1500, 1000])
def test_a_page_of_the_trade_center_opened_by_its_name_is_seen(gui, width):
    """With the signals, the 3D view or the world prices on view, "Trade Center → Outlook" changed a page nobody could see."""
    gui.root.deiconify()
    gui._open_markets()
    window = gui._markets_window
    try:
        window.geometry(f"{width}x860+0+0")
        for _ in range(5):
            gui.root.update()
        for before in ("Signals", "3D", "World prices", "Heatmap"):
            for page in ("Outlook", "Events", "Scenarios", "Calendar", "Periods"):
                gui_places.open_named(gui, "_open_markets", before)
                gui.root.update()
                gui_places.open_named(gui, "_open_markets", page)
                gui.root.update()
                assert _on_view(window, page), f"{page} after {before}, {width} pixels wide"
    finally:
        window.close()
        gui.root.update()


def test_the_buttons_open_forms(gui, monkeypatch):
    gui.root.deiconify()
    asked = []
    monkeypatch.setattr(gui, "_open_onion_navigation", lambda: asked.append("onion"))
    for (method, page), button in gui_places.BUTTONS.items():
        if button.startswith("gui."):
            gui_places.open_named(gui, method, page)
            continue
        before = set(gui.root.winfo_children())
        getattr(gui, method)()
        gui.root.update()
        window = next(window for window in gui_places._windows_opened(gui, before) if hasattr(window, button))
        monkeypatch.setattr(type(window), button, lambda self, name=button: asked.append(name))
        gui_places.open_named(gui, method, page)
        window.destroy()
        gui.root.update()
    assert sorted(asked) == ["details_form", "email_setup_form", "find_people", "onion", "open_image_research"]


@pytest.mark.parametrize("name, where, page", [
    ("brain in 3D", "view:operator", ""), ("the 3D brain", "view:operator", ""), ("your brain", "view:operator", ""), ("the globe", "_open_intelligence", ""), ("the world map", "_open_intelligence", ""),
    ("my invoices", "_open_business:Invoices", ""), ("the business plan", "_open_business:Business model", ""), ("the Trade Center in 3D", "_open_markets", "3D"), ("my goals", "_open_mind:Goals & facts", ""),
    ("the signals page of the Trade Center", "_open_markets", "Signals"), ("business invoices", "_open_business", "Invoices"),
])
def test_a_window_has_the_names_people_use(name, where, page):
    """"Open the brain in 3D" looked for a program of that name (on screen, 2026-12-24)."""
    assert gui_places.named(name)[:2] == (where, page)


def test_every_other_name_leads_to_a_page_that_exists(gui):
    for method, label, names in gui_places._ALSO:
        window, _, page = method.partition(":")
        if window.startswith("_open") and page and window != "_open_control_studio":
            assert callable(getattr(gui, window)) and page in gui_places.PAGES[window] and label.startswith("Studios → "), names
    assert gui_places.named("word") is None and gui_places.named("invoice for Ana") is None


def test_every_studio_opens_a_real_window_and_is_found_by_name(gui):
    from app.gui_features import feature_inventory

    labels = [label for _section, rows in STUDIOS for label, _method in rows]
    assert len(labels) == len(set(labels)) >= 44 and max(len(rows) for _section, rows in STUDIOS) <= 12       # a menu that fits every screen
    assert all(callable(getattr(gui, method.partition(":")[0])) for _section, rows in STUDIOS for _label, method in rows)
    assert list(gui._studio_sections) == [section for section, _rows in STUDIOS]
    for (_section, rows), menu in zip(STUDIOS, gui._studio_sections.values()):
        assert [menu.entrycget(index, "label") for index in range(menu.index("end") + 1)] == [label for label, _method in rows]
    keys = {row.key.split(":", 1)[1] for row in feature_inventory(gui)}
    assert not {method for _section, rows in STUDIOS for _label, method in rows} - keys - {"_open_control_studio:voice"}


def test_the_menu_opens_the_window_of_its_line(gui, monkeypatch):
    called = []
    monkeypatch.setattr(gui, "_open_jobs", lambda: called.append("jobs"))
    monkeypatch.setattr(gui, "_open_control_studio", lambda page: called.append(page))
    gui._studio_sections["Money & work"].invoke(0)
    gui._studio_sections["HAYAT itself"].invoke("Models")
    assert called == ["jobs", "models"]


def test_a_click_in_the_chat_opens_the_page(gui, monkeypatch):
    gui.root.deiconify()
    gui._append("assistant", "HAYAT\nYour firewall is fine. Test a password in Studios → Security → Passwords, or read https://example.org/a.")
    gui.root.update()
    ranges = {tag: gui.chat.tag_nextrange(tag, "1.0") for tag in gui.chat.tag_names() if tag.startswith("source_")}
    assert "Studios → Security → Passwords" in [gui.chat.get(*found) for found in ranges.values() if found]
    opened = []
    monkeypatch.setattr(gui, "_open_source", opened.append)
    assert gui._follow_link(SCHEME + "Studios → Security → Passwords") == "break" and opened == []
    studio = gui._security_studio
    try:
        assert studio.tabs.tab(studio.tabs.select(), "text") == "Passwords"
        gui._follow_link("https://example.org/a")
        assert opened == ["https://example.org/a"]
    finally:
        studio.destroy()


def test_the_keys_window_opens_at_a_group(gui):
    gui.root.deiconify()
    gui_places.open_place(gui, "Studios → Keys → Jobs")
    gui.root.update()
    window = next(child for child in gui.root.winfo_children() if type(child).__name__ == "KeysWindow")
    try:
        group = window.groups["jobs"]
        assert 0 <= group.winfo_rooty() - window.winfo_rooty() < window.winfo_height(), "the group's title is on screen"
    finally:
        window.destroy()


def test_a_panel_can_have_links_too(gui):
    import tkinter as tk

    from app.gui_rich import insert_markdown

    box, followed = tk.Text(gui.root), []
    insert_markdown(box, "Turn it on: **Windows Security → Virus & threat protection**. See [the guide](https://example.org/g).", follow=followed.append)
    tags = [tag for tag in box.tag_names() if tag.startswith("link")]
    assert [box.get(*box.tag_nextrange(tag, "1.0")) for tag in sorted(tags)] == ["Windows Security → Virus & threat protection", "the guide"]
    insert_markdown(plain := tk.Text(gui.root), "Windows Security → Virus & threat protection")
    assert not [tag for tag in plain.tag_names() if tag.startswith("link")]
    box.destroy()
    plain.destroy()
