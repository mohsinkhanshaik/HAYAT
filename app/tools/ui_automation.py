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

Tk, Java and game windows, remote desktops and toolbars a program draws itself name nothing. There, and only there,
HAYAT looks at the window's picture instead (app/perception/by_sight.py): "click Save" finds the word Save in it, "click
the gear" the drawn gear, and the reply says that it was found by sight and whether the window changed (2026-12-22).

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


class NotNamed(LookupError):
    """No control of the window carries the name asked for."""


#: What Windows itself names in every window: a window that names only these names nothing.
_FRAME = {"system", "minimize", "minimise", "maximize", "maximise", "restore", "close", "system menu bar", "application", "title bar"}


#: What is said when several fit; the owner answers with it (``which_one``), and the planner knows the argument by it.
WHICH_ONE = "Say which one, for example “the second one” (index 2)."


_SAID = {"Button": "button", "MenuItem": "menu", "Edit": "text box", "CheckBox": "checkbox", "RadioButton": "choice", "TabItem": "tab", "ListItem": "item", "Hyperlink": "link", "ComboBox": "list", "TreeItem": "item",
         "SplitButton": "button", "MenuBarItem": "menu"}


def _where(item: Any, target: Any) -> str:
    """", at the top right": where a control lies in its window, to tell two of the same name apart."""
    from app.perception.looking import where_in

    try:
        inner, outer = item.rectangle(), target.rectangle()
        wide, high = outer.right - outer.left, outer.bottom - outer.top
        return ", " + where_in((inner.left - outer.left, inner.top - outer.top, inner.right - outer.left, inner.bottom - outer.top), wide, high)
    except Exception:                                                          # some controls have no geometry
        return ""


def _ticked(control: Any) -> bool | None:
    """Whether a checkbox or switch is on; None for a control that is neither on nor off."""
    try:
        return {0: False, 1: True}.get(int(control.get_toggle_state()))
    except Exception:                                                          # a plain button has no such state
        return None


def literal_keys(text: str) -> str:
    """Text in pywinauto's notation as it stands. There + ^ % are Shift, Ctrl and Alt, ~ is Enter and brackets are groups:
    "50% (a + b)" pressed Alt and lost its spaces, and a text holding "%{F4}" would have closed the window. A character
    beyond 16 bits (an emoji) goes as the two halves Windows wants."""
    units = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-16-le", "surrogatepass")
    plain = "".join(chr(int.from_bytes(units[at:at + 2], "little")) for at in range(0, len(units), 2))
    return re.sub(r"[+^%~(){}]", lambda match: "{" + match[0] + "}", plain).replace("\n", "{ENTER}").replace("\t", "{TAB}")


class UIAutomation:
    #: How long a named window may take to appear. A program just launched is not in the list at once: "open the
    #: calculator and work out 1234 times 5678" launched Calculator, and the next step found "No open window matches
    #: 'calculator'" though its window opened a moment later (live, 2026-12-16).
    APPEAR_SECONDS = 3.0
    #: How long a named control may take to appear in a window that is already open (a dialog filling in).
    CONTROL_SECONDS = 2.0

    def __init__(self, desktop: Callable[[], Any] | None = None, *, send_keys: Callable[[str], None] | None = None,
                 in_front: Callable[[Any], bool] | None = None, sight: Any = None) -> None:
        self._desktop = desktop
        self._send_keys = send_keys
        self._in_front = in_front
        self.sight = sight              # app/perception/by_sight.Sight, for windows that name nothing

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
        title, method = target.window_text(), "Windows UI Automation"
        if not content_lines and self._names_nothing(lines, title) and (seen_words := self._seen(target, "words")):
            content, method = seen_words, "read from the window's picture"
            lines = [line for line in seen_words.splitlines() if line.strip()]
            content_lines = len(lines)
        return {"window": title, "text": content[:max_chars], "truncated": len(content) > max_chars, "lines": len(lines),
                "read_at": time.strftime("%H:%M:%S"), "method": method, "content_lines": content_lines}

    @staticmethod
    def _names_nothing(names: list[str], title: str) -> bool:
        """Whether a window names no more than Windows does for every window (its title and the buttons of its frame)."""
        return sum(name.strip().lower() not in _FRAME and name.strip() != title.strip() for name in names) < 3

    def _seen(self, target: Any, what: str) -> Any:
        """What the window's picture shows ("words" or "labels"); empty without eyes or when it won't be looked at."""
        handle = getattr(target, "handle", None)
        if self.sight is None or not handle:
            return ""
        try:
            return getattr(self.sight, what)(int(handle))
        except Exception:
            log_swallowed(_log, "looking at a window that names nothing")
            return ""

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
        title = target.window_text()
        if self._names_nothing([row["name"] for row in rows], title) and (seen := self._seen(target, "labels")):
            rows = [{"name": found.text, "kind": "words in the picture", "box": None, "enabled": True, "automation_id": ""} for found in seen[:limit]]
            return {"window": title, "elements": rows, "count": len(rows),
                    "basis": "This program names none of its controls. These are the words its window shows; ui_click finds them there."}
        return {"window": title, "elements": rows, "count": len(rows),
                "basis": "Names as the app gives them to screen readers; press one with ui_click by its name."}

    # ------------------------------------------------------------------ acting
    def _match(self, target: Any, name: str, kind: str, index: int) -> Any:
        wanted = name.strip().lower().replace("&", "")
        kinds = (kind,) if kind else INTERACTIVE
        named = lambda item: (item.element_info.name or "").strip().lower().replace("&", "")
        deadline = time.monotonic() + self.CONTROL_SECONDS
        while True:  # a dialog may still be filling in its controls: wait a little before calling one missing
            items = self._elements(target, kinds)
            matches = [item for item in items if named(item) == wanted or (item.element_info.automation_id or "").lower() == wanted]
            # Then as whole words of a longer name, then as the beginning of one: "red" is no part of "Shared folders".
            for shape in (rf"(?<!\w){re.escape(wanted)}(?!\w)", rf"(?<!\w){re.escape(wanted)}") if wanted and not matches else ():
                matches = matches or [item for item in items if (len(wanted) > 3 or shape.endswith(r"(?!\w)")) and re.search(shape, named(item))]
            if matches or time.monotonic() >= deadline:
                break
            time.sleep(0.25)
        if not matches:
            nearby = sorted({(item.element_info.name or "").strip() for item in items if (item.element_info.name or "").strip()})[:15]
            raise NotNamed(f"No control named {name!r} in {target.window_text()!r}." + (" It has: " + ", ".join(nearby) if nearby else ""))
        if len(matches) > 1 and not index:
            options = "; ".join(f"{position}. {item.element_info.name} ({_SAID.get(item.element_info.control_type, item.element_info.control_type)}{_where(item, target)})"
                                for position, item in enumerate(matches[:8], 1))
            raise LookupError(f"{len(matches)} controls match {name!r} in {target.window_text()!r}: {options}. {WHICH_ONE}")
        if index > len(matches):
            raise LookupError(f"There are only {len(matches)} controls that match {name!r} in {target.window_text()!r}.")
        chosen = matches[index - 1 if index > 0 else index]
        if not chosen.element_info.enabled:
            raise PermissionError(f"{chosen.element_info.name!r} is greyed out (disabled) right now.")
        return chosen

    def click(self, name: str, kind: str = "", window: str = "", index: int = 0, how: str = "", to: str = "") -> dict[str, Any]:
        """Press a control. ``how``: "double" or "right"; ``to``: "on" or "off" for something that is ticked or not."""
        target = self.window(window)
        before = target.window_text()
        try:
            control = self._match(target, name, kind, index)
        except NotNamed as missing:
            return self._press_by_sight(target, before, name, index, window, missing, how)
        label = control.element_info.name
        ticked = _ticked(control) if to else None
        if ticked is not None and ticked == (to == "on"):
            return {"clicked": label, "kind": control.element_info.control_type, "window": before, "window_after": before, "method": "none",
                    "already": to, "complete": True}
        method = {"double": "double click", "right": "right click"}.get(how, "invoke")
        try:
            {"double": control.double_click_input, "right": control.right_click_input}[how]() if how else control.toggle() if ticked is not None else control.invoke()
        except Exception:
            if how:
                raise
            method = "click"
            control.click_input()
        time.sleep(.3)
        return {"clicked": label, "kind": control.element_info.control_type, "window": before, "window_after": self._after(window, before),
                "method": method, **({"to": to} if to and _ticked(control) == (to == "on") else {}), "complete": True}

    def _after(self, window: str, before: str) -> str:
        """The title of a named window after something was done in it."""
        try:
            return self.window(window).window_text() if window else before
        except LookupError:
            return "(the window closed)"

    def _press_by_sight(self, target: Any, before: str, name: str, index: int, window: str, missing: NotNamed, how: str = "") -> dict[str, Any]:
        """A control the program doesn't name, found and pressed in the window's picture."""
        handle = getattr(target, "handle", None)
        if self.sight is None or not handle:
            raise missing
        from app.perception.by_sight import NotSeen

        try:
            pressed = self.sight.press(int(handle), name, index, how)
        except NotSeen as unseen:
            raise LookupError(f"{missing} {unseen}") from unseen
        return {"clicked": pressed["clicked"], "kind": "", "window": before, "window_after": "(the window closed)" if pressed["window_gone"] else self._after(window, before),
                "method": "by sight", "found_by": pressed["found_by"], "changed": pressed["changed"], **({"how": how} if how else {}), "complete": True}

    def type(self, name: str, text: str, window: str = "", replace: bool = True) -> dict[str, Any]:
        target = self.window(window)
        edits = self._elements(target, ("Edit", "ComboBox", "Document"))
        handle = getattr(target, "handle", None)
        if not edits and self.sight is not None and handle:                    # the program names no text box at all
            typed = self.sight.type(int(handle), name, text, replace, self._send_keys or _send_keys)
            return {"typed_into": typed["typed_into"], "window": target.window_text(), "verified": typed["verified"], "method": "by sight",
                    "found_by": typed["found_by"], "complete": True}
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
            control.type_keys(literal_keys(text), with_spaces=True, set_foreground=True)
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

    send_keys(sequence, with_spaces=True, pause=.01 if len(sequence) > 60 else .05)


def register_ui_automation_tools(registry: Any, automation: UIAutomation | None = None) -> UIAutomation:
    automation = automation or UIAutomation()

    def obj(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
        return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}
    window = {"type": "string", "maxLength": 120, "description": "An app (notepad, chrome, excel…) or words of the window title; "
                                                                  "empty = the topmost window that is not HAYAT."}
    registry.register("ui_read", "Read a desktop window's title and visible text through Windows UI Automation (what a screen reader "
                      "hears); of a program that names nothing, from the window's picture. Read-only.", obj({"window": window, "max_chars": {"type": "integer", "minimum": 200, "maximum": 50000}}),
                      "low", "computer_observe", automation.read)
    registry.register("ui_elements", "List a desktop window's buttons, menu items, boxes, checkboxes and tabs by name, kind and position, "
                      "through Windows UI Automation; of a program that names nothing, the words its window shows. Read-only.", obj({"window": window, "limit": {"type": "integer", "minimum": 1, "maximum": 400}}),
                      "low", "computer_observe", automation.elements)
    registry.register("ui_click", "Press a button, menu item, tab or checkbox in a desktop window by its name (\"Save\", \"OK\", \"File\"), "
                      "wherever it is on screen; several matches are offered, never guessed. What the program doesn't name is found by "
                      "sight: its words, or what it looks like (\"the gear icon\", \"the magnifying glass\"). Approval required.",
                      obj({"name": {"type": "string", "minLength": 1, "maxLength": 120}, "kind": {"enum": ["", *INTERACTIVE]}, "window": window,
                           "index": {"type": "integer", "minimum": -1, "maximum": 50, "description": "Which of several: 1 is the first, -1 the last."},
                           "how": {"enum": ["", "double", "right"], "description": "A double or a right click instead of a press."},
                           "to": {"enum": ["", "on", "off"], "description": "For a checkbox or switch: how it should be afterwards."}}, ("name",)),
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


_IN_WINDOW = r"\s+(?:in|on|of|inside)\s+(?:the\s+|my\s+)?(?P<window>[\w .'&-]{2,60}?)(?:\s+(?:window|app|application|program))?"
_WINDOW = rf"(?:{_IN_WINDOW})?"
_HOW = r"(?:(?P<how>double|right)[\s-]?)?"
#: A control's name with or without quotation marks, straight or curly. An apostrophe inside a word belongs to it: "click Don't save".
_CHARACTER = r"(?:[^'\"“”‘’]|(?<=\w)['’](?=\w))"
_OPEN, _SHUT = r"['\"“‘]?", r"['\"”’]?"
#: A text to type in its quotation marks; “It's me” may hold an apostrophe.
_WORDS = (r"(?:\"(?P<text>[^\"]{1,2000})\"|“(?P<text2>[^”]{1,2000})”|'(?P<text3>(?:[^']|(?<=\w)'(?=\w)){1,2000})'|‘(?P<text4>(?:[^’]|(?<=\w)’(?=\w)){1,2000})’)")
_CLICK = re.compile(rf"^(?:please\s+)?{_HOW}(?:click|tap|press|hit|push|choose|select)\s+(?:on\s+)?(?:the\s+)?(?:(?P<nth>first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last)\s+)?{_OPEN}(?P<name>{_CHARACTER}{{1,80}}?){_SHUT}"
                    r"(?:\s+(?P<kind>button|menu item|menu|tab|link|checkbox|check box|icon|option|item|entry|symbol|switch))" + _WINDOW + r"\s*[.!]?$", re.IGNORECASE)
_CLICK_BARE = re.compile(rf"^(?:please\s+)?{_HOW}(?:click|tap)\s+(?:on\s+)?(?:the\s+)?{_OPEN}(?P<name>(?!\d){_CHARACTER}{{1,80}}?){_SHUT}" + _WINDOW + r"\s*[.!]?$",
                         re.IGNORECASE)
#: "Tick Remember me in Login", "untick the box Remember me", "turn on the Dark mode switch in Settings".
_BOX = r"(?:check\s?box|tick\s?box|box|option|toggle|switch|setting)"
_TICK = re.compile(rf"^(?:please\s+)?(?:(?P<on>tick|check)|(?P<off>untick|uncheck)|(?:turn|switch)\s+(?:(?P<up>on)|off))\s+(?:the\s+)?(?P<box1>{_BOX}\s+)?{_OPEN}(?P<name>{_CHARACTER}{{2,80}}?){_SHUT}(?P<box2>\s+{_BOX})?"
                   + _WINDOW + r"\s*[.!]?$", re.IGNORECASE)
_PRESS_BARE = re.compile(rf"^(?:please\s+)?(?:press|hit|push)\s+(?:on\s+)?(?:the\s+)?{_OPEN}(?P<name>(?!\d){_CHARACTER}{{1,60}}?){_SHUT}" + _IN_WINDOW + r"\s*[.!]?$", re.IGNORECASE)
_MENU = re.compile(rf"^(?:please\s+)?open\s+(?:the\s+)?{_OPEN}(?P<name>[\w &-]{{2,40}}?){_SHUT}\s+menu" + _IN_WINDOW + r"\s*[.!]?$", re.IGNORECASE)
_TYPE = re.compile(r"^(?:please\s+)?(?:type|enter|write)\s+" + _WORDS + r"\s+(?:in|into|in to)\s+(?:the\s+)?"
                   r"(?P<name>[\w .'&-]{1,60}?)(?:\s+(?:box|field|text box))?" + _WINDOW + r"\s*[.!]?$", re.IGNORECASE)
#: Without quotation marks only when the box is called one: "type Anna into the name field", "fill in the city box with Leeds".
_TYPE_BARE = re.compile(r"^(?:please\s+)?(?:type|enter|put)\s+(?P<text>\S.{0,400}?)\s+(?:in|into|in to)\s+(?:the\s+)?(?P<name>[\w .'&-]{1,60}?)\s+(?:text\s+)?(?:box|field)"
                        + _WINDOW + r"\s*[.!]?$", re.IGNORECASE)
_FILL = re.compile(r"^(?:please\s+)?fill\s+(?:in\s+|out\s+)?(?:the\s+)?(?P<name>[\w .'&-]{1,60}?)\s+(?:text\s+)?(?:box|field)\s+(?:in\s+)?with\s+(?:" + _WORDS + r"|(?P<bare>[^'\"“”‘’].{0,400}?))"
                   + _WINDOW + r"\s*[.!]?$", re.IGNORECASE)
_READ = re.compile(r"^(?:please\s+)?(?:read|what\s+does|what(?:'s|\s+is)\s+in)\s+(?:the\s+)?(?P<window>[\w .'&-]{2,60}?)\s+(?:window|app)"
                   r"(?:\s+say)?\s*[?.!]?$", re.IGNORECASE)
_ELEMENTS = re.compile(r"^(?:please\s+)?(?:(?:what|which|list(?:\s+the)?|show(?:\s+me)?(?:\s+the)?)\s+(?:buttons|controls|options|menus)"
                       r"(?:\s+(?:are(?:\s+there)?|can\s+(?:i|you)\s+(?:press|click)|does\s+it\s+have))?|what\s+can\s+(?:i|you)\s+(?:press|click(?:\s+on)?))\s+(?:in|on)\s+(?:the\s+)?(?P<window>[\w .'&-]{2,60}?)(?:\s+(?:window|app))?\s*[?.!]?$",
                       re.IGNORECASE)
_KEYS = re.compile(r"^(?:please\s+)?(?:press|hit|send|use)\s+(?:the\s+)?(?:shortcut\s+|keys?\s+)?"
                   r"(?P<keys>(?:(?:ctrl|control|alt|shift)\s*[+-]\s*){0,3}(?:f\d{1,2}|enter|return|escape|esc|tab|delete|home|end|"
                   r"page\s*up|page\s*down|[a-z0-9]))(?:\s+key)?\s+(?:in|on|to)\s+(?:the\s+)?(?P<window>[\w .'&-]{2,60}?)"
                   r"(?:\s+(?:window|app|application))?\s*[.!]?$", re.IGNORECASE)
UI_TOOL_NAMES = ("ui_read", "ui_elements", "ui_click", "ui_type", "ui_keys")
KINDS = {"button": "Button", "menu item": "MenuItem", "menu": "MenuItem", "tab": "TabItem", "link": "Hyperlink", "checkbox": "CheckBox", "check box": "CheckBox"}
_NTH = {word: at for at, word in enumerate(("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"), 1)} | {"last": -1}
_WHICH = re.compile(r"(?i)^\W*(?:(?:please|click|press|take|choose|i\s+mean|i\s+want|it['’]?s)\s+)*(?:on\s+)?(?:the\s+|number\s+|no\.?\s*|#\s*)?(?P<n>first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|\d{1,2})(?:st|nd|rd|th)?(?:\s+(?:one|button|link))?(?:\s+please)?\W*$")


_PROGRAMS = {"explorer", "file explorer", "paint", "photos", "settings", "windows settings", "task manager", "control panel", "firefox", "brave", "opera", "vlc", "steam", "obs", "gimp", "blender", "notepad++",
             "visual studio", "visual studio code", "vs code", "acrobat", "word", "wordpad", "powershell", "terminal", "slack", "skype", "audacity", "libreoffice", "snipping tool", "camera", "clock", "maps", "store"}


def _is_a_program(name: str) -> bool:
    from app.windows.applications import WindowsApplicationController

    return name.strip().lower() in _PROGRAMS or name.strip().lower() in WindowsApplicationController.TITLE_PATTERNS


def which_one(text: str, choice: dict[str, Any]) -> int:
    """Which of the places just offered is meant ("the second one", "3", "the last"), or 0."""
    match = _WHICH.match(str(text or ""))
    number = 0 if match is None else _NTH.get(match["n"].lower()) or int(match["n"]) if match["n"].isdigit() or match["n"].lower() in _NTH else 0
    return number if number == -1 or 1 <= number <= int(choice.get("count") or 0) else 0


def offered(event: dict[str, Any]) -> dict[str, Any]:
    """What was offered when several controls fit, kept so that "the second one" can be pressed; {} otherwise."""
    error = str((event.get("result") or {}).get("error") or "")
    found = re.search(r"(\d+) (?:controls match|places in the window say) ", error)
    if event.get("tool") != "ui_click" or WHICH_ONE not in error or not found:
        return {}
    return {"arguments": dict(event.get("arguments") or {}), "count": int(found[1]), "at": time.time()}


def _meant(session: Any, text: str) -> dict[str, Any] | None:
    """The arguments of the press that was waiting for a choice, once this message makes it."""
    choice = getattr(session, "pending_choice", None) or {}
    if not choice or time.time() - float(choice.get("at") or 0) > 300 or "“the second one”" not in str(getattr(session, "last_response", "")):
        return None
    number = which_one(text, choice)
    return {**choice["arguments"], "index": number} if number else None


def _said(match: re.Match[str]) -> str:
    """The words to type, whichever quotation marks they stood in."""
    return next((value for key, value in match.groupdict().items() if value and (key.startswith("text") or key == "bare")), "")


def ui_plan(goal: str, session: Any = None) -> list[tuple[str, str, dict[str, Any]]] | None:
    """Desktop requests by control name, in plain words; None when the words are something else."""
    text = " ".join(str(goal or "").split())
    if chosen := _meant(session, text):
        window = str(chosen.get("window") or "")
        return [("Press the one that was chosen.", "ui_click", chosen), ("Read the window after pressing, to confirm the effect.", "ui_read", {"window": window} if window else {})]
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
                 {"name": match["name"].strip(), "text": _said(match), **({"window": window} if window else {})})]
    if match := _FILL.match(text) or _TYPE_BARE.match(text):
        window = (match["window"] or "").strip()
        return [("Type into the named box and read it back.", "ui_type",
                 {"name": match["name"].strip(), "text": _said(match).strip(), **({"window": window} if window else {})})]
    if match := _READ.match(text):
        return [("Read the window's text through UI Automation.", "ui_read", {"window": match["window"].strip()})]
    if match := _ELEMENTS.match(text):
        return [("List the window's controls through UI Automation.", "ui_elements", {"window": match["window"].strip()})]
    match = _TICK.match(text)
    if match and not re.match(r"(?i)(?:office|score|set|plot|number)\b", match["name"]) and (
            match["box1"] or match["box2"] or (match["window"] or re.search("['\"“‘]", text)) and re.match(r"(?i)(?:please\s+)?(?:un|tick)", text)):
        window = (match["window"] or "").strip()
        return [("Set the named checkbox.", "ui_click", {"name": match["name"].strip(), "to": "on" if match["on"] or match["up"] else "off", **({"window": window} if window else {})}),
                ("Read the window after pressing, to confirm the effect.", "ui_read", {"window": window} if window else {})]
    match = _CLICK.match(text)
    if match and not match["window"] and match["kind"].lower() not in KINDS and re.match(r"(?i)(?:please\s+)?(?:choose|select)\b", text):
        return None                                                          # "choose the cheapest option" is about a decision
    match = match or _CLICK_BARE.match(text) or _MENU.match(text)
    if match is None and (pressing := _PRESS_BARE.match(text)) and _is_a_program(pressing["window"]):
        match = pressing                                                     # "press the magnifying glass in Explorer"; "hit the gym in Leeds" is none
    if match:
        named = match.groupdict()
        name = match["name"].strip()
        if re.fullmatch(r"\d+\s*,\s*\d+|(?:at|on)\s.*|here|there|this|that|it|them|somewhere|anywhere|the|a|an|one|button|link", name, re.IGNORECASE):
            return None  # coordinates stay with the pointer tools; "click here" names nothing
        if re.match(r"(?:web\s*)?(?:browser|page|website|site|tab's|web)\b", name, re.IGNORECASE):
            return None  # "click the browser login link" is a web page's link: the browser tools read and press those
        window = (match["window"] or "").strip()
        kind = "MenuItem" if match.re is _MENU else KINDS.get((named.get("kind") or "").lower(), "")
        nth = _NTH.get((named.get("nth") or "").lower(), 0)
        arguments = {"name": name, **({"kind": kind} if kind else {}), **({"window": window} if window else {}), **({"index": nth} if nth else {}), **({"how": named["how"].lower()} if named.get("how") else {})}
        return [("Press the named control through UI Automation.", "ui_click", arguments),
                ("Read the window after pressing, to confirm the effect.", "ui_read", {"window": window} if window else {})]
    return None


# ---------------------------------------------------------------------- the reply
_GROUPS = {"Button": "Buttons", "SplitButton": "Buttons", "MenuItem": "Menus", "MenuBarItem": "Menus", "TabItem": "Tabs", "Edit": "Text boxes", "ComboBox": "Lists to choose from",
           "CheckBox": "Checkboxes", "RadioButton": "Choices", "Hyperlink": "Links", "ListItem": "Items", "TreeItem": "Items"}
_ALSO_READ = re.compile(r"(?i)\b(?:read|says?|tell|what|show\s+me|result|see)\b")


def told(history: list[dict[str, Any]], goal: str = "") -> str:
    """What was read or pressed, in sentences; "" when another tool took part or a step failed."""
    steps = [(str(event.get("tool")), event.get("result") or {}) for event in history or [] if event.get("tool")]
    if not steps or any(tool not in UI_TOOL_NAMES or not result.get("success") or not isinstance(result.get("output"), dict) for tool, result in steps):
        return ""
    pressed = any(tool in ("ui_click", "ui_type", "ui_keys") for tool, _result in steps)
    parts = []
    for tool, result in steps:
        value = result["output"]
        window = str(value.get("window") or "the window")
        if tool == "ui_click":
            did = {"double click": "double-clicked", "right click": "right-clicked"}.get(str(value.get("method")), {"double": "double-clicked", "right": "right-clicked"}.get(str(value.get("how")), "pressed"))
            state = {"on": "is ticked now", "off": "is not ticked any more"}.get(str(value.get("to")), "")
            parts.append(f"**{value.get('clicked')}** in {window} was already {'ticked' if value['already'] == 'on' else 'not ticked'}, so I left it as it is." if value.get("already")
                         else f"**{value.get('clicked')}** in {window} {state}." if state else f"I {did} **{value.get('clicked')}** in {window}." + _afterwards(value, window) + _by_sight(value))
        elif tool == "ui_type":
            parts.append(f"I typed it into **{value.get('typed_into')}** in {window}" + (", and it stands there now." if value.get("verified") else ". I couldn't read it back there, so please check that it arrived."))
        elif tool == "ui_keys":
            parts.append(f"I pressed {value.get('keys')} in {window}." + _afterwards(value, window))
        elif tool == "ui_read" and (not pressed or _ALSO_READ.search(goal)):
            shown = "\n".join(line for line in str(value.get("text") or "").splitlines() if line.strip())
            note = " (read from its picture, so a letter may be wrong)" if "picture" in str(value.get("method")) else ""
            parts.append(f"**{window}** shows{note}:\n\n{shown}" + ("\n\nThere is more in it than fits here." if value.get("truncated") else "") if shown else f"{window} shows no text I can read.")
        elif tool == "ui_elements":
            parts.append(_listed(value, window))
    return "\n\n".join(parts)


_SEVERAL = re.compile(r"(?s)(?P<n>\d+) (?:controls match|places in the window say) '(?P<name>.*?)'(?: in '(?P<window>.*?)')?: (?P<options>.+?)\. Say which one,")
_MISSING = re.compile(r"(?s)No control named '(?P<name>.*?)' in '(?P<window>.*?)'\.(?: It has: (?P<has>.*?))?(?P<looked> I looked at the window's picture.*)?$")
_NO_WINDOW = re.compile(r"No open window matches '(?P<window>.*?)'")
_GREY = re.compile(r"'(?P<name>.*?)' is greyed out")


def not_done(history: list[dict[str, Any]]) -> str:
    """Why the last press or typing didn't happen, as a person would say it, with what to do next; "" for anything else."""
    last = next((event for event in reversed(history or []) if event.get("tool")), {})
    result = last.get("result") or {}
    error = str(result.get("error") or "")
    if last.get("tool") not in UI_TOOL_NAMES or result.get("success") or not error:
        return ""
    if found := _SEVERAL.search(error):
        where = f"in {found['window']}" if found["window"] else "in the window"
        options = "\n".join(f"- {option}" for option in re.split(r"; (?=\d+\. )", found["options"]))
        return f"“{found['name']}” is there {found['n']} times {where}:\n\n{options}\n\nWhich one do you mean? Say for example “the second one”."
    if found := _MISSING.search(error):
        named = [name.strip() for name in (found["has"] or "").split(",") if name.strip().lower() not in _FRAME and name.strip()]
        return (f"I don't see “{found['name']}” in {found['window']}" + (", neither by its name nor in its picture." if found["looked"] else ".")
                + (" It has: " + ", ".join(named) + "." if named else ""))
    if found := _NO_WINDOW.search(error):
        return f"No window of “{found['window']}” is open, so there was nothing to press. Once it is open, ask me again."
    if found := _GREY.search(error):
        return f"“{found['name']}” is greyed out there right now, so it can't be pressed."
    return ""


def _afterwards(value: dict[str, Any], window: str) -> str:
    after = str(value.get("window_after") or window)
    return " The window closed." if after == "(the window closed)" else f" The window is now called “{after}”." if after != window else ""


def _by_sight(value: dict[str, Any]) -> str:
    if value.get("method") != "by sight":
        return ""
    way = "by its words" if value.get("found_by") == "words" else "by what it looks like"
    then = {True: "The window changed after that.", False: "The window looks the same as before, so it may not have reacted."}.get(value.get("changed"), "")  # type: ignore[arg-type]
    return f" The program doesn't name it, so I found it {way} in the window's picture. {then}".rstrip()


def _listed(value: dict[str, Any], window: str) -> str:
    rows = [row for row in value.get("elements") or [] if row.get("name")]
    if not rows:
        return f"I found nothing to press in {window}."
    if rows[0].get("kind") == "words in the picture":
        return (f"{window} names none of its controls. These are the words it shows:\n\n" + " · ".join(str(row["name"]) for row in rows[:80])
                + "\n\nSay “click …” with one of them, or say what an icon looks like, and I look for it there.")
    groups: dict[str, list[str]] = {}
    for row in rows:
        names = groups.setdefault(_GROUPS.get(str(row.get("kind")), "Other"), [])
        name = str(row["name"]) + ("" if row.get("enabled", True) else " (greyed out)")
        if name not in names:
            names.append(name)
    return f"What can be pressed in {window}:\n\n" + "\n".join(f"- **{kind}:** " + ", ".join(names[:40]) + (f" and {len(names) - 40} more" if len(names) > 40 else "") for kind, names in groups.items())
