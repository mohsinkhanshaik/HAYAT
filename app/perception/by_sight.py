"""Finding a button by looking at its window, where the program names nothing (app/tools/ui_automation.py).

Windows UI Automation knows the controls of most programs by name. Tk, Java and game windows, remote desktops and toolbars that a
program draws itself name nothing: "click Save" ended in "No control named 'Save'" in front of a window that said Save in large
letters. Here the window's picture is used instead:

* a control with words on it is found by Windows' own text recogniser, which also says where each word stands;
* one without words ("the gear", "the play button") is found by HAYAT's brain, which has to recognise it a second time from close up;
* two places that fit are never chosen between: they are named, and the owner picks.

A press by sight goes only to the window that was looked at: it is brought to the front, the point is checked to belong to it, and
a second picture tells whether anything changed.
"""
from __future__ import annotations

import logging
import re
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

Box = tuple[int, int, int, int]
Word = tuple[str, Box]

#: Interface text is small, so a window is read enlarged, and twice: a word that stands alone on a button is missed at one size and
#: read at another ("Close" and "Leads" at three times their size, not at two). A picture wider than this is read once.
SIZES, WIDEST = (2, 3), 2600
PLACE_TOKENS = 400


class NotSeen(LookupError):
    """Nothing in the window's picture is what was asked for."""


class SeveralSeen(LookupError):
    """More than one place fits; ``places`` holds them from top to bottom."""

    def __init__(self, message: str, places: list[Found]) -> None:
        super().__init__(message)
        self.places = places


@dataclass(frozen=True)
class Found:
    box: Box
    text: str            # what stands there, or what it is
    how: str             # "words" or "picture"

    @property
    def middle(self) -> tuple[int, int]:
        return (self.box[0] + self.box[2]) // 2, (self.box[1] + self.box[3]) // 2


# ---------------------------------------------------------------------- words and where they stand
def read_words(picture: Any, recogniser: Any = None, sizes: tuple[int, ...] = ()) -> list[list[Word]]:
    """The picture's lines of text, each word with its place, from every reading (the same words may come more than once).
    Empty when Windows has no text recogniser."""
    if recogniser is None:
        from app.perception.camera.ocr import WindowsMediaOcr

        recogniser = WindowsMediaOcr()
    if not recogniser.available:
        return []
    lines: list[list[Word]] = []
    with tempfile.TemporaryDirectory(prefix="hayat-sight-") as folder:
        for times in (sizes or SIZES) if picture.width <= WIDEST else (1,):
            path = Path(folder) / f"window-{times}.png"
            shown = picture.resize((picture.width * times, picture.height * times), 3) if times > 1 else picture
            shown.convert("RGB").save(path, compress_level=1)
            lines += [[(text, tuple(round(edge / times) for edge in box)) for text, box in line] for line in recogniser.words(path)]
    return lines


def labels(lines: list[list[Word]]) -> list[Found]:
    """The words that stand together: "Save   Cancel   Help" in one row are three labels."""
    found = []
    for line in lines:
        group: list[Word] = []
        for word in sorted(line, key=lambda item: item[1][0]):
            if group:
                high = max(1, group[-1][1][3] - group[-1][1][1], word[1][3] - word[1][1])
                if word[1][0] - group[-1][1][2] > .8 * high:
                    found.append(_together(group))
                    group = []
            group.append(word)
        if group:
            found.append(_together(group))
    return found


def _together(words: list[Word]) -> Found:
    boxes = [box for _text, box in words]
    return Found((min(box[0] for box in boxes), min(box[1] for box in boxes), max(box[2] for box in boxes), max(box[3] for box in boxes)), " ".join(text for text, _box in words), "words")


#: Letters a text recogniser takes for one another.
_ALIKE = str.maketrans({"0": "o", "1": "l", "i": "l", "|": "l", "!": "l", "5": "s", "8": "b", "é": "e", "è": "e", "ü": "u", "ö": "o", "ä": "a"})


def plain(text: str) -> str:
    """A label without what doesn't count: case, dots, arrows, the letters that look alike."""
    return re.sub(r"[^\w]+", "", str(text or "").casefold()).translate(_ALIKE).replace("rn", "m").replace("vv", "w")


def _says(text: str, name: str) -> str:
    """The label's words when they are this name and nothing else, or "". A drawn icon beside them is often read as a letter or two."""
    wanted, words = plain(name), text.split()
    while len(words) > 1 and not re.search(r"\w", words[0]) and words[0] not in name:
        words = words[1:]
    ways = [words] + ([words[1:]] if len(words) > 1 and len(plain(words[0])) <= 2 else []) + ([words[:-1]] if len(words) > 1 and len(plain(words[-1])) <= 1 else [])
    brackets = re.compile(r"[()\[\]{}<>/]")
    return next((said for said in map(" ".join, ways) if plain(said) == wanted and (brackets.search(name) or not brackets.search(said.strip("()[]{}<>/ ")))), "")


def _spelled(text: str) -> str:
    """A label as it is written, so that "Zoom +" and "Zoom -" are two."""
    return " ".join(re.sub(r"[—–−]", "-", text.casefold()).split()).strip(" .…:▾▼⌄")


def named(lines: list[list[Word]], name: str, picture: Any = None) -> list[Found]:
    """The places that carry this name: whole labels first, then the words within a longer one, then a label misread by a letter."""
    wanted = plain(name)
    if not wanted:
        return []
    every = labels(lines)
    if whole := _once([Found(found.box, said, found.how) for found in every if (said := _says(found.text, name))], name):
        # Of several, the one written exactly so; the one that begins with a capital, as labels do and running text doesn't; the one in a
        # box of its own, as a button is and a heading isn't.
        for better in (lambda found: _spelled(found.text) == _spelled(name), lambda found: found.text.lstrip("•·-—* ")[:1].isupper(), lambda found: picture is not None and boxed(picture, found.box)):
            if len(whole) > 1 and (fitting := [found for found in whole if better(found)]):
                whole = fitting
        return whole
    inside = []
    count = len(name.split())
    for line in lines:
        words = sorted(line, key=lambda item: item[1][0])
        for size in {count, count + 1, max(1, count - 1)}:                     # "Log in" may be read as "Login", and "Setup" as "Set up"
            inside += [_together(words[start:start + size]) for start in range(len(words) - size + 1) if plain("".join(text for text, _box in words[start:start + size])) == wanted]
    if inside:
        return _once(inside, name)
    if len(wanted) >= 5:
        close = [(SequenceMatcher(None, plain(found.text), wanted).ratio(), found) for found in every]
        best = max((score for score, _found in close), default=0.0)
        if best >= .84:
            return _once([found for score, found in close if score >= best - .02], name)
    return []


def boxed(picture: Any, box: Box) -> bool:
    """Whether these words stand in a small box of their own colour or with its own frame, as on a button or a tab."""
    import numpy as np

    left, top, right, bottom = box
    high = max(8, bottom - top)
    pixels = np.asarray(picture.convert("RGB"), dtype=np.int16)
    tall, wide = pixels.shape[:2]
    top, bottom, left, right = max(1, top - 2), min(tall - 2, bottom + 2), max(1, left - 2), min(wide - 2, right + 2)
    if right <= left or bottom <= top:
        return False
    ground = np.median(np.concatenate([pixels[top, left:right], pixels[bottom, left:right]]), axis=0)

    def runs(line: Any) -> int:
        """How far the ground's colour goes on along a line of pixels."""
        other = np.abs(line - ground).max(axis=1) > 14
        return int(other.argmax()) if other.any() else len(line)

    middle = (left + right) // 2
    above, below = runs(pixels[max(0, top - 4 * high):top, middle][::-1]), runs(pixels[bottom:bottom + 4 * high, middle])
    level = (top + bottom) // 2
    before, after = runs(pixels[level, max(0, left - 16 * high):left][::-1]), runs(pixels[level, right:right + 16 * high])
    return above + below + high <= 3.6 * high and before + after <= 16 * high


def field_beside(picture: Any, label: Box) -> Box | None:
    """The box to type into that belongs to a label: the nearest one to its right, else the one below it.

    A field is a flat area of one to three lines' height with an edge all round; the ground around it goes on much further."""
    import numpy as np

    pixels = np.asarray(picture.convert("RGB"), dtype=np.int16)
    tall, wide = pixels.shape[:2]
    left, top, right, bottom = label
    high = max(9, bottom - top)

    def run(line: Any, ground: Any) -> int:
        other = np.abs(line - ground).max(axis=1) > 10
        return int(other.argmax()) if other.any() else len(line)

    def box_at(x: int, y: int) -> Box | None:
        if not (2 <= x < wide - 2 and 2 <= y < tall - 2):
            return None
        ground = pixels[y, x]
        above, below = y - run(pixels[:y, x][::-1], ground), y + run(pixels[y:, x], ground)
        row = min(above + 2, below - 1)                                        # just under the upper edge, where no text stands
        before, after = x - run(pixels[row, :x][::-1], ground), x + run(pixels[row, x:], ground)
        fits = 1.15 * high <= below - above <= 3.6 * high and after - before >= 3.5 * high and above > 0 and below < tall
        return (before, above, after, below) if fits and (before > 3 or after < wide - 3) else None     # the ground between two rows runs from edge to edge

    for step in range(4, 26 * high, max(3, high // 3)):
        if (box := box_at(right + step, (top + bottom) // 2)) and box[0] >= right - 3:
            return box
    for step in range(3, 4 * high, 3):
        for along in (5, 9 * high, 16 * high):                                 # what already stands in the field hides its ground at the left
            if (box := box_at(left + along, bottom + step)) and box[1] >= bottom - 3 and abs(box[0] - left) <= 2 * high:
                return box
    return None


def _once(places: list[Found], name: str) -> list[Found]:
    """One place for what several readings found, in the wording closest to the name."""
    kept: list[Found] = []
    for place in sorted(places, key=lambda found: _spelled(found.text) != _spelled(name)):
        if not any(place.box[0] < other.box[2] and other.box[0] < place.box[2] and place.box[1] < other.box[3] and other.box[1] < place.box[3] for other in kept):
            kept.append(place)
    return sorted(kept, key=lambda found: (found.box[1], found.box[0]))


# ---------------------------------------------------------------------- what has no words
CLOSE_UP = "This is one icon or control of a program's window, enlarged. Could it be this: {name}? Look at its shape. Reply with one word only: YES or NO."


def by_brain(picture: Any, name: str, see: Callable[[str, Any, int], str]) -> list[Found]:
    """The places where the brain sees this control and, looking again from close up, still does. ``see(prompt, picture, most)``."""
    from app.perception.looking import PLACES, boxes

    thing = re.sub(r"(?i)^(?:the|an?|my)\s+", "", name.strip())
    if not re.search(r"(?i)\b(?:button|icon|control|symbol|box|tab|link|menu|switch|arrow|cross|slider|checkbox|field)\b", thing):
        thing += " button or icon"
    found = boxes(see(PLACES.format(thing=thing), picture, PLACE_TOKENS), *picture.size)
    sure = []
    for box in found[:6]:
        if (box[2] - box[0]) * (box[3] - box[1]) > .25 * picture.width * picture.height:
            continue                                                          # a quarter of the window is no control
        if re.match(r"\W*yes\b", see(CLOSE_UP.format(name=name.strip()), _close_up(picture, box), 8), re.I):
            sure.append(Found(box, name.strip(), "picture"))
    return sure


def _close_up(picture: Any, box: Box) -> Any:
    """The control alone, with a little of what is around it, enlarged. The brain's places are a few pixels off: a frame drawn
    along them cut through small icons, and it no longer knew them (a calendar, 3 of 3 times)."""
    across, down = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    wide, high = max(26, 1.7 * (box[2] - box[0])) / 2, max(26, 1.7 * (box[3] - box[1])) / 2
    part = picture.crop((max(0, round(across - wide)), max(0, round(down - high)), min(picture.width, round(across + wide)), min(picture.height, round(down + high)))).convert("RGB")
    times = max(1, round(420 / max(part.size)))
    return part.resize((part.width * times, part.height * times), 1)


# ---------------------------------------------------------------------- finding
def find(picture: Any, name: str, *, see: Callable[[str, Any, int], str] | None = None, index: int = 0, lines: list[list[Word]] | None = None) -> Found:
    """The one place in a window's picture that is this control. Raises NotSeen or SeveralSeen."""
    lines = read_words(picture) if lines is None else lines
    bare = re.sub(r"(?i)^(?:the|an?|my)\s+|\s+(?:button|icon|tab|link|menu(?:\s+item)?|checkbox|field|box)$", "", name.strip())
    places = named(lines, bare, picture) or named(lines, name, picture)
    if not places and see is not None:
        places = by_brain(picture, name, see)
    if not places:
        raise NotSeen(f"I looked at the window's picture and don't see {name.strip()!r} in it.")
    places.sort(key=lambda place: (place.box[1] // 12, place.box[0]))
    if len(places) > 1 and not (index == -1 or 1 <= index <= len(places)):
        from app.perception.looking import where_in
        from app.tools.ui_automation import WHICH_ONE

        spots = "; ".join(f"{number}. {place.text} ({where_in(place.box, *picture.size)})" for number, place in enumerate(places[:8], 1))
        raise SeveralSeen(f"{len(places)} places in the window say {name.strip()!r}: {spots}. {WHICH_ONE}", places)
    return places[index - 1 if index > 0 else -1] if len(places) > 1 else places[0]


def changed(before: Any, after: Any) -> bool | None:
    """Whether a window looks different after a press; None when that can't be told (another size, no picture)."""
    if before is None or after is None:
        return None
    if before.size != after.size:
        return True
    from PIL import ImageChops

    difference = ImageChops.difference(before.convert("L"), after.convert("L")).point(lambda value: 255 if value > 24 else 0)
    return sum(difference.histogram()[1:]) > 40                              # a blinking text cursor is about 1 x 16 pixels


# ---------------------------------------------------------------------- pressing
class Sight:
    """A window looked at and pressed by its picture. The pieces that touch Windows can be replaced in tests."""

    def __init__(self, brain: Callable[[], Any] = lambda: None, *, look: Callable[[int], Any] | None = None, press: Callable[[int, float, float, str], None] | None = None,
                 in_front: Callable[[int], bool] | None = None, recogniser: Any = None, pause: Callable[[float], None] = time.sleep) -> None:
        self.brain, self._look, self._press, self.in_front, self.recogniser, self.pause = brain, look, press, in_front, recogniser, pause

    def look(self, handle: int) -> tuple[Any, tuple[float, float, float]] | None:
        if self._look is not None:
            return self._look(handle)
        from app.windows.top_windows import window_look

        return window_look(handle)

    def see(self) -> Callable[[str, Any, int], str] | None:
        """The brain's eyes, or None when no model that sees is there."""
        provider = self.brain()
        if provider is None or not hasattr(provider, "generate_vision"):
            return None

        def seen(prompt: str, picture: Any, most: int) -> str:
            with tempfile.TemporaryDirectory(prefix="hayat-sight-") as folder:
                path = Path(folder) / "part.png"
                picture.convert("RGB").save(path, compress_level=1)
                return str(provider.generate_vision(prompt, path, temperature=0.0, max_tokens=most).content or "")
        return seen

    def words(self, handle: int) -> str:
        """The window's text as it stands in its picture, for a window that hands none out."""
        shown = self.look(handle)
        return "" if shown is None else "\n".join(" ".join(text for text, _box in line) for line in read_words(shown[0], self.recogniser, SIZES[:1]))

    def labels(self, handle: int) -> list[Found]:
        """The words a window shows, those that stand together as one, from top to bottom and each wording once."""
        shown = self.look(handle)
        found = [] if shown is None else sorted(labels(read_words(shown[0], self.recogniser, SIZES[:1])), key=lambda place: (place.box[1] // 12, place.box[0]))
        return list({place.text: place for place in found}.values())

    def press(self, handle: int, name: str, index: int = 0, how: str = "") -> dict[str, Any]:
        """Find the named control in the window's picture, press it, and say whether the window changed."""
        shown = self.look(handle)
        if shown is None:
            raise NotSeen("The window doesn't show itself to me (it is minimised, protected or not answering).")
        picture, (left, top, scale) = shown
        place = find(picture, name, see=self.see(), index=index, lines=read_words(picture, self.recogniser))
        across, down = place.middle
        (self._press or press_at)(handle, left + across / scale, top + down / scale, how)
        self.pause(.6)
        after = None
        try:
            after = self.look(handle)
        except Exception:                                                    # the press closed the window
            log_swallowed(_log, "looking at a window after pressing in it")
        return {"clicked": place.text, "found_by": place.how, "at": [round(left + across / scale), round(top + down / scale)],
                "changed": changed(picture, after[0]) if after else None, "window_gone": after is None}

    def field(self, picture: Any, name: str) -> Found:
        """The text box that carries this label (or the window's only one, without a name)."""
        if name.strip():
            bare = re.sub(r"(?i)^(?:the|an?|my)\s+|\s+(?:text\s+)?(?:box|field|input)$", "", name.strip())
            beside = [(label, box) for label in named(read_words(picture, self.recogniser), bare) if (box := field_beside(picture, label.box))]
            if len(beside) == 1:
                return Found(beside[0][1], beside[0][0].text, "words")
            thing = f'text box (a field one can type into) that belongs to the label "{bare}"'
        else:
            thing = "text box (a field one can type into)"
        see = self.see()
        places = [] if see is None else by_brain(picture, thing, see)
        if not places:
            raise NotSeen(f"I looked at the window's picture and don't see a text box {'for ' + repr(name.strip()) if name.strip() else ''} in it.".replace("  ", " "))
        if len(places) > 1:
            raise SeveralSeen(f"{len(places)} text boxes in the window could be meant. Name the one to type into by the words beside it.", places)
        return Found(places[0].box, name.strip() or "the text box", "picture")

    def type(self, handle: int, name: str, text: str, replace: bool, send: Callable[[str], None]) -> dict[str, Any]:
        """Click into a text box found by its label and type there; the box is looked at again to see whether the text arrived."""
        from app.tools.ui_automation import literal_keys

        shown = self.look(handle)
        if shown is None:
            raise NotSeen("The window doesn't show itself to me (it is minimised, protected or not answering).")
        picture, (left, top, scale) = shown
        place = self.field(picture, name)
        across, down = place.middle
        (self._press or press_at)(handle, left + across / scale, top + down / scale, "")
        self.pause(.2)
        if not (self.in_front or _in_front)(handle):
            raise RuntimeError("The window did not stay in front, so nothing was typed: it would have gone to another one.")
        if replace and place.box[3] - place.box[1] < 64 * scale:                # one line: what stands there is replaced; a larger text never is
            send("{HOME}+{END}")
        send(literal_keys(text))
        self.pause(.4)
        after = self.look(handle)
        stands = ""
        if after is not None and after[0].size == picture.size:
            around = (max(0, place.box[0] - 4), max(0, place.box[1] - 4), min(picture.width, place.box[2] + 4), min(picture.height, place.box[3] + 4))
            stands = " ".join(word for line in read_words(after[0].crop(around), self.recogniser) for word, _box in line)
        wanted = plain(text)
        return {"typed_into": place.text, "found_by": place.how, "verified": bool(wanted) and (wanted in plain(stands) or plain(stands)[:12] != "" and wanted.endswith(plain(stands)[-12:]))}


def _in_front(handle: int) -> bool:
    import ctypes

    return int(ctypes.windll.user32.GetForegroundWindow() or 0) == int(handle)


def press_at(handle: int, across: float, down: float, how: str = "") -> None:
    """A click at a point of the screen, only when that point belongs to this window (counted in the screen's own pixels).
    ``how``: "double" or "right" instead of one with the left button."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    user32.GetAncestor.argtypes, user32.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    aware = getattr(user32, "SetThreadDpiAwarenessContext", None)
    before = None
    if aware is not None:
        aware.restype, aware.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
        before = aware(ctypes.c_void_p(-4))
    try:
        point = wintypes.POINT(round(across), round(down))
        if user32.IsIconic(wintypes.HWND(handle)):
            raise RuntimeError("The window is minimised, so nothing was pressed.")
        for attempt in range(3):
            under = user32.GetAncestor(user32.WindowFromPoint(point), 2)
            if under and int(under) == int(handle):
                break
            user32.SetForegroundWindow(wintypes.HWND(handle))
            time.sleep(.15 * (attempt + 1))
        else:
            raise RuntimeError("Another window lies over that place and did not make way, so nothing was pressed.")
        if not user32.SetCursorPos(point.x, point.y):
            raise RuntimeError("Windows did not let the pointer move there, so nothing was pressed.")
        time.sleep(.05)
        down_button, up_button = (0x0008, 0x0010) if how == "right" else (0x0002, 0x0004)
        for _click in range(2 if how == "double" else 1):
            user32.mouse_event(down_button, 0, 0, 0, 0)
            time.sleep(.03)
            user32.mouse_event(up_button, 0, 0, 0, 0)
            time.sleep(.04)
    finally:
        if aware is not None and before:
            aware(before)
