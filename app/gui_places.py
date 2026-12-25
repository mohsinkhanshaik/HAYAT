"""Where things are: every studio by section, and the names in HAYAT's replies that open them.

"Open Studios → Keys → Jobs" told the owner where to go and left the going to them, through a menu of 47 lines that was taller than
a laptop's screen (2026-12-22). The menu now has sections, and wherever a reply names a place it is a link.

Only the places written here can be opened. A name in a web page or a message that HAYAT quotes opens the same window and nothing
else, and Windows' pages are fixed addresses: no address is ever taken from a text."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
import logging
import re
from typing import Any

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

#: The Studios menu: (section, ((label, method of the window), …)). "name:page" calls the method with that page.
STUDIOS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    ("Everyday", (("Command Center (everything live)", "_open_command_center"), ("Searches", "_open_searches"), ("Knowledge Library", "_open_knowledge"),
                  ("Accounts & sign-in (Google, Microsoft, GitHub…)", "_open_accounts"), ("Screen & computer", "_open_workspace_tools"), ("Learn a language", "_open_learn"),
                  ("Private networking", "_open_networking"))),
    ("The world", (("Global intelligence", "_open_intelligence"), ("World atlas & video wall", "_open_atlas"), ("Explore & deep look", "_open_explore"), ("Around me (hazard radar)", "_open_radar"),
                   ("My cameras", "_open_my_cameras"), ("OSINT research", "_open_control_studio:osint"), ("Onion page navigator", "_open_onion_navigation"), ("Plate recognition (ANPR)", "_open_anpr"))),
    ("Money & work", (("Jobs (search, match, apply)", "_open_jobs"), ("Business", "_open_business"), ("HAYAT Wallet (decisions, pots, bills)", "_open_money_desk"),
                      ("Portfolio & net worth (USD)", "_open_portfolio"), ("Trade Center (crypto, stocks, world events)", "_open_markets"),
                      ("World prices (gold, oil, currencies, farm goods)", "_open_markets:World prices"), ("Web3 explorer & agentic web (Web 4.0)", "_open_web3"))),
    ("HAYAT itself", (("HAYAT's face (live, lip-synced)", "_open_face_window"), ("HAYAT's face: expression library", "_open_face_library"), ("Voice", "_open_control_studio:voice"),
                      ("Models", "_open_control_studio:models"), ("Languages & persona", "_open_languages"), ("Mind: topics, growth, scorecard", "_open_mind"), ("Learning atlas", "_open_learning_atlas"),
                      ("Tools & connections", "_open_connections"), ("Connected AI: OpenAI, Anthropic, Gemini", "_open_connected_ai"), ("Operation view", "_open_operation_preview"))),
    ("Science & pictures", (("Scientific Workbench: data, statistics, relationships", "_open_scientific_workbench"), ("Research lab: robustness, security, models", "_open_research_lab"),
                            ("Reverse engineering (REA)", "_open_reverse_engineer"), ("Replica app studio", "_open_workspace_tools:replica"), ("Local image tools", "_open_local_image_tools"),
                            ("Person detection", "_open_workspace_tools:people"), ("Enrolled people (local)", "_open_enrolled_faces"))),
    ("Safety & keys", (("Security (scams, passwords, this computer)", "_open_security"), ("Location privacy (who can see where you are)", "_open_location_privacy"), ("Router & home network", "_open_router"),
                       ("Wi-Fi sensing (CSI, movement, camera check)", "_open_sensing"), ("Keys (unlock cameras and stock prices)", "_open_keys"),
                       ("Research access (contact, robots.txt, site rules)", "_open_research_access"))),
)

#: Pages of Windows, as Windows itself names them (ms-settings: https://learn.microsoft.com/windows/apps/develop/launch/launch-settings).
WINDOWS: dict[str, str] = {
    "windows security → virus & threat protection": "windowsdefender://threat", "windows security → protection history": "windowsdefender://history",
    "windows security → firewall & network protection": "windowsdefender://network", "windows security": "windowsdefender:",
    "windows settings → windows update": "ms-settings:windowsupdate", "windows settings → device encryption": "ms-settings:deviceencryption",
    "windows settings → remote desktop": "ms-settings:remotedesktop", "windows settings → proxy": "ms-settings:network-proxy",
    "windows settings → accounts → sign-in options": "ms-settings:signinoptions", "windows settings → apps → startup": "ms-settings:startupapps",
    "windows settings → privacy & security → location": "ms-settings:privacy-location", "windows settings → privacy & security → camera": "ms-settings:privacy-webcam",
    "windows settings → privacy & security → microphone": "ms-settings:privacy-microphone", "windows settings → apps → installed apps": "ms-settings:appsfeatures",
}


def short_name(label: str) -> str:
    """"Location privacy (who can see where you are)" and "Mind: topics, growth" as a reply calls them."""
    return re.split(r"\s*[(:]", label, maxsplit=1)[0].strip().lower()


_BY_NAME: dict[str, str] = {}
for _section, _rows in STUDIOS:
    for _label, _method in _rows:
        _BY_NAME.setdefault(short_name(_label), _method)
_BY_NAME |= {"hayat wallet": "_open_money_desk", "world atlas": "_open_atlas", "web3 explorer": "_open_web3", "tools & connections": "_open_connections", "onion pages": "_open_onion_navigation"}
#: Windows whose name alone, before an arrow, is a place too ("Business → Products").
_ROOTS = ("Searches", "Private networking", "Business", "Trade Center", "Jobs", "Keys", "Security", "Global intelligence", "Location privacy", "Knowledge Library", "Mind")

#: The pages of the windows, as their tabs are called (tests/test_gui_places.py opens every one of them).
PAGES: dict[str, tuple[str, ...]] = {
    "_open_security": ("This computer", "Links & messages", "Passwords", "After a scam", "Remote defense", "Machine scan", "Poisoning & decoys"),
    "_open_keys": ("Jobs", "Cameras", "Markets"),
    "_open_jobs": ("Matches", "Applications", "Profile", "CV review", "Learn", "Sources", "Career radar"),
    "_open_business": ("Invoices", "Clients", "Leads", "Expenses", "Wallet", "Income streams", "Deep review", "Launch", "Products", "Business model"),
    "_open_money_desk": ("Decisions", "Pots", "Bills", "Rules & targets", "History"),
    "_open_markets": ("World prices", "Heatmap", "3D", "Signals", "Outlook", "Events", "Scenarios", "Calendar", "Periods"),
    "_open_web3": ("Networks & blocks", "Explorer", "DeFi", "Agentic web (Web 4.0)", "Watched addresses"),
    "_open_intelligence": ("Map", "Events", "Alerts", "Watches", "Sources", "Assessment", "Reports", "Cameras", "Resources", "Context", "Explore"),
    "_open_anpr": ("Records", "Review queue", "Vehicles", "Parking events", "Settings & privacy"),
    "_open_onion_navigation": ("Find onion sites", "Page evidence", "Links"),
    "_open_mind": ("Topics", "Goals & facts", "Development", "Scorecard", "Forecasts", "Memory & learning", "System"),
    "_open_research_lab": ("Robustness", "Cyber defence", "Software analysis", "Model discovery", "Causes", "Graph"),
    "_open_connected_ai": ("Research", "Connections", "Evidence"),
    "_open_connections": ("Explore tools", "System connections"),
    "_open_accounts": ("Connect", "Work with it"),
    "_open_networking": ("Contact", "Evidence & fit", "Outreach draft"),
    "_open_workspace_tools": ("Live screen & computer", "Person detection", "Replica app studio"),
    "_open_knowledge": ("Selected evidence", "HAYAT self-check"),
}
#: Small windows behind a button of a window: (window, what replies call it) -> the window's own method. Each only opens a form or a
#: window; "gui." marks a window of its own.
BUTTONS: dict[tuple[str, str], str] = {
    ("_open_business", "My details"): "details_form", ("_open_business", "Email setup"): "email_setup_form", ("_open_networking", "Find people"): "find_people",
    ("_open_searches", "Image research"): "open_image_research", ("_open_searches", "Onion pages"): "gui._open_onion_navigation",
}
#: Other names people use when they say "open …": (window or "view:" of the main window, what it is called, the names).
_ALSO: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("_open_jobs", "Studios → Jobs", ("job desk", "job search", "job studio", "job center", "job centre")), ("_open_money_desk", "Studios → HAYAT Wallet", ("wallet", "money desk")),
    ("_open_portfolio", "Studios → Portfolio & net worth", ("portfolio", "net worth")), ("_open_markets", "Studios → Trade Center", ("trade centre", "trading center", "trading centre", "markets")),
    ("_open_markets:World prices", "Studios → World prices", ("commodity prices", "commodities", "raw materials", "metal prices")),
    ("_open_web3", "Studios → Web3 explorer", ("web3", "agentic web")), ("_open_knowledge", "Studios → Knowledge Library", ("knowledge",)), ("_open_accounts", "Studios → Accounts & sign-in", ("accounts", "connected accounts")),
    ("_open_workspace_tools", "Studios → Screen & computer", ("computer control", "live screen")), ("_open_learn", "Studios → Learn a language", ("language course", "language lessons")),
    ("_open_networking", "Studios → Private networking", ("networking", "contacts")), ("_open_atlas", "Studios → World atlas", ("atlas", "video wall")), ("_open_explore", "Studios → Explore & deep look", ("explore", "deep look")),
    ("_open_radar", "Studios → Around me", ("radar", "hazard radar")), ("_open_my_cameras", "Studios → My cameras", ("my cameras", "cameras")), ("_open_control_studio:osint", "Studios → OSINT research", ("osint",)),
    ("_open_onion_navigation", "Studios → Onion pages", ("onion navigator", "onion sites")), ("_open_anpr", "Studios → Plate recognition", ("anpr", "number plates", "license plates")),
    ("_open_face_window", "Studios → HAYAT's face", ("face", "avatar", "hayat face", "face window")), ("_open_face_library", "HAYAT's face: expression library", ("expression library", "expressions")),
    ("_open_control_studio:voice", "Studios → Voice", ("voice settings", "voice studio", "microphone and voice")), ("_open_languages", "Studios → Languages & persona", ("languages", "persona")),
    ("_open_connections", "Studios → Tools & connections", ("connections",)), ("_open_scientific_workbench", "Studios → Scientific Workbench", ("workbench", "science workbench")), ("_open_research_lab", "Studios → Research lab", ("lab",)),
    ("_open_reverse_engineer", "Studios → Reverse engineering", ("rea",)), ("_open_local_image_tools", "Studios → Local image tools", ("image tools",)), ("_open_enrolled_faces", "Studios → Enrolled people", ("enrolled faces",)),
    ("_open_security", "Studios → Security", ("security center", "security centre")), ("_open_router", "Studios → Router & home network", ("router", "home network")), ("_open_sensing", "Studios → Wi-Fi sensing", ("wifi sensing", "sensing")),
    ("_open_keys", "Studios → Keys", ("api keys",)), ("_open_downloads", "the Downloads window", ("downloads window", "download manager")), ("_open_help", "What can HAYAT do?", ("help", "guide", "what can hayat do")),
    ("_open_features", "the list of features", ("features", "feature list", "tool finder")), ("_open_activity", "Activity", ("activity",)), ("_open_reasoning_desk", "the reasoning desk", ("reasoning desk",)),
    ("_open_team_workspace", "the worker teams", ("team", "teams of workers", "worker teams", "team workspace")), ("_open_revenue", "the income workspace", ("revenue", "income workspace", "income")), ("_open_video_studio", "the video studio", ("video studio",)),
    ("_open_vision_controls", "Vision", ("vision", "vision controls")), ("open_camera_view", "the camera preview", ("eye", "camera preview", "camera view")),
    ("_open_intelligence", "Studios → Global intelligence", ("globe", "3d globe", "earth", "3d earth", "world map", "3d world map", "news feed", "live news", "live global feed", "world monitor")),
    ("_open_business:Invoices", "Studios → Business → Invoices", ("invoices",)), ("_open_business:Clients", "Studios → Business → Clients", ("clients",)), ("_open_business:Expenses", "Studios → Business → Expenses", ("expenses",)),
    ("_open_business:Business model", "Studios → Business → Business model", ("business model", "business plan")), ("_open_mind:Goals & facts", "Studios → Mind → Goals & facts", ("goals", "goals and facts")),
    ("_open_mind:Scorecard", "Studios → Mind → Scorecard", ("scorecard",)), ("_open_mind:Development", "Studios → Mind → Development", ("development stages",)), ("_open_jobs:Applications", "Studios → Jobs → Applications", ("job applications",)),
    ("view:chat", "the chat", ("chat", "conversation")), ("view:history", "Conversations", ("history", "conversations", "chat history", "conversation history")), ("view:tasks", "Tasks", ("tasks", "task list")),
    ("view:task_graph", "the plan editor", ("plan editor",)), ("view:gallery", "the gallery", ("gallery", "image gallery")), ("view:background", "Background learning", ("background", "background learning")),
    ("view:operator", "Brain 5D", ("brain", "brain 5d", "5d brain", "brain in 5d", "brain 3d", "3d brain", "brain in 3d", "brain map", "brain mesh", "brain sphere", "living brain", "system map", "operator")), ("view:invention", "the invention studio", ("invention", "invention studio", "inventions")),
    ("view:memory", "Memory", ("memory",)), ("view:training", "Training", ("training view", "training review")), ("view:health", "Health", ("health", "system health")), ("view:improve", "Improve", ("improve",)),
    ("view:toolbox", "the toolbox", ("toolbox",)), ("view:tools", "Tools", ("tools",)), ("view:settings", "HAYAT's settings", ("hayat settings", "hayats settings")), ("studios", "the Studios menu", ("studios", "studios menu", "studio menu")),
)
_ALL_PAGES = {page for pages in PAGES.values() for page in pages} | {page for _window, page in BUTTONS}

_ARROW = r"\s*(?:→|›|>)\s*"
_NAMES = "|".join(re.escape(name) for name in sorted(_BY_NAME, key=len, reverse=True))
_PAGE = "|".join(re.escape(page) for page in sorted(_ALL_PAGES, key=len, reverse=True))
_WINDOWS = "|".join(r"\s+".join("(?:→|›|>)" if word == "→" else re.escape(word) for word in name.split()) for name in sorted(WINDOWS, key=len, reverse=True) if "→" in name)
_PLACE = re.compile(rf"\b(?i:(?P<windows>{_WINDOWS}))\b|\b(?i:Studios{_ARROW}(?P<studio>{_NAMES})(?:{_ARROW}(?P<page>{_PAGE})(?![\w&]))?)"
                    rf"|(?<!Windows )(?<!→ )(?<!> )(?<!& )\b(?P<root>{'|'.join(_ROOTS)}){_ARROW}(?P<sub>{_PAGE})(?![\w&])")
SCHEME = "hayat:"


def _page_of(method: str, name: str | None) -> str:
    """The page as its window calls it; "" when that window has no such page."""
    wanted = (name or "").casefold()
    return next((page for page in (*PAGES.get(method, ()), *(page for window, page in BUTTONS if window == method)) if page.casefold() == wanted), "")


def _places(text: str) -> Iterator[tuple[int, int, str, str]]:
    """(start, end, window or Windows address, page) for every place named in a text."""
    if not re.search(r"→|›|Studios", text):
        return
    for match in _PLACE.finditer(text):
        if match["windows"]:
            yield *match.span(), WINDOWS[re.sub(_ARROW, " → ", " ".join(match["windows"].split())).lower()], ""
            continue
        method = _BY_NAME[(match["studio"] or match["root"]).lower()]
        page = _page_of(method, match["page"] or match["sub"])
        if page or match["studio"]:                                            # "Studios → Jobs → Invoices": Jobs has no such page
            yield match.start(), match.end() if page else match.end("studio"), method, page


def places_in(text: str) -> list[tuple[int, int]]:
    """Where the names of HAYAT's windows and of Windows' pages stand in a text."""
    return [(start, end) for start, end, _where, _page in _places(text)]


def target(name: str) -> tuple[str, str]:
    """(method or Windows address, page) for a name found by places_in; ("", "") for anything else."""
    return next(((where, page) for _start, _end, where, page in _places(name)), ("", ""))


def _spoken(name: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", re.sub(r"['’]", "", str(name).casefold().replace("&", " and ").replace("-", " "))))


_SPOKEN: dict[str, tuple[str, str]] = {_spoken(name): (method, label) for method, label, names in _ALSO for name in names}
for _section, _rows in STUDIOS:
    for _label, _method in _rows:
        _SPOKEN.setdefault(_spoken(short_name(_label)), (_method, "Studios → " + re.split(r"\s*[(:]", _label, maxsplit=1)[0].strip()))


def named(name: str) -> tuple[str, str, str] | None:
    """(window, page, what it is called) for one of HAYAT's own windows, by a name the owner says: "Trade Center", "the jobs window",
    "business invoices", "the signals page of the Trade Center". None for anything else."""
    said = re.sub(r"^(?:the|my|your|hayats)\s+", "", _spoken(name))
    for wanted in dict.fromkeys((said, re.sub(r"\s+(?:window|studio|view|tab|panel|section|screen|page)$", "", said))):
        if found := _SPOKEN.get(wanted):
            return found[0], "", found[1]
    for window in sorted(_SPOKEN, key=len, reverse=True):
        method, label = _SPOKEN[window]
        rest = next((match[1] for pattern in (rf"{re.escape(window)}\s+(.+)", rf"(.+?)(?:\s+(?:page|tab))?\s+(?:of|in|from|on)\s+(?:the\s+|my\s+)?{re.escape(window)}") if (match := re.fullmatch(pattern, said))), "")
        rest = re.sub(r"^(?:in|the)\s+|\s+(?:page|tab)$", "", rest)                 # "the Trade Center in 3D"
        for page in PAGES.get(method, ()) if rest else ():
            if _spoken(page) == rest:
                return method, page, label
    return None


def open_own(gui: Any, method: str, page: str = "") -> None:
    """Open what named() found: a studio, a view of the main window, or the Studios menu itself. Called on the window's own thread."""
    if method == "studios":
        button = gui.root.nametowidget(gui._studios_menu.winfo_parent())
        gui._studios_menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
    elif method.startswith("view:"):
        gui.show_view(method[5:])
    else:
        open_named(gui, method, page)


def on_the_globe(code: str) -> bool:
    """Whether the globe has this country's outline (its map leaves out about forty small states)."""
    import json

    from app.earth_globe import ASSETS

    global _outlined
    if _outlined is None:
        try:
            _outlined = frozenset(str(country["code"]) for country in json.loads((ASSETS / "countries.json").read_text(encoding="utf-8"))["countries"])
        except (OSError, ValueError, KeyError):
            log_swallowed(_log, "reading which countries the globe has")
            _outlined = frozenset()
    return code in _outlined


_outlined: frozenset[str] | None = None


def open_globe_at(gui: Any, place: dict[str, Any]) -> None:
    """Global intelligence with its map turned to a country ("code") or to a town. Called on the window's own thread."""
    before = getattr(gui, "_intelligence_window", None)
    gui._open_intelligence()
    window = getattr(gui, "_intelligence_window", None)
    if window is None or not window.winfo_exists():
        return
    window.notebook.select(window.tabs["map"])
    if window is not before and not window._map_focus:                     # opened for this place alone: the map gets the room of the empty lists
        window.expand_map()
    window.update_idletasks()                                              # its size decides how near a country is shown
    if code := place.get("code"):
        if not window.globe_ready():
            return                                                         # the window says why
        window.go_to("country", next(index for index, country in enumerate(window._globe_earth.countries) if country["code"] == code))
        return
    window.go_to("place", (str(place["name"]).casefold(), place["name"], place.get("region", ""), place.get("country", ""), place["latitude"], place["longitude"]), source="the place search")


def with_places(segments: Iterable[Any]) -> Iterator[Any]:
    """The pieces of a formatted reply (app/gui_rich.py), with every place in them a link. Program text and web links stay as they are."""
    from dataclasses import replace

    for segment in segments:
        spans = [] if segment.href or {"md_code", "md_codeblock"} & set(segment.tags) else places_in(segment.text)
        done = 0
        for start, end in spans:
            if start > done:
                yield replace(segment, text=segment.text[done:start])
            yield replace(segment, text=segment.text[start:end], href=SCHEME + segment.text[start:end])
            done = end
        if done < len(segment.text) or not spans:
            yield replace(segment, text=segment.text[done:]) if done else segment


def _plain(text: Any) -> str:
    return re.sub(r"[^\w&]+", " ", str(text)).strip().casefold()


def show_page(window: Any, page: str) -> bool:
    """Bring up the page of a window that carries this name. Only pages are shown: no button is pressed here."""
    import tkinter as tk
    from tkinter import ttk

    wanted = _plain(page)
    if not wanted:
        return False
    for name in getattr(window, "tab_frames", None) or ():
        if _plain(name) == wanted:
            window.show_tab(name)
            return True
    waiting = [window]
    while waiting:
        widget = waiting.pop(0)
        if isinstance(widget, ttk.Notebook):
            for tab in widget.tabs():
                if _plain(widget.tab(tab, "text")) == wanted and str(widget.tab(tab, "state")) == "normal":
                    widget.select(tab)
                    reveal = getattr(window, "reveal_pages", None)
                    if reveal is not None:                      # these pages stand beside something that may not be on view now
                        reveal(widget)
                    return True
        elif isinstance(widget, ttk.Radiobutton) and "Segment" in str(widget.cget("style")) and _plain(widget.cget("text")) == wanted:
            widget.invoke()
            return True
        waiting.extend(child for child in widget.winfo_children() if not isinstance(child, tk.Toplevel))
    return False


def _windows_opened(gui: Any, before: set[Any]) -> list[Any]:
    """The windows a studio's method may have opened or brought to the front: new ones first, then the others from front to back.

    More than the first, because a preview can open beside the studio or float above it."""
    import tkinter as tk

    fresh = [child for child in gui.root.winfo_children() if isinstance(child, tk.Toplevel) and child not in before]
    gui.root.update_idletasks()
    order = [gui.root.nametowidget(name) for name in reversed(gui.root.tk.splitlist(gui.root.tk.call("wm", "stackorder", ".")))]
    return fresh + [window for window in order if window not in fresh and isinstance(window, tk.Toplevel)] or [gui.root]


def open_named(gui: Any, method: str, page: str = "") -> None:
    """Open one studio, on a page of it when one is named."""
    name, _, fixed = method.partition(":")
    button = BUTTONS.get((name, page), "")
    if button.startswith("gui."):
        getattr(gui, button[4:])()
        return
    opener = getattr(gui, name)
    if fixed or page and name == "_open_keys":  # the keys are one long list: it opens at the group or the key itself
        opener(fixed or page)
        return
    before = set(gui.root.winfo_children()) if page else set()
    opener()
    if not page:
        return
    windows = _windows_opened(gui, before)                                     # a preview may have opened beside the studio
    if button:
        if window := next((window for window in windows if hasattr(window, button)), None):
            getattr(window, button)()
    else:
        any(show_page(window, page) for window in windows)


def open_place(gui: Any, name: str) -> bool:
    """Follow a link to a place. False when the name is none of the places above."""
    where, page = target(name.removeprefix(SCHEME))
    if not where:
        return False
    if where.startswith("_"):
        open_named(gui, where, page)
        return True
    import os

    try:
        os.startfile(where)
    except OSError:
        log_swallowed(_log, "opening a page of Windows")
        os.startfile("ms-settings:windowsdefender" if where.startswith("windowsdefender") else "ms-settings:")
    return True


def fill_menu(gui: Any, menu: Any, style: dict[str, Any]) -> dict[str, Any]:
    """The Studios menu: one submenu a section. Returns them by section."""
    import tkinter as tk

    sections: dict[str, Any] = {}
    for section, rows in STUDIOS:
        sub = tk.Menu(menu, tearoff=0, **style)
        for label, method in rows:
            sub.add_command(label=label, command=lambda method=method: open_named(gui, method))
        menu.add_cascade(label=section, menu=sub)
        sections[section] = sub
    return sections
