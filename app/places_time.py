"""Clock times in more than one place (2026-12-29): which questions are about them, and what the brain gets to work them out.

"I'm in Berlin, she is in Lisbon and she in Singapore, when are we all at work?" was answered from the head: nine o'clock in Singapore as two in Berlin (it is three in summer), and a
common time in the afternoon, when Singapore sleeps. The zones of the places are known here (app/calendar_facts.py); the rest is one small program with ready functions that know
summer time (``hours_in_common``, ``time_there`` and ``time_between`` in app/solver_kit.py).
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

_NAME = r"[A-ZÀ-Þ][\w'’-]*(?:\s+(?:(?:de|do|da|la|of)\s+)?[A-ZÀ-Þ][\w'’-]*){0,2}"
#: Where a place stands: "in Berlin", "from Berlin to New York", "New York time", "lands in", "leaves Berlin". A bare "to Jordan" or "and Florence" may be a person.
_PLACES = tuple(re.compile(pattern) for pattern in (
    rf"\b(?:[Ii]n|[Ff]rom|[Nn]ear|[Bb]etween|[Ll]eav(?:es?|ing)|[Dd]epart(?:s|ing)?)\s+(?P<first>{_NAME})(?:\s*,?\s+(?:and|or|to)\s+(?:in\s+)?(?P<second>{_NAME}))?",
    rf"\b(?:[Ff]l(?:y|ies|ew|ight|ying)|[Tt]rain|[Aa]rriv\w+|[Ll]and\w*)\b[^.?!\n]{{0,40}}?\b(?:to|at)\s+(?P<goal>{_NAME})",
    rf"\b(?P<own>{_NAME})(?:['’]s)?\s+(?:local\s+)?(?:time|clock)\b"))
_SMALL = re.compile(r"\b(?:in|from|to|between|and)\s+(?P<name>[a-zà-ÿ]{3,}(?:\s+[a-zà-ÿ]{3,})?)|\b(?P<own>[a-zà-ÿ]{3,}(?:\s+[a-zà-ÿ]{3,})?)\s+time\b")
#: "3 pm EST": what people mean by it is the clock of that place, summer or winter.
_LETTERS = {"UTC": "UTC", "GMT": "Etc/GMT", "CET": "Europe/Berlin", "CEST": "Europe/Berlin", "BST": "Europe/London", "EST": "America/New_York", "EDT": "America/New_York", "ET": "America/New_York",
            "CST": "America/Chicago", "CDT": "America/Chicago", "CT": "America/Chicago", "MST": "America/Denver", "MDT": "America/Denver", "MT": "America/Denver", "PST": "America/Los_Angeles",
            "PDT": "America/Los_Angeles", "PT": "America/Los_Angeles", "IST": "Asia/Kolkata", "JST": "Asia/Tokyo", "SGT": "Asia/Singapore", "HKT": "Asia/Hong_Kong", "AEST": "Australia/Sydney",
            "AEDT": "Australia/Sydney", "MSK": "Europe/Moscow"}
_SHORT = re.compile(rf"(?:\d|\d\s*[ap]\.?m\.?)\s*(?P<letters>{'|'.join(sorted(_LETTERS, key=len, reverse=True))})\b")
_FACE = (r"(?:\b\d{1,2}[:.]\d{2}\b(?:\s*[ap]\.?m\b)?|\b\d{1,2}\s*[ap]\.?m\b|\b\d{1,2}\s*(?:to|-|–|until|till)\s*\d{1,2}\b(?!\s*(?:days?|weeks?|people|years?|months?|%|percent))|"
         r"\b\d{1,2}\s*o['’]clock\b|\b(?:noon|midnight)\b)")
_CLOCK = re.compile(rf"(?i){_FACE}")
_ASKS = re.compile(r"(?i)\b(?:what\s+time|when|which\s+hours?|what\s+hours?|how\s+long|(?:until|from|at)\s+(?:when|what)|what(?:['’]s|\s+is|\s+would|\s+will)\s+(?:that|this|it|\d)|too\s+(?:late|early)|"
                   r"(?:can|could|should|may)\s+(?:i|we)\b[^.?!\n]{0,40}\b(?:call|ring|phone|reach|meet|talk))\b")
#: The clocks of the places are meant, whether or not each place is known here.
_EACH_CLOCK = re.compile(r"(?i)\bin\s+(?:my|his|her|their|your|our)\s+(?:own\s+)?(?:local\s+)?time\b(?!\s+(?:as|at|off|with))|\blocal\s+times?\b|\btime\s*zones?\b|"
                         r"\bwhat\s+time\s+(?:is|will|would)\b[^.?!\n]{0,40}\b(?:when|if)\s+it(?:['’]?s|\s+is)\b|\b(?:when|if)\s+it(?:['’]?s|\s+is)\s+\d[^.?!\n]{0,40}\bwhat\s+time\b")
_HERE = re.compile(r"(?i)\b(?:here|(?:my|our)\s+(?:own\s+)?(?:local\s+)?(?:time(?:\s*zone)?|clock)|for\s+(?:me|us))\b")

WRITE = (
    "Do not answer yet. The question is about clock times in places whose clocks differ, and that is easy to get wrong in the head. Write one short Python 3 program that works it out: a single "
    "```python block and nothing else, twelve lines or fewer, no function, no comments; every time and place in it stands in the question, and no difference between two clocks is worked out in your head. "
    "These are ready and know summer time:\n"
    "```python\n"
    "from hayat_tools import hours_in_common, time_there, time_between\n"
    "# from when to when all of them are there: one entry for each person, first the one in whose time the answer is wanted\n"
    "print('RESULT:', hours_in_common('2026-03-17', ('Europe/Madrid', '9:00', '17:30'), ('Asia/Kolkata', '9:30', '18:00')))\n"
    "# what the clock in the second place shows at a time in the first one\n"
    "print('RESULT:', time_there('2026-03-17 15:00', 'Europe/Madrid', 'Asia/Tokyo'))\n"
    "# how long from a time in one place to a time in another\n"
    "print('RESULT:', time_between('2026-03-17 10:15', 'Europe/Madrid', '2026-03-17 13:05', 'America/New_York'))\n"
    "```\n"
    "'here' as a place is this computer's own clock. If all times of the question belong to one place, calculate with datetime instead. As the last line print('RESULT:', ...) with exactly what is asked "
    "for, before it yes or no when the question asks whether something is so. If it needs something that the question does not say, write only: NO PROGRAM")


_DAY_OR_MONTH = re.compile(r"(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day|Jan|Feb|Mar(?:ch)?\b|Apr|May\b|June?\b|July?\b|Aug|Sep|Oct|Nov|Dec")
#: Cities that a time zone is named after and that are ordinary words as well.
_ALSO_WORDS = {"wake", "center", "easter", "knox", "resolute", "midway", "south", "north", "apia", "metro", "male"}


@lru_cache(maxsize=1)
def _named_after_a_city() -> frozenset[str]:
    from app.intelligence.radio import zones

    return frozenset(zone.rsplit("/", 1)[1].replace("_", " ").casefold() for *_where, zone in zones()) - _ALSO_WORDS


def _zone(name: str, *, small: bool = False) -> tuple[str, str] | None:
    """The place at the beginning of these words and its zone: "Lisbon On Tuesday" is Lisbon. In small letters only a big city, a state or a country counts: "bed" is a town too."""
    from app.calendar_facts import _STATES, _code, zone_at
    from app.intent.live_web import _PLACE_ZONES

    words = name.split()
    for count in range(len(words), 0, -1):
        said = " ".join(words[:count]).removesuffix("'s").removesuffix("’s")
        if small and not (said in _named_after_a_city() or said in _PLACE_ZONES or said in _STATES or _code(said)):
            continue
        plain = "".join(letter for letter in unicodedata.normalize("NFKD", said) if not unicodedata.combining(letter))
        if found := zone_at(said) or zone_at(plain):                                 # São Paulo stands as Sao Paulo in the table
            return said, found[1]
    return None


def places_in(request: str, unknown: list[str] | None = None) -> list[tuple[str, str]]:
    """The places a request names, with their time zones: [("Berlin", "Europe/Berlin"), ...]. ``unknown`` gets the names that are not known here."""
    text, found = " ".join(str(request or "").split()), {}
    for match in (match for pattern in _PLACES for match in pattern.finditer(text)):
        for name in filter(None, match.groupdict().values()):
            if (known := _zone(name)) is not None:
                found.setdefault(*known)
            elif unknown is not None and name not in unknown and not _DAY_OR_MONTH.match(name):
                unknown.append(name)
    for match in _SHORT.finditer(text):
        found.setdefault(match["letters"], _LETTERS[match["letters"]])
    if len(found) < 2:                                                               # written without capitals: "what time is it in tokyo when it's 3 pm in berlin"
        for match in _SMALL.finditer(text):
            if (known := _zone(match["name"] or match["own"], small=True)) is not None:
                found.setdefault(*known)
    return list(found.items())


def _differs(zone: str, other: str, now: datetime) -> bool:
    """Whether the clocks of two places show something else, today or half a year on; "" is this computer's own."""
    for moment in (now, now + timedelta(days=182)):
        one, two = (moment.astimezone(ZoneInfo(name)) if name else moment.astimezone() for name in (zone, other))
        if one.utcoffset() != two.utcoffset():
            return True
    return False


def asks(request: str, now: datetime | None = None) -> bool:
    """Whether this asks for a time that depends on the clocks of two places."""
    text = " ".join(str(request or "").split())
    if len(text) > 2000 or not _CLOCK.search(text) or not _ASKS.search(text):
        return False
    unknown: list[str] = []
    now, places = now or datetime.now().astimezone(), places_in(text, unknown)
    if any(_differs(places[0][1], zone, now) for _name, zone in places[1:]) or len(places) + len(unknown) > 1 and _EACH_CLOCK.search(text):
        return True
    return bool(places) and len(places) == 1 and _HERE.search(text) is not None and _differs(places[0][1], "", now)


def how(request: str, now: datetime | None = None, *, earlier: str = "") -> str:
    """What the brain is told to write the program: the ready functions, the zones of the places and today's date. ``earlier``: what was said before, for "and if she works until six?"."""
    unknown: list[str] = []
    now, places = now or datetime.now().astimezone(), places_in(request, unknown) or places_in(earlier, unknown)
    zones = ", ".join([*(f"{name} is '{zone}'" for name, zone in places), *(f"for {name} write the zone yourself, as 'Area/City'" for name in unknown[:4])])
    return f"{WRITE}\nThe places: {zones or 'none is named'}. Today is {now:%A, %Y-%m-%d}: take it when the question names no day."


_SHOWN = re.compile(r"(?i)(?<![\d.,:/$€£₹])(?P<hour>2[0-4]|[01]?\d)(?:[:.](?P<minute>[0-5]\d))?(?:\s*(?P<half>[ap])\.?\s?m\b)?(?![\d:%]|[.,]\d)|\b(?P<word>noon|midday|midnight)\b")


def minutes_in(text: str) -> set[int]:
    """The clock times in a text as minutes of the day. A bare "9" or "3:00" may be morning or afternoon and counts as both."""
    found: set[int] = set()
    for match in _SHOWN.finditer(str(text or "")):
        if match["word"]:
            found.add(0 if match["word"].casefold() == "midnight" else 720)
            continue
        hour, minute = int(match["hour"]) % 24, int(match["minute"] or 0)
        if match["half"]:
            found.add((hour % 12 + (12 if match["half"].casefold() == "p" else 0)) * 60 + minute)
        else:
            found.update({hour * 60 + minute} | ({(hour + 12) % 24 * 60 + minute} if hour <= 12 else set()))
    return found


def left_out(result: str, reply: str) -> bool | None:
    """Whether a reply gives other clock times than the program found; None when the result holds none. "From 3 to 5 pm" says what "15:00 to 17:00" does."""
    wanted = {int(hour) % 24 * 60 + int(minute) for hour, minute in re.findall(r"\b(\d{1,2}):(\d{2})\b", str(result or ""))}
    return not wanted <= minutes_in(reply) if wanted else None
