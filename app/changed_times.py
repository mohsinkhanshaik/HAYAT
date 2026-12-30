"""What a reply concludes from a changed time, held against the two times.

"It's 2:50 pm, not 3:55 pm" got "That gives you an extra hour to get ready", and "the shop closes at 5, not 6" "an extra hour before closing" (practice, 28 December
2026): both the wrong way round, and nobody had asked. Somebody who believes it misses the flight. Told in the instructions to draw no conclusions, the brain drew
more of them; so the two times are read here, and a sentence that contradicts them is left out.
"""
from __future__ import annotations

import re

_TIME = r"(?<![\d.,:/$€£₹-])(?:[01]?\d|2[0-4])(?:[:.][0-5]\d)?(?:\s*(?:[ap]\.?m\b\.?|o['’]clock))?(?![\d%/:]|[.,]\d)"
_A, _B = rf"(?P<a>{_TIME})", rf"(?P<b>{_TIME})"
#: Which of the two is the new time: ``b`` unless the pattern stands in the second list.
_NEW_LAST = (rf"\bfrom\s+{_A}\s+to\s+{_B}", rf"\bnot\s+(?:at\s+)?{_A}\s*,?\s+but\s+(?:at\s+)?{_B}", rf"{_A}\s+(?:was|is)\s+(?:the\s+)?(?:old|wrong)\b[^.!?\n]*[.!?,;]\s+(?:it['’]?s\s+|now\s+)?(?:at\s+)?{_B}")
_NEW_FIRST = (rf"{_B}\s*,?\s+(?:and\s+)?not\s+(?:at\s+)?{_A}", rf"{_B}\s*,?\s+(?:instead\s+of|rather\s+than)\s+(?:at\s+)?{_A}", rf"\bto\s+{_B}\s+from\s+{_A}",
              rf"{_B}\s*[.!,;–—-]+\s+{_A}\s+(?:was|is)\s+(?:the\s+|an?\s+)?(?:old|wrong|previous|first)\b")
#: What makes a bare number a time of day: "at 5", "closes at 5", "from 9 to 11:30".
_OF_THE_DAY = re.compile(r"(?i)\d[:.][0-5]\d|\d\s*[ap]\.?m\b|o['’]clock|\bat\s+\d|\b(?:moved|changed|shifted|postponed|pushed|brought\s+forward|rescheduled)\b")
_MOVED = re.compile(r"(?i)\b(?:moved|changed?|shifted|postponed|pushed|brought|rescheduled|put\s+(?:back|off)|delayed)\b")
_COUNTED = re.compile(r"(?i)^\s*(?:people|guests|items|euros?|dollars?|pounds?|kg|km|miles?|pages?|percent|pieces|boxes|days?|weeks?|months?|years?|hours?|minutes?|mins?)\b")
_WORDS = {"half": .5, "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "couple": 2}
_LENGTH = re.compile(r"(?i)\b(?P<n>\d+(?:\.\d+)?|half|an?|one|two|three|four|five|six|a\s+couple\s+of)\s+(?:(?P<half>half\s+)?(?P<unit>hours?|hrs?|minutes?|mins?))(?P<and>\s+and\s+a\s+half|\s+and\s+(?P<m>\d+)\s+min\w*)?")
_LATER = re.compile(r"(?i)\b(?:hours?|minutes?|mins?|half|bit|little|even|much|way|lot|now|that['’]?s|it['’]?s)\s+later\b|\blater\s+(?:than|then|start|departure|flight|slot|time|one)\b")
_EARLIER = re.compile(r"(?i)\b(?:hours?|minutes?|mins?|half|bit|little|even|much|way|lot|now|that['’]?s|it['’]?s)\s+(?:earlier|sooner)\b|\b(?:earlier|sooner)\s+(?:than|then|start|departure|flight|slot|time|one)\b")
_MORE = re.compile(r"(?i)\b(?:extra|additional|more|bonus)\s+(?:(?:half|an?|couple\s+of|\d+)\s+)*(?:hours?|minutes?|mins?|time|breathing\s+(?:room|space)|buffer|sleep|leeway|room)\b|\b(?:hours?|minutes?|time)\s+(?:extra|more)\b")
_LESS = re.compile(r"(?i)\bless\s+(?:time|breathing\s+(?:room|space)|buffer|sleep|leeway|room)\b|\b(?:hours?|minutes?)\s+less\b|\b(?:tighter|cuts?\s+it\s+close)\b")
_SENTENCES = re.compile(r"(?<=[.!?…])(?:\s+|$)|\n+")


def _minutes(said: str, other: str) -> int | None:
    """A time as minutes of the day; without am or pm it takes over what the other one has."""
    found = re.match(r"(\d{1,2})(?:[:.](\d\d))?\s*([ap])?", said.strip().casefold())
    if found is None or int(found[1]) > 24:
        return None
    hour, half = int(found[1]), found[3] or (re.search(r"\d\s*([ap])\.?m", other.casefold()) or [None, None])[1]
    if half and hour <= 12:
        hour = hour % 12 + (12 if half == "p" else 0)
    return hour * 60 + int(found[2] or 0)


def change_in(text: str) -> tuple[int, str] | None:
    """(minutes by which a time moved, the new time as it was written), + for later; None when a message tells no such change or more than one."""
    text = " ".join(str(text or "").split())
    if not _OF_THE_DAY.search(text) or len(text) > 400:
        return None
    found = [match for pattern in (*_NEW_LAST, *_NEW_FIRST) for match in re.finditer(rf"(?i){pattern}", text)
             if "from" not in match[0].casefold() or _MOVED.search(text)]                    # "I work from 9 am to 5 pm" is no change
    if len({(match.start("a"), match.start("b")) for match in found}) != 1:
        return None
    match = found[0]
    if any(_COUNTED.match(text[match.end(name):]) for name in ("a", "b")):
        return None
    old, new = _minutes(match["a"], match["b"]), _minutes(match["b"], match["a"])
    if old is None or new is None or old == new:
        return None
    moved = new - old
    if not re.search(r"(?i)[ap]\.?m\b", match["a"] + match["b"]) and max(old, new) <= 12 * 60 + 59:
        moved = (moved + 360) % 720 - 360                                        # "from 11 to 1" is two hours later
    return moved, match["b"].strip()


def _length(sentence: str) -> float | None:
    """The minutes a sentence speaks of: "an hour and a half", "90 minutes", "half an hour"."""
    if re.search(r"(?i)\bhalf\s+an?\s+hour\b", sentence):
        return 30
    if whole := re.search(r"(?i)\b(\d+|one|two|three|four|five|six)\s+and\s+a\s+half\s+(?:hours?|hrs?)\b", sentence):
        return 60 * (float(whole[1]) if whole[1].isdigit() else _WORDS[whole[1].casefold()]) + 30
    found = _LENGTH.search(sentence)
    if found is None:
        return None
    number = found["n"].casefold()
    count = _WORDS["couple"] if "couple" in number else _WORDS[number] if number in _WORDS else float(number)
    if found["half"]:
        count = .5 if count == 1 else count
    minutes = count * (60 if found["unit"][0] in "hH" else 1)
    return minutes + (30 if found["and"] and "half" in found["and"].casefold() else float(found["m"] or 0))


def is_wrong(sentence: str, moved: int, text: str) -> bool:
    """Whether a sentence of the reply contradicts the change he told."""
    later, earlier = _LATER.search(sentence), _EARLIER.search(sentence)
    more, less = _MORE.search(sentence), _LESS.search(sentence)
    if not (later or earlier or more or less):
        return False
    if later and moved < 0 or earlier and moved > 0:
        return True
    if not re.search(r"(?i)\bopen(?:s|ing)?\b", text) and (more and moved < 0 or less and moved > 0):      # a shop that opens earlier does give more time
        return True
    said = _length(sentence)
    return said is not None and abs(said - abs(moved)) > max(10, abs(moved) * .15)


def without_wrong_conclusion(reply: str, text: str) -> str:
    """The reply without the sentences that turn a changed time the wrong way round."""
    change = change_in(text)
    if change is None:
        return reply
    moved, new = change
    pieces, at, kept, dropped = _SENTENCES.finditer(reply), 0, "", False
    for piece in [*pieces, None]:
        end = piece.end() if piece is not None else len(reply)
        sentence = reply[at:end]
        if sentence.strip() and is_wrong(sentence, moved, text):
            dropped = True
        else:
            kept += sentence
        at = end
    if not dropped:
        return reply
    kept = kept.strip()
    return kept if re.search(r"\w{2}", kept) else f"Got it: {new}."
