"""Desktop apps by their controls, not by pixels: Windows UI Automation (the layer screen readers use).

Clicking at screen coordinates breaks when a window moves, the display scale changes or a theme
differs. UI Automation names every button, menu item, box and tab the way the app itself does, so
HAYAT can read a window, list what can be pressed, press "Save" or type into "File name" wherever
they are on screen.

* ``ui_read``: the window's title and visible text (read-only).
* ``ui_elements``: its interactive controls: name, kind, position, enabled (read-only).
* ``ui_click``: press a control by its name; several matches are offered, never guessed.
* ``ui_type``: type into a named text box and read it back.
* ``ui_keys`` (2026-12-19): press a shortcut such as Ctrl+S in a *named* window. The window is brought to the front
  and checked to be there before anything is sent, so keys never land in whatever else had the focus (the
  coordinate tools ``computer_hotkey`` and ``computer_press_key`` send to the focused window, whichever it is).

A control that is not there yet (a dialog still filling in after a click) is waited for briefly before HAYAT says
it is missing (``CONTROL_SECONDS``).

Pressing and typing go through the same "computer_input" permission and approval as the existing
coordinate click and typing tools; reading is "computer_observe", like a screenshot. With no
window named, the target is the topmost visible window that is not HAYAT itself (HAYAT is usually
in front while the owner gives the instruction).
"""
from __future__ import annotations

import logging
import os
import re
import time
from typing import Any, Callable

from app.logging import log_swallowed
from app.windows.top_windows import top_level_windows as _top_level_windows

_log = logging.getLogger(__name__)

INTERACTIVE = ("Button", "MenuItem", "Edit", "CheckBox", "RadioButton", "TabItem", "ListItem", "Hyperlink", "ComboBox", "TreeItem",
               "SplitButton", "MenuBarItem")
TEXTUAL = ("Text", "Edit", "Document", "Button", "MenuItem", "ListItem", "TabItem", "Hyperlink", "CheckBox", "RadioButton", "TreeItem",
           "DataItem", "HeaderItem", "Group", "Pane")
DEPTH = 14


def _info(element: Any) -> dict[str, Any]:
    info = element.element_info
    try:
        rect = element.rectangle()
        box = [rect.left, rect.top, rect.right, rect.bottom]
    except Exception:  # some controls have no geometry
        box = None
    return {"name": (info.name or "").strip(), "kind": info.control_type or "", "box": box,
            "enabled": bool(getattr(info, "enabled", True)), "automation_id": getattr(info, "automation_id", "") or ""}


class UIAutomation:
    #: How long a named window may take to appear. A program just launched is not in the list at once: "open the
    #: calculator and work out 1234 times 5678" launched Calculator, and the next step found "No open window matches
    #: 'calculator'" though its window opened a moment later (live, 2026-12-16).
    APPEAR_SECONDS = 3.0
    #: How long a named control may take to appear in a window that is already open (a dialog filling in).
    CONTROL_SECONDS = 2.0

    def __init__(self, desktop: Callable[[], Any] | None = None, *, send_keys: Callable[[str], None] | None = None,
                 in_front: Callable[[Any], bool] | None = None) -> None:
        self._desktop = desktop
        self._send_keys = send_keys
        self._in_front = in_front

    def desktop(self) -> Any:
        if self._desktop is not None:
            return self._desktop()
        from pywinauto import Desktop
        return Desktop(backend="uia")

    # ------------------------------------------------------------------ the window
    def window(self, window: str = "") -> Any:
        """A named window (an app such as notepad, or words of its title), else the topmost one that is not HAYAT."""
        from app.windows.applications import WindowsApplicationController
        pattern = WindowsApplicationController.TITLE_PATTERNS.get(window.strip().lower()) if window else None

        def wanted(title: str) -> bool:
            if not title.strip() or title.startswith("HAYAT") or title in ("Program Manager", "Task Switching"):
                return False
            if window:
                if pattern and not re.match(pattern, title):
                    return False
                if not pattern and window.strip().lower() not in title.lower():
                    return False
            return True

        deadline = time.monotonic() + (self.APPEAR_SECONDS if window else 0.0)
        while True:
            if self._desktop is None:
                # The windows are listed through Win32, and only the one chosen is opened through UI Automation. Asked
                # of every window from a worker thread, UI Automation also asks this process's own windows, which only
                # the busy GUI thread can answer: after 20-50 s the list came back empty, "No open window matches
                # 'calculator'" with Calculator open in front (live, 2026-12-16).
                candidates = [handle for handle, title, owner in _top_level_windows()
                              if owner != os.getpid() and wanted(title)]
            else:
                candidates = []
                for item in self.desktop().windows(visible_only=True, top_level_only=True):
                    try:
                        title = item.window_text() or ""
                    except Exception:  # a window closing while listed
                        log_swallowed(_log, "reading a window title")
                        continue
                    if wanted(title):
                        candidates.append(item)
            if candidates or time.monotonic() >= deadline:
                break
            time.sleep(0.25)
        if not candidates:
            raise LookupError(f"No open window matches {window!r}." if window else "No open window to work with besides HAYAT.")
        if self._desktop is None:
            return self.desktop().window(handle=candidates[0]).wrapper_object()
        return candidates[0]

    def _elements(self, target: Any, kinds: tuple[str, ...]) -> list[Any]:
        try:
            items = target.descendants(depth=DEPTH)
        except TypeError:  # older pywinauto: no depth argument
            items = target.descendants()
        return [item for item in items if (item.element_info.control_type or "") in kinds]

    # ------------------------------------------------------------------ reading
    def read(self, window: str = "", max_chars: int = 6000) -> dict[str, Any]:
        target = self.window(window)
        lines, seen, content_lines = [], set(), 0
        for item in self._elements(target, TEXTUAL):
            info = item.element_info
            # Accessibility values can expose the actual password behind bullets.
            try:
                if getattr(info, "is_password", False) or getattr(getattr(info, "element", None), "CurrentIsPassword", False):
                    continue
            except Exception:
                log_swallowed(_log, "checking a control's password flag")
                continue
            text = (info.name or "").strip()
            if info.control_type in ("Edit", "Document"):
                try:
                    value = item.get_value() if hasattr(item, "get_value") else ""
                    text = (value or text or "").strip()
                except Exception:
                    log_swallowed(_log, "reading a text box's value")
            if text and text not in seen:
                seen.add(text)
                lines.append(text)
                if info.control_type in ("Text", "Edit", "Document", "DataItem"):
                    content_lines += 1
        content = "\n".join(lines)
        return {"window": target.window_text(), "text": content[:max_chars], "truncated": len(content) > max_chars, "lines": len(lines),
                "read_at": time.strftime("%H:%M:%S"), "method": "Windows UI Automation", "content_lines": content_lines}

    def elements(self, window: str = "", limit: int = 120) -> dict[str, Any]:
        target = self.window(window)
        rows = []
        for item in self._elements(target, INTERACTIVE):
            row = _info(item)
            if not row["name"] and not row["automation_id"]:
                continue
            rows.append(row)
            if len(rows) >= limit:
                break
        return {"window": target.window_text(), "elements": rows, "count": len(rows),
                "basis": "Names as the app gives them to screen readers; press one with ui_click by its name."}

    # ------------------------------------------------------------------ acting
    def _match(self, target: Any, name: str, kind: str, index: int) -> Any:
        wanted = name.strip().lower().replace("&", "")
        kinds = (kind,) if kind else INTERACTIVE
        named = lambda item: (item.element_info.name or "").strip().lower().replace("&", "")
        deadline = time.monotonic() + self.CONTROL_SECONDS
        while True:  # a dialog may still be filling in its controls: wait a little before calling one missing
            items = self._elements(target, kinds)
            exact = [item for item in items if named(item) == wanted or (item.element_info.automation_id or "").lower() == wanted]
            matches = exact or [item for item in items if wanted and wanted in named(item)]
            if matches or time.monotonic() >= deadline:
                break
            time.sleep(0.25)
        if not matches:
            nearby = sorted({(item.element_info.name or "").strip() for item in items if (item.element_info.name or "").strip()})[:15]
            raise LookupError(f"No control named {name!r} in {target.window_text()!r}." + (" It has: " + ", ".join(nearby) if nearby else ""))
        if len(matches) > 1 and index < 1:
            options = "; ".join(f"{position}. {item.element_info.name} ({item.element_info.control_type})"
                                for position, item in enumerate(matches[:8], 1))
            raise LookupError(f"{len(matches)} controls match {name!r}: {options}. Say which one (index).")
        chosen = matches[max(0, index - 1)] if index else matches[0]
        if not chosen.element_info.enabled:
            raise PermissionError(f"{chosen.element_info.name!r} is greyed out (disabled) right now.")
        return chosen

    def click(self, name: str, kind: str = "", window: str = "", index: int = 0) -> dict[str, Any]:
        target = self.window(window)
        before = target.window_text()
        control = self._match(target, name, kind, index)
        label = control.element_info.name
        method = "invoke"
        try:
            control.invoke()
        except Exception:
            method = "click"
            control.click_input()
        time.sleep(.3)
        try:
            after = self.window(window).window_text() if window else before
        except LookupError:
            after = "(the window closed)"
        return {"clicked": label, "kind": control.element_info.control_type, "window": before, "window_after": after, "method": method,
                "complete": True}

    def type(self, name: str, text: str, window: str = "", replace: bool = True) -> dict[str, Any]:
        target = self.window(window)
        edits = self._elements(target, ("Edit", "ComboBox", "Document"))
        if not name and len(edits) == 1:
            control = edits[0]
        else:
            control = self._match(target, name, "Edit", 0) if name else None
        if control is None:
            raise LookupError("Name the box to type into: this window has " + str(len(edits)) + " text boxes.")
        try:
            existing = str(control.get_value() if hasattr(control, "get_value") else "")
        except Exception:
            existing = ""
        # Replacing is for single-line fields (a file name, a search box). A document or a multi-line editor is never
        # wiped: in a live check the whole text of an open Notepad tab was replaced; text there goes in at the cursor.
        single_line = control.element_info.control_type in ("Edit", "ComboBox") and "\n" not in existing and "\r" not in existing
        if replace and single_line and hasattr(control, "set_edit_text"):
            control.set_edit_text(text)
        else:
            control.type_keys(text, with_spaces=True, set_foreground=True)
        try:
            readback = control.get_value() if hasattr(control, "get_value") else ""
        except Exception:
            readback = ""
        return {"typed_into": control.element_info.name or "(text box)", "window": target.window_text(),
                "verified": bool(readback) and text in str(readback), "complete": True}

    def keys(self, keys: list[str], window: str) -> dict[str, Any]:
        """Press a shortcut in a named window, only once that window is checked to be in front."""
        if not (window or "").strip():
            raise ValueError("Name the window the keys are for (an app such as notepad, or words of its title); without one, "
                             "keys would go to whatever has the focus.")
        sequence = key_sequence(keys)
        target = self.window(window)
        title = target.window_text()
        try:
            target.set_focus()
        except Exception as exc:
            raise RuntimeError(f"{title!r} could not be brought to the front ({type(exc).__name__}); no keys were sent.") from exc
        in_front = self._in_front or _foreground_is
        if not in_front(target):
            raise RuntimeError(f"{title!r} did not come to the front, so no keys were sent: they would have gone to another window.")
        (self._send_keys or _send_keys)(sequence)
        time.sleep(.3)
        try:
            after = self.window(window).window_text()
        except LookupError:
            after = "(the window closed)"
        return {"keys": "+".join(str(key).strip() for key in keys), "window": title, "window_after": after, "sent_as": sequence,
                "in_front_checked": True, "complete": True}


#: Modifiers in pywinauto's send_keys notation. The Windows key is not one: its shortcuts act on the whole system.
MODIFIERS = {"ctrl": "^", "control": "^", "alt": "%", "shift": "+"}
SPECIAL_KEYS = {"enter": "{ENTER}", "return": "{ENTER}", "tab": "{TAB}", "esc": "{ESC}", "escape": "{ESC}", "space": "{SPACE}",
                "backspace": "{BACKSPACE}", "delete": "{DELETE}", "del": "{DELETE}", "insert": "{INSERT}", "home": "{HOME}",
                "end": "{END}", "pageup": "{PGUP}", "pagedown": "{PGDN}", "up": "{UP}", "down": "{DOWN}", "left": "{LEFT}",
                "right": "{RIGHT}", **{f"f{number}": f"{{F{number}}}" for number in range(1, 13)}}
_SYSTEM_KEYS = {"win", "windows", "lwin", "rwin", "super", "cmd", "command", "meta", "start"}


def key_sequence(keys: list[str]) -> str:
    """["ctrl", "shift", "s"] → "^+s": one key with up to three modifiers. The Windows key and Alt+F4 are refused."""
    if not isinstance(keys, list) or not 1 <= len(keys) <= 4 or not all(isinstance(key, str) for key in keys):
        raise ValueError("Give 1-4 key names, e.g. [\"ctrl\", \"s\"] or [\"f5\"].")
    names = [re.sub(r"\s+", "", key.strip().strip("{}").lower()) for key in keys]
    if _SYSTEM_KEYS & set(names):
        raise PermissionError("The Windows key acts on the whole system (the run box, locking, the desktop), not on one window: "
                              "it is not sent.")
    modifiers = list(dict.fromkeys(name for name in names if name in MODIFIERS))
    main = [name for name in names if name not in MODIFIERS]
    if len(main) != 1:
        raise ValueError("Give exactly one key besides Ctrl, Alt and Shift, e.g. [\"ctrl\", \"s\"].")
    key = main[0]
    if key == "f4" and "alt" in modifiers:
        raise PermissionError("Alt+F4 closes the window: close_application does that and checks it is gone.")
    if key in SPECIAL_KEYS:
        token = SPECIAL_KEYS[key]
    elif len(key) == 1 and (key.isalnum() or key in "-=;',./\\`[]"):
        token = "{" + key + "}" if key in "[]" else key
    else:
        raise ValueError(f"Unknown key {key!r}: use a letter, a digit, punctuation, F1-F12, Enter, Tab, Escape, Space, the "
                         "arrows, Home, End, Page Up/Down, Insert, Delete or Backspace.")
    return "".join(MODIFIERS[name] for name in modifiers) + token


def _foreground_is(target: Any) -> bool:
    import ctypes

    handle = getattr(target, "handle", None)
    return bool(handle) and int(ctypes.windll.user32.GetForegroundWindow() or 0) == int(handle)


def _send_keys(sequence: str) -> None:
    from pywinauto.keyboard import send_keys

    send_keys(sequence)


def register_ui_automation_tools(registry: Any, automation: UIAutomation | None = None) -> UIAutomation:
    automation = automation or UIAutomation()

    def obj(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
        return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}
    window = {"type": "string", "maxLength": 120, "description": "An app (notepad, chrome, excel…) or words of the window title; "
                                                                  "empty = the topmost window that is not HAYAT."}
    registry.register("ui_read", "Read a desktop window's title and visible text through Windows UI Automation (what a screen reader "
                      "hears). Read-only.", obj({"window": window, "max_chars": {"type": "integer", "minimum": 200, "maximum": 50000}}),
                      "low", "computer_observe", automation.read)
    registry.register("ui_elements", "List a desktop window's buttons, menu items, boxes, checkboxes and tabs by name, kind and position, "
                      "through Windows UI Automation. Read-only.", obj({"window": window, "limit": {"type": "integer", "minimum": 1, "maximum": 400}}),
                      "low", "computer_observe", automation.elements)
    registry.register("ui_click", "Press a button, menu item, tab or checkbox in a desktop window by its name (\"Save\", \"OK\", \"File\"), "
                      "wherever it is on screen; several matches are offered, never guessed. Approval required.",
                      obj({"name": {"type": "string", "minLength": 1, "maxLength": 120}, "kind": {"enum": ["", *INTERACTIVE]}, "window": window,
                           "index": {"type": "integer", "minimum": 0, "maximum": 50}}, ("name",)),
                      "high", "computer_input", automation.click)
    registry.register("ui_type", "Type text into a named text box in a desktop window (or its only one) and read it back. A "
                      "single-line field is replaced; a document or multi-line editor gets the text at its cursor and is never "
                      "wiped. Approval required.", obj({"name": {"type": "string", "maxLength": 120}, "text": {"type": "string", "maxLength": 20000},
                                         "window": window, "replace": {"type": "boolean"}}, ("text",)),
                      "high", "computer_input", lambda text, name='', window='', replace=True: automation.type(name, text, window, replace))
    registry.register("ui_keys", "Press a keyboard shortcut (such as Ctrl+S, F5 or Enter) in a named desktop window. The window is "
                      "brought to the front and checked to be there before the keys are sent, so they never reach another "
                      "window. The Windows key and Alt+F4 are refused. Approval required.",
                      obj({"keys": {"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 12}, "minItems": 1,
                                    "maxItems": 4},
                           "window": {**window, "minLength": 2, "description": "An app (notepad, excel…) or words of the window title."}},
                          ("keys", "window")),
                      "high", "computer_input", automation.keys)
    return automation


_WINDOW = r"(?:\s+(?:in|on|of)\s+(?:the\s+)?(?P<window>[\w .'&-]{2,60}?)(?:\s+(?:window|app|application))?)?"
_CLICK = re.compile(r"^(?:please\s+)?(?:click|tap|press|choose|select)\s+(?:on\s+)?(?:the\s+)?['\"]?(?P<name>[^'\"]{1,80}?)['\"]?"
                    r"(?:\s+(?P<kind>button|menu item|menu|tab|link|checkbox))" + _WINDOW + r"\s*[.!]?$", re.IGNORECASE)
_CLICK_BARE = re.compile(r"^(?:please\s+)?(?:click|tap)\s+(?:on\s+)?(?:the\s+)?['\"]?(?P<name>[^'\"\d][^'\"]{0,79}?)['\"]?" + _WINDOW + r"\s*[.!]?$",
                         re.IGNORECASE)
_TYPE = re.compile(r"^(?:please\s+)?(?:type|enter|write)\s+['\"](?P<text>[^'\"]{1,2000})['\"]\s+(?:in|into|in to)\s+(?:the\s+)?"
                   r"(?P<name>[\w .'&-]{1,60}?)(?:\s+(?:box|field|text box))?" + _WINDOW + r"\s*[.!]?$", re.IGNORECASE)
_READ = re.compile(r"^(?:please\s+)?(?:read|what\s+does|what(?:'s|\s+is)\s+in)\s+(?:the\s+)?(?P<window>[\w .'&-]{2,60}?)\s+(?:window|app)"
                   r"(?:\s+say)?\s*[?.!]?$", re.IGNORECASE)
_ELEMENTS = re.compile(r"^(?:please\s+)?(?:what|which|list(?:\s+the)?|show(?:\s+me)?(?:\s+the)?)\s+(?:buttons|controls|options|menus)"
                       r"(?:\s+(?:are|can\s+i\s+press))?\s+(?:in|on)\s+(?:the\s+)?(?P<window>[\w .'&-]{2,60}?)(?:\s+(?:window|app))?\s*[?.!]?$",
                       re.IGNORECASE)
_KEYS = re.compile(r"^(?:please\s+)?(?:press|hit|send|use)\s+(?:the\s+)?(?:shortcut\s+|keys?\s+)?"
                   r"(?P<keys>(?:(?:ctrl|control|alt|shift)\s*[+-]\s*){0,3}(?:f\d{1,2}|enter|return|escape|esc|tab|delete|home|end|"
                   r"page\s*up|page\s*down|[a-z0-9]))(?:\s+key)?\s+(?:in|on|to)\s+(?:the\s+)?(?P<window>[\w .'&-]{2,60}?)"
                   r"(?:\s+(?:window|app|application))?\s*[.!]?$", re.IGNORECASE)
UI_TOOL_NAMES = ("ui_read", "ui_elements", "ui_click", "ui_type", "ui_keys")
KINDS = {"button": "Button", "menu item": "MenuItem", "menu": "MenuItem", "tab": "TabItem", "link": "Hyperlink", "checkbox": "CheckBox"}


def ui_plan(goal: str) -> list[tuple[str, str, dict[str, Any]]] | None:
    """Desktop requests by control name, in plain words; None when the words are something else."""
    text = " ".join(str(goal or "").split())
    if (match := _KEYS.match(text)) and (re.search(r"[+-]", match["keys"]) or len(match["keys"]) > 1):
        # A shortcut for a named window: a single letter alone ("press a in notepad") is typing, not a shortcut.
        keys = [part for part in re.split(r"\s*[+-]\s*", match["keys"].lower().replace("page up", "pageup").replace("page down", "pagedown"))
                if part]
        window = match["window"].strip()
        return [("Press the shortcut in that window, once it is checked to be in front.", "ui_keys", {"keys": keys, "window": window}),
                ("Read the window after the shortcut, to confirm the effect.", "ui_read", {"window": window})]
    if match := _TYPE.match(text):
        window = (match["window"] or "").strip()
        return [("Type into the named box and read it back.", "ui_type",
                 {"name": match["name"].strip(), "text": match["text"], **({"window": window} if window else {})})]
    if match := _READ.match(text):
        return [("Read the window's text through UI Automation.", "ui_read", {"window": match["window"].strip()})]
    if match := _ELEMENTS.match(text):
        return [("List the window's controls through UI Automation.", "ui_elements", {"window": match["window"].strip()})]
    match = _CLICK.match(text) or _CLICK_BARE.match(text)
    if match:
        name = match["name"].strip()
        if re.fullmatch(r"\d+\s*,\s*\d+|(?:at|on)\s.*|here|there|this|that|it|them|somewhere|anywhere|the|a|an|one|button|link", name, re.IGNORECASE):
            return None  # coordinates stay with the pointer tools; "click here" names nothing
        if re.match(r"(?:web\s*)?(?:browser|page|website|site|tab's|web)\b", name, re.IGNORECASE):
            return None  # "click the browser login link" is a web page's link: the browser tools read and press those
        window = (match["window"] or "").strip()
        kind = KINDS.get((match.groupdict().get("kind") or "").lower(), "")
        arguments = {"name": name, **({"kind": kind} if kind else {}), **({"window": window} if window else {})}
        return [("Press the named control through UI Automation.", "ui_click", arguments),
                ("Read the window after pressing, to confirm the effect.", "ui_read", {"window": window} if window else {})]
    return None
