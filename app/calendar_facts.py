"""Questions about the calendar and the sky, answered by working them out: "when is Easter 2027?", "when do the clocks go back?", "when is the
next total solar eclipse?", "what time is sunset in Leeds?".

They went to a web search or to the brain. In 24 everyday questions (2026-12-22) the next total eclipse came back as one that had passed four
months before, the next leap year and the clock change were answered about something else, and each took 5 to 27 seconds. Every one of them
follows from a rule: the feasts from app/moving_days.py, the Sun and the Moon from app/sky.py, the clocks from the time-zone database. So
they are answered at once, without a connection, for any year from 1900 to 2100.

Only whole questions of these shapes are answered; anything else returns None and goes its normal way. Three more ways in: ``facts_note`` gives
the brain the dates a longer request needs, ``follow_up`` reads "and in 2028?" after such a question, and the tool ``sky_times`` looks up a
town that is not known on this computer (or the owner's own place) before the same sums are done. docs/calendar-and-sky.md.
"""
from __future__ import annotations

import csv
import json
import math
import re
from collections.abc import Callable, Iterable
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta, tzinfo
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app import moving_days, sky
from app.moving_days import FIRST, LAST, Feast, coming, days_of, feasts_named, gone, nth

_ROOT = Path(__file__).resolve().parents[1]
WORKED_OUT = "Worked out from the calendar on this computer."
FROM_THE_SKY = "Worked out on this computer from where the Sun and the Moon stand."
FROM_THE_ZONES = "From the time-zone database on this computer."

_LEAD = re.compile(r"(?i)^\s*(?:(?:hey|hi|hello|so|and|ok(?:ay)?|please|hayat|um+|well|also|btw|just|quick\s+question)[,:!\s]+)*"
                   r"(?:(?:(?:can|could|would|will)\s+you\s+)?(?:please\s+)?(?:tell\s+me|work\s+out|remind\s+me|let\s+me\s+know|find\s+out|check)\s+|"
                   r"(?:do\s+you\s+know|i\s+(?:want|need|would\s+like|['’]?d\s+like)\s+to\s+know|i\s+wonder|any\s+idea|have\s+you\s+any\s+idea)\s+)?")
_TAIL = re.compile(r"(?i)(?:[\s,]+(?:please|pls|thanks|thank\s+you|hayat|exactly|by\s+the\s+way|do\s+you\s+know|you\s+know))*[\s?.!]*$")
_YEAR = re.compile(r"(?i)[\s,(]*\b(?:(?:in|of|for|during|the\s+year|(?<!new\s)year)\s+)*(?:(?P<n>(?:19|20|21)\d\d)|(?P<which>this|next|last)\s+year)(?:['’]s)?\b\)?")
_MONTHS = {name.lower(): number for number, name in enumerate(("January", "February", "March", "April", "May", "June", "July", "August", "September",
                                                               "October", "November", "December"), 1)}
_WEEKDAYS = {name.lower(): number for number, name in enumerate(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"))}


def _plain(text: str) -> str:
    value = " ".join(str(text or "").replace("’", "'").split())
    return _TAIL.sub("", _LEAD.sub("", value, count=1))


def _long(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B %Y}"


def _short(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def _away(day: date, today: date) -> str:
    gap = (day - today).days
    if abs(gap) > 730:
        years = abs(gap) / 365.2425
        said = f"{'about ' if abs(years - round(years)) > .04 else ''}{years:.0f} years"
        return f"in {said}" if gap > 0 else f"{said} ago"
    return {0: "today", 1: "tomorrow", -1: "yesterday"}.get(gap) or (f"in {gap} days" if gap > 0 else f"{-gap} days ago")


def _hour(moment: datetime) -> str:
    return f"{moment.strftime('%I').lstrip('0') or '12'}:{moment:%M} {moment:%p}".replace("AM", "am").replace("PM", "pm")


def _on(day: date, today: date, hour: str = "") -> str:
    """"tomorrow, Wednesday 23 December 2026, at 5:28 pm" or "on Friday 22 January 2027 at 5:28 pm, in 31 days"."""
    away = _away(day, today)
    if abs((day - today).days) < 2:
        return f"{away}, {_long(day)}" + (f", at {hour}" if hour else "")
    return f"on {_long(day)}" + (f" at {hour}" if hour else "") + f", {away}"


def _span(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    if minutes >= 60:
        return f"{minutes // 60} h {minutes % 60} min"
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"


def _listed(names: Iterable[str]) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def _one_of(match: re.Match[str] | None, name: str) -> str:
    """A named part of a match in small letters with single spaces, "" when it is not there."""
    return " ".join(((match.groupdict().get(name) if match else "") or "").lower().split())


def _take_year(text: str, today: date) -> tuple[str, int | None]:
    """A phrase without its year, and the year: "easter in 2027" -> ("easter", 2027)."""
    match = _YEAR.search(text)
    if not match:
        return text, None
    year = int(match["n"]) if match["n"] else today.year + {"this": 0, "next": 1, "last": -1}[match["which"].lower()]
    return " ".join((text[:match.start()] + " " + text[match.end():]).split()), year


# ---------------------------------------------------------------- feasts and holidays

_WHEN = re.compile(r"(?i)^(?:when(?:'?s)?\b|(?:on|in)\s+(?:what|which)\s+(?:date|day|month)\b|(?:what|which)(?:'?s)?\s+(?:(?:is|was|are|were|will\s+be)\s+)?(?:the\s+)?"
                   r"(?:exact\s+|actual\s+|start(?:ing)?\s+)?(?:dates?|day(?:\s+of\s+the\s+(?:week|month))?|weekday|month)\b|(?:the\s+)?dates?\s+(?=of|for))\s*(?P<rest>.+)$")
_UNTIL = re.compile(r"(?i)^how\s+(?:many\s+(?P<unit>days?|weeks?|months?|sleeps)|long|much\s+(?:time|longer))\s*(?:is|are|do|have|has|left|there|we|i|it|got|to\s+go|away|more|now|\s)*"
                    r"\b(?:until|till|til|before|to)\s+(?P<rest>.+)$")
_OFF = re.compile(r"(?i)^how\s+(?:many\s+(?P<unit>days?|weeks?)\s+(?:away|off)|far\s+(?:away|off)|long\s+away|soon)\s+(?:is|are)\s+(?P<rest>.+)$")
_AUXILIARY = re.compile(r"(?i)^(?:(?:is|was|will|are|were|does|do|did|has|of|for|on|it|be)\s+)+")
_VERBS = re.compile(r"(?i)(?:\s+(?:be|is|was|falls?|fell|falling|on|starts?|started|starting|begins?|began|beginning|ends?|ended|ending|finish(?:es|ed)?|over|celebrated|observed|"
                    r"held|kept|takes?\s+place|happen(?:s|ing)?|come|coming|due|again|expected|supposed\s+to|going\s+to|right|now|then|first|date|dates|actually))+$")
_FIRST_DAY = re.compile(r"(?i)^(?:the\s+)?(?P<part>start|beginning|first\s+day|1st\s+day|end|last\s+day)\s+of\s+")
_WHICH = re.compile(r"(?i)^(?:the\s+)?(?P<which>next|this|coming|upcoming|last|previous|latest)\s+")
_ENDS = re.compile(r"(?i)\b(?:ends?|ended|ending|finish(?:es|ed)?|over|last\s+day)\b")
_PAST = re.compile(r"(?i)\b(?:was|were|did|last|previous|ago)\b")
_COUNTRY = re.compile(r"(?i)\s+(?:in|for|across|over)\s+(?P<c>(?:the\s+)?[a-z][a-z. ]{1,30})$")


@dataclass(frozen=True)
class Asked:
    """A question about a named day, taken apart."""

    feasts: tuple[Feast, ...]
    year: int | None
    shape: str                                                          # "when" or "until"
    unit: str = "days"
    ends: bool = False
    past: bool = False
    place: str = ""
    said: str = ""                                                      # the name that was used


#: Where the new moon is looked for with the eye and most months begin a day after Saudi Arabia's (every feast of 2025 to 2027 in India's lists).
_DAY_LATER = re.compile(r"(?i)(?:the\s+)?(?:india|pakistan|bangladesh|sri\s+lanka|hyderabad|delhi|mumbai|karachi|lahore|dhaka|kolkata|kerala)\Z")


def _named(rest: str) -> tuple[tuple[Feast, ...], str, str]:
    """The feasts a phrase names once its verbs are off, the country said with it, and the name itself."""
    value = _AUXILIARY.sub("", rest)
    for _ in range(3):
        value = _WHICH.sub("", _FIRST_DAY.sub("", _VERBS.sub("", value))).strip(" ,'")
    if found := feasts_named(value):
        return found, "", value
    if match := _COUNTRY.search(value):
        place = match["c"]
        bare = _VERBS.sub("", value[:match.start()]).strip(" ,'")
        if found := feasts_named(bare, re.sub(r"(?i)^the\s+", "", place)):
            return found, place, bare
    return (), "", ""


def asked_day(text: str, today: date) -> Asked | None:
    """The named day a whole question asks about, or None."""
    value = _plain(text)
    if not 4 <= len(value) <= 130:
        return None
    match, shape = _UNTIL.match(value) or _OFF.match(value), "until"
    if match is None:
        match, shape = _WHEN.match(value), "when"
    if match is not None:
        rest, year = _take_year(match["rest"], today)
        feasts, place, said = _named(rest)
    else:
        # "Easter 2027", "next Eid", "Diwali date 2027": a name with a year or a word that asks for its day.
        rest, year = _take_year(value, today)
        dated = year is not None or re.search(r"(?i)\bdates?\b", rest) or re.match(r"(?i)(?:the\s+)?(?:next|upcoming)\s", rest)
        feasts, place, said = _named(rest) if dated and len(rest.split()) <= 6 else ((), "", "")
    if not feasts:
        return None
    unit = (match.groupdict().get("unit") or "days").lower() if match is not None and shape == "until" else "days"
    return Asked(feasts, year, shape, "weeks" if unit.startswith("week") else "days", bool(_ENDS.search(value)), bool(_PAST.search(value)), place, said)


def _day_said(feast: Feast, asked: Asked, today: date) -> tuple[date, ...]:
    if feast.note == moving_days.MOON_SEEN and _DAY_LATER.match(asked.place):
        late = replace(feast, days=lambda year, own=feast: [day + timedelta(days=1) for day in days_of(own, year)], note="", where=f"in {asked.place}")
        return _day_said(late, asked, today)
    if asked.year is not None:
        return days_of(feast, asked.year)
    if asked.past:
        return tuple(filter(None, [gone(feast, today)]))
    if feast.lasts > 1 and (before := gone(feast, today)) and today < before + timedelta(days=feast.lasts):
        return (before,)                                                # it is going on now
    return tuple(filter(None, [coming(feast, today)]))


def _about(feast: Feast, day: date, today: date, ends: bool = False, said: str = "", place: str = "") -> str:
    """One day in a sentence: "Easter is on Sunday 28 March 2027, in 96 days (Good Friday 26 March, Easter Monday 29 March)."""
    name = feast.name[0].upper() + feast.name[1:]
    if other := next((other for other in feast.also if other.lower().replace("'", "") == said.lower().replace("'", "")), ""):
        name = f"{other} ({feast.name})"
    late = feast.note == moving_days.MOON_SEEN and bool(_DAY_LATER.match(place))
    where = f" in {place[0].upper() + place[1:]}" if late else f" {feast.where}" if feast.where else ""
    if feast.name == "Ramadan" and ends:
        last = moving_days.ramadan_ends(day - timedelta(days=late)) + timedelta(days=late)
        after = last + timedelta(days=1)
        return f"Ramadan{where} {'ended' if last < today else 'ends'} {_on(last, today)}; Eid al-Fitr is the day after, {after:%A} {after.day} {after:%B}."
    if ends and feast.lasts > 1:
        last = day + timedelta(days=feast.lasts - 1)
        return f"{name} {'ended' if last < today else 'ends'} {_on(last, today)}; it {'began' if day <= today else 'begins'} on {_short(day)}."
    if feast.lasts > 1:
        verb = "began" if day <= today else "is expected to begin" if feast.note == moving_days.MOON_SEEN else "begins"
    else:
        verb = "was" if day < today else "is" if day == today or feast.note != moving_days.MOON_SEEN else "is expected"
        verb = verb.replace("is", "are").replace("was", "were") if name.endswith("elections") else verb
    beside = f" ({feast.beside(day)})" if feast.beside and not late else ""
    return f"{name}{where} {verb} {_on(day, today)}{beside}."


def feast_answer(text: str, today: date) -> str | None:
    asked = asked_day(text, today)
    if asked is None:
        return None
    if asked.year is not None and not FIRST <= asked.year <= LAST:
        return f"I work these days out for the years {FIRST} to {LAST}, so not for {asked.year}."
    found = [(feast, day) for feast in asked.feasts for day in _day_said(feast, asked, today)]
    if not found:
        # A lunar feast can miss a year of ours, 11 days shorter than it is.
        return f"{asked.feasts[0].name} doesn't fall in {asked.year}." if asked.year is not None else None
    found.sort(key=lambda row: row[1], reverse=asked.past)
    if asked.shape == "until":
        feast, day = found[0]
        gap = (day - today).days
        if gap < 0:
            if asked.year is not None or feast.lasts > 1:
                return f"{_about(feast, day, today, asked.ends, asked.said, asked.place)}\n{WORKED_OUT}"
            return None
        weeks, days = divmod(gap, 7)
        count = (f"{weeks} week{'s' * (weeks != 1)}" + (f" and {days} day{'s' * (days != 1)}" if days else "") if asked.unit == "weeks" and weeks else f"{gap} day{'s' * (gap != 1)}")
        lines = [f"{count} until {feast.name}{f' {feast.where}' if feast.where and len(asked.feasts) > 1 else ''}: {_long(day)}." if gap else f"It's today: {feast.name}, {_long(day)}."]
        lines += [_about(other, when, today, place=asked.place) for other, when in found[1:2]]
    elif len(asked.feasts) == 2 and asked.feasts[0].name.startswith("Eid") and asked.year is None:
        (feast, day), (other, when) = found[0], found[-1]
        lines = [f"{_about(feast, day, today, place=asked.place)} {_about(other, when, today, place=asked.place)}"]
    else:
        lines = [" ".join(_about(feast, day, today, asked.ends, asked.said, asked.place) for feast, day in found[:4])]
    notes = list(dict.fromkeys(feast.note for feast, day in found if feast.note and day >= today))
    if notes and _DAY_LATER.match(asked.place):
        notes = [note.replace(moving_days.MOON_SEEN, "That is a day after Saudi Arabia, as in most years; the sighting of the new moon decides.") for note in notes]
    return "\n".join(filter(None, [lines[0] + "".join(f" {line}" for line in lines[1:]) + (f" {notes[0]}" if notes else ""), WORKED_OUT]))


def day_named(phrase: str, today: date, *, past: bool = False) -> date | None:
    """The date a phrase such as "easter", "next eid" or "ramadan 2027" stands for, for sums with dates (app/dates.py). `past`: the last one before today."""
    rest, year = _take_year(" ".join(str(phrase or "").replace("’", "'").split()).strip(" .?!"), today)
    if not rest or len(rest) > 60:
        return None
    past = past or bool(re.match(r"(?i)(?:the\s+)?(?:last|previous)\s", rest))
    feasts, _place, _said = _named(rest)
    days = [day for feast in feasts for day in (days_of(feast, year) if year else [gone(feast, today) if past else coming(feast, today)]) if day]
    return (max(days) if past else min(days)) if days else None


#: A name inside a longer request whose day the brain needs ("plan a trip over Easter", "what should I cook for Diwali?").
#: Feasts whose name inside a longer sentence can hardly mean anything else (also used by app/said_day.py).
FEAST_WORDS = (r"easter(?:\s+(?:sunday|monday))?|good\s+friday|pancake\s+day|lent|ramadan|ramzan|eid(?:[\s-]+(?:ul|al)[\s-]+\w+)?|bakrid|diwali|deepavali|holi|dussehra|navratri|raksha\s+bandhan|rakhi|janmashtami|"
               r"ganesh\s+chaturthi|makar\s+sankranti|pongal|ugadi|hanukkah|chanukah|passover|purim|rosh\s+hashanah|yom\s+kippur|(?:chinese|lunar)\s+new\s+year|mid-autumn\s+festival|thanksgiving|"
               r"black\s+friday|cyber\s+monday|mother's\s+day|father's\s+day|mothering\s+sunday|labor\s+day|memorial\s+day|mlk\s+day|presidents'?\s+day|nowruz")
_IN_TEXT = re.compile(rf"(?i)\b(?:{FEAST_WORDS})(?:\s+(?:19|20|21)\d\d|\s+(?:this|next)\s+year)?\b")


#: Days that stand on the same date each year: their weekday is what a letter or a plan gets wrong.
_ON_A_DATE = re.compile(r"(?i)\b(?P<name>christmas\s+(?:eve|day)|boxing\s+day|new\s+year'?s?\s+(?:eve|day)|hallowe'?en|valentine'?s\s+day|christmas)(?:\s+(?P<y>(?:19|20|21)\d\d))?\b")
_FIXED = {"christmas eve": (12, 24), "christmas day": (12, 25), "christmas": (12, 25), "boxing day": (12, 26), "new year eve": (12, 31), "new year day": (1, 1), "halloween": (10, 31), "valentine day": (2, 14)}
_LATER_LANDS = re.compile(r"(?i)\b(?P<land>india|pakistan|bangladesh|sri\s+lanka|hyderabad|delhi|mumbai|karachi|lahore|dhaka|kolkata|kerala)\b")


def _ahead(day: date, today: date) -> str:
    left = (day - today).days
    return f", in {left} days" if left > 1 else ", tomorrow" if left == 1 else ", today" if left == 0 else ""


def named_days(text: str, today: date) -> list[str]:
    """The dates of the feasts a request names, for the brain: it knows their rules and gets the day wrong."""
    value, lines = " ".join(str(text or "").replace("’", "'").split()), {}
    for match in _IN_TEXT.finditer(value):
        rest, year = _take_year(match.group(0), today)
        for feast in feasts_named(rest):
            days = days_of(feast, year) if year else tuple(filter(None, [coming(feast, today)]))
            later = _LATER_LANDS.search(value) if feast.note == moving_days.MOON_SEEN else None
            for day in days[:1]:
                lines[f"{feast.name}{f' {feast.where}' if feast.where else ''}: {_long(day)}{_ahead(day, today)}" + (f" ({feast.beside(day)})" if feast.beside else "")
                      + (f"; in {later['land'].title()} most likely a day later, {_long(day + timedelta(days=1))}" if later else "") + ("; the exact day waits for the new Moon to be seen" if feast.note == moving_days.MOON_SEEN else "")] = None
        if len(lines) >= 4:
            break
    for match in _ON_A_DATE.finditer(value):
        month, number = _FIXED[" ".join(re.sub(r"'?s?(?=\s|$)|'", "", match["name"].lower().replace("christmas", "christma#")).replace("christma#", "christmas").split())]
        year = int(match["y"] or today.year)
        day = date(year + (not match["y"] and date(year, month, number) < today), month, number)
        name = " ".join(match["name"].split())
        if not any(_long(day) in line for line in lines):
            lines[f"{name[0].upper() + name[1:]}: {_long(day)}{_ahead(day, today)}"] = None
    return list(lines)[:5]


# ---------------------------------------------------------------- the clocks

_CLOCKS = re.compile(r"(?i)^(?:(?:when|what\s+(?:date|day|time)|(?:on\s+)?which\s+(?:date|day|weekend|night))(?:'s|\s+is|\s+are|\s+was)?\s*(?:the\s+)?(?:next\s+)?)?(?:do|does|did|will|are|is)?\s*(?:we\s+|it\s+)?(?:now\s+)?"
                     r"(?:(?:(?:put|turn|set|change|move|wind)\s+)?(?:the\s+|our\s+)?clocks?\s*(?P<way>(?:go(?:es|ing)?|change|changing|move|turn(?:ed)?|put|set|spring|fall|be\s+(?:put|turned|changed))?\s*(?:back|forward|forwards|ahead|backwards?)?(?:\s+(?:an|one)\s+hour)?)"
                     r"|(?:the\s+)?(?:clock|time)\s+change|(?:daylight[\s-]+savings?(?:\s+time)?|dst|british\s+summer\s+time|bst|summer\s+time)(?:\s+time)?\s*(?P<edge>starts?|begins?|ends?|finish(?:es)?|over|change|kick\s+in|on|in\s+effect|now|happen(?:ing)?)?)"
                     r"(?:\s+(?:again|next|happen(?:ing)?|this\s+(?:autumn|spring|fall|winter|summer)|for\s+(?:winter|summer|(?:the\s+)?(?:autumn|spring|fall))))*(?P<rest>.*)$")
#: "Does Arizona observe daylight saving time?", "do they change the clocks in Japan?"
_HAS_SUMMER_TIME = re.compile(r"(?i)^(?:do|does|is\s+there|did)\s+(?:they\s+|we\s+)?(?:(?P<a>(?:the\s+)?[a-z][a-z .'-]{1,40}?)\s+)?(?:(?:observe|have|use|do|follow|keep)\s+)?(?:daylight[\s-]+savings?(?:\s+time)?|dst|summer\s+time|change\s+(?:the\s+|their\s+)?clocks?)(?:\s+(?:in|for)\s+(?P<b>(?:the\s+)?[a-z][a-z .'-]{1,40}?))?$")
_GONE = re.compile(r"(?i)^(?:have|had|did)\s+(?:the\s+)?clocks?\s+(?:already\s+)?(?:gone|go|went|been\s+put|changed|change)\b\s*(?P<way>back|forward)?(?:\s+(?:an|one)\s+hour)?(?:\s+(?:yet|already|today|last\s+(?:night|weekend)))*(?P<rest>.*)$")
_SOON = re.compile(r"(?i)\s*\b(?P<w>tonight|today|tomorrow|this\s+(?:weekend|week|month)|next\s+(?:weekend|week|month))\b")
_IN_PLACE = re.compile(r"(?i)^\s*(?:(?:in|for|at|across|over|from)\s+(?P<place>(?:the\s+)?[a-z][a-z .'-]{1,40}?))?\s*(?:now|right\s+now|today|at\s+the\s+moment|currently|again|next)?\s*$")
#: Countries whose parts keep different clocks: the zone that stands for them, and the parts that never change.
_PARTLY = {"the US": ("America/New_York", "Most of Arizona and all of Hawaii don't change their clocks."), "Canada": ("America/Toronto", "Most of Saskatchewan and Yukon don't change their clocks."),
           "Australia": ("Australia/Sydney", "Queensland, Western Australia and the Northern Territory don't change their clocks.")}
#: States and provinces, whose clocks differ within one country.
_STATES = {name: zone for zone, names in {
    "America/New_York": "connecticut delaware florida kentucky maine maryland massachusetts new-hampshire new-jersey north-carolina ohio pennsylvania rhode-island south-carolina vermont virginia west-virginia", "America/Detroit": "michigan",
    "America/Chicago": "alabama arkansas illinois iowa kansas louisiana minnesota mississippi missouri nebraska north-dakota oklahoma south-dakota tennessee texas wisconsin", "America/Indiana/Indianapolis": "indiana",
    "America/Denver": "colorado montana new-mexico utah wyoming", "America/Boise": "idaho", "America/Phoenix": "arizona", "America/Los_Angeles": "california nevada oregon washington-state", "America/Anchorage": "alaska",
    "Pacific/Honolulu": "hawaii", "America/Toronto": "ontario quebec", "America/Vancouver": "british-columbia", "America/Edmonton": "alberta", "America/Winnipeg": "manitoba", "America/Regina": "saskatchewan", "America/Halifax": "nova-scotia",
    "America/Moncton": "new-brunswick", "America/St_Johns": "newfoundland", "America/Whitehorse": "yukon", "Australia/Sydney": "new-south-wales nsw", "Australia/Melbourne": "victoria", "Australia/Brisbane": "queensland",
    "Australia/Perth": "western-australia", "Australia/Adelaide": "south-australia", "Australia/Hobart": "tasmania", "Australia/Darwin": "northern-territory"}.items() for name in (words.replace("-", " ") for words in names.split())}
_ALIAS = {"us": "the US", "usa": "the US", "america": "the US", "united states": "the US", "states": "the US", "united states of america": "the US", "uk": "the UK", "britain": "the UK",
          "united kingdom": "the UK", "great britain": "the UK", "england": "England", "scotland": "Scotland", "wales": "Wales", "northern ireland": "Northern Ireland", "europe": "Europe", "eu": "the EU",
          "uae": "the UAE", "netherlands": "the Netherlands", "philippines": "the Philippines"}


#: The time-zone list calls these otherwise: its "Samoa (American)" was taken for Samoa, a day away (2026-12-24).
_OTHER_NAMES = {"WSM": "WS", "ASM": "AS", "CAF": "CF", "COG": "CG", "KNA": "KN", "MAF": "MF", "STP": "ST", "SXM": "SX", "TCA": "TC", "VCT": "VC", "VGB": "VG", "CHI": "JE"}


#: Countries on several clocks, and a name that two places share: a big city for each clock.
_SEVERAL_CLOCKS = {
    "the US": ("New York America/New_York", "Chicago America/Chicago", "Denver America/Denver", "Los Angeles America/Los_Angeles", "Honolulu Pacific/Honolulu"),
    "Canada": ("Halifax America/Halifax", "Toronto America/Toronto", "Winnipeg America/Winnipeg", "Calgary America/Edmonton", "Vancouver America/Vancouver"),
    "Australia": ("Sydney Australia/Sydney", "Brisbane Australia/Brisbane", "Adelaide Australia/Adelaide", "Darwin Australia/Darwin", "Perth Australia/Perth"),
    "Brazil": ("São Paulo America/Sao_Paulo", "Manaus America/Manaus"), "Mexico": ("Mexico City America/Mexico_City", "Cancún America/Cancun", "Tijuana America/Tijuana"),
    "Russia": ("Moscow Europe/Moscow", "Yekaterinburg Asia/Yekaterinburg", "Novosibirsk Asia/Novosibirsk", "Vladivostok Asia/Vladivostok"),
    "Indonesia": ("Jakarta Asia/Jakarta", "Bali Asia/Makassar", "Jayapura Asia/Jayapura"), "Georgia": ("Tbilisi (the country) Asia/Tbilisi", "Atlanta (the US state) America/New_York")}


@lru_cache(maxsize=1)
def _codes() -> dict[str, str]:
    """A country's three letters (app/country_figures.py) to its two, by the list that comes with the time zones."""
    from importlib.resources import files

    from app.country_figures import place_named

    found: dict[str, str] = {}
    try:
        lines = files("tzdata").joinpath("zoneinfo").joinpath("iso3166.tab").read_text(encoding="utf-8").splitlines()
    except (OSError, ModuleNotFoundError):
        return found
    for line in lines:
        if line.startswith("#") or "\t" not in line:
            continue
        two, name = line.split("\t", 1)
        inside = re.search(r"\((.+?)\)", name)
        bare = re.sub(r"\s*\(.+?\)", "", name)
        for said in filter(None, (name, bare if not inside or bare != "Korea" else "", inside and f"{inside[1]} {bare}", inside and inside[1])):
            if (three := place_named(said)) and ":" not in three:
                found.setdefault(three, two)
                break
    named = {line[:2] for line in lines if line[2:3] == "\t"}
    return found | {three: two for three, two in _OTHER_NAMES.items() if two in named}


def _code(country: str) -> str:
    """The two letters of a country, however it is called; "" for anything else."""
    from app.country_figures import place_named

    return _codes().get(place_named(re.sub(r"(?i)^the\s+", "", country.strip(" .'"))) or "", "")


#: Places that the World Bank's list of countries doesn't have.
_NO_LETTERS = {"kosovo": "Europe/Belgrade", "taiwan": "Asia/Taipei", "vatican city": "Europe/Rome", "vatican": "Europe/Rome", "western sahara": "Africa/El_Aaiun"}


@lru_cache(maxsize=256)
def zone_of(place: str) -> tuple[str, str] | None:
    """(how the place is written, its time zone) for a country, a state or a big city; None when it is not known here."""
    from app.intent.live_web import _PLACE_ZONES
    from app.intelligence.radio import zones

    low = re.sub(r"^the\s+", "", " ".join(place.lower().split()).strip(" .'"))
    said = _ALIAS.get(low) or " ".join(word if word in {"of", "and", "the"} else word.capitalize() for word in low.split())
    if said in _PARTLY:
        return said, _PARTLY[said][0]
    if low in {"europe", "eu"}:
        return said, "Europe/Brussels"
    if zone := _STATES.get(low) or _PLACE_ZONES.get(low) or _NO_LETTERS.get(low):
        return said, zone
    if low in {"scotland", "wales", "northern ireland"}:
        return said, "Europe/London"
    if spot := _known_spot(low):                                         # not the town that is being looked up: the answer for this name is kept
        return spot.name, spot.zone
    code = _code(low)
    own = [name for _lat, _lon, codes, name in zones() if code and code in codes]
    if own:
        year = date.today().year
        return said, next((name for name in own if clock_changes(name, year)), own[0])
    return None


@lru_cache(maxsize=512)
def clock_changes(zone: str, year: int) -> tuple[tuple[datetime, int], ...]:
    """The moments (UTC) of a year at which a zone's clocks change, and by how many minutes."""
    there, found = ZoneInfo(zone), []

    def offset(moment: datetime) -> timedelta:
        return moment.astimezone(there).utcoffset() or timedelta()

    start = datetime(year, 1, 1, tzinfo=UTC)
    for day in range(0, 366, 7):
        low, high = start + timedelta(days=day), start + timedelta(days=day + 7)
        if (before := offset(low)) != offset(high):
            while high - low > timedelta(seconds=1):
                middle = low + (high - low) / 2
                low, high = (middle, high) if offset(middle) == before else (low, middle)
            moment = high.replace(microsecond=0)
            found.append((moment, round((offset(high) - before).total_seconds() / 60)))
    return tuple((moment, minutes) for moment, minutes in found if moment.year == year)


def _change(zone: str, now: datetime, way: int, year: int | None) -> tuple[date, str, str, int] | None:
    """One change: its day there, the hour before and after it, and the minutes. `way` is 1 forward, -1 back, 0 either."""
    years = [year] if year else [now.year, now.year + 1]
    for moment, minutes in (item for y in years for item in clock_changes(zone, y)):
        if (way and (minutes > 0) != (way > 0)) or (year is None and moment < now):
            continue
        after = moment.astimezone(ZoneInfo(zone))
        before = after - timedelta(minutes=minutes)
        return before.date(), _hour(before.replace(tzinfo=None)), _hour(after.replace(tzinfo=None)), minutes
    return None


def _last_change(zone: str, now: datetime, way: int = 0) -> tuple[date, str, str, int] | None:
    """The change before now."""
    gone_ = [_change(zone, moment - timedelta(seconds=1), way, None) for year in (now.year - 1, now.year) for moment, minutes in clock_changes(zone, year)
             if moment <= now and (not way or (minutes > 0) == (way > 0))]
    return gone_[-1] if gone_ else None


def _change_said(place: str, change: tuple[date, str, str, int], today: date) -> str:
    day, before, after, minutes = change
    way, past = "forward" if minutes > 0 else "back", day < today
    length = "an hour" if abs(minutes) == 60 else f"{abs(minutes)} minutes"
    # The Union changes at the same moment everywhere, so the hour differs by zone.
    hours = f"at {before}{' UK time' if place.startswith('the UK and') else ''} they {'were' if past else 'are'} set to {after}"
    return (f"In {place} the clocks {'went' if past else 'go'} {way} {_on(day, today)}: {hours}, "
            f"so {'that night ' + ('was ' if past else 'is ') + length + ' longer' if minutes < 0 else length + (' was' if past else ' is') + ' lost'}.")


def _window(word: str, today: date) -> tuple[date, date]:
    """The days "tonight", "this weekend" or "next month" stand for."""
    low = " ".join(word.lower().split())
    monday = today - timedelta(days=today.weekday())
    if low in {"today", "tonight", "tomorrow"}:
        # The clocks change, and the Moon is eclipsed, in the hours after midnight: tonight reaches into tomorrow.
        return today + timedelta(days=low == "tomorrow"), today + timedelta(days=0 if low == "today" else 1)
    if low.endswith("month"):
        first = date(today.year + (today.month == 12 and low.startswith("next")), today.month % 12 + 1 if low.startswith("next") else today.month, 1)
        return first, date(first.year + (first.month == 12), first.month % 12 + 1, 1) - timedelta(days=1)
    start = monday + timedelta(days=(5 if low.endswith("weekend") else 0) + (7 if low.startswith("next") else 0))
    return start, start + timedelta(days=1 if low.endswith("weekend") else 6)


_EVERYWHERE = (("the UK and the rest of Europe", "Europe/London"), ("the US and Canada", "America/New_York"))


def _clock_places(name: str) -> list[tuple[str, str]] | None:
    """The places a question about the clocks is about: the one it names, or Europe and North America. None for an unknown place."""
    if not name:
        return list(_EVERYWHERE)
    found = zone_of(name)
    return [found] if found else None


def clocks_answer(text: str, now: datetime) -> str | None:
    value, year = _take_year(_plain(text), now.date())
    today = now.date()
    if match := _HAS_SUMMER_TIME.match(value):
        name = _one_of(match, "a") or _one_of(match, "b")
        if not name or name in {"they", "we", "you", "it", "people"} or (found := zone_of(name)) is None:
            return None
        said, zone = found
        if (change := _change(zone, now, 0, None)) is None:
            return f"No, {said} doesn't change its clocks.\n{FROM_THE_ZONES}"
        return f"Yes. {_change_said(said, change, today)}" + (f" {_PARTLY[said][1]}" if said in _PARTLY else "") + f"\n{FROM_THE_ZONES}"
    if match := _GONE.match(value):
        place = _IN_PLACE.match(match["rest"])
        places = _clock_places(_one_of(place, "place")) if place else None
        if not places:
            return None
        way = {"back": -1, "forward": 1}.get(_one_of(match, "way"), 0)
        lines = []
        for said, zone in places:
            last, coming_ = _last_change(zone, now), _change(zone, now, way, None)
            if last is None or coming_ is None:
                lines.append(f"{said[0].upper() + said[1:]} doesn't change its clocks.")
                continue
            done = not way or (last[3] > 0) == (way > 0)
            lines.append(("Yes. " if done else "Not yet. ") * (not lines) + _change_said(said, last if done else coming_, today))
        return " ".join(lines) + f"\n{FROM_THE_ZONES}"
    match = _CLOCKS.match(value)
    if not match or not re.search(r"(?i)\b(?:when|what|which|clocks?|dst|daylight|time\s+change|bst)\b", value):
        return None
    way_said, edge, rest = _one_of(match, "way"), _one_of(match, "edge"), match["rest"]
    asks_yes = bool(re.match(r"(?i)(?:is|are|do|does|will)\b", value))
    asks_now = (asks_yes and bool(re.match(r"(?i)(?:is|are)\b", value))) or edge in {"on", "in effect", "now"}
    if not re.match(r"(?i)(?:when|what|which|on\s+which|is|are|do|does|will)\b", value) and not year:
        return None
    if re.search(r"(?i)\bclocks?\b", value) and not re.search(r"(?i)back|forward|ahead|chang|spring|fall", value):
        return None                                                     # "what time do the clocks say"
    soon = _SOON.search(rest) or (_SOON.search(value) if asks_yes else None)
    place = _IN_PLACE.match(_SOON.sub("", rest))
    if place is None:
        return None
    name = _one_of(place, "place") or ("uk" if re.search(r"(?i)\bbst\b|british\s+summer", value) else "")
    places = _clock_places(name)
    if places is None:
        return None
    way = -1 if re.search(r"back|fall", way_said) or re.search(r"end|finish|over", edge) else 1 if re.search(r"forward|ahead|spring", way_said) or re.search(r"start|begin|kick", edge) else 0
    if soon and asks_yes and not asks_now:
        first, last = _window(soon["w"], today)
        changes = [(said, change) for said, zone in places if (change := _change(zone, now - timedelta(days=1), way, None))]
        due = [(said, change) for said, change in changes if first <= change[0] <= last]
        said_ = " ".join(_change_said(said, change, today) for said, change in due or changes)
        return f"{'Yes.' if due else 'No.'} {said_}\n{FROM_THE_ZONES}" if changes else f"No, {places[0][0]} doesn't change its clocks.\n{FROM_THE_ZONES}"
    if asks_now and name:
        said, zone = places[0]
        there = now.astimezone(ZoneInfo(zone))
        ahead = bool(there.dst())
        change = _change(zone, now, 0, None)
        state = "is on summer time now" if ahead else "is not on summer time now" if change else "doesn't change its clocks"
        offset = f"{there:%z}"
        return (f"{'Yes' if ahead else 'No'}, {said} {state} ({there.tzname()}, UTC{offset[:3]}:{offset[3:]})." + (f" {_change_said(said, change, today)}" if change else "")
                + f"\n{FROM_THE_ZONES}")
    lines, still = [], []
    for said, zone in places:
        change = _change(zone, now, way, year)
        if change is None:
            still.append(said)
            continue
        lines.append(_change_said(said, change, today))
        if way and name and (other := _change(zone, now, -way, year)):
            lines.append(f"They {'went' if other[0] < today else 'go'} {'back' if way > 0 else 'forward'} on {_long(other[0])}.")
        elif not way and year and (other := _change(zone, now, -1 if change[3] > 0 else 1, year)):
            lines.append(_change_said(said, other, today).replace(f"In {said} the", "The", 1))
        if name and said in _PARTLY:
            lines.append(_PARTLY[said][1])
    lines += [("No, " + said if asks_yes and not lines else said[0].upper() + said[1:]) + f" doesn't change its clocks{f' in {year}' if year else ''}." for said in still]
    return " ".join(lines) + f"\n{FROM_THE_ZONES}"


# ---------------------------------------------------------------- places

@dataclass(frozen=True)
class Spot:
    name: str
    lat: float
    lon: float
    zone: str
    code: str = ""


def _zone_near(lat: float, lon: float, code: str) -> str:
    from app.intelligence.radio import distance_km, zones

    if code == "UA" and (lat > 46.25 or lon < 32.4):                    # all but Crimea: Odesa and Donetsk lie nearer to Simferopol, an hour away, than to Kyiv
        return "Europe/Kyiv"
    rows = [row for row in zones() if code and code in row[2]] or zones()
    return min(rows, key=lambda row: distance_km(lat, lon, row[0], row[1]))[3] if rows else "UTC"


def _zone_here(lat: float, lon: float, code: str, now: datetime) -> str:
    """The time zone of this computer's own place: of the main cities near it the first that shows the hour which this computer shows."""
    from app.intelligence.radio import distance_km, zones

    rows = [row for row in zones() if code in row[2] and now.astimezone(ZoneInfo(row[3])).utcoffset() == now.utcoffset()]
    return min(rows, key=lambda row: distance_km(lat, lon, row[0], row[1]))[3] if rows else _zone_near(lat, lon, code)


@lru_cache(maxsize=512)
def _hours_ahead(zone: str, year: int) -> tuple[float, float]:
    return tuple(datetime(year, month, 12, 12, tzinfo=ZoneInfo(zone)).utcoffset().total_seconds() / 3600 for month in (1, 7))


#: The states and provinces of the US, Canada and Australia that keep one clock from border to border. The others (Michigan, Texas, Ontario …) lie in two zones.
_TWO_CLOCKS = frozenset({"alaska", "arizona", "florida", "idaho", "indiana", "kansas", "kentucky", "michigan", "nebraska", "nevada", "north dakota", "oregon", "south dakota", "tennessee", "texas",
                         "ontario", "quebec", "british columbia", "newfoundland", "new south wales", "nsw", "western australia"})
_ONE_CLOCK = {**{name: zone for name, zone in _STATES.items() if name not in _TWO_CLOCKS}, "new york": "America/New_York", "georgia": "America/New_York", "district of columbia": "America/New_York",
              "washington": "America/Los_Angeles", "prince edward island": "America/Halifax", "australian capital territory": "Australia/Sydney"}


def sure_zone(lat: float, lon: float, code: str, region: str) -> str:
    """The time zone of a town of the list; "" where another clock is too near to tell, and the town is looked up.

    The clock of the nearest main city was wrong for one town in eleven in the countries that have several: Dowagiac in Michigan had the hour of Knox, Indiana (2026-12-24)."""
    from app.intelligence.radio import distance_km, zones

    if code in {"US", "CA", "AU"}:
        return _ONE_CLOCK.get(region.lower(), "")
    zone, year = _zone_near(lat, lon, code), date.today().year
    if code == "UA":
        return zone
    others = [distance_km(lat, lon, row[0], row[1]) for row in zones() if code in row[2] and _hours_ahead(row[3], year) != _hours_ahead(zone, year)]
    nearest = min((distance_km(lat, lon, row[0], row[1]) for row in zones() if row[3] == zone), default=0.0)
    return zone if not others or min(others) > 4 * nearest + 40 else ""


@lru_cache(maxsize=1)
def _towns() -> dict[str, list[tuple[float, float, str, str, str]]]:
    """The towns of the GeoNames list on this computer (Location privacy installs it), by name: latitude, longitude, name, region, country."""
    found: dict[str, list[tuple[float, float, str, str, str]]] = {}
    path = _ROOT / "data" / "places" / "places.csv"
    if path.is_file():
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                found.setdefault(row["name"].lower(), []).append((float(row["lat"]), float(row["lon"]), row["name"], row["admin1"], row["cc"]))
    return found


@lru_cache(maxsize=1)
def _region_names() -> dict[str, set[tuple[str, str]]]:
    """The regions of that list by what they are called: region, country."""
    from app.location_privacy import region_words

    found: dict[str, set[tuple[str, str]]] = {}
    for region, code in {(row[3], row[4]) for rows in _towns().values() for row in rows}:
        for word in region_words(region):
            found.setdefault(word, set()).add((region, code))
    return found


#: Lands and islands that the list knows only as a small town somewhere else.
_NO_TOWN = frozenset({"bohemia", "istria", "mesopotamia", "moravia", "rhodes", "savoy", "skye"})


def _more_than_a_town(name: str, region: str, code: str) -> bool:
    """Whether a town of the list bears the name of a country, a state or a region elsewhere.

    Where the list is installed, "Greece" was a town in the state of New York, "UK" one in Russia and "Goa" one in the Philippines (2026-12-24)."""
    from app.country_figures import place_named

    return bool(name in _NO_TOWN or name in _STATES or name in _ALIAS or name in _NO_LETTERS or place_named(name) or _region_names().get(name, set()) - {(region, code)})


@lru_cache(maxsize=1)
def _main_cities() -> dict[str, list[Spot]]:
    """The main city of every time zone, by name, from the list that comes with the time zones: Oslo, Dubai, Karachi, Chicago."""
    from importlib.resources import files

    found: dict[str, list[Spot]] = {}
    try:
        lines = files("tzdata").joinpath("zoneinfo").joinpath("zone.tab").read_text(encoding="utf-8").splitlines()
    except (OSError, ModuleNotFoundError):
        return found
    for line in lines:
        parts = line.split("\t")
        match = re.fullmatch(r"([+-])(\d\d)(\d\d)(\d\d)?([+-])(\d{3})(\d\d)(\d\d)?", parts[1]) if not line.startswith("#") and len(parts) > 2 else None
        if match:
            lat = (int(match[2]) + int(match[3]) / 60 + int(match[4] or 0) / 3600) * (-1 if match[1] == "-" else 1)
            lon = (int(match[6]) + int(match[7]) / 60 + int(match[8] or 0) / 3600) * (-1 if match[5] == "-" else 1)
            name = parts[2].rsplit("/", 1)[-1].replace("_", " ")
            found.setdefault(name.lower(), []).append(Spot(name, lat, lon, parts[2], parts[0]))
    return found


#: The town of the question being answered, when it had to be looked up (the tool ``sky_times``).
_LOOKED_UP: ContextVar[Spot | None] = ContextVar("looked_up_town", default=None)


def _spot(name: str) -> Spot | None:
    return _LOOKED_UP.get() or _known_spot(name)


@lru_cache(maxsize=512)
def _known_spot(name: str) -> Spot | None:
    """A town by its name, with its country when one is said ("cambridge, uk"). None for one that is not known, or that could be several."""
    from app.intelligence.gazetteer import CITIES

    low = re.sub(r"^the\s+", "", " ".join(name.lower().split()).strip(" .'"))
    town, _, region = (part.strip() for part in low.partition(","))
    if not region and (split := re.fullmatch(r"(.+?)\s+in\s+(.+)", town)):
        town, region = split[1], split[2]
    if town in CITIES:
        lat, lon, country = CITIES[town]
        code = _code(country)
        if not region or _code(region) == code:
            return Spot(" ".join(word.capitalize() for word in town.split()), lat, lon, _zone_near(lat, lon, code), code)
    if (known := _main_cities().get(town, [])) and (own := [spot for spot in known if not region or _code(region) == spot.code]):
        return own[0]
    rows = _towns().get(town, [])
    if region:
        code = _code(region)
        rows = [row for row in rows if row[4] == code or row[3].lower() == region]
    # The same name in two countries, or twice in one: asking the web with the whole question is better than a guess.
    if not rows or max(row[0] for row in rows) - min(row[0] for row in rows) > .6 or max(row[1] for row in rows) - min(row[1] for row in rows) > .9:
        return None
    lat, lon, said, own, code = rows[0]
    if not region:
        from app.location_privacy import country_name

        if _more_than_a_town(town, own, code):
            return None
        # Nobody else said which one it is, so the answer does: "In Chillicothe, Ohio the Sun sets at …".
        where = own if code in {"US", "CA", "AU"} else country_name(code)
        said = f"{said}, {where}" if where and where != said else said
    return Spot(said, lat, lon, zone, code) if (zone := sure_zone(lat, lon, code, own)) else None


# ---------------------------------------------------------------- the Moon, the seasons, eclipses

_PHASE = re.compile(r"(?i)^(?:(?:when(?:'s|\s+is|\s+was|\s+will\s+be|\s+are)?|what\s+(?:date|day|time)\s+(?:is|was|are)|(?:what|which)\s+(?:date|day)\s+(?:is|was)|what's\s+the\s+date\s+of)\s+|(?=(?:next\s+)?(?:full|new|blue|super)\s*moon))(?:it\s+)?(?:the\s+)?(?P<which>next|last|previous|coming|first)?\s*"
                    r"(?P<phase>full|new|half|blue|super|first\s+quarter|last\s+quarter)\s*moons?(?:\s+(?:dates?|due|again|be))*(?P<rest>.*)$")
_IS_PHASE = re.compile(r"(?i)^(?:is\s+(?:it|there|tonight|today)\s+(?:a\s+)?|(?:is|will)\s+(?:the\s+)?moon\s+(?:be\s+)?)(?P<phase>full|new)(?:\s+moon)?(?P<rest>.*)$")
_MOON_NOW = re.compile(r"(?i)^(?:what(?:'s|\s+is|\s+are|\s+will\s+be)?\s+(?:the\s+)?(?:current\s+)?(?:moon'?s?\s+phase|phase\s+(?:of\s+the\s+moon|is\s+the\s+moon(?:\s+in)?)|moon\s+(?:look(?:ing)?\s+like|doing))|"
                       r"(?:the\s+)?(?:current\s+)?moon\s+phase|(?:which|what)\s+phase\s+is\s+the\s+moon(?:\s+in)?|how\s+(?:full|much\s+of\s+the\s+moon)\s+is\s+(?:the\s+moon|lit|visible))(?:\s+(?:in|at|now|right\s+now|today|tonight|currently|at\s+the\s+moment))*(?P<rest>.*)$")
_QUARTERS = {"new": 0, "first quarter": 1, "half": 1, "full": 2, "blue": 2, "super": 2, "last quarter": 3}
#: Nearer than this at full, the Moon is commonly called a supermoon. There is no official limit.
_NEAR_KM = 360_000


def _here(ut: float, zone: tzinfo | None) -> datetime:
    moment = sky.moment_of(ut)
    try:
        return moment.astimezone(zone)
    except (OSError, OverflowError, ValueError):                        # Windows' own clock rules begin in 1970
        return moment


def zone_at(place: str) -> tuple[str, str] | None:
    """(how the place is written, its time zone) for a country, a state or any town known on this computer."""
    if found := zone_of(place):
        return found
    spot = _known_spot(place)
    return (spot.name, spot.zone) if spot else None


def clock_in(place: str, now: datetime | None = None) -> str | None:
    """"In Samoa it's 1:22 AM on Friday, 25 December 2026 (UTC+13:00)", from this computer's clock; None for a place that is not known here.

    The clock knew only the cities that have a time zone of their name: Kosovo, Mongolia, the USA and Leeds were searched for, and
    Samoa was taken for American Samoa, a day earlier (2026-12-24)."""
    found = zone_at(place)
    return _clock_said(*found, now) if found else None


def _clock_said(said: str, zone: str, now: datetime | None = None) -> str:
    moment = (now or datetime.now().astimezone()).astimezone(ZoneInfo(zone))

    def hour(at: datetime) -> str:
        return f"{at.hour % 12 or 12}:{at:%M %p}"

    day, source = f"{moment:%A}, {moment.day} {moment:%B %Y}", "from this computer's clock and the time-zone database"
    if several := _SEVERAL_CLOCKS.get(said):
        parts = [(city, moment.astimezone(ZoneInfo(name))) for city, _space, name in (part.rpartition(" ") for part in several)]
        others = [f"{hour(at)} in {city}" + (f" ({at:%A})" if at.date() != moment.date() else "") for city, at in parts]
        return f"In {said} it's {', '.join(others[:-1])} and {others[-1]}, on {day}, {source}."
    offset, letters = f"{moment:%z}", moment.tzname() or ""
    return f"In {said} it's {hour(moment)} on {day} ({letters + ', ' if letters.isalpha() else ''}UTC{offset[:3]}:{offset[3:]}), {source}."


def _zone_said(rest: str, now: datetime) -> tuple[tzinfo | None, str] | None:
    """The zone to give hours in: a place's when one is named, else this computer's. None when words are left over."""
    place = _IN_PLACE.match(rest)
    if place is None:
        return None
    if not place["place"]:
        return now.tzinfo, "this computer's time"
    found = zone_of(place["place"])
    return (ZoneInfo(found[1]), f"time in {found[0]}") if found else None


def _month_said(rest: str, today: date) -> tuple[str, int | None]:
    match = re.search(rf"(?i)\s*\b(?:in|of|for|this|next)\s+(?P<m>{'|'.join(_MONTHS)})\b", rest)
    if match:
        return (rest[:match.start()] + rest[match.end():]).strip(), _MONTHS[match["m"].lower()]
    if match := re.search(r"(?i)\s*\b(?:in\s+)?(?P<which>this|next)\s+month\b", rest):
        return (rest[:match.start()] + rest[match.end():]).strip(), today.month if match["which"].lower() == "this" else today.month % 12 + 1
    return rest, None


def _phases_between(start: datetime, end: datetime, phase: int) -> list[float]:
    found, ut = [], sky.julian(start) - 1
    while (ut := sky.next_phase(ut + .01, phase)) < sky.julian(end):
        if ut >= sky.julian(start):
            found.append(ut)
    return found


def moon_answer(text: str, now: datetime) -> str | None:
    value = _plain(text)
    today, ut = now.date(), sky.julian(now)
    if match := _MOON_NOW.match(value):
        where = _zone_said(match["rest"], now)
        if where is None:
            return None
        state, full, new = sky.moon_now(ut), _here(sky.next_phase(ut, 2), where[0]), _here(sky.next_phase(ut, 0), where[0])
        first, second = sorted((("full moon", full), ("new moon", new)), key=lambda row: row[1])
        lit = f"{round(state.lit * 100)}% of its face is lit"
        said = f"The Moon is at its {state.name}" if state.name.endswith("quarter") else f"It's a {state.name}" if state.name.endswith("moon") else f"The Moon is a {state.name}"
        there_today = now.astimezone(where[0]).date()
        return (f"{said}: {lit}. The next {first[0]} is {_on(first[1].date(), there_today, _hour(first[1]))} ({where[1]}), "
                f"the next {second[0]} on {_long(second[1].date())}.\n{FROM_THE_SKY}")
    match = _PHASE.match(value)
    if match is None:
        if (match := _IS_PHASE.match(value)) is None:
            return None
        where = _zone_said(re.sub(r"(?i)\b(?:tonight|today|tomorrow|now)\b", "", match["rest"]), now)
        if where is None or re.search(r"(?i)tomorrow", match["rest"]):
            return None
        near = _here(sky.phase_near(ut, _QUARTERS[match["phase"].lower()]), where[0])
        name, gap = f"{match['phase'].lower()} moon", (near.date() - now.astimezone(where[0]).date()).days
        coming_ = _here(sky.next_phase(ut, _QUARTERS[match["phase"].lower()]), where[0])
        there_today = now.astimezone(where[0]).date()
        return ((f"Yes, the {name} is today, at {_hour(near)} ({where[1]})." if gap == 0 else f"{'Almost' if abs(gap) == 1 else 'No'}. The {'last ' + name + ' was' if near < now else 'next ' + name + ' is'} "
                 + (f"{_on(near.date(), there_today)}, and the next one is on {_long(coming_.date())}." if near < now else f"{_on(near.date(), there_today, _hour(near))} ({where[1]}).")) + f"\n{FROM_THE_SKY}")
    phase = " ".join(match["phase"].lower().split())
    rest, year = _take_year(match["rest"], today)
    rest, month = _month_said(rest, today)
    if (where := _zone_said(rest, now)) is None:
        return None
    zone, there = where
    past = (match["which"] or "").lower() in {"last", "previous"}
    if year and not 1970 < year <= LAST:
        return None
    if phase == "blue":
        # The second full moon in one month of the calendar.
        start = datetime(year or today.year, 1, 1, tzinfo=zone) if year else now
        moons = [_here(item, zone) for item in _phases_between(start - timedelta(days=0 if year else 31), start + timedelta(days=366 if year else 1700), 2)]
        blue = [b for a, b in zip(moons, moons[1:]) if (a.year, a.month) == (b.year, b.month) and (b >= now or year)]
        if not blue:
            return f"{year} has no blue moon (a second full moon in one month).\n{FROM_THE_SKY}" if year else None
        return f"The {'next ' if not year else ''}blue moon{f' of {year}' if year else ''}, the second full moon in one month, is {_on(blue[0].date(), today)}.\n{FROM_THE_SKY}"
    if phase == "super":
        moons = _phases_between(datetime(year, 1, 1, tzinfo=zone), datetime(year + 1, 1, 1, tzinfo=zone), 2) if year else _phases_between(now, now + timedelta(days=800), 2)
        near = [(_here(item, zone), sky.moon(item + sky.delta_t(item)).km) for item in moons]
        near = [(when, km) for when, km in near if km < _NEAR_KM]
        if not near:
            return None
        rule = f"Counted here: a full moon nearer than {_NEAR_KM:,} km (there is no official limit)."
        if year:
            return f"The supermoon{'s' * (len(near) > 1)} of {year}: {_listed(f'{when.day} {when:%B} ({round(km, -2):,.0f} km)' for when, km in near)}. {rule}\n{FROM_THE_SKY}"
        when, km = near[0]
        return f"The next supermoon is {_on(when.date(), now.astimezone(zone).date(), _hour(when))} ({there}), when the full moon is {round(km, -2):,.0f} km away. {rule}\n{FROM_THE_SKY}"
    if phase == "half" and not (year or month or past):
        # Half lit twice a month: whichever of the two quarters comes first.
        first, second = sorted((sky.next_phase(ut, 1), "first quarter, the right half lit in the north") if quarter == 1 else (sky.next_phase(ut, 3), "last quarter, the left half lit in the north") for quarter in (1, 3))
        (one, what), (two, other) = (_here(first[0], zone), first[1]), (_here(second[0], zone), second[1])
        return f"The next half moon is {_on(one.date(), now.astimezone(zone).date(), _hour(one))} ({there}): the {what}. The one after it is on {_long(two.date())} ({other.split(',')[0]}).\n{FROM_THE_SKY}"
    index = _QUARTERS[phase]
    if year or month:
        year = year or (today.year if month and month >= today.month else today.year + 1)
        first = datetime(year, month or 1, 1, tzinfo=zone)
        last = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=zone) if month else datetime(year + 1, 1, 1, tzinfo=zone)
        found = [_here(item, zone) for item in _phases_between(first, last, index)]
        if not found:
            return f"There is no {phase} moon in {first:%B %Y}.\n{FROM_THE_SKY}"
        if month:
            return f"The {phase} moon{'s' * (len(found) > 1)} in {first:%B %Y} {'are' if len(found) > 1 else 'is'} on {_listed(f'{_long(item.date())} at {_hour(item)}' for item in found)} ({there}).\n{FROM_THE_SKY}"
        return f"The {phase} moons of {year} are on {_listed(f'{item.day} {item:%B}' for item in found)} ({there}).\n{FROM_THE_SKY}"
    moment = _here(sky.phase_near(ut - .75 * sky.MONTH, index) if past and sky.phase_near(ut, index) > ut else sky.phase_near(ut, index) if past else sky.next_phase(ut, index), zone)
    after = "" if past else f" The one after it is on {_long(_here(sky.next_phase(sky.julian(moment) + 5, index), zone).date())}."
    name = "first-quarter (half)" if phase == "half" else phase
    return f"The {'last' if past else 'next'} {name} moon {'was' if past else 'is'} {_on(moment.date(), now.astimezone(zone).date(), _hour(moment))} ({there}).{after}\n{FROM_THE_SKY}"


_SEASON = re.compile(r"(?i)^(?:(?:when|what\s+(?:date|day|time))(?:'s|\s+is|\s+was|\s+does|\s+do|\s+did|\s+will)?|what(?:'s|\s+is|\s+was))\s+(?:it\s+)?(?:the\s+)?(?:date\s+of\s+(?:the\s+)?|first\s+day\s+of\s+|start\s+of\s+|beginning\s+of\s+|next\s+)?"
                     r"(?P<what>(?:winter|summer|june|december|midsummer|midwinter)\s+solstice|(?:spring|vernal|march|autumn(?:al)?|fall|september)\s+equinox|(?:the\s+)?(?:next\s+)?(?:solstice|equinox)|(?:shortest|longest)\s+(?:day|night)(?:\s+of\s+(?:the|this)\s+year)?|"
                     r"(?:astronomical\s+)?(?:spring|summer|autumn|fall|winter))(?P<verb>(?:\s+(?:officially|actually|be|on|start(?:s|ed)?|begin(?:s)?|began|fall|due|ends?|ended|over|finish(?:es)?))*)(?P<rest>.*)$")
_SEASON_NAMES = (("spring", "the March equinox", "autumn"), ("summer", "the June solstice", "winter"), ("autumn", "the September equinox", "spring"), ("winter", "the December solstice", "summer"))
_SOUTH = re.compile(r"(?i)\b(?:southern\s+hemisphere|australia|new\s+zealand|south\s+africa|argentina|chile|sydney|melbourne|perth|brisbane|auckland|johannesburg|cape\s+town)\b")


def season_answer(text: str, now: datetime) -> str | None:
    value = _plain(text)
    match = _SEASON.match(value)
    if match is None:
        return None
    what, today = re.sub(r"^(?:the\s+)?(?:next\s+)?", "", match["what"].lower()), now.date()
    ends = bool(re.search(r"(?i)\b(?:ends?|ended|over|finish(?:es)?)\b", match["verb"]))
    if re.fullmatch(r"(?:astronomical\s+)?(?:spring|summer|autumn|fall|winter)", what) and not ends and not re.search(r"(?i)start|begin|began|first\s+day", value):
        return None                                                     # "what is winter like in Oslo"
    rest, year = _take_year(match["rest"], today)
    south = bool(_SOUTH.search(rest))
    rest = _SOUTH.sub("", re.sub(r"(?i)\b(?:in|for|the|northern\s+hemisphere|uk|us|usa|europe|india|england|canada|here)\b", "", rest)).strip(" ,'")
    if rest and not re.fullmatch(r"(?i)(?:officially|start|begin|this|on|\s)+", rest):
        return None
    if what in {"solstice", "equinox"}:
        quarter = min((0, 2) if what == "equinox" else (1, 3), key=lambda q: next(sky.season(y, q) for y in (today.year, today.year + 1) if sky.season(y, q) > sky.julian(now)))
    else:
        quarter = (0 if re.search(r"march|spring|vernal", what) else 1 if re.search(r"june|summer", what) else 2 if re.search(r"september|autumn|fall", what) else 3 if re.search(r"december|winter", what)
                   else 3 if ("shortest day" in what or "longest night" in what) else 1)
        if south and not re.search(r"march|june|september|december", what):
            quarter = (quarter + 2) % 4
        quarter = (quarter + ends) % 4                                  # winter ends when spring begins
    this = _here(sky.season(year or today.year, quarter), now.tzinfo)
    moments = [this] if year else [this, _here(sky.season(today.year + 1, quarter), now.tzinfo)]
    moment = this if year or this.date() >= today or (today - this.date()).days < 40 and not ends else moments[-1]
    name, event, other = _SEASON_NAMES[quarter]
    here, there = (other, name) if south else (name, other)
    day = moment.date()
    verb = "was" if day < today else "is"
    length = {1: "the longest day of the year" if not south else "the shortest day of the year", 3: "the shortest day of the year" if not south else "the longest day of the year"}.get(quarter, "day and night are about equally long")
    where = "the southern half of the world" if south else "the northern half of the world"
    first = f"{event[0].upper() + event[1:]} {verb} {_on(day, today, _hour(moment))} (this computer's time)."
    second = f"In {where} {here} {'began' if day < today else 'begins'} then{': ' + length if quarter % 2 else ', when ' + length}; in the other half it is {there}."
    asked_start, month = re.search(r"start|begin|began|first", value, re.I), ("March", "June", "September", "December")[quarter]
    if asked_start and re.search(r"(?i)australia|new\s+zealand|sydney|melbourne|perth|brisbane|auckland", value):
        # Down under a season begins with its month; the solstice is only the shortest or longest day.
        return f"In Australia and New Zealand {here} starts on 1 {month}. {first}\n{FROM_THE_SKY}"
    third = f" Weather services count {here} from 1 {month}." if asked_start else ""
    after = f" The next one is on {_long(moments[-1].date())}." if day < today and not year else ""
    return f"{first} {second}{after}{third}\n{FROM_THE_SKY}"


@lru_cache(maxsize=1)
def _outlines() -> tuple[dict, ...]:
    """The countries' outlines HAYAT's globe draws (Natural Earth)."""
    try:
        return tuple(json.loads((Path(__file__).parent / "assets" / "earth" / "countries.json").read_text(encoding="utf-8"))["countries"])
    except (OSError, ValueError, KeyError):
        return ()


_FULL_NAME = {"United States of America": "the United States", "Dem. Rep. Congo": "the DR Congo", "Central African Rep.": "the Central African Republic", "Dominican Rep.": "the Dominican Republic", "United Kingdom": "the United Kingdom",
              "United Arab Emirates": "the UAE", "Eq. Guinea": "Equatorial Guinea", "S. Sudan": "South Sudan", "Bosnia and Herz.": "Bosnia and Herzegovina", "W. Sahara": "Western Sahara", "Fr. S. Antarctic Lands": "", "Czechia": "Czechia",
              "Philippines": "the Philippines", "Netherlands": "the Netherlands", "Bahamas": "the Bahamas", "Solomon Is.": "the Solomon Islands", "Falkland Is.": "the Falkland Islands", "Gambia": "the Gambia", "Somaliland": "Somalia", "N. Cyprus": "Cyprus"}


def _land_name(name: str, lat: float, lon: float) -> str:
    """How a country is called in a sentence; a far-off part of one goes by its own name."""
    if name == "France" and lon < -40:
        return "French Guiana"
    if name == "United States of America" and lat > 50 and lon < -129:
        return "Alaska"
    return _FULL_NAME.get(name, name)


@lru_cache(maxsize=2)
def _land(step: float = .25):
    """Which country each quarter of a degree of land belongs to (row, column -> number in `_outlines`, 0 for sea)."""
    import numpy as np
    from PIL import Image, ImageDraw

    width, height = round(360 / step), round(180 / step)
    image = Image.new("I", (width, height), 0)
    draw = ImageDraw.Draw(image)
    for number, country in enumerate(_outlines(), 1):
        for ring in country["polygons"]:
            if len(ring) < 3:
                continue
            draw.polygon([((lon + 180) / step, (90 - lat) / step) for lon, lat in ring], fill=number)
    return np.asarray(image)


@lru_cache(maxsize=64)
def lands_under(eclipse: sky.Eclipse) -> tuple[str, ...]:
    """The countries over which the full shadow or the ring passes, in the order it reaches them."""
    import numpy as np

    path = sky.path_of(eclipse, 2)
    if not path or not _outlines():
        return ()
    land, step = _land(), .25
    near = np.zeros_like(land, dtype=bool)
    for index, (lat, lon) in enumerate(path):
        # Where the day begins and ends the shadow falls so flat that it is drawn out far past the last point of the middle line.
        reach = 9 if index in {0, len(path) - 1} else 2.4
        wide = min(180, reach / max(.05, math.cos(lat * sky.RAD)))
        rows = range(max(0, int((90 - lat - reach) / step)), min(land.shape[0], int((90 - lat + reach) / step) + 1))
        columns = [int((lon + 180 + ahead * step) / step) % land.shape[1] for ahead in range(-int(wide / step), int(wide / step) + 1)]
        near[np.ix_(list(rows), columns)] = True
    rows, columns = np.nonzero(near & (land > 0))
    if not len(rows):
        return ()
    when = sky.full_shadow_over(eclipse, np.stack([90 - (rows + .5) * step, (columns + .5) * step - 180], axis=1))
    first: dict[str, float] = {}
    for moment, number, row, column in zip(when.tolist(), land[rows, columns].tolist(), rows.tolist(), columns.tolist()):
        name = _land_name(_outlines()[number - 1]["name"], 90 - row * step, column * step - 180)
        if moment and name:
            first[name] = min(first.get(name, 1e12), moment)
    return tuple(sorted(first, key=lambda name: first[name]))


@lru_cache(maxsize=64)
def _regions(eclipse: sky.Eclipse) -> tuple[str, ...]:
    """The continents from which an eclipse is seen, from where the middles of their countries lie."""
    seen: dict[str, list[bool]] = {}
    for country in _outlines():
        lon, lat = country["label"]
        if eclipse.of == "moon":
            here = sky.height_of(sky.moon, eclipse.ut, lat, lon) > 0
        else:
            here = sky.seen_from(eclipse, lat, lon).size > .01
        part = country["continent"]
        if part in {"North America", "South America"}:
            part = "the Americas" if eclipse.of == "moon" else part
        seen.setdefault(part, []).append(here)
    whole = [name for name, values in seen.items() if name not in {"Antarctica", "Seven seas (open ocean)"} and sum(values) >= .75 * len(values)]
    partly = [name for name, values in seen.items() if name not in {"Antarctica", "Seven seas (open ocean)", *whole} and sum(values) >= max(1, .12 * len(values))]
    return tuple(whole + [f"parts of {name}" for name in partly])


_ECLIPSE = re.compile(r"(?i)^(?:(?P<lead>when(?:'s|\s+is|\s+was|\s+will(?:\s+there)?(?:\s+be)?|\s+are|\s+were|\s+does|\s+do)?|what(?:'s|\s+is|\s+was)\s+the\s+date\s+of|what\s+(?:date|day|time)\s+(?:is|was)|(?:is|are|will|was|were)\s+there\s+(?:be\s+)?(?:going\s+to\s+be\s+)?|"
                      r"how\s+(?:many|long\s+(?:is\s+it\s+)?until)|list(?:\s+all)?|(?:what|which)(?:'s|\s+is|\s+was|\s+are)?)\s*|(?=(?:the\s+)?(?:next|last|previous|upcoming)\b)|(?=(?:solar\s+|lunar\s+)?eclipses\b))"
                      r"(?:it\s+|there\s+)?(?:the\s+|an?\s+|any\s+|all\s+)?(?P<which>next|last|previous|coming|upcoming|first)?\s*(?P<count>two|three|four|five|\d)?\s*"
                      r"(?P<words>(?:(?:total|full|complete|annular|ring\s+of\s+fire|partial|hybrid|penumbral|solar|lunar|sun|moon|blood)\s+)*)(?P<noun>eclipses?|blood\s+moon|ring\s+of\s+fire)(?:\s+of\s+the\s+(?P<body>sun|moon))?"
                      r"(?P<verb>(?:\s+(?:be|happen(?:ing)?|due|again|visible|seen|(?:to\s+)?see|expected|occur|are\s+there|will\s+there\s+be|were\s+there|coming(?:\s+up)?))*)(?P<rest>.*)$")
_FROM = re.compile(r"(?i)^\s*(?:(?:visible|seen|that\s+(?:is|will\s+be|can\s+be)\s+(?:visible|seen))\s+)?(?:(?:(?:in|from|over|for|across|at)\s+)?(?P<place>(?:the\s+)?[a-z][a-z .,'-]{1,40}?))?\s*(?:happen|be\s+visible|be|visible|again)?\s*$")


@dataclass(frozen=True)
class _View:
    """From where an eclipse is looked at: a town, or a country in rough squares."""

    name: str
    spots: tuple[tuple[float, float], ...]
    zone: str = ""                                                      # a town's own time zone
    ground: tuple[tuple[float, float], ...] = ()                        # a country's land in a fine grid

    def path_over(self, eclipse: sky.Eclipse) -> bool:
        """Whether the full shadow or the ring passes over it. Most paths run far away, which a dozen points of the middle line show at once."""
        import numpy as np

        ground = np.array(self.ground or self.spots)
        if line := sky.path_of(eclipse, 8):
            def upon(points):
                lat, lon = points[:, 0] * sky.RAD, points[:, 1] * sky.RAD
                return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], axis=1)
            if (upon(ground) @ upon(np.array(line)).T).max() < math.cos(20 * sky.RAD):
                return False
        return bool(sky.full_shadow_over(eclipse, ground).any())

    def without_alaska(self) -> _View:
        return replace(self, ground=tuple((lat, lon) for lat, lon in self.ground if not (lat > 50 and lon < -129)))


def _view_of(place: str) -> _View | None:
    if spot := _spot(place):
        return _View(spot.name, ((spot.lat, spot.lon),), spot.zone)
    return _country_view(place)


@lru_cache(maxsize=32)
def _country_view(place: str) -> _View | None:
    from app.country_figures import place_named

    code = place_named(re.sub(r"(?i)^the\s+", "", place.strip(" .'")))
    number = next((index for index, row in enumerate(_outlines(), 1) if code and row["code"] == code), None)
    if number is None:
        return None
    import numpy as np

    rows, columns = np.nonzero(_land() == number)
    if not len(rows):
        return None
    every = max(1, len(rows) // 70)
    name = _outlines()[number - 1]["name"]
    ground = tuple((90 - (row + .5) * .25, (column + .5) * .25 - 180) for row, column in zip(rows.tolist(), columns.tolist()))
    return _View(_FULL_NAME.get(name, name), ground[::every], "", ground)


def _best_view(eclipse: sky.Eclipse, view: _View) -> sky.Seen:
    """What the best placed spot sees of an eclipse of the Sun: the spots of a country are weighed roughly first."""
    if not view.zone and eclipse.lat is not None:
        # Far more than a quarter of the way round the Earth from the shadow's middle nothing is seen.
        near = [spot for spot in view.spots if eclipse.kind == "partial" or _angle(spot, (eclipse.lat, eclipse.lon or 0.0)) < 105]
        if not near:
            return sky.Seen(0.0, eclipse.ut, "", 0.0, None, None, 0.0)
    return max((sky.seen_from(eclipse, lat, lon) for lat, lon in view.spots), key=lambda seen: seen.size)


def _angle(one: tuple[float, float], two: tuple[float, float]) -> float:
    a, b, step = one[0] * sky.RAD, two[0] * sky.RAD, (one[1] - two[1]) * sky.RAD
    return math.acos(max(-1.0, min(1.0, math.sin(a) * math.sin(b) + math.cos(a) * math.cos(b) * math.cos(step)))) / sky.RAD


def _eclipse_said(eclipse: sky.Eclipse, today: date, name: str, view: _View | None = None, seen: sky.Seen | None = None) -> str:
    """One eclipse in two or three sentences."""
    moment = eclipse.moment
    past = moment.date() < today
    was = "was" if past else "is"
    # A town has its own date: at 04:13 UTC on 12 January it is still the evening of the 11th in New York.
    there = _here(seen.ut if seen is not None else eclipse.ut, ZoneInfo(view.zone)) if view and view.zone else None
    lead = f"{name} {was} {_on((there or moment).date(), today)}"
    if eclipse.of == "moon":
        what = {"total": f"The Moon {was} wholly in the Earth's shadow for {_span(round(eclipse.seconds / 60) * 60)}", "partial": f"At its deepest {round(eclipse.size * 100)}% of the Moon's width {was} in the Earth's shadow",
                "penumbral": f"The Moon only {'passed' if past else 'passes'} through the pale edge of the shadow, which is hard to notice"}[eclipse.kind]
        regions = _regions(eclipse) if view is None else ()
        clock = f"deepest at {_hour(there)} there ({moment:%H:%M} UTC)" if there else f"deepest at {moment:%H:%M} UTC"
        return f"{lead}, {clock}. {what}." + (f" It {was} up in the sky then in {_listed(regions)}." if regions else "")
    if seen is not None and view is not None:
        lands = lands_under(eclipse) if eclipse.kind != "partial" else ()
        ring = eclipse.kind == "annular"
        where = f" It {was} {'a ring of fire' if ring else 'total'} over {_listed(lands)}." if lands else ""
        if there:
            share = f"total for {_span(seen.seconds)}" if seen.kind == "total" else f"a ring of fire for {_span(seen.seconds)}" if seen.kind == "annular" else f"partial, with up to {round(seen.size * 100)}% of the Sun's width covered"
            return f"{lead}. In {view.name} it {was} {share}, at about {_hour(there)} there.{where if seen.kind == 'partial' else ''}"
        if seen.kind == "partial":
            return f"{lead}. There it {was} partial, with up to about {round(seen.size * 20) * 5}% of the Sun's width covered, at about {_here(seen.ut, UTC):%H:%M} UTC.{where}"
        others = [land for land in lands if land != view.name]
        return f"{lead}. It {was} {'a ring of fire' if seen.kind == 'annular' else 'total'} along a narrow path there, at about {_here(seen.ut, UTC):%H:%M} UTC, and partial in the rest of the country." + (f" The path also {'crossed' if past else 'crosses'} {_listed(others)}." if others else "")
    if eclipse.kind == "partial":
        regions = _regions(eclipse)
        return f"{lead}, deepest at {moment:%H:%M} UTC. Up to {round(eclipse.size * 100)}% of the Sun's width {was} covered, and it {was} total nowhere." + (f" It {was} seen from {_listed(regions)}." if regions else "")
    lands, regions = lands_under(eclipse), _regions(eclipse)
    kind = {"total": f"It {was} total", "annular": f"It {was} a ring of fire (the Moon {was} a little too small to cover the Sun)", "hybrid": f"It {was} total in the middle of its path and a ring at the ends"}[eclipse.kind]
    path = f" along a narrow path over {_listed(lands)}" if lands else " only over the sea"
    longest = f"; at its longest it {'lasted' if past else 'lasts'} {_span(eclipse.seconds)}" if eclipse.seconds else ""
    return f"{lead}, deepest at {moment:%H:%M} UTC. {kind}{path}{longest}." + (f" Around the path it {was} partial, seen from {_listed(regions)}." if regions else "")


def _eclipse_row(item: sky.Eclipse, today: date, year: bool = False) -> str:
    lands = lands_under(item) if item.of == "sun" and item.kind != "partial" else ()
    day = item.moment.date()
    return (f"- {_long(day) if not year else f'{day.day} {day:%B}'}: {item.kind} {'solar' if item.of == 'sun' else 'lunar'} eclipse" + (f", {'a ring' if item.kind == 'annular' else 'total'} over {_listed(lands)}" if lands else "")
            + (" (past)" if year and day < today else ""))


def _seen_eclipses(view: _View, of: str, kinds: tuple[str, ...], start: float, *, back: bool, year: int | None, today: date, name: str) -> str | None:
    """The first eclipse a place sees, of the kind asked for."""
    if of == "moon":
        for eclipse in sky.eclipses("moon", start, kinds=kinds or ("total", "partial"), count=14, back=back):
            if any(sky.height_of(sky.moon, eclipse.ut, lat, lon) > 0 for lat, lon in view.spots[::8]):
                return None if year and eclipse.moment.year != year else _eclipse_said(eclipse, today, name, view)
        return None
    whole = kinds and "partial" not in kinds                            # only the narrow path counts
    for eclipse in sky.eclipses("sun", start, count=5 if year else 170, back=back, most_years=LAST + 1 - today.year if not back else today.year - FIRST):
        if year and eclipse.moment.year != year:
            break
        if whole and (eclipse.kind not in kinds or not view.path_over(eclipse)):
            continue
        seen = _best_view(eclipse, view)
        if seen.size < .02 or kinds == ("partial",) and seen.kind != "partial":
            continue
        if seen.kind == "partial" and not view.zone and eclipse.kind != "partial" and view.path_over(eclipse):
            # The spots looked from lie far apart; the narrow path runs between them.
            seen = replace(seen, kind="annular" if eclipse.kind == "annular" else "total")
        said = _eclipse_said(eclipse, today, name, view, seen)
        if view.name == "the United States" and seen.kind != "partial" and "the United States" not in lands_under(eclipse):
            said = said.replace("along a narrow path there", "along a narrow path in Alaska", 1).replace(" The path also crosses Alaska.", "").replace("crosses Alaska and ", "crosses ")
            others = view.without_alaska()
            later = None if back else next((other for other in sky.eclipses("sun", eclipse.ut, kinds=kinds or (seen.kind,), count=40, most_years=60) if others.path_over(other)), None)
            if later:
                said += f" The next one over the other states is on {_long(later.moment.date())}."
        return said
    return None


#: "Can I see the next lunar eclipse from London?", "Will the next solar eclipse be visible in India?": an eclipse, and whether it is seen from there.
_SEE_IT = re.compile(
    r"(?i)^(?:(?:can|could|will|would|do|am|are)\s+(?:i|we|you|they|(?:people|anyone|someone)(?:\s+(?:in|from)\s+(?P<who>(?:the\s+)?[a-z][a-z .,'-]{1,40}?))?)\s+(?:be\s+)?(?:able\s+to\s+)?(?:see|watch|observe|view|catch)\s+(?P<a>[^?]*?\beclipse\b[^?]*?)"
    r"|(?:will|is|was|would)\s+(?P<b>[^?]*?\beclipse\b[^?]*?)\s+(?:be\s+|going\s+to\s+be\s+)?(?:visible|seen|viewable))"
    r"(?:\s+(?:in|from|over|across|at)\s+(?P<place>(?!.*\s(?:in|from|on|of)\s)(?:the\s+)?[a-z][a-z .,'-]{1,40}?)|\s+here)?(?:\s+(?P<late>tonight|tomorrow|this\s+(?:week|month|year)|next\s+(?:week|month|year)))?$")
#: Where an eclipse is "seen" that is not a place on Earth: "the eclipse in the photo".
_NO_PLACE = re.compile(r"(?i)(?:the\s+(?:photos?|pictures?|images?|videos?|menu|app|list|sky|air|window|screen|dark|day\s*time|morning|evening|afternoon|night|film|movie|book|game|plane|train|car)|this|that|an?|some|any|space)\b")


@dataclass(frozen=True)
class _SeeIt:
    """Which eclipse a "can I see it from ...?" is about, and from where ("here" when no place is said)."""

    of: str                                                             # "sun", "moon" or "" for either
    kinds: tuple[str, ...]
    place: str
    first: date | None = None                                           # the days it is looked for in; None for simply the next one
    last: date | None = None
    span: str = ""


def _seen_asked(value: str, today: date) -> _SeeIt | None:
    """None for "the eclipse in the photo" and for "Can I watch Eclipse?", which is a film."""
    match = _SEE_IT.match(value)
    if match is None:
        return None
    what = f"{(match['a'] or match['b']).strip()} {match['late'] or ''}".strip()
    rest, year = _take_year(re.sub(r"(?i)^(?:the|an?|any)\s+", "", what), today)
    rest, month = _month_said(rest, today)
    if not month and (named := re.search(rf"(?i)\b(?:{'|'.join(_MONTHS)})\b", rest)):    # "the August 2027 eclipse", "the 2 August solar eclipse"
        rest, month = " ".join((rest[:named.start()] + rest[named.end():]).split()), _MONTHS[named[0].lower()]
    if month:                                                           # the number of the day says nothing the month does not
        rest = re.sub(r"(?i)^\s*(?:the\s+)?\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?", "", rest)
    soon = _SOON.search(rest)
    asked = _ECLIPSE.match(f"when is the {_SOON.sub('', rest)}".strip())
    if (asked is None or not re.fullmatch(r"(?i)\s*(?:in|of|on)?\s*(?:the\s+)?(?:\d{1,2}(?:st|nd|rd|th)?)?\s*(?:of)?\s*", asked["rest"]) or year and not FIRST <= year <= LAST
            or not re.match(r"(?i)(?:the|an?|any|next|solar|lunar|total|partial|annular)\b", what)):
        return None
    place = " ".join((match["place"] or match["who"] or "here").split())
    if _NO_PLACE.match(place):
        return None
    words, body = f"{_one_of(asked, 'words')} {_one_of(asked, 'noun')}", _one_of(asked, "body")
    of = "moon" if body == "moon" or re.search(r"lunar|moon|blood|penumbral", words) else "sun" if body == "sun" or re.search(r"solar|sun|annular|ring|hybrid", words) else ""
    kinds = ("total", "hybrid") if re.search(r"total|full|complete|blood", words) else ("annular", "hybrid") if re.search(r"annular|ring", words) else ("partial",) if "partial" in words else ()
    first = last = None
    span = ""
    if soon:
        (first, last), span = _window(soon["w"], today), " ".join(soon["w"].lower().split())
    elif month:
        of_year = year or today.year + (month < today.month)
        first, last = date(of_year, month, 1), date(of_year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
        span = f"in {first:%B %Y}"
    elif year:
        first, last, span = date(year, 1, 1), date(year, 12, 31), f"in {year}"
    return _SeeIt(of, kinds, "here" if _HERE.match(place) else place, first, last, span)


def _seen_or_not(asks: _SeeIt, now: datetime) -> str | None:
    """Yes or no, and what is seen there; when it is not, the next one that is."""
    today, start = now.date(), sky.julian(now)
    view = _view_of(asks.place.lower())
    if view is None:
        return None
    bodies = [asks.of] if asks.of else ["sun", "moon"]
    adjective = {("total", "hybrid"): "total ", ("annular", "hybrid"): "annular ", ("partial",): "partial "}.get(asks.kinds, "")
    label = f"{adjective}{ {'sun': 'solar ', 'moon': 'lunar '}.get(asks.of, '')}eclipse"
    if asks.first and asks.last:
        first = max(asks.first, today) if asks.last >= today else asks.first    # of this year only what is still to come
        begin = sky.julian(datetime(first.year, first.month, first.day)) - .01
        found = [item for one in bodies for item in sky.eclipses(one, begin, kinds=asks.kinds, count=7, most_years=1.02) if first <= item.moment.date() <= asks.last]
    else:
        found = [item for one in bodies for item in sky.eclipses(one, start, kinds=asks.kinds)]
        found = sorted(found, key=lambda item: item.ut)[:1]
    looked = []                                                         # (eclipse, what is seen of it, whether it is above the horizon)
    for item in sorted(found, key=lambda item: item.ut):
        seen = _best_view(item, view) if item.of == "sun" else None
        looked.append((item, seen, seen.size >= .02 or view.path_over(item) if seen else any(sky.height_of(sky.moon, item.ut, lat, lon) > 0 for lat, lon in view.spots[::8])))
    good = [(item, seen) for item, seen, up in looked if up and (item.of == "sun" or item.kind != "penumbral")]
    if len(good) > 1:
        return f"Yes, {len(good)} of them {asks.span}:\n" + "\n".join(f"- {_eclipse_said(item, today, 'The ' + adjective + ('solar' if item.of == 'sun' else 'lunar') + ' eclipse', view, seen)}" for item, seen in good) + f"\n{FROM_THE_SKY}"
    if good:
        item, seen = good[0]
        kind = "solar" if item.of == "sun" else "lunar"
        name = f"The next {adjective}{kind} eclipse" if not asks.first else f"The {adjective}{kind} eclipse" if len(looked) == 1 else f"The one {adjective}{kind} eclipse {asks.span} seen {'well ' if item.of == 'moon' else ''}there"
        return f"Yes. {_eclipse_said(item, today, name, view, seen)}\n{FROM_THE_SKY}"
    if not looked:
        lead, of, after = f"No. There is no {label} {'left ' if asks.first and asks.first < today <= asks.last else ''}{asks.span}.", asks.of or "sun", max(start, sky.julian(datetime(asks.last.year, asks.last.month, asks.last.day)) + 1)
    elif len(looked) > 1:
        faint = sum(up for _item, _seen, up in looked)
        lead = f"No. None of the {len(looked)} {label}s {asks.span} is seen {'well ' if faint else ''}from {view.name}{'; the Moon only passes through the pale edge of the shadow, which is hard to notice' if faint else ''}."
        of, after = asks.of or "sun", looked[-1][0].ut + .5
    else:
        item, _seen, up = looked[0]
        kind, was, day = "solar" if item.of == "sun" else "lunar", "was" if item.moment.date() < today else "is", _long(item.moment.date())
        name = f"The next {adjective}{kind} eclipse" if not asks.first else f"The {adjective}{kind} eclipse"
        lead = f"Hardly. {name}, on {day}, {was} only a pale one: the Moon passes through the edge of the Earth's shadow, which is hard to notice." if up else f"No. {name}, on {day}, {was} not seen from {view.name}."
        of, after = item.of, item.ut + .5
    later = _seen_eclipses(view, of, asks.kinds, max(after, start), back=False, year=None, today=today, name=f"The next {adjective}{'solar' if of == 'sun' else 'lunar'} eclipse seen {'well ' if of == 'moon' else ''}in {view.name}")
    return f"{lead}{f' {later}' if later else ''}\n{FROM_THE_SKY}"


def eclipse_answer(text: str, now: datetime) -> str | None:
    value = _plain(text)
    if asks := _seen_asked(value, now.date()):
        return _seen_or_not(asks, now)
    match = _ECLIPSE.match(value)
    if match is None:
        return None
    today, start = now.date(), sky.julian(now)
    words, lead, which = f"{_one_of(match, 'words')} {_one_of(match, 'noun')}", _one_of(match, "lead"), _one_of(match, "which")
    rest, year = _take_year(match["rest"], today)
    rest, month = _month_said(rest, today)
    soon = _SOON.search(rest)
    if (place := _FROM.match(_SOON.sub("", rest))) is None:
        return None
    where = _one_of(place, "place")
    if re.match(r"(?:list|what|which)\b", lead) and not which and not year and not where:
        return None                                                     # "what is a lunar eclipse?"
    body = _one_of(match, "body")
    of = "moon" if body == "moon" or re.search(r"lunar|moon|blood|penumbral", words) else "sun" if body == "sun" or re.search(r"solar|sun|annular|ring|hybrid", words) else ""
    kinds = ("total", "hybrid") if re.search(r"total|full|complete|blood", words) else ("annular", "hybrid") if re.search(r"annular|ring", words) else ("partial",) if "partial" in words else ("penumbral",) if "penumbral" in words else ()
    past = which in {"last", "previous"} or bool(re.search(r"(?i)^(?:when|what)\s*(?:'s\s+|\s)(?:was|were)\b", value))
    adjective = {("total", "hybrid"): "total ", ("annular", "hybrid"): "annular ", ("partial",): "partial ", ("penumbral",): "penumbral "}.get(kinds, "")
    label, order = f"{adjective}{ {'sun': 'solar ', 'moon': 'lunar '}.get(of, '')}eclipse", "last" if past else "next"
    bodies = [of] if of else ["sun", "moon"]
    if where:
        view = _view_of(where)
        if view is None or year and not FIRST <= year <= LAST:
            return None
        begin = sky.julian(datetime(year, 1, 1)) if year else start
        lines = []
        for item in bodies:
            kind = "solar" if item == "sun" else "lunar"
            name = f"The {'first' if year else order} {adjective}{kind} eclipse seen in {view.name}{f' in {year}' if year else ''}"
            said = _seen_eclipses(view, item, kinds, begin, back=past, year=year, today=today, name=name)
            lines.append(said or f"No {adjective}{kind} eclipse {f'of {year}' if year else f'from now to {LAST}' if not past else f'since {FIRST}'} is seen in {view.name}.")
        return "\n\n".join(lines) + f"\n{FROM_THE_SKY}"
    if year or month or soon:
        if year and not FIRST <= year <= LAST:
            return None
        if soon:
            first, last = _window(soon["w"], today)
        elif month:
            of_year = year or today.year + (month < today.month)
            first, last = date(of_year, month, 1), date(of_year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
        else:
            first, last = date(year, 1, 1), date(year, 12, 31)
        found = sorted((item for one in bodies for item in sky.eclipses(one, sky.julian(datetime(first.year, first.month, first.day)) - .01, kinds=kinds, count=7, most_years=1.02)
                        if first <= item.moment.date() <= last), key=lambda item: item.ut)
        span = f"in {year}" if year and not month and not soon else f"in {first:%B %Y}" if month else " ".join(soon["w"].lower().split())
        if not found:
            coming_ = min((item for one in bodies for item in sky.eclipses(one, max(start, sky.julian(datetime(last.year, last.month, last.day)) + 1), kinds=kinds)), key=lambda item: item.ut, default=None)
            after = f" The next one is on {_long(coming_.moment.date())}." if coming_ else ""
            return f"{'No. ' if lead.startswith(('is', 'are', 'will')) else ''}There is no {label} {span}.{after}\n{FROM_THE_SKY}"
        if len(found) == 1:
            only = f"The only {adjective}{'solar' if found[0].of == 'sun' else 'lunar'} eclipse {span}"
            return f"{_eclipse_said(found[0], today, only)}\n{FROM_THE_SKY}"
        return f"There are {len(found)} {label}s {span}:\n" + "\n".join(_eclipse_row(item, today, year=True) for item in found) + f"\n{FROM_THE_SKY}"
    count = _DATE_WORDS.get(_one_of(match, "count")) or int(_one_of(match, "count") or 1)
    found = sorted((item for one in bodies for item in sky.eclipses(one, start, kinds=kinds, count=count, back=past)), key=lambda item: item.ut, reverse=past)
    if not found:
        return None
    if count > 1:
        return f"The {order} {count} {label}s:\n" + "\n".join(_eclipse_row(item, today) for item in found[:count]) + f"\n{FROM_THE_SKY}"
    lines = [_eclipse_said(item, today, f"The {order} {adjective}{'solar' if item.of == 'sun' else 'lunar'} eclipse") for item in found[:1 if of else 2]]
    if of == "moon" and not kinds and found[0].kind == "penumbral" and not past and (real := sky.eclipses("moon", found[0].ut, kinds=("partial", "total"))):
        lines.append(_eclipse_said(real[0], today, "The next one you can see well"))
    return "\n\n".join(lines) + f"\n{FROM_THE_SKY}"


# ---------------------------------------------------------------- the Sun's day at a place

_SUN = re.compile(r"(?i)^(?:(?:what|at\s+what)\s+time(?:'s|\s+is|\s+does|\s+do|\s+will|\s+did|\s+was)?|when(?:'s|\s+is|\s+does|\s+will|\s+did|\s+was)?|how\s+long\s+is|how\s+many|how\s+much|what(?:'s|\s+is)\s+(?:the\s+)?(?:time\s+of\s+)?)?\s*(?:the\s+)?"
                  r"(?P<what>sun\s*rise|sun\s*set|sun\s*down|sun\s*up|sun\s+(?:rises?|sets?|come(?:s)?\s+up|go(?:es)?\s+down|be\s+up)|(?:it\s+)?(?:gets?|be|get)\s+(?:dark|light)|day\s*light(?:\s+hours)?|(?:hours\s+of\s+)?day\s*light|day(?:\s+length)?|length\s+of\s+(?:the\s+)?day|solar\s+noon|dawn|dusk)(?:\s+times?)?(?:\s+(?:is|are)\s+there)?"
                  r"(?P<rest>.*)$")
_PRAYERS = {"fajr": "Fajr", "fajar": "Fajr", "suhoor": "Fajr", "sehri": "Fajr", "dhuhr": "Dhuhr", "zuhr": "Dhuhr", "dhuhur": "Dhuhr", "zohar": "Dhuhr", "asr": "Asr", "maghrib": "Maghrib", "magrib": "Maghrib", "iftar": "Maghrib", "iftari": "Maghrib", "isha": "Isha", "isha'a": "Isha", "ishaa": "Isha"}
_PRAYER = re.compile(rf"(?i)^(?:(?:what|at\s+what)\s+time(?:'s|\s+is|\s+are|\s+does)?|when(?:'s|\s+is|\s+are|\s+does)?|what(?:'s|\s+is|\s+are)|give\s+me|show\s+me)?\s*(?:the\s+)?(?P<what>(?:{'|'.join(_PRAYERS)})(?:\s+(?:prayer|salah|salat|namaz|azan|adhan))?|(?:muslim\s+|islamic\s+)?(?:prayers?|salah|salat|namaz|adhan|azan))"
                     r"(?:\s+times?|\s+timings?|\s+begin|\s+start)*(?P<rest>.*)$")
_DAY_SAID = re.compile(r"(?i)\s*\b(?:on\s+)?(?P<d>today|tonight|tomorrow|this\s+(?:morning|evening|afternoon)|now|right\s+now|(?:the\s+)?\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:" + "|".join(_MONTHS) + r")(?:\s+\d{4})?|(?:" + "|".join(_MONTHS) + r")\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|"
                       r"(?:next\s+|this\s+)?(?:" + "|".join(_WEEKDAYS) + r"))\b")


def _day_and_place(rest: str, now: datetime) -> tuple[date, Spot | None, str] | None:
    """The day and the town of the rest of a question ("tomorrow in Leeds"), and the town's name when it is not known here. None when words are left over."""
    from app.dates import last_and_coming, parse_date

    day, today = None, now.date()
    if match := _DAY_SAID.search(rest):
        said = " ".join(match["d"].lower().split())
        rest = (rest[:match.start()] + " " + rest[match.end():]).strip()
        name = said.split()[-1]
        day = (today + timedelta(days=1) if said == "tomorrow" else last_and_coming(name, today)[1] if name in _WEEKDAYS else today if not re.search(r"\d", said) else parse_date(re.sub(r"^the\s+|\bof\s+", "", said), today))
        if day is None:
            return None
        if day < today and re.search(r"\d", said) and not re.search(r"\d{4}", said):
            day = parse_date(re.sub(r"^the\s+|\bof\s+", "", said) + f" {today.year + 1}", today) or day    # the coming 3 March, not the last one
    rest = re.sub(r"(?i)^\s*(?:the\s+)?(?:times?|prayers?)\b", "", rest).strip(" ,")
    match = re.fullmatch(r"(?i)(?:(?:in|at|for|over|from)\s+)?(?P<p>(?:the\s+)?[^\W\d_][\w .,'-]{1,45}?)?", rest)
    if match is None:
        return None
    spot = _spot(match["p"].lower()) if match["p"] else _LOOKED_UP.get()
    if spot is None:
        # "When does it get dark matter?" names no town: one that is not known here needs its "in".
        named = re.fullmatch(r"(?i)(?:in|at|for|over|from)\s+(?!(?:my|our|your|his|her|their|this|that|these|those|an?|some|any|every|which|what)\b)(.+)", rest)
        return (day or today, None, "" if not match["p"] else named[1]) if not match["p"] or named else None
    return day or now.astimezone(ZoneInfo(spot.zone)).date(), spot, ""


def _clock(ut: float | None, zone: ZoneInfo) -> str:
    if ut is None:
        return ""
    moment = _here(ut, zone) + timedelta(seconds=30)
    return _hour(moment)


def _hours_of(day: date, zone: ZoneInfo) -> float:
    return (datetime(day.year, day.month, day.day, 12, tzinfo=zone).utcoffset() or timedelta()).total_seconds() / 3600


def _day_said_at(day: date, now: datetime, zone: tzinfo) -> str:
    """"today (Tuesday 22 December)". Where it is already another day there, the date alone: whose tomorrow it is would be a guess."""
    here, there = now.date(), now.astimezone(zone).date()
    word = {0: "today", 1: "tomorrow"}.get((day - here).days) if here == there else None
    return f"{word} ({day:%A} {day.day} {day:%B})" if word else f"on {_long(day)}"


def _sun_asked(value: str) -> tuple[str, str] | None:
    """What a question about the Sun asks for ("sunset"), and the rest of it with the day and the town."""
    match = _SUN.match(value)
    if match is None or not re.match(r"(?i)(?:what|when|at\s+what|how\s+(?:long|many|much)|sun\s*\w*|dawn|dusk|day\s*\w*|hours|solar)\b", value):
        return None
    what = " ".join(match["what"].lower().split())
    return None if what == "day" and not re.match(r"(?i)how\s+long\s+is\s+the\s+day", value) else (what, match["rest"])


def sun_answer(text: str, now: datetime) -> str | None:
    asks = _sun_asked(_plain(text))
    if asks is None:
        return None
    what = asks[0]
    found = _day_and_place(asks[1], now)
    if found is None:
        return None
    day, spot, _name = found
    if spot is None:
        return None                                                     # sky_request sends it to the tool, which looks the place up
    zone, hours = ZoneInfo(spot.zone), _hours_of(day, ZoneInfo(spot.zone))
    rise, fall = (sky.sun_at(day, spot.lat, spot.lon, rising=way, zone_hours=hours) for way in (True, False))
    first, last = (sky.sun_at(day, spot.lat, spot.lon, -6, rising=way, zone_hours=hours) for way in (True, False))
    when = _day_said_at(day, now, zone)

    def at(ut: float) -> str:
        """The hour, with a word where the evening of that day ends after midnight (Reykjavik in June)."""
        return _clock(ut, zone) + (" (just after midnight that night)" if _here(ut, zone).date() > day else "")

    if rise is None or fall is None:
        up = sky.height_of(sky.sun, sky.sun_noon(day, spot.lon, hours), spot.lat, spot.lon) > 0
        return f"In {spot.name} the Sun {'stays up all day and night' if up else 'does not rise'} {when}.\n{FROM_THE_SKY}"
    length = _span((fall - rise) * 86400)
    if re.search(r"dark|dusk", what):
        lead = f"In {spot.name} it gets dark at about {at(last)} {when}, when twilight ends; the Sun sets at {at(fall)}." if last else f"In {spot.name} it stays light all night {when}; the Sun sets at {at(fall)}."
    elif re.search(r"light|dawn", what) and "daylight" not in what.replace(" ", ""):
        lead = f"In {spot.name} it gets light at about {at(first)} {when}, and the Sun rises at {at(rise)}." if first else f"In {spot.name} it stays light all night {when}; the Sun rises at {at(rise)}."
    elif re.search(r"length|day\s*light|^day", what):
        lead = f"In {spot.name} the day is {length} long {when}: the Sun rises at {at(rise)} and sets at {at(fall)}."
    elif "noon" in what:
        lead = f"In {spot.name} the Sun stands highest at {at(sky.sun_noon(day, spot.lon, hours))} {when}."
    else:
        setting = bool(re.search(r"set|down", what))
        lead = f"In {spot.name} the Sun {'sets' if setting else 'rises'} at {at(fall if setting else rise)} {when} and {'rises' if setting else 'sets'} at {at(rise if setting else fall)}; the day is {length} long."
    return f"{lead}\n{FROM_THE_SKY}"


#: The Sun's depth at Fajr and Isha by the authority each country follows; Isha as "+90" is minutes after Maghrib.
_METHODS = {"MWL": ("the Muslim World League", 18, 17), "ISNA": ("the Islamic Society of North America", 15, 15), "Egypt": ("the Egyptian General Authority of Survey", 19.5, 17.5), "Makkah": ("Umm al-Qura University, Mecca", 18.5, "+90"),
            "Karachi": ("the University of Islamic Sciences, Karachi", 18, 18), "Dubai": ("the UAE's authority", 18.2, 18.2), "Turkey": ("Turkey's Diyanet", 18, 17), "Singapore": ("Singapore's MUIS", 20, 18)}
_BY_LAND = {"US": "ISNA", "CA": "ISNA", "EG": "Egypt", "SD": "Egypt", "LY": "Egypt", "SY": "Egypt", "LB": "Egypt", "IQ": "Egypt", "SA": "Makkah", "YE": "Makkah", "QA": "Makkah", "PK": "Karachi", "IN": "Karachi", "BD": "Karachi", "AF": "Karachi", "AE": "Dubai", "TR": "Turkey",
            "SG": "Singapore", "MY": "Singapore", "ID": "Singapore"}


def prayer_times(day: date, spot: Spot) -> tuple[dict[str, float | None], str]:
    """The five prayers of a day at a place, and whose rule for Fajr and Isha was used."""
    authority, fajr, isha = _METHODS[_BY_LAND.get(spot.code, "MWL")]
    hours = _hours_of(day, ZoneInfo(spot.zone))
    noon = sky.sun_noon(day, spot.lon, hours)
    tt = noon + sky.delta_t(noon)
    declination = math.asin(math.sin(sky.tilt(tt) * sky.RAD) * math.sin(sky.sun(tt).lon * sky.RAD)) / sky.RAD
    shadow = math.atan(1 / (1 + math.tan(abs(spot.lat - declination) * sky.RAD))) / sky.RAD
    maghrib = sky.sun_at(day, spot.lat, spot.lon, rising=False, zone_hours=hours)
    late = maghrib + int(isha) / 1440 if isinstance(isha, str) and maghrib else None if isinstance(isha, str) else sky.sun_at(day, spot.lat, spot.lon, -isha, rising=False, zone_hours=hours)
    return {"Fajr": sky.sun_at(day, spot.lat, spot.lon, -fajr, rising=True, zone_hours=hours), "Sunrise": sky.sun_at(day, spot.lat, spot.lon, rising=True, zone_hours=hours), "Dhuhr": noon + 1.5 / 1440,
            "Asr": sky.sun_at(day, spot.lat, spot.lon, shadow, rising=False, zone_hours=hours), "Maghrib": maghrib, "Isha": late}, authority


def _prayer_asked(value: str) -> tuple[str, str] | None:
    """Which prayer a question asks the hour of ("fajr", or "prayer" for all five), and the rest of it."""
    match = _PRAYER.match(value)
    if match is None:
        return None
    word = match["what"].lower().split()[0]
    timed = re.search(r"(?i)\btim(?:es?|ings?)\b", value)
    if word not in _PRAYERS and not timed:
        return None                                                     # "what is prayer?" is not about its hours
    if word in _PRAYERS and not timed and not re.match(r"(?i)(?:when|what\s+time|at\s+what\s+time)\b", value):
        return None
    return word, match["rest"]


def prayer_answer(text: str, now: datetime) -> str | None:
    value = _plain(text)
    asks = _prayer_asked(value)
    if asks is None:
        return None
    word = asks[0]
    found = _day_and_place(asks[1], now)
    if found is None:
        return None
    day, spot, _name = found
    if spot is None:
        return None
    times, authority = prayer_times(day, spot)
    zone = ZoneInfo(spot.zone)
    when = _day_said_at(day, now, zone)
    note = f"Worked out from the Sun by the rule of {authority}; Asr by the earlier (standard) time. Mosques can differ by some minutes."
    if word in _PRAYERS and "times" not in value.lower():
        name = _PRAYERS[word]
        if times[name] is None:
            return f"In {spot.name} the Sun doesn't sink low enough for {name} {when}, so ask your mosque which rule it follows.\n{note}"
        extra = " (Iftar)" if word.startswith("iftar") else " (Suhoor ends then)" if word in {"suhoor", "sehri"} else ""
        return f"{name}{extra} in {spot.name} is at {_clock(times[name], zone)} {when}.\n{note}"
    return (f"Prayer times in {spot.name} {when}: " + ", ".join(f"{name} {_clock(ut, zone) if ut else 'not reached'}" for name, ut in times.items()) + f".\n{note}")


# ---------------------------------------------------------------- the year itself

_NEXT_LEAP = re.compile(r"(?i)^(?:when(?:'s|\s+is|\s+was|\s+will\s+be|\s+are|\s+were)?|what(?:'s|\s+is|\s+was|\s+are|\s+were)?|which(?:\s+(?:year|years))?(?:\s+(?:is|are|was))?|what\s+years?\s+(?:is|are|was))\s+(?:the\s+)?(?P<which>next|last|previous|upcoming)?\s*(?P<count>two|three|four|five|six|ten|\d{1,2})?\s*leap\s+years?(?:\s+(?:be|after\s+(?P<after>\d{4})|from\s+now))?$")
_IS_LEAP = re.compile(r"(?i)^(?:is|was|will)\s+(?:the\s+year\s+)?(?P<y>\d{4}|this\s+year|next\s+year|last\s+year|it)\s+(?:be\s+)?a\s+leap\s+year$")
_LEAP_BETWEEN = re.compile(r"(?i)^(?:(?:what|which)\s+(?:are\s+)?(?:the\s+)?|(?:list|how\s+many)\s+(?:all\s+)?(?:the\s+)?)(?:years\s+(?:are|were)\s+)?leap\s+years?\s+(?:are\s+there\s+|were\s+there\s+)?(?:between|from)\s+(?P<a>\d{4})\s+(?:and|to)\s+(?P<b>\d{4})$")
_WEEK = re.compile(r"(?i)^(?:(?:what|which)(?:'s|\s+is)?\s+(?:the\s+)?(?:current\s+)?(?:(?:iso|calendar)\s+)?week(?:\s+(?:number|no\.?))?(?:\s+of\s+the\s+year)?(?:\s+(?:is\s+(?:it|this|today)|are\s+we\s+(?:in|on)|now))?|(?:the\s+)?(?:current\s+)?week\s+number)(?:\s+(?:is|of|for)\s+(?P<when>.+?))?(?:\s+(?:in|today|now|of\s+the\s+year|right\s+now))*$")
_DAY_OF_YEAR = re.compile(r"(?i)^(?:(?:what|which)(?:'s)?\s+(?:is\s+)?(?:the\s+)?(?:number\s+)?day\s+(?:number\s+)?of\s+the\s+year\s+(?:is\s+(?:it|today)|are\s+we\s+(?:in|on))?|what\s+(?:number\s+)?day\s+(?:number\s+)?of\s+the\s+year)\s*(?:is\s+(?:it|today))?(?:\s+(?:today|now))?$")
_LEFT = re.compile(r"(?i)^how\s+many\s+(?P<unit>days|weeks|working\s+days|work\s*days|weekends|months)\s+(?:are\s+)?(?:there\s+)?(?:(?:left|remain(?:ing)?|to\s+go)\s+(?:are\s+there\s+)?(?:(?:in|of)\s+)?|(?:(?:left|remain(?:ing)?|to\s+go)\s+)?(?:until|till|before)\s+the\s+end\s+of\s+)(?:(?:the\s+|this\s+)(?P<span>year|month)|(?P<y>20\d\d))$")
_DAYS_IN = re.compile(rf"(?i)^how\s+many\s+(?P<unit>days|weeks)\s+(?:are\s+)?(?:there\s+)?(?:in|does|did|has)\s+(?:(?:the\s+year\s+)?(?P<y>\d{{4}})|(?P<m>{'|'.join(_MONTHS)})(?:\s+(?P<my>\d{{4}}))?|(?P<w>this|next|last)\s+(?P<span>month|year)|a\s+leap\s+year)(?:\s+(?:have|has))?$")
_THIRTEENTH = re.compile(r"(?i)^(?:when(?:'s|\s+is|\s+was)?|what(?:'s|\s+is)\s+the\s+date\s+of|how\s+many)\s+(?:the\s+)?(?P<which>next|last|previous)?\s*friday(?:s)?\s+(?:the\s+)?(?:13(?:th)?(?:s)?|thirteenths?)(?:\s+(?:are\s+(?:there\s+)?|were\s+(?:there\s+)?)?(?:in\s+)?(?P<y>\d{4}|this\s+year|next\s+year))?$")
_COUNTED = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5, "5th": 5, "last": -1}
_NTH = re.compile(rf"(?i)^(?:(?:when(?:'s|\s+is|\s+was|\s+will)?|what(?:'s|\s+is|\s+was)?\s+(?:the\s+)?date\s+(?:is|of|was)|what\s+(?:date|day)\s+(?:is|was)|what(?:'s|\s+is))\s+)?(?:the\s+)?(?P<n>{'|'.join(_COUNTED)})\s+(?P<day>{'|'.join(_WEEKDAYS)})\s+(?:of|in)\s+(?P<m>{'|'.join(_MONTHS)}|this\s+month|next\s+month|last\s+month)(?:\s+(?P<y>\d{{4}}|this\s+year|next\s+year))?$")
#: "How many days are in this month?"
_DATE_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10}


def _leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _year_of(said: str | None, today: date) -> int:
    low = " ".join(str(said or "this").lower().split())
    return int(low) if low.isdigit() else today.year + (1 if low.startswith("next") else -1 if low.startswith("last") else 0)


def year_answer(text: str, now: datetime) -> str | None:
    """Leap years, week numbers, days left, Friday the 13th and "the third Monday of March"."""
    from app.dates import parse_date

    value, today = _plain(text), now.date()
    if match := _IS_LEAP.match(value):
        year = _year_of(None if match["y"].lower() == "it" else match["y"], today)
        why = ("it divides by 400" if year % 400 == 0 else "it divides by 100 but not by 400" if year % 100 == 0 else "it divides by 4" if year % 4 == 0 else "it does not divide by 4")
        return f"{'Yes' if _leap(year) else 'No'}, {year} {'is' if year >= today.year else 'was'} {'' if _leap(year) else 'not '}a leap year: {why}. February {'has' if year >= today.year else 'had'} {29 if _leap(year) else 28} days.\n{WORKED_OUT}"
    if match := _LEAP_BETWEEN.match(value):
        years = [year for year in range(int(match["a"]), min(int(match["b"]), int(match["a"]) + 400) + 1) if _leap(year)]
        return f"{len(years)} leap year{'s' * (len(years) != 1)} from {match['a']} to {match['b']}" + (f": {_listed(map(str, years))}." if years else ".") + f"\n{WORKED_OUT}"
    if match := _NEXT_LEAP.match(value):
        if not match["which"] and not match["count"] and not match["after"]:
            return None if re.match(r"(?i)what(?:'s|\s+is)", value) else f"Leap years come every four years: the next are {_listed(str(year) for year in range(today.year, today.year + 14) if _leap(year) and date(year, 2, 29) >= today)}.\n{WORKED_OUT}"
        back = (match["which"] or "").lower() in {"last", "previous"}
        count = _DATE_WORDS.get((match["count"] or "").lower()) or int(match["count"] or 1)
        start = int(match["after"]) + 1 if match["after"] else today.year + 0
        years, year = [], start
        while len(years) < count and 0 < year < 10000:
            if _leap(year) and (match["after"] or (date(year, 2, 29) >= today if not back else date(year, 2, 29) < today)):
                years.append(year)
            year += -1 if back else 1
        if count == 1:
            day = date(years[0], 2, 29)
            this = " (this year)" if years[0] == today.year else ""
            return f"The {'last' if back else 'next'} leap year{' after ' + match['after'] if match['after'] else ''} {'was' if back else 'is'} {years[0]}{this}: its 29 February {'was' if back else 'is'} a {day:%A}.\n{WORKED_OUT}"
        return f"The {'last' if back else 'next'} {count} leap years are {_listed(map(str, years))}.\n{WORKED_OUT}"
    if match := _WEEK.match(value):
        day = parse_date(re.sub(r"(?i)\bof\s+", "", match["when"]), today) if match["when"] and not re.fullmatch(r"(?i)it|this|today|now|the\s+year", match["when"]) else today
        if day is None:
            return None
        year, week, weekday = day.isocalendar()
        monday = day - timedelta(days=weekday - 1)
        return f"{'It' if day == today else _short(day)} is {'in ' if day != today else ''}week {week} of {year}, Monday {_short(monday)} to Sunday {_short(monday + timedelta(days=6))} (weeks as ISO and Europe count them, from the week with the first Thursday).\n{WORKED_OUT}"
    if _DAY_OF_YEAR.match(value):
        total = 366 if _leap(today.year) else 365
        return f"Today, {_long(today)}, is day {today.timetuple().tm_yday} of {total}.\n{WORKED_OUT}"
    if (match := _LEFT.match(value)) and (not match["y"] or int(match["y"]) == today.year):
        whole = _one_of(match, "span") != "month"
        end = date(today.year, 12, 31) if whole else date(today.year + (today.month == 12), today.month % 12 + 1, 1) - timedelta(days=1)
        gap, unit = (end - today).days, " ".join(match["unit"].lower().split())
        ahead = [today + timedelta(days=step) for step in range(1, gap + 1)]
        span = f"{today.year}" if whole else f"{today:%B}"
        count = {"days": f"{gap} day{'s' * (gap != 1)}", "weeks": f"{gap // 7} week{'s' * (gap // 7 != 1)} and {gap % 7} day{'s' * (gap % 7 != 1)}", "months": f"{12 - today.month} whole month{'s' * (12 - today.month != 1)} and {(date(today.year + (today.month == 12), today.month % 12 + 1, 1) - today).days - 1} days",
                 "working days" if unit != "workdays" else "workdays": f"{sum(day.weekday() < 5 for day in ahead)} weekdays (Monday to Friday, holidays not taken off)", "weekends": " and ".join(f"{(number := sum(day.weekday() == at for day in ahead))} {name}{'s' * (number != 1)}" for at, name in ((5, "Saturday"), (6, "Sunday")))}[unit]
        return f"{count} are left in {span} after today ({_long(today)}).\n{WORKED_OUT}" if gap else f"Today is the last day of {span}.\n{WORKED_OUT}"
    if match := _DAYS_IN.match(value):
        if match["m"] or (match["span"] or "").lower() == "month":
            month = _MONTHS[match["m"].lower()] if match["m"] else (today.month - 1 + {"this": 0, "next": 1, "last": -1}[match["w"].lower()]) % 12 + 1
            year = int(match["my"]) if match["my"] else today.year + (0 if match["m"] else (today.month == 12 and month == 1) - (today.month == 1 and month == 12))
            days = (date(year + month // 12, month % 12 + 1, 1) - date(year, month, 1)).days
            name = f"{date(year, month, 1):%B}"
            if month == 2 and not match["my"] and match["m"]:
                return f"February has 28 days, and 29 in a leap year; in {year} it has {days}.\n{WORKED_OUT}"
            return f"{name}{f' {year}' if match['my'] or not match['m'] else ''} has {days} days" + (f", {days // 7} weeks and {days % 7} days" if match["unit"].lower() == "weeks" else "") + f".\n{WORKED_OUT}"
        year = int(match["y"]) if match["y"] else today.year + {"this": 0, "next": 1, "last": -1}[match["w"].lower()] if match["w"] else 0
        days = 366 if not year or _leap(year) else 365
        named = f"{year}" if year else "A leap year"
        return f"{named} has {days} days" + (f", which is 52 weeks and {days - 364} day{'s' * (days > 365)}" if match["unit"].lower() == "weeks" else "") + f".\n{WORKED_OUT}"
    if match := re.match(r"(?i)^how\s+many\s+days\s+(?:are\s+(?:there\s+)?|does\s+)(?:in\s+)?(?:this|the\s+current)\s+month(?:\s+have)?$", value):
        days = (date(today.year + (today.month == 12), today.month % 12 + 1, 1) - date(today.year, today.month, 1)).days
        return f"{today:%B} has {days} days.\n{WORKED_OUT}"
    if match := _THIRTEENTH.match(value):
        if match["y"] or re.match(r"(?i)how\s+many", value):
            year = _year_of(match["y"], today)
            days = [date(year, month, 13) for month in range(1, 13) if date(year, month, 13).weekday() == 4]
            return f"{year} has {len(days)} Friday{'s' * (len(days) != 1)} the 13th: {_listed(f'{day.day} {day:%B}' for day in days)}.\n{WORKED_OUT}"
        back, day = (match["which"] or "").lower() in {"last", "previous"}, today
        while day.day != 13 or day.weekday() != 4:
            day += timedelta(days=-1 if back else 1)
        return f"The {'last' if back else 'next'} Friday the 13th {'was' if back else 'is'} in {day:%B %Y}: {_short(day)}, {_away(day, today)}.\n{WORKED_OUT}"
    if match := _NTH.match(value):
        low = " ".join(match["m"].lower().split())
        step = {"this month": 0, "next month": 1, "last month": -1}.get(low)
        month = _MONTHS.get(low) or (today.month - 1 + (step or 0)) % 12 + 1
        year = _year_of(match["y"], today) if match["y"] else today.year + ((today.month - 1 + step) // 12 if step is not None else month < today.month)
        day = nth(year, month, _WEEKDAYS[match["day"].lower()], _COUNTED[match["n"].lower()])
        if day.month != month:
            return f"{date(year, month, 1):%B %Y} has no {match['n'].lower()} {match['day'].capitalize()}.\n{WORKED_OUT}"
        return f"The {match['n'].lower()} {match['day'].capitalize()} of {day:%B %Y} {'was' if day < today else 'is'} {_short(day)}, {_away(day, today)}.\n{WORKED_OUT}"
    return None


# ---------------------------------------------------------------- days off, and the Chinese year

_NATIONS = {"england": "England and Wales", "scotland": "Scotland", "northern ireland": "Northern Ireland", "ireland": "Ireland", "us": "the United States"}
_NATION = {"": "england", "uk": "england", "united kingdom": "england", "britain": "england", "great britain": "england", "england": "england", "wales": "england", "england and wales": "england", "london": "england", "scotland": "scotland",
           "northern ireland": "northern ireland", "ireland": "ireland", "republic of ireland": "ireland", "us": "us", "usa": "us", "america": "us", "united states": "us", "states": "us"}
_OFF_DAY = r"(?P<who>uk|us|u\.s\.|american|english|british|scottish|irish)?\s*(?P<kind>bank|public|federal|national)\s+holidays?"
_NEXT_OFF = re.compile(rf"(?i)^(?:when(?:'s|\s+is|\s+was|\s+are)?|what(?:'s|\s+is|\s+are)?|how\s+(?:long|many\s+days)\s+(?:is\s+it\s+)?(?:until|till))?\s*(?:the\s+)?(?P<which>next|last|previous|upcoming)\s+{_OFF_DAY}(?:\s+(?:in|for)\s+(?P<place>(?:the\s+)?[a-z ]{{2,30}}?))?$")
_LIST_OFF = re.compile(rf"(?i)^(?:(?:when|what|which|list|show(?:\s+me)?|give\s+me|how\s+many)(?:'s|\s+are|\s+is)?(?:\s+all)?\s+)?(?:the\s+)?{_OFF_DAY}(?:\s+dates?)?(?:\s+are\s+there)?(?:\s+(?:in|for)\s+(?P<place>(?:the\s+)?[a-z ]{{2,30}}?))?$")
_IS_OFF = re.compile(rf"(?i)^is\s+(?P<day>.{{3,40}}?)\s+(?:a|an)\s+{_OFF_DAY}(?:\s+(?:in|for)\s+(?P<place>(?:the\s+)?[a-z ]{{2,30}}?))?$")


def _holidays_of(nation: str, year: int) -> dict[date, str]:
    return moving_days.federal_holidays(year) if nation == "us" else moving_days.bank_holidays(year, nation)


def holiday_answer(text: str, now: datetime) -> str | None:
    """Bank holidays in the United Kingdom and Ireland and federal holidays in the United States."""
    from app.dates import parse_date

    value, year = _take_year(_plain(text), now.date())
    today = now.date()
    match = _NEXT_OFF.match(value) or _IS_OFF.match(_plain(text)) or _LIST_OFF.match(value)
    if match is None:
        return None
    who = {"american": "us", "u.s.": "us", "english": "england", "british": "uk", "scottish": "scotland", "irish": "ireland"}.get(_one_of(match, "who"), _one_of(match, "who"))
    kind, place = _one_of(match, "kind"), re.sub(r"^the\s+", "", _one_of(match, "place")) or who
    if kind == "federal":
        place = place or "us"
    elif kind in {"public", "national"} and not place:
        return None                                                     # it depends on the country, which was not said
    nation = _NATION.get(place)
    if nation is None or (nation == "us") != (kind != "bank" and place in {"us", "usa", "america", "united states", "states"}) and nation == "us" and kind == "bank" and not place:
        return None
    where = _NATIONS[nation]
    word = "federal holiday" if nation == "us" else "public holiday" if nation == "ireland" else "bank holiday"
    source = WORKED_OUT + (" A government can add or move one." if nation != "us" else "")
    if "day" in match.groupdict():
        day = parse_date(re.sub(r"(?i)\bof\s+", "", match["day"]), today) or day_named(match["day"], today)
        if day is None and _one_of(match, "day") in _WEEKDAYS:
            from app.dates import last_and_coming
            day = last_and_coming(_one_of(match, "day"), today)[1]
        if day is None or not 2021 <= day.year <= LAST:
            return None
        name = _holidays_of(nation, day.year).get(day)
        for moved, title in _holidays_of(nation, day.year).items():
            bare = re.sub(r"\s*\((?:substitute day|observed)\)$", "", title)
            if not name and bare != title and any(day in days_of(feast, day.year) for feast in feasts_named(bare)):
                return f"Yes, {bare} is a {word} in {where}. In {day.year} it falls on a {day:%A}, so the day off is {_long(moved)}.\n{source}"
        coming_ = next((other for y in (day.year, day.year + 1) for other in _holidays_of(nation, y) if other > day), None)
        return (f"Yes, {_long(day)} is a {word} in {where}: {name}." if name else f"No, {_long(day)} is not a {word} in {where}." + (f" The next one after it is {_long(coming_)} ({_holidays_of(nation, coming_.year)[coming_]})." if coming_ else "")) + f"\n{source}"
    if "which" in match.groupdict():
        days = [(day, name) for y in range(today.year - 1, today.year + 2) for day, name in _holidays_of(nation, y).items()]
        if _one_of(match, "which") in {"last", "previous"}:
            day, name = [row for row in days if row[0] < today][-1]
            return f"The last {word} in {where} was {_on(day, today)}: {name}.\n{source}"
        (day, name), (after, other) = [row for row in days if row[0] >= today][:2]
        return f"The next {word} in {where} is {_on(day, today)}: {name}. The one after it is on {_long(after)} ({other}).\n{source}"
    if not year and not place and kind != "bank":
        return None
    year = year or today.year
    if not 2021 <= year <= LAST:
        return None
    rows = _holidays_of(nation, year)
    also = " Scotland and Northern Ireland have some other days: ask me for them by name." if nation == "england" and place != "england" else ""
    return f"The {len(rows)} {word}s in {where} in {year}:\n" + "\n".join(f"- {day:%A} {day.day} {day:%B}: {name}" for day, name in rows.items()) + f"\n{also.strip() + ' ' if also else ''}{source}"


_ZODIAC = re.compile(r"(?i)^(?:what|which)(?:'s|\s+is|\s+was)?\s+(?:the\s+|my\s+)?(?:chinese\s+)?(?:(?:zodiac|year)\s+)?(?:chinese\s+)?(?:animal|zodiac(?:\s+(?:animal|sign))?|sign|year\s+of\s+the\s+what)\s*(?P<rest>.*)$")
_WHAT_YEAR = re.compile(r"(?i)^(?:(?:what|which)\s+(?:chinese\s+)?(?:animal\s+)?(?:year|animal)\s+(?:is|was)(?:\s+it)?|is|was)\s*(?P<rest>.*?)(?:\s+(?:the\s+)?(?:in|by|of|according\s+to)\s+the\s+(?:chinese\s+(?:zodiac|calendar)))$")


def zodiac_answer(text: str, now: datetime) -> str | None:
    """"What Chinese zodiac animal is 2027?": the year begins in January or February, so a birthday before that belongs to the year before."""
    value, year = _take_year(_plain(text), now.date())
    match = _ZODIAC.match(value) or _WHAT_YEAR.match(value)
    if match is None or not re.search(r"(?i)chinese|zodiac", value) or re.search(r"(?i)\bstar\s+sign|horoscope|western", value):
        return None
    if re.sub(r"(?i)\b(?:am|i|if|was|born|for|is|it|the|in|of|a|person|someone|year|people|now|this|chinese|zodiac|calendar)\b", "", match["rest"]).strip(" ,'"):
        return None
    if year is None and re.search(r"(?i)\b(?:i|my|born)\b", value):
        return None                                                     # the owner's own: the brain may know their birthday
    year = year or now.year
    if not FIRST < year < LAST:
        return None
    begins, ends = moving_days.chinese_day(year, 1, 1), moving_days.chinese_day(year + 1, 1, 1) - timedelta(days=1)
    animal, before = moving_days.ANIMALS[(year - 4) % 12], moving_days.ANIMALS[(year - 5) % 12]
    return (f"{year} is the Year of the {animal}: it {'began' if begins <= now.date() else 'begins'} on {_short(begins)} and {'ended' if ends < now.date() else 'ends'} on {_short(ends)}. "
            f"The days before {begins.day} {begins:%B} still belong to the {before}.\n{WORKED_OUT}")


# ---------------------------------------------------------------- the whole

#: One of these must stand in a question before any of the patterns above is tried: it keeps every other message at a few microseconds.
_WORTH = re.compile(r"(?i)\b(?:when|until|till|til|date|dates|day|days|week(?:end)?s?|months?|holidays?|zodiac|(?:mon|tues|wednes|thurs|fri|satur|sun)days?|clocks?|dst|daylight|time\s*-?\s*(?:zone\s+)?(?:difference|gap|offset)|ahead|behind|hours\s+apart|moon|eclipses?|leap|sun\s*(?:rise|set|down|up)|sun|dark|light|dawn|dusk|solstice|equinox|prayers?|salah|namaz|azan|adhan|salat|suhoor|sehri|iftar|fajr|dhuhr|zuhr|asr|maghrib|isha|how\s+long|how\s+far|next|"
                    r"(?:19|20|21)\d\d)\b")
_ANSWERS: tuple[Callable[[str, datetime], str | None], ...] = (year_answer, holiday_answer, zodiac_answer, clocks_answer, moon_answer, eclipse_answer, season_answer, sun_answer, prayer_answer, lambda text, now: hours_between(text, now))


_BETWEEN_CLOCKS = re.compile(
    r"(?i)^(?:(?:so|and|ok(?:ay)?|hey)[\s,]+)*(?:"
    r"(?:(?:what(?:['’]?s|\s+is)|calculate|work\s+out)\s+)?(?:the\s+)?(?:current\s+)?(?:time|hour)(?:\s*-?\s*zone)?\s+(?:difference|gap|offset)\s+(?:between\s+(?P<a>.+?)\s+and\s+(?P<b>.+?)|from\s+(?P<c>.+?)\s+to\s+(?P<d>.+?)|(?:with|to|in)\s+(?P<e>.+?))"
    r"|how\s+(?:many\s+hours|much|far)\s+(?:ahead|behind)(?:\s+in\s+time)?\s+(?:is|are)\s+(?P<f>.+?)(?:\s+(?:of|from|to|compared\s+(?:to|with))\s+(?P<g>.+?))?"
    r"|how\s+(?:many\s+hours|much|far)\s+(?:is|are)\s+(?P<h>.+?)\s+(?:ahead|behind)(?:\s+(?:of\s+)?(?P<i>.+?))?"
    r"|how\s+many\s+hours\s+apart\s+are\s+(?P<j>.+?)\s+and\s+(?P<k>.+?)|is\s+(?P<l>.+?)\s+(?:ahead\s+(?:of|or\s+behind)|behind(?:\s+or\s+ahead(?:\s+of)?)?)\s+(?P<m>.+?)(?:\s+in\s+time)?"
    r")(?:\s+(?:right\s+now|now|today|at\s+the\s+moment|currently))?[\s?.!]*$")
_THIS_CLOCK = re.compile(r"(?i)^(?:here|me|us|my\s+(?:place|time|zone|time\s*zone|home|town|city)|home|local\s+time|(?:my|this)\s+computer)$")


def _hours_said(hours: float) -> str:
    whole, minutes = int(hours), round((hours - int(hours)) * 60)
    return " ".join(part for part in (f"{whole} hour{'s' if whole != 1 else ''}" if whole else "", f"{minutes} minutes" if minutes else "") if part)


def hours_between(text: str, now: datetime) -> str | None:
    """"What's the time difference between Oslo and Tokyo?", also with the day on which it changes; None unless both places are known here.

    Such questions went to the brain, which has no table of time zones (2026-12-24)."""
    if not (match := _BETWEEN_CLOCKS.match(text)):
        return None
    said = [part.strip(" .,?!") for part in match.groups() if part]
    first, other = (said[0], said[1]) if len(said) == 2 else (said[0], "here")
    if match["b"] or match["d"]:
        first, other = other, first                                        # "between Oslo and Tokyo" is told about Tokyo, seen from Oslo

    def clocks(place: str) -> list[tuple[str, str]] | None:
        if _THIS_CLOCK.match(place):
            return [("here", "")]
        found = zone_at(place)
        if not found:
            return None
        return [(city, zone) for city, _space, zone in (part.rpartition(" ") for part in _SEVERAL_CLOCKS.get(found[0], ()))] or [found]

    def offset(zone: str, at: datetime) -> float:
        return ((at.astimezone(ZoneInfo(zone)) if zone else at.astimezone()).utcoffset() or timedelta()).total_seconds() / 3600

    there, base = clocks(first), clocks(other)
    if not there or not base or len(there) > 1 and len(base) > 1 or {name for name, _zone in there} & {name for name, _zone in base}:
        return None
    turned = len(base) > 1                                                 # one place is compared with each clock of a country that has several
    (name, zone), many = (there[0], base) if turned else (base[0], there)

    def told(left: str, right: str, hours: float) -> str:
        left, right = ("Your time" if left == "here" else left), ("you" if right == "here" else right)
        return f"{left} has the same time as {right}" if not hours else f"{left} is {_hours_said(abs(hours))} {'ahead of' if hours > 0 else 'behind'} {right}"

    lines = [told(name, city, offset(zone, now) - offset(there_zone, now)) if turned else told(city, name, offset(there_zone, now) - offset(zone, now)) for city, there_zone in many]
    if len(many) > 1:
        return "Right now:\n" + "\n".join(f"- {line}" for line in lines) + "\nWorked out from this computer's clock and the time-zone database."
    city, there_zone = many[0]

    def hour(at_zone: str) -> str:
        moment = now.astimezone(ZoneInfo(at_zone)) if at_zone else now.astimezone()
        return f"{moment.hour % 12 or 12}:{moment:%M %p} on {moment:%A}"

    difference = offset(there_zone, now) - offset(zone, now)
    start = now.astimezone(UTC)
    changed = next((day for step in range(1, 367) if offset(there_zone, day := start + timedelta(days=step)) - offset(zone, day) != difference), None)
    answer = f"{lines[0]} right now. It's {hour(there_zone)} {'here' if city == 'here' else f'in {city}'} and {hour(zone)} {'here' if name == 'here' else f'in {name}'}."
    if changed:
        same = changed - timedelta(days=1)
        while changed - same > timedelta(minutes=1):                       # the minute it changes: the day is told as it is in that place
            middle = same + (changed - same) / 2                           # (from California, Oslo's 28 March was called the 27th, 2026-12-24)
            if offset(there_zone, middle) - offset(zone, middle) != difference:
                changed = middle
            else:
                same = middle
        later = offset(there_zone, changed) - offset(zone, changed)
        moved, moved_zone = (city, there_zone) if offset(there_zone, changed) != offset(there_zone, now) else (name, zone)
        day = changed.astimezone(ZoneInfo(moved_zone)) if moved_zone else changed.astimezone()
        whose = "your clocks change" if moved == "here" else f"the clocks change in {moved}"
        answer += f" From {day.day} {day:%B %Y} it's {_hours_said(abs(later)) or 'no difference'}, when {whose}."
    return answer + "\nWorked out from this computer's clock and the time-zone database."


@lru_cache(maxsize=256)
def _answer(text: str, now: datetime) -> str | None:
    return next((answer for answer in (lambda t, n: feast_answer(t, n.date()), *_ANSWERS) if (said := answer(text, now))), None) and said


def calendar_answer(text: str, now: datetime | None = None) -> str | None:
    """A worked-out answer to a whole question about the calendar or the sky, or None."""
    value = " ".join(str(text or "").split())
    if not 6 <= len(value) <= 160 or not _WORTH.search(value):
        return None
    moment = now or datetime.now().astimezone()
    return _answer(value, moment.replace(second=0, microsecond=0))


# ---------------------------------------------------------------- places that have to be looked up

TOOL_NAMES = frozenset({"sky_times"})
_HERE = re.compile(r"(?i)(?:here|(?:my|our)\s+(?:own\s+)?(?:place|town|city|village|area|location|house|flat|home|garden|window|balcony|street)|where\s+(?:i|we)\s+(?:am|are|live)|home)\Z")


#: What "time in …" can name that is no town: "in UTC", "in seconds", "in the meeting", "at work"; and what makes it more than a town's name.
_NOT_A_TOWN = re.compile(r"(?i)^(?:the\s+(?!(?:hague|bronx|dalles|woodlands|villages)\b).*|home|work|school|church|sea|space|heaven|hell|history|prison|jail|bed|hand|total|general|utc|gmt|zulu|unix|epoch|military|real|"
                         r"[ecmpa][sd]?t|ces?t|[bij]st|aes?t|english|spanish|french|german|hindi|arabic|urdu|words?|numbers?|digits?|(?:milli)?seconds?|minutes?|hours?)$|"
                         r"\b(?:my|our|your|his|her|its|their|this|that|these|those|an|some|any|every|which|what|where|when|while|if|and|or|but|than|versus|vs|compared|is|it|it's|then|now|today|tonight|tomorrow|yesterday|after|"
                         r"before|during|to|from|with|at)\b|\d")


def _a_town(name: str) -> bool:
    return 2 <= len(name) <= 40 and len(name.split()) <= 5 and not _HERE.match(name) and not _NOT_A_TOWN.search(name)


def sky_request(text: str, now: datetime | None = None) -> dict[str, Any] | None:
    """The arguments of ``sky_times`` for a question about the Sun, the prayers, an eclipse or the time whose town is not said, or not known on this computer."""
    from app.answer_format import split_form
    from app.intent.live_web import clock_place

    whole = _plain(text)
    value = _plain(split_form(whole)[0])                                # "What time is sunset in Leeds? Just the time."
    if (there := clock_place(value)) and _a_town(there) and (there[0].isupper() or re.search(r"(?i)\bwhat", value)) and zone_at(there) is None:
        return {"place": there, "about": "time", "asked": whole}         # it was left to the brain's memory
    if not 6 <= len(value) <= 160 or not _WORTH.search(value):
        return None
    moment = (now or datetime.now().astimezone()).replace(second=0, microsecond=0)
    if asked := _seen_asked(value, moment.date()):
        return {"place": asked.place, "asked": whole} if asked.place == "here" or _view_of(asked.place.lower()) is None else None
    if (match := _ECLIPSE.match(value)) and (place := _FROM.match(_SOON.sub("", _month_said(_take_year(match["rest"], moment.date())[0], moment.date())[0]))):
        name = _one_of(place, "place")
        if _HERE.match(name):
            return {"place": "here", "asked": whole}
        if name and re.search(r"(?i)\b(?:in|from|over|at)\s+\S", match["rest"]) and not re.match(r"(?:my|our|your|this|that|an?|some|any|space|history)\b", name) and _view_of(name) is None:
            return {"place": " ".join(place["place"].split()), "asked": whole}
        return None
    asks = _sun_asked(value) or _prayer_asked(value)
    found = _day_and_place(asks[1], moment) if asks else None
    if found is None or found[1] is not None:
        return None
    return {"place": "here" if not found[2] or _HERE.match(found[2]) else found[2], "asked": whole}


class PlaceUnknown(ValueError):
    """The town of a question could not be found; the words are for the owner."""

    for_owner = True


class SkyTimes:
    """Sunrise, sunset, prayer times, eclipses and the time for a town that has to be looked up first."""

    def __init__(self, resolve: Callable[[str], dict[str, Any]], *, clock: Callable[[], datetime] | None = None) -> None:
        self.resolve, self._clock = resolve, clock or (lambda: datetime.now().astimezone())

    def answer(self, place: str = "here", asked: str = "", about: str = "sunset", day: str = "today") -> dict[str, Any]:
        from app.answer_format import bare_value, split_form
        from app.intent.live_web import clock_place

        here = place.strip().lower() in {"", "here"}
        try:
            where = self.resolve("" if here else place)
        except ValueError as exc:
            raise PlaceUnknown("I don't know where this computer is. Name the town, for example “What time is sunset in Leeds?”" if here
                               else f"I couldn't find a place called “{place}”. Say the town with its country, for example “Cambridge, UK”.") from exc
        code = str(where.get("country_code") or "").upper()
        lat, lon = float(where["latitude"]), float(where["longitude"])
        name = str(where["name"]).split(",")[0].strip() or place
        zone = str(where.get("timezone") or "")                          # the look-up's own
        try:
            ZoneInfo(zone)
        except (KeyError, ValueError, OSError):
            zone = _zone_here(lat, lon, code, self._clock()) if here else sure_zone(lat, lon, code, str(where.get("region") or ""))
            if not zone:                                                 # Siberia: a guess would be hours out
                raise PlaceUnknown(f"There is more than one time zone around {name}, and I can't tell which one counts there. Name a town in it.") from None
        spot = Spot(name, lat, lon, zone, code)
        question = asked or {"prayers": f"prayer times {day}", "solar eclipse": "when is the next solar eclipse here", "lunar eclipse": "when is the next lunar eclipse here",
                             "time": f"what time is it in {spot.name}"}.get(about, f"what time is {about} {day}")
        question, bare, _confidence = split_form(question)
        token = _LOOKED_UP.set(spot)
        try:
            now = self._clock().replace(second=0, microsecond=0)
            said = _clock_said(spot.name, spot.zone, now) if clock_place(question) else next((said for answer in (sun_answer, prayer_answer, eclipse_answer) if (said := answer(question, now))), None)
        finally:
            _LOOKED_UP.reset(token)
        if said is None:
            raise ValueError("I could not read which day or which time you mean. Ask for the time, sunrise, sunset, daylight, prayer times or the next eclipse at a place.")
        return {"place": where["name"], "latitude": round(lat, 4), "longitude": round(lon, 4), "zone": spot.zone, "answer": bare_value(said, question) if bare else said, **({"bare": True} if bare else {})}


def report_lines(value: dict[str, Any]) -> str:
    parts = list(dict.fromkeys(part.strip() for part in str(value.get("place") or "").split(",") if part.strip())) if not value.get("bare") else []  # "Just the time."
    return str(value.get("answer") or "") + (f"\nFor {', '.join(parts)}." if len(parts) > 1 else "")


def register_sky_times(registry: Any, resolve: Callable[[str], dict[str, Any]]) -> SkyTimes:
    times = SkyTimes(resolve)
    registry.register(
        "sky_times",
        "The time in a town, when the Sun rises and sets there, how long the day is, when it gets dark, the Muslim prayer times and the next eclipses seen from it, worked out from the time zones and the positions of the Sun and the Moon.",
        {"type": "object", "properties": {
            "place": {"type": "string", "maxLength": 200, "description": "A town, or \"here\" for the owner's own place"},
            "about": {"type": "string", "enum": ["sunrise", "sunset", "daylight", "dawn", "dusk", "solar noon", "prayers", "solar eclipse", "lunar eclipse", "time"]},
            "day": {"type": "string", "maxLength": 40, "description": "today, tomorrow, a weekday or a date such as 21 June 2027"},
            "asked": {"type": "string", "maxLength": 160, "description": "The question itself, when it is one sentence"}}, "additionalProperties": False},
        "low", "public_web_read", times.answer)
    return times


# ---------------------------------------------------------------- inside longer requests, and after an answer

_CLAUSE = re.compile(r"(?i)\s*(?:[?!;]+|\.(?=\s|$)|,\s+(?:and|but|then|also|so)\s+|,\s+|\s+(?:and|but|then|because|so\s+that)\s+(?=when|what|how|where|is|are|who|which|does|do|can|should|i\b|tell|give|write|suggest|make|plan))\s*")


#: A poem or a joke about Easter needs no date.
_PLAYFUL = re.compile(r"(?i)\b(?:poem|poetry|joke|jokes|haiku|limerick|riddle|riddles|song|lyrics|rap|story|fairy\s?tale|pun|puns|quotes?|wishes|slogan)\b")
_SUN_IN_TEXT = re.compile(r"(?i)\b(?P<what>sunset|sundown|sunrise|sun\s+(?:sets?|rises?|goes\s+down|comes\s+up)|golden\s+hour|dusk|dawn|get(?:s|ting)?\s+dark|daylight|how\s+long\s+(?:are|is)\s+the\s+days?)\b")
_CAPITALS = re.compile(r"\b(?:in|at|near|over|from|to|around)\s+(?:the\s+)?(?P<p>[A-Z][\w.'-]+(?:\s+[A-Z][\w.'-]+){0,2})")
_CLOCKS_IN_TEXT = re.compile(r"(?i)\bclocks?\s+(?:will\s+|are\s+)?(?:chang|go(?:ing)?\b|mov|turn|spring|fall)|\bdaylight[\s-]+saving")


def _of_the_place(value: str, moment: datetime, days: list[date]) -> list[str]:
    """What a longer request needs to know of the Sun or the clocks at the place it names: "propose at sunset in Paris on Valentine's Day"."""
    names = [" ".join(words[:count]) for match in _CAPITALS.finditer(value) for words in [match["p"].strip(".'-").split()] for count in range(len(words), 0, -1)]
    lines = []
    if sun := _SUN_IN_TEXT.search(value):
        from app.said_day import days_in

        day = next(iter(days), None) or next((item.day for item in days_in(value, moment)), moment.date())
        what = "how long is the day" if re.search(r"(?i)daylight|how\s+long", sun["what"]) else "what time does it get dark" if re.search(r"(?i)dark|dusk", sun["what"]) else "what time is sunrise" if re.search(r"(?i)rise|dawn|comes", sun["what"]) else "what time is sunset"
        if name := next((name for name in names if _known_spot(name)), None):
            said = sun_answer(f"{what} in {name} on {day.day} {day:%B %Y}", moment)
            lines += [said.split("\n")[0]] if said else []
    if _CLOCKS_IN_TEXT.search(value) and (name := next((name for name in names if zone_of(name)), None)) and (said := clocks_answer(f"when do the clocks change in {name}", moment)):
        lines.append(said.split("\n")[0])
    return lines


def facts_note(text: str, now: datetime | None = None) -> str | None:
    """The dates and hours a longer request needs, for the brain: "when is the next solar eclipse and how do I photograph it?", "plan my Diwali party"."""
    value = " ".join(str(text or "").replace("’", "'").split())
    if not 8 <= len(value) <= 1500 or _PLAYFUL.search(value):
        return None
    moment = now or datetime.now().astimezone()
    lines: dict[str, None] = {}
    for clause in _CLAUSE.split(value)[:12]:
        if clause and len(clause) >= 8 and (said := calendar_answer(clause, moment)):
            lines[" ".join(said.split("\n")[0:6])] = None
        if len(lines) >= 3:
            break
    known = named_days(value, moment.date())
    for line in known:
        if not any(line.split(":")[0].split(" ")[0] in said for said in lines):
            lines[line] = None
    if not any("Sun " in line or "clocks" in line for line in lines):
        first = [datetime.strptime(found.group(0), "%A %d %B %Y").date() for line in known[:1] if (found := re.search(r"\w+day \d{1,2} \w+ \d{4}", line))]
        lines.update(dict.fromkeys(_of_the_place(value, moment, first)))
    if not lines:
        return None
    return (f"Worked out on this computer (today is {_long(moment.date())}):\n" + "\n".join(f"- {line}" for line in lines)
            + "\nThese are right: use them instead of a date or an hour from memory, and only where the request needs them.")


_AND = re.compile(r"(?i)^(?:and|what\s+about|how\s+about|and\s+what\s+about|same\s+for|ok(?:ay)?\s+and)\s+(?P<rest>.+?)[\s?.!]*$")


def follow_up(text: str, before: str, now: datetime | None = None) -> str | None:
    """"And in 2028?", "what about Diwali?", "and in the US?" after a question about the calendar: the whole question it stands for."""
    from app.intent.live_web import clock_place

    match = _AND.match(" ".join(str(text or "").replace("’", "'").split()))
    moment = now or datetime.now().astimezone()
    if match and (place := clock_place(before)) and (_a_town(place) or zone_at(place)):    # "what time is it in Samoa?", then "and in Kosovo?" or "and in Leeds?"
        there = re.sub(r"(?i)^(?:over\s+)?(?:in|at|for)\s+", "", match["rest"])
        return f"what time is it in {there}" if zone_at(there) or there != match["rest"] and _a_town(there) else None
    if not match or calendar_answer(before, moment) is None:
        return None
    rest, earlier = match["rest"], _plain(before)
    bare, year = _take_year(rest, moment.date())
    if year and not re.sub(r"(?i)\b(?:in|for|of|the)\b", "", bare).strip(" ,"):
        return f"{_take_year(earlier, moment.date())[0]} in {year}"
    if feasts_named(bare.strip(" ,")):
        old = _take_year(earlier, moment.date())[1]
        return f"when is {bare.strip(' ,')}" + (f" in {year or old}" if year or old else "")
    if place := re.match(r"(?i)(?:in|for|from)\s+(?P<p>.+)$", rest):
        old = re.search(r"(?i)\s+(?:in|for|from)\s+(?!\d|this|next|last)(?:the\s+)?[a-z][a-z .'-]*?(?=\s+(?:in\s+)?\d{4}|\s+(?:today|tomorrow|this|next)\b|$)", earlier)
        return (earlier[:old.start()] + f" in {place['p']}" + earlier[old.end():]) if old else f"{earlier} in {place['p']}"
    return None
