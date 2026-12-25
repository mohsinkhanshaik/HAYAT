"""Timers, alarms and reminders that really go off: in the chat, in the terminal, aloud, with a chime.

HAYAT used to answer "I can't run a countdown timer: nothing in HAYAT can ring or alert you when the time is up",
and "remind me in 5 minutes" had a route but nothing that could fire at a time (red-team audit 2026-11-22: timers
and alarms UNSUPPORTED, time-based reminders NOT TESTED). Now:

* "Start a timer for 3 minutes called tea", "set a 10 minute timer", "timer 90 seconds" start a countdown;
* "Set an alarm for 7:30", "wake me up at 6am", "set an alarm for 7 every weekday" set an alarm;
* "Remind me in 20 minutes to call Ana", "remind me to take my pills at 5pm", "remind me every day at 9 to drink
  water", "remind me on 3 March to pay the tax", "remind me the day before Diwali to buy sweets", "remind me every
  month on the 1st to pay the rent", "remind me every 30 minutes until 5pm to stretch" set a reminder with the
  owner's own words (days are read by app/said_day.py);
* "Stop the tea timer", "cancel my alarm", "cancel the reminder about Ana", "snooze", "what timers are running?",
  "how long is left on the tea timer?" work on them.

When one comes due it is said the way a finished search is (AssistantService.deliver_notice): a message in the chat
and the terminal, spoken at a pause when voice is on, and a chime. They live in data/memory/reminders.db, so they
survive a restart; one that came due while HAYAT was closed is said when it starts again, with the time it was due.
Nothing here acts on the computer: a reminder says its words, it never runs them as a task.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
import threading
import time
import uuid
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from app.logging import log_swallowed
from app import concurrency, repeats
from app.said_hour import plain_hours

_log = logging.getLogger(__name__)

# ------------------------------------------------------------------------------------------------- reading requests

_NUMBERS = {"a": 1, "an": 1, "a couple of": 2, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
            "forty five": 45, "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90}
_UNITS = {"s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1, "m": 60, "min": 60, "mins": 60, "minute": 60,
          "minutes": 60, "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600}
_AMOUNT = (r"(?:\d+(?:[.,]\d+)?|a\s+couple\s+of|an?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|"
           r"thirty|forty(?:[- ]five)?|fifty|sixty|ninety)")
_UNIT = r"(?:seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)"
_PART = rf"{_AMOUNT}\s*-?\s*{_UNIT}\b"
DURATION = (rf"(?:half(?:\s+an?|-)?\s*hour|(?:(?:three|3)\s+quarters|(?:an?\s+)?quarter)\s+of\s+an\s+hour|an?\s+hour\s+and\s+a\s+half|"
            rf"{_PART}(?:\s*(?:,|and)?\s*{_PART})*)")
_DURATION_RE = re.compile(rf"(?i)\b{DURATION}")
_PART_RE = re.compile(rf"(?i)(?P<amount>{_AMOUNT})\s*-?\s*(?P<unit>{_UNIT})\b")
TIME = r"(?:noon|midday|midnight|(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*(?P<ampm>a\.?\s?m\.?|p\.?\s?m\.?)?)"
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAY = r"(?:today|tonight|tomorrow(?:\s+(?:morning|evening|night))?|(?:on\s+)?(?:next\s+)?(?:%s))" % "|".join(_WEEKDAYS)
_ASK = (r"^\W*(?:(?:hey\s+)?(?:hayat|jarvis)[,!:]?\s+)?(?:please\s+)?(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?"
        r"(?:i\s+(?:need|want)\s+(?:you\s+to\s+)?)?")
#: A client's billable work timer is another thing (the business tools' time_timer_start).
_WORK = re.compile(r"(?i)\b(?:work|client|clients|billable|billing|tracking|track|tracked|hours\s+for|project|"
                   r"invoice|job)\b")
_KINDS = {"timer": "timer", "timers": "timer", "countdown": "timer", "countdowns": "timer", "alarm": "alarm",
          "alarms": "alarm", "reminder": "reminder", "reminders": "reminder"}
_KIND = r"(?P<kind>timers?|countdowns?|alarms?|reminders?)"


def _kind(group: str) -> str:
    return rf"(?P<{group}>timers?|countdowns?|alarms?|reminders?)"


#: Time left on something running. "How much is left for food per day if the trip is 7 days?" is about his money, and
#: was answered with the timers that were running (2026-12-09): "how much" alone needs the timer named.
_LEFT = re.compile(rf"(?i){_ASK}how\s+(?:(?P<time>long|much\s+time)|much)\s+(?:is\s+|has\s+)?(?:left|remaining|to\s+go)"
                   r"(?:\s+(?P<named>(?:on|for|of)\s+(?:the|my)\s+(?:(?P<label>[\w'-]+)\s+)?(?:timer|countdown|alarm|reminder)))?"
                   r"(?=\s*(?:[.?!,]|$|\b(?:until|till|before|now|please|hayat)\b))(?(time)|(?(named)|(?!)))")
_LIST = re.compile(
    rf"(?i){_ASK}(?:(?:what|which|show(?:\s+me)?|list|tell\s+me|read\s+out)\s+(?:are\s+)?(?:all\s+)?(?:my|the|any)?\s*"
    rf"(?:running\s+|active\s+|pending\s+|current\s+|upcoming\s+)?{_kind('kind')}\b"
    rf"|(?:do\s+i\s+have|are\s+there|is\s+there|have\s+i\s+(?:got|set))\s+(?:any\s+|an?\s+)?(?:running\s+|active\s+)?"
    rf"{_kind('kind2')}\b|how\s+many\s+{_kind('kind3')}\b|(?:what|when)(?:['’]?s|\s+is)\s+(?:my|the)\s+next\s+{_kind('kind4')}\b)")
_CANCEL = re.compile(
    rf"(?i){_ASK}(?:stop|cancel|end|kill|turn\s+off|switch\s+off|dismiss|delete|remove|clear|silence|forget)\s+"
    r"(?:the\s+|my\s+|that\s+|this\s+)?(?:(?P<every>all|every|both)\s+(?:of\s+)?(?:the\s+|my\s+)?)?"
    rf"(?:(?P<label>[\w:.'-]+(?:\s+[\w:.'-]+)?)\s+)??{_KIND}\b(?:\s+(?:about|for|to|called|named|at)\s+"
    r"(?P<about>[^.!?]+))?")
_SNOOZE = re.compile(rf"(?i){_ASK}snooze\b(?:\s+(?:it|that|this|the\s+(?:alarm|timer|reminder)))?"
                     rf"(?:\s+(?:for\s+)?(?P<duration>{DURATION}))?")
_TIMER_START = re.compile(rf"(?i){_ASK}(?:(?:start|set|run|begin|make|create|put\s+on|give\s+me|add)\b.{{0,60}}?"
                          rf"\b(?:timer|countdown)\b|(?:a\s+)?(?:timer|countdown)\s+(?:for\s+)?{DURATION}|"
                          rf"count\s+down\s+(?:from\s+)?{DURATION})")
_ALARM = re.compile(rf"(?i){_ASK}(?:(?:set|create|make|put\s+on|add)\s+(?:me\s+)?(?:an?\s+|my\s+|the\s+)?"
                    r"(?:\w+\s+)?alarm\b|wake\s+me\s+(?:up\s+)?(?:at|in|by|tomorrow|on|every)\b|alarm\s+(?:for|at)\b)")
#: "Remind me, what time is the debate?" and "remind me when's the dentist" ask to be told again: they were answered
#: "When should I remind you to what time is the debate?" (2026-12-09). "Remind me when the cake is done" is a reminder.
_REMIND = re.compile(rf"(?i){_ASK}(?:remind\s+me|(?:set|create|make|add|put\s+in)\s+(?:me\s+)?(?:a|another|an)\s+(?:new\s+)?reminder|don'?t\s+let\s+me\s+forget)\b(?![\s,:;.-]+(?:again[\s,:;.-]+)?(?:(?:what|who|whom|whose|which|why|how|"
                     r"whether|where|of\s+(?:what|how))\b|(?:what|who|where)['’]s\b|"
                     r"when(?:['’]s|\s+(?:is|are|was|were|does|do|did|will))\b))")
_QUESTION = re.compile(r"(?i)^\W*(?:how|what|why|when|where|which|who|whose|is|are|does|do|did|should|explain|"
                       r"tell\s+me\s+(?:about|how|what|why))\b")
_LABEL_CALLED = re.compile(r"(?i)\b(?:called|named|labell?ed|titled)\s+[\"“']?(?P<label>[^\"”'.!?,]{1,40})")
_LABEL_BEFORE = re.compile(r"(?i)\b(?P<label>[a-z][\w'-]{1,20})\s+(?:timer|countdown|alarm)\b")
_NOT_A_LABEL = set(_UNITS) | set(_NUMBERS) | {"the", "my", "this", "that", "new", "another", "set", "start", "quick",
                                             "minute", "second", "hour", "long", "short", "countdown", "timer", "alarm",
                                             "simple", "morning", "evening", "daily", "an", "a", "one"}
_AT_TIME = re.compile(rf"(?i)\b(?:at|for|by|around|@)\s+{TIME}\b(?!\s*(?:minutes?|mins?|hours?|seconds?|people|"
                      r"times|items|percent|%))")
_BARE_TIME = re.compile(rf"(?i)\b{TIME}\b")
_AND_TIME = re.compile(rf"(?i)^\s*(?:,\s*(?:and\s+)?|and\s+|&\s*)(?:at\s+)?{TIME}(?=\s*(?:$|[,.!?&]|\b(?:and|to|that|about|every|each|on|please|daily|tomorrow|today)\b))")
_DAY_RE = re.compile(rf"(?i)\b{_DAY}\b")
_IN = re.compile(rf"(?i)\b(?:in|after)\s+(?P<duration>{DURATION})")
_WORDS_LEAD = re.compile(r"(?i)^\s*(?:to|that|about|of|for)\s+")


def parse_duration(text: str) -> int | None:
    """Seconds in "3 minutes", "1 hour 30 minutes", "90 seconds", "half an hour", "1.5 hours", "5m"; None if none."""
    value = str(text or "").lower()
    if quarters := re.search(r"\b(?:(three|3)\s+quarters|(?:an?\s+)?quarter)\s+of\s+an\s+hour\b", value):
        return 2700 if quarters.group(1) else 900
    if re.search(r"\bhalf(?:\s+an?|-)?\s*hour\b", value):
        return 1800
    if re.search(r"\ban?\s+hour\s+and\s+a\s+half\b", value):
        return 5400
    found = _DURATION_RE.search(value)
    if found is None:
        return None
    total = 0.0
    for part in _PART_RE.finditer(found.group(0)):
        amount = part["amount"].replace(",", ".")
        number = float(amount) if amount[0].isdigit() else _NUMBERS.get(amount.replace("-", " "), 0)
        total += number * _UNITS[part["unit"]]
    return int(round(total)) if total > 0 else None


def _clock(match: re.Match) -> tuple[int, int, bool] | None:
    """(hour, minute, whether am/pm was said) from a TIME match, or None when it is no time of day."""
    word = match.group(0).strip().lower().split()[-1]                    # "at noon": the word itself
    if word in {"noon", "midday"}:
        return 12, 0, True
    if word == "midnight":
        return 0, 0, True
    if match.group("h") is None:
        return None
    hour, minute = int(match.group("h")), int(match.group("m") or 0)
    ampm = (match.group("ampm") or "").replace(".", "").replace(" ", "").lower()
    if minute > 59 or hour > 23 or (ampm and not 1 <= hour <= 12):
        return None
    if ampm == "pm" and hour != 12:
        hour += 12
    elif ampm == "am" and hour == 12:
        hour = 0
    return hour, minute, bool(ampm) or hour > 12 or hour == 0


def _on_the_wall(moment: datetime, now: datetime) -> datetime:
    """That hour as the clock on the wall will show it. The clocks may change in between: a reminder for nine in April, set in
    December, was kept with December's offset and would have come at ten."""
    here = now.astimezone()
    return moment.replace(tzinfo=None).astimezone() if here.utcoffset() == now.utcoffset() else moment


def _next_at(now: datetime, hour: int, minute: int, *, said_ampm: bool) -> datetime:
    """The next time the clock shows hour:minute; "at 7" is the next 7:00, am or pm."""
    hours = [hour] if said_ampm or hour >= 12 else [hour, hour + 12]
    candidates = []
    for value in hours:
        candidate = now.replace(hour=value % 24, minute=minute, second=0, microsecond=0)
        candidates.append(candidate if candidate > now else candidate + timedelta(days=1))
    return _on_the_wall(min(candidates), now)


class Doubt(ValueError):
    """The words name a day that can be read two ways, one that has passed, or a repeat without its day: what to ask."""

    def __init__(self, question: str, *, repeat: dict[str, Any] | None = None, clock: tuple[int, int, bool] | None = None, either: Any = ()) -> None:
        super().__init__(question)
        self.repeat, self.clock = repeat, f"{clock[0]:02}:{clock[1]:02}" if clock else ""
        self.either = [day.isoformat() for day in either]


#: A day after one of these belongs to what is to be done ("book the flight for 3 March", "finish it by Friday"), not to the reminder.
_ITS_OWN_DAY = re.compile(r"(?i)\b(?:for|of|by|from|until|till|since|about|before|after|called|named)\s+(?:the\s+)?$")
_WHAT_TO_DO = re.compile(r"(?i)(?:^|\s)(?:to|that|about)\s")
_AFTER_A_DAY = re.compile(r"(?i)[\s,.!?]*(?:please|thanks|thank\s+you|hayat)?[\s,.!?]*$")
_STARTING = re.compile(r"(?i)\b(?:starting|beginning|from|as\s+of)(?:\s+(?:on|from))?\s*$")
_ONLY_A_TIME = re.compile(rf"(?i)^\W*{TIME}\W*$")


def _day_meant(text: str, now: datetime) -> Any:
    """The day the reminder is for: named before what to do ("on Thursday to prepare for Friday"), else at the very end of it."""
    from app.said_day import days_in

    days = days_in(text, now)
    todo = _WHAT_TO_DO.search(text)
    lead = [day for day in days if todo is None or day.start < todo.start()]
    if lead:
        return lead[0]
    if todo is not None and todo.group(0).strip().lower() == "that" and not _AT_TIME.search(text):
        return None                                                     # "that my passport expires on 3 March": when to say so is another day
    # What follows the day at the end may only be the hour: "call Ana on Friday at 5".
    closing = [day for day in days if not _ITS_OWN_DAY.search(text[:day.start]) and _AFTER_A_DAY.match(_AT_TIME.sub(" ", text[day.end:]))]
    return closing[-1] if closing else None


def _day_and_clock(text: str, now: datetime, *, bare: bool) -> tuple[Any, tuple[int, int, bool] | None, bool, str]:
    """The day and the hour a text names, whether that hour is midnight, and the text without them."""
    day = _day_meant(text, now)
    # The day is taken out first: "by 3 March" held an hour ("by 3") and "on 14 January at 9:30" was set for that night.
    rest = text if day is None else _STARTING.sub(" ", text[:day.start]) + " " + text[day.end:]
    at = _AT_TIME.search(rest) or (_BARE_TIME.search(rest) if bare else None)
    clock = _clock(at) if at else None
    if clock is None:
        return day, None, False, rest
    return day, clock, at.group(0).lower().endswith("midnight"), rest[:at.start()] + rest[at.end():]


def _days_apart(text: str) -> list[str]:
    """The same request once for each day it names: "on Friday at 9 and Monday at 10 to call Ana"."""
    asked = _ASKED.match(text)
    body = text[asked.end():] if asked else text
    todo = _WHAT_TO_DO.search(body)
    lead, tail = (body[:todo.start()], body[todo.start():]) if todo else (body, "")
    return [f"remind me {part}{tail}" for part in re.split(r"(?i)\s*(?:,\s*(?:and\s+)?|\band\b)\s*", lead.strip()) if part]


def _hours_apart(text: str) -> list[str]:
    """The same request once for each hour it names: "every day at 9 and 21 to take my pills" is two reminders."""
    at = _AT_TIME.search(text)
    if at is None or _clock(at) is None:
        return [text]
    hours, end = [at.group(0)], at.end()
    while (more := _AND_TIME.search(text[end:])) and _clock(more):
        hours.append("at " + re.sub(r"(?i)^\s*(?:,\s*(?:and\s+)?|and\s+|&\s*)(?:at\s+)?", "", more.group(0)))
        end += more.end()
    return [text[:at.start()] + hour + text[end:] for hour in hours]


def _hour(clock: tuple[int, int, bool] | None, part: str, *, alarm: bool) -> tuple[int, int]:
    """The hour meant on a named day: "at 5" is five in the afternoon for a reminder and in the morning for an alarm; none is nine."""
    from app.said_day import HOURS

    if clock is None:
        return HOURS.get(part, 9), 0
    hour, minute, said_ampm = clock
    if not said_ampm and hour < 12 and (part in {"afternoon", "evening", "night", "tonight"} or not alarm and hour < 7 and part != "morning"):
        hour += 12                                                      # nobody asks to be reminded at five in the morning without saying so
    return hour, minute


def _when(text: str, now: datetime, *, alarm: bool = False, bare: bool = False,
          usual: tuple[int, int, bool] | None = None) -> tuple[datetime | None, str]:
    """The moment a request names ("in 20 minutes", "at 5pm", "tomorrow at 9", "on 3 March at 7:30", "the day before
    Easter") and the text with that phrase removed; (None, text) when it names none. `usual` is an hour said before."""
    if found := _IN.search(text):
        seconds = parse_duration(found["duration"])
        if seconds:
            return now + timedelta(seconds=seconds), (text[:found.start()] + text[found.end():])
    day, clock, midnight, rest = _day_and_clock(text, now, bare=bare or alarm)
    if day is None and clock is None:
        return None, text
    if day is not None and day.doubt:
        raise Doubt(day.doubt, clock=clock or usual, either=day.either)
    if day is None:
        return _next_at(now, clock[0], clock[1], said_ampm=clock[2]), rest
    clock = clock or (usual if day.hour is None else None)
    if clock is None:
        if day.now:                                                     # "in three days": at the hour it is now
            return _on_the_wall(datetime(day.day.year, day.day.month, day.day.day, now.hour, now.minute, now.second, tzinfo=now.tzinfo), now), rest
        if day.day == now.date() and day.hour is None:
            return None, text                                           # "remind me today": when?
    hour, minute = _hour(clock, day.part, alarm=alarm) if clock or day.part or day.hour is None else (day.hour, 0)
    moment = datetime(day.day.year, day.day.month, day.day.day, hour, minute, tzinfo=now.tzinfo) + timedelta(days=midnight)       # midnight ends the day
    if moment > now:
        return _on_the_wall(moment, now), rest
    if day.day == now.date():
        if clock is None:                                               # "tonight", said at nine in the evening
            return now.replace(second=0, microsecond=0) + timedelta(minutes=30), rest
        if day.implied:                                                 # "at 7 in the morning", said at eight
            return _on_the_wall(moment + timedelta(days=1), now), rest
        if not clock[2] and hour < 12 and day.part != "morning" and moment.replace(hour=hour + 12) > now:
            return _on_the_wall(moment.replace(hour=hour + 12), now), rest
        if re.search("|".join(_WEEKDAYS), text[day.start:day.end].lower()):
            return _on_the_wall(moment + timedelta(days=7), now), rest  # "on Tuesday at 9", said on a Tuesday at noon
    raise Doubt(f"{moment.day} {moment:%B %Y} at {say_time(moment, moment)} has already passed. When should I remind you?", clock=clock)


#: What to ask when a repeat names no day: "every month to back up".
_WHICH_DAY = {"week": "On which day of the week? For example: on Friday at 5.", "month": "On which day of the month? For example: on the 1st at 9.",
              "year": "On which day of the year? For example: on 3 March."}


_A_TIME = re.sub(r"\?P<\w+>", "?:", TIME)
#: "Until 5pm", "till Friday", "until the end of January": what stands there is read by _ending, or it belongs to what to do.
_UNTIL = re.compile(r"(?i)[\s,]*\b(?:up\s+)?(?:until|till|til)\s+(?P<when>[^,.!?;]+)")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_END_OF = re.compile(rf"(?i)^(?:(?:the\s+)?end\s+of\s+(?:the\s+|this\s+)?(?P<unit>day|week|month|year|{'|'.join(_MONTHS)})\b|(?P<month>{'|'.join(_MONTHS)})\s*$)")
#: "Until I say stop": it goes on, and the words are nothing to be reminded of.
_NO_END = re.compile(r"(?i)^(?:further\s+notice|i\s+(?:say|tell|ask|cancel|stop|want)\b.*)")
_FROM_TO = re.compile(rf"(?i)[\s,]*\b(?:from|between)\s+(?P<from>{_A_TIME})\s*(?:to|and|until|till|-|–)\s*(?P<to>{_A_TIME})\b")
_SO_LONG = re.compile(r"(?i)[\s,]*\bfor\s+(?P<next>(?:the\s+)?next\s+|the\s+coming\s+|another\s+)?(?P<n>an?|\d{1,3}|two|three|four|five|six|seven|eight|ten|twelve)?\s*"
                      r"(?P<unit>minute|hour|day|week|fortnight|month|year)s?\b")
_SO_MANY = re.compile(r"(?i)[\s,]*\b(?:(?P<n>\d{1,2}|two|three|four|five|six|ten)\s+times|(?P<two>twice))\b(?!\s+(?:an?|per|every|each|daily|in)\b)")
_EACH = {"minute": 60, "hour": 3600, "day": 86400, "week": 7 * 86400, "fortnight": 14 * 86400, "month": 30 * 86400, "year": 365 * 86400}


def _length(rule: dict[str, Any]) -> int:
    """About how many seconds lie between two of them."""
    every = rule["every"]
    if every == "interval":
        return int(rule["seconds"])
    return _EACH[{"days": "day", "weekday": "day", "feast": "year"}.get(every, every)] * int(rule.get("count") or 1)


def _ending(rule: dict[str, Any], text: str, now: datetime) -> tuple[Any, str]:
    """When a repeating one ends, for the time it first comes, and the text without the words for it; (None, text) when it names no end."""
    from app.said_day import add_months, days_in

    def without(found: re.Match[str], end: int | None = None) -> str:
        return text[:found.start()] + " " + text[found.end() if end is None else end:]

    if found := _UNTIL.search(text):
        when, todo = found["when"], _WHAT_TO_DO.search(found["when"])
        if todo:
            when = when[:todo.start()]
        rest = without(found, found.start("when") + len(when))
        if _NO_END.match(when):
            return None, rest
        if last := _END_OF.match(when):
            today, unit = now.date(), (last["unit"] or last["month"]).lower()
            if unit in _MONTHS:                                         # "until March" ends with February, "until the end of March" with March
                month = _MONTHS.index(unit) + 1
                begins = date(today.year + (month < today.month or month == today.month and not last["unit"]), month, 1)
                after = add_months(begins, 1) if last["unit"] else begins
            else:
                after = {"day": today + timedelta(days=1), "week": today + timedelta(days=7 - today.weekday()), "month": add_months(today.replace(day=1), 1),
                         "year": date(today.year + 1, 1, 1)}[unit]
            return (lambda first: (after - timedelta(days=1)).isoformat()), rest
        days = days_in(when, now)
        left = when if not days else when[:days[0].start] + " " + when[days[0].end:]
        clock = _BARE_TIME.search(left)
        hour = _clock(clock) if clock else None
        left = left[:clock.start()] + left[clock.end():] if hour else left
        if days and len(days) == 1 and not days[0].doubt and not re.sub(r"(?i)\b(?:on|at|the|please|hayat)\b|\W", "", left):
            day = days[0].day
            if hour is None and days[0].hour is None:
                return (lambda first: day.isoformat()), rest
            at = _hour(hour, days[0].part, alarm=False) if hour else (days[0].hour, 0)
            return (lambda first: _on_the_wall(datetime(day.year, day.month, day.day, *at, tzinfo=now.tzinfo), now)), rest
        # "Every day to study until 9": the hour is of the studying. "Every half an hour until 9" ends then.
        if hour and rule["every"] == "interval" and not re.sub(r"(?i)\b(?:at|please|hayat)\b|\W", "", left):
            ends = _next_at(now, hour[0], hour[1], said_ampm=hour[2])
            if ends.date() > now.date() and ends - now > timedelta(hours=18):       # "until 2pm", said at ten past two
                raise Doubt(f"{say_time(ends, ends)} has already passed today. Until when should it go on?", repeat=rule)
            return (lambda first: ends), rest
        return None, text
    if (found := _SO_LONG.search(text)) and (found["next"] or found["n"]):
        length = _EACH[found["unit"].lower()] * (int(found["n"]) if (found["n"] or "").isdigit() else _NUMBERS.get((found["n"] or "one").lower(), 1))
        todo = _WHAT_TO_DO.search(text)
        # "To book the room for 2 hours" is about the room, unless it goes on for longer than it takes to come back.
        if found["next"] or todo is None or found.start() < todo.start() or length > _length(rule) and not text[found.end():].strip(" ,.!?"):
            if rule["every"] == "interval":
                return (lambda first: now + timedelta(seconds=length)), without(found)
            if length >= _EACH["day"]:                                  # seven days: the seventh is the last
                return (lambda first: (first + timedelta(seconds=length) - timedelta(days=1)).date().isoformat()), without(found)
    if rule["every"] == "interval" and (found := _SO_MANY.search(text)):
        count = 2 if found["two"] else int(found["n"]) if found["n"].isdigit() else _NUMBERS[found["n"].lower()]
        return (lambda first: first + timedelta(seconds=(count - 1) * rule["seconds"])), without(found)
    return None, text


def _hours_of_the_day(rule: dict[str, Any], text: str, now: datetime) -> tuple[datetime, datetime, str] | None:
    """ "Every hour from 9 to 5": the first one still to come, the last hour, and the text without it."""
    found = _FROM_TO.search(text) if rule["every"] == "interval" else None
    begins, ends = (_clock(_BARE_TIME.search(found[side])) for side in ("from", "to")) if found else (None, None)
    if not begins or not ends:
        return None
    start = _hour(begins, "", alarm=False)
    until = (ends[0] + 12 if not ends[2] and ends[:2] <= start and ends[0] < 12 else ends[0], ends[1])
    if until <= start:
        return None
    for days in range(2):
        day = now + timedelta(days=days)
        first, last = (day.replace(hour=hour % 24, minute=minute, second=0, microsecond=0) for hour, minute in (start, until))
        while first <= now:
            first += timedelta(seconds=rule["seconds"])
        if first <= last:
            return first, last, text[:found.start()] + " " + text[found.end():]
    return None


def _comes_back(rule: dict[str, Any], text: str, part: str, now: datetime, *, alarm: bool = False, bare: bool = False,
                usual: tuple[int, int, bool] | None = None) -> tuple[datetime, str, dict[str, Any]]:
    """The first time a repeating one comes, the text without its day and hour, and the rule with the day it was told and its end."""
    if hours := _hours_of_the_day(rule, text, now):
        first, last, rest = hours
        return _on_the_wall(first, now), rest, {**rule, "until": last.isoformat()}
    end, text = _ending(rule, text, now)
    first, rest, rule = _first_of_many(rule, text, part, now, alarm=alarm, bare=bare, usual=usual)
    if end is not None:
        until = end(first)
        rule = {**rule, "until": until if isinstance(until, str) else until.isoformat()}
        if repeats.over(rule, first):
            raise Doubt(f"The first one would come at {say_time(first, now)}, after the end you gave. When should I remind you?")
    return first, rest, rule


def _first_of_many(rule: dict[str, Any], text: str, part: str, now: datetime, *, alarm: bool = False, bare: bool = False,
                   usual: tuple[int, int, bool] | None = None) -> tuple[datetime, str, dict[str, Any]]:
    if rule["every"] == "interval":
        at, rest = _when(text, now, alarm=alarm, bare=bare)
        return at or now + timedelta(seconds=rule["seconds"]), rest, rule
    day, clock, _midnight, rest = _day_and_clock(text, now, bare=bare or alarm)
    if day is not None and day.doubt:
        raise Doubt(day.doubt, repeat=rule, clock=clock or usual, either=day.either)
    clock = clock or usual
    if alarm and clock is None and not part:
        raise Doubt("What time should the alarm go off? For example: 7:30.", repeat=rule)
    start = None if day is None or day.implied else day.day
    if start is not None and rule["every"] == "week" and rule.get("weekday") is None:
        rule = {**rule, "weekday": start.weekday()}
    elif start is not None and rule["every"] in {"month", "year"} and not rule.get("nth") and not rule.get("day"):
        rule = {**rule, "day": start.day}
    hour, minute = _hour(clock, part or (day.part if day is not None else ""), alarm=alarm)
    first = repeats.first(rule, hour, minute, now, start)
    if first is None:
        raise Doubt(_WHICH_DAY.get(rule["every"], "On which day?"), repeat=rule, clock=clock)
    if rule["every"] in {"month", "year"} and not rule.get("nth"):
        rule = {**rule, "day": rule.get("day") or first.day}
    return _on_the_wall(first.replace(tzinfo=now.tzinfo), now), rest, rule


@dataclass
class Request:
    """What a message asks of the timers, alarms and reminders."""

    action: str                     # timer | alarm | reminder | cancel | change | keep | list | left | snooze | clarify
    kind: str = ""                  # timer | alarm | reminder (for cancel/list/left), "" for all
    seconds: int | None = None      # a timer's length, or a snooze's
    at: datetime | None = None      # when an alarm or a reminder goes off (local, aware)
    label: str = ""                 # a timer's or alarm's name ("tea")
    words: str = ""                 # what a reminder says, in the owner's words
    repeat: dict[str, Any] | None = None
    every: bool = False             # cancel every one of the kind
    about: str = ""                 # cancel the one whose words or label contain this
    question: str = ""              # for clarify: what to ask
    clock: str = ""                 # for clarify: the hour already said ("17:00")
    either: list[str] = field(default_factory=list)     # for clarify: the days it could be ("Do you mean 3 April or 4 March?")
    more: list[datetime] = field(default_factory=list)  # further times: "every day at 9 and 21"
    ids: list[str] = field(default_factory=list)        # exactly these ones, to cancel or to change (app/reminder_changes.py)
    said: str = ""                                      # for change: the new time in the owner's words

    def to_dict(self) -> dict[str, Any]:
        return {"action": self.action, "kind": self.kind, "seconds": self.seconds,
                "at": self.at.isoformat() if self.at else None, "label": self.label, "words": self.words,
                "repeat": self.repeat, "every": self.every, "about": self.about, "question": self.question,
                "more": [moment.isoformat() for moment in self.more], "ids": self.ids, "said": self.said}


def _clean_words(text: str) -> str:
    words = " ".join(str(text or "").split()).strip(" ,.;:!?")
    words = _WORDS_LEAD.sub("", re.sub(r"(?i)^(?:and|also|then)\s+(?=(?:to|that|about)\s)", "", words))
    words = re.sub(r"(?i)^(?:please\s+)", "", words).strip(" ,.;:!?")
    return words[:200]


def _label(text: str) -> str:
    if found := _LABEL_CALLED.search(text):
        return found["label"].strip()
    for found in _LABEL_BEFORE.finditer(text):
        word = found["label"].lower()
        if word not in _NOT_A_LABEL and not word.isdigit():
            return found["label"]
    # "A 10 minute timer for tea", "a timer for the eggs for 7 minutes".
    rest = _DURATION_RE.sub(" ", text)
    if found := re.search(r"(?i)\b(?:timer|countdown)\b.*?\bfor\s+(?:(?:the|my|some|a|an)\s+)?(?P<label>[a-z][\w'’-]*(?:\s+(?!for\b|please\b|thanks\b)[a-z][\w'’-]*)?)\s*"
                          r"(?:for\s*)?(?:,?\s*(?:please|thanks|thank\s+you))?\W*$", rest):
        return "" if {word.lower() for word in found["label"].split()} & (_NOT_A_LABEL | {"for", "please", "thanks", "me", "about", "around"}) else found["label"]
    return ""


def parse(text: str, now: datetime | None = None, *, pending_words: str = "", pending: dict[str, Any] | None = None) -> Request | None:
    """What `text` asks of timers, alarms and reminders, or None when it asks something else.

    `pending` is one still waiting for its time ("remind me every month to pay the rent" -> "On which day of the month?"): what
    kind it is, its words, its repeat and the hour already said. A bare time phrase then sets it ("on the 1st", "at 5pm").
    """
    waiting = dict(pending or {}) if pending else {"kind": "reminder", "words": pending_words} if pending_words else {}
    now, text = now or datetime.now().astimezone(), plain_hours(text)
    try:
        found = _parse(text, now, waiting)
        if found is None or found.action not in {"reminder", "alarm"}:
            return found
        ways = _hours_apart(" ".join(str(text or "").split()))
        if len(ways) == 1 and re.match(r"(?i)and\s", found.words):
            ways = _days_apart(" ".join(str(text or "").split()))
            if not 1 < len(ways) <= 6 or any((one := _parse(way, now, waiting)) is None or one.at is None for way in ways):
                raise Doubt("That names more than one time, and I couldn't read them all. When should the first one come? Then ask for the next one.")
        if 1 < len(ways) <= 6:
            each = [_parse(way, now, waiting) for way in ways]
            if all(one is not None and one.at is not None for one in each):
                each.sort(key=lambda one: one.at)
                return replace(each[0], more=[one.at for one in each[1:]])
        return found
    except Doubt as doubt:
        value = " ".join(str(text or "").split())
        if not (_REMIND.match(value) or _ALARM.match(value) or waiting):
            return None
        kind = "alarm" if _ALARM.match(value) else "reminder" if _REMIND.match(value) else waiting.get("kind") or "reminder"
        words = str(waiting.get("words") or "") if waiting else _todo(_ASKED.sub("", value, count=1)) if kind == "reminder" else ""
        return Request("clarify", kind=kind, words=words, question=str(doubt), repeat=doubt.repeat or waiting.get("repeat"), clock=doubt.clock, either=doubt.either)


def _todo(body: str) -> str:
    """What to do, without the day before it: "on 03/04 to pay the tax" -> "pay the tax"."""
    todo = _WHAT_TO_DO.search(f" {body}")
    return _clean_words(f" {body}"[todo.start():] if todo else body)


#: What comes before the reminder's own words. "Set a reminder: call Ana on Friday" and "add a reminder for 3 March to pay the tax" too.
_ASKED = re.compile(r"(?i)^.*?\b(?:remind\s+me|reminder|let\s+me\s+forget)\b\s*(?:[:,-]\s*|for\s+me\b\s*|for\s+(?!me\b)(?=\S))?")
#: Words about when that name no day: "on my birthday to rest", "when the cake is done".
_UNKNOWN_DAY = re.compile(r"(?i)^\s*(?P<when>(?:on|at|in|before|after|during|around)\s+[^.?!]{2,40}?)\s+(?P<todo>(?:to|that|about)\s+.+)$")
_UNKNOWN_EVENT = re.compile(r"(?i)^\s*(?P<when>(?:when|once|as\s+soon\s+as|after|if|whenever)\s+[^.?!]{3,60}?)(?:\s+(?P<todo>to\s+.+))?$")


#: What may stand around a time that answers "When?": "ok, make it Friday at 5 then".
_JUST_WHEN = re.compile(r"(?i)^\W*(?:(?:ok(?:ay)?|yes|yeah|sure|please|make\s+it|let'?s\s+say|say|how\s+about|maybe|then|and|at|on|for|it|the|about|around|hayat|thanks|thank\s+you|um|uh|well|remind\s+me|it(?:'s|\s+is)|that(?:'s|\s+is)|i\s+mean[t]?|every)\b\W*)*$")


def _one_of(value: str, either: list[str]) -> str:
    """Which of two days an answer picks: "the first one", "April", "the second"."""
    if len(either) != 2:
        return value
    low, days = value.lower(), [datetime.fromisoformat(day) for day in either]
    if not re.search(r"\d", low):
        named = [day for day in days if f"{day:%B}".lower() in low or f"{day:%b}".lower() in low.split()]
        picked = named[0] if len(named) == 1 else days[0] if re.search(r"\b(?:first|former)\b", low) else days[1] if re.search(r"\b(?:second|latter|last)\b", low) else None
        if picked and len(low.split()) <= 5:
            return f"on {picked.date().isoformat()}"
    return value


def _answered(value: str, now: datetime, waiting: dict[str, Any]) -> Request | None:
    """The time said for a timer, an alarm or a reminder that was waiting for one, or None when the message is about something else."""
    kind, clock = str(waiting.get("kind") or "reminder"), str(waiting.get("clock") or "")
    usual = (int(clock[:2]), int(clock[3:5]), True) if clock else None
    if kind == "timer":
        found = _DURATION_RE.search(value)
        seconds = parse_duration(value)
        return Request("timer", kind="timer", seconds=seconds) if seconds and _JUST_WHEN.match(value[:found.start()] + " " + value[found.end():]) else None
    value = _one_of(value, list(waiting.get("either") or []))
    value = re.sub(rf"(?i)^\W*({'|'.join(_WEEKDAYS)})s\b", r"on \1s", value)
    said = repeats.read(value, parse_duration)
    rule = said.rule or waiting.get("repeat")
    if rule and rule["every"] == "month" and not rule.get("day") and (last := re.search(r"(?i)\b(?:on\s+)?the\s+(?:last\s+day|end)\b(?:\s+of\s+(?:the|each|every)\s+month)?", said.rest)):
        rule, said = {**rule, "day": 31}, replace(said, rule={**rule, "day": 31}, rest=said.rest[:last.start()] + " " + said.rest[last.end():])
    alarm, bare = kind == "alarm", bool(_ONLY_A_TIME.match(value))
    if rule:
        try:
            at, rest, rule = _comes_back(rule, said.rest, said.part, now, alarm=alarm, bare=bare, usual=usual)
        except Doubt:
            day, hour, _midnight, left = _day_and_clock(said.rest, now, bare=bare or alarm)
            if day is None and hour is None and said.rule is None or not _JUST_WHEN.match(left):
                return None                                             # "what is the weather?" is no answer to "On which day of the month?"
            raise
        named = rest.split() != said.rest.split() or said.rule is not None      # something of the message was a day or an hour
    else:
        at, rest = _when(value, now, alarm=alarm, bare=bare, usual=usual)
        named = at is not None
    if at is None or not named or not _JUST_WHEN.match(rest):
        return None
    return Request(kind, kind=kind, at=at, words="" if alarm else str(waiting.get("words") or ""), label=str(waiting.get("words") or "")[:60] if alarm else "", repeat=rule or None)


def _parse(text: str, now: datetime, waiting: dict[str, Any]) -> Request | None:
    value = " ".join(str(text or "").split())
    if not value or len(value) > 400:
        return None
    if _WORK.search(value) and re.search(r"(?i)\btimers?\b", value):
        return None                     # a client's work timer: the business tools' own

    if found := _LEFT.match(value):
        return Request("left", kind="", label=(found["label"] or "").strip())
    if found := _CANCEL.match(value):
        label = (found["label"] or "").strip()
        if label.lower() in {"the", "my", "all", "every"}:
            label = ""
        about = (found["about"] or "").strip()
        # "Cancel the water reminders", "stop my timers": all of them.
        return Request("cancel", kind=_KINDS[found["kind"].lower()], label=label, every=bool(found["every"]) or found["kind"].lower().endswith("s"), about=about)
    if found := _SNOOZE.match(value):
        return Request("snooze", seconds=parse_duration(found["duration"] or "") or 540)
    if found := _LIST.match(value):
        return Request("list", kind=_KINDS[(found["kind"] or found["kind2"] or found["kind3"] or found["kind4"]).lower()])
    if _TIMER_START.match(value) and not _ALARM.match(value):
        seconds = parse_duration(value)
        if not seconds:
            return Request("clarify", kind="timer", question="How long should the timer run? For example: a timer "
                                                             "for 10 minutes.")
        return Request("timer", kind="timer", seconds=seconds, label=_label(value))
    if _ALARM.match(value):
        said = repeats.read(value, parse_duration)
        repeat = said.rule
        if repeat:
            at, _rest, repeat = _comes_back(repeat, said.rest, said.part, now, alarm=True)
        else:
            at, _rest = _when(value, now, alarm=True)
        if at is None:
            return Request("clarify", kind="alarm", question="What time should the alarm go off? For example: "
                                                             "an alarm for 7:30.")
        label = _label(value)
        if not label and (purpose := re.search(r"(?i)\bto\s+(?P<purpose>(?:go|get|leave|catch|start|take|call|"
                                               r"pick|wake)\b[^.!?]{0,40})", value)):
            label = purpose["purpose"].strip()
        return Request("alarm", kind="alarm", at=at, label=label, repeat=repeat)
    if _REMIND.match(value):
        body = _ASKED.sub("", value, count=1)
        said = repeats.read(body, parse_duration)
        repeat = said.rule
        if repeat:
            at, rest, repeat = _comes_back(repeat, said.rest, said.part, now)
        else:
            at, rest = _when(body, now)
            todo = _WHAT_TO_DO.search(rest)
            if repeats.several_times(rest) and at is None:
                raise Doubt("One reminder comes at one hour: for several times a day, set one for each, for example “remind me every day at 9 to take my pills” and then the same at 21:00. When should the first one come?")
            if unread := re.search(r"(?i)\b(?:every|each)\b[^,.!?]*", rest[:todo.start()] if todo else ""):
                raise Doubt(f"I didn't understand “{unread.group(0).strip()}”. I can repeat a reminder every day, weekday, week, month or year, on days of the week, every so many minutes, "
                            "hours, days, weeks or months, or on a day like the first Monday of every month. When should I remind you?")
        words = _clean_words(rest)
        if at is None and (named := _UNKNOWN_DAY.match(rest) or _UNKNOWN_EVENT.match(rest)):
            when, todo = named["when"].strip(), " ".join((named["todo"] or "").split())
            event = _UNKNOWN_EVENT.match(rest)
            return Request("clarify", kind="reminder", words=_clean_words(todo) or words,
                           question=(f"I can't tell by myself {when}. " if event else f"I don't know which day or hour “{when}” is. ")
                           + f"When should I remind you{' ' + todo if todo else ''}? For example: in 20 minutes, at 5pm, or on 3 March.")
        if at is None:
            lead = re.match(r"(?i)\s*(about|that)\s", rest)       # "remind me about the dentist" is not "to the dentist"
            joined = f" {lead[1].lower() if lead else 'to'} {words}" if words else ""
            return Request("clarify", kind="reminder", words=words,
                           question=(f"When should I remind you{joined}? For example: in 20 "
                                     "minutes, at 5pm, or tomorrow at 9."))
        return Request("reminder", kind="reminder", at=at, words=words, repeat=repeat)
    return _answered(value, now, waiting) if waiting else None


# ---------------------------------------------------------------------------------------------------- saying times


def say_time(moment: datetime, now: datetime | None = None) -> str:
    """"7:30 AM", "7:30 AM tomorrow", "9:00 AM on Friday 5 December"."""
    now = now or datetime.now().astimezone()
    local = moment.astimezone(now.tzinfo)
    clock = local.strftime("%I:%M %p").lstrip("0")
    if local.date() == now.date():
        return clock
    if local.date() == (now + timedelta(days=1)).date():
        return f"{clock} tomorrow"
    far = f" {local.year}" if (local.date() - now.date()).days > 300 or local.year != now.year else ""
    return f"{clock} on {local.strftime('%A')} {local.day} {local.strftime('%B')}{far}"


def say_duration(seconds: float) -> str:
    """"3 minutes", "2 minutes 10 seconds"; from ten minutes up, to the nearest minute ("in 20 minutes", not
    "in 19 minutes 59 seconds" a moment after it was set)."""
    seconds = max(0, int(round(seconds)))
    if seconds >= 2 * 86400:                                            # "71 days", not "1,698 hours 31 minutes"
        return f"{round(seconds / 86400)} days"
    if seconds >= 600:
        seconds = int(round(seconds / 60.0)) * 60
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    parts = [f"{hours} hour{'s' * (hours != 1)}"] if hours else []
    if minutes:
        parts.append(f"{minutes} minute{'s' * (minutes != 1)}")
    if secs and not hours:
        parts.append(f"{secs} second{'s' * (secs != 1)}")
    return " ".join(parts) or "0 seconds"


def _stem(word: str) -> str:
    return re.sub(r"(?:ing|ies|es|ed|s)$", "", word) if len(word) > 4 else word


_NOT_NAMING = {"the", "my", "a", "an", "that", "this", "about", "to", "for", "at", "on", "of", "and", "with", "one", "reminder", "alarm", "timer", "s"}
_EVERY = {"daily": "every day", "weekly": "every week", "monthly": "every month", "yearly": "every year", "hourly": "every hour"}


def fits(row: dict[str, Any], said: str, now: datetime | None = None) -> bool:
    """Whether a name given to one that is set means this one: its words ("water", "calling Ana"), its hour ("7 am"), its day ("tomorrow's") or its repeat ("daily").

    ``row``: "label", "words", "at" (ISO) and "repeats". "Cancel my 7 am alarm" found none, since 7 am is written 7:00 AM."""
    from app.said_day import days_in

    now = now or datetime.now().astimezone()
    name = re.sub(r"['’]s\b", "", " ".join(plain_hours(said).lower().split())).strip(" .,!?'\"“”")
    if not name:
        return False
    due, words = datetime.fromisoformat(row["at"]).astimezone(now.tzinfo), f"{row.get('label') or ''} {row.get('words') or ''}".lower()
    if name in words or _EVERY.get(name, name) in str(row.get("repeats") or "").lower() and name.split()[0] in {"every", *_EVERY}:
        return True
    rest = name
    for day in [day for day in days_in(rest, now) if not day.implied][:1]:
        if day.day != due.date():
            return False
        rest = " ".join((rest[:day.start] + " " + rest[day.end:]).split())
    if (hour := _BARE_TIME.search(rest)) and (clock := _clock(hour)):
        if (due.hour, due.minute) != clock[:2] and (clock[2] or (due.hour % 12, due.minute) != (clock[0] % 12, clock[1])):
            return False
        rest = rest[:hour.start()] + rest[hour.end():]
    wanted = [_stem(word) for word in re.findall(r"\w+", rest) if word not in _NOT_NAMING]
    have = [_stem(word) for word in re.findall(r"\w+", words)]
    return (rest != name or bool(wanted)) and all(any(word == other or min(len(word), len(other)) >= 4 and (word.startswith(other) or other.startswith(word))
                                                      for other in have) for word in wanted)


def say_repeat(repeat: dict[str, Any] | None, now: datetime | None = None) -> str:
    return repeats.say(repeat, now)


def next_due(row: dict[str, Any], now: datetime) -> datetime | None:
    """When a repeating one that came just now comes again; None after its last time."""
    repeat, due = row["repeat"], datetime.fromisoformat(row["due_at"])
    if repeat.get("every") == "interval":
        while due <= now:
            due += timedelta(seconds=int(repeat.get("seconds") or 3600))
    else:                                                               # nine in the morning is nine again after the clocks have changed
        due = repeats.following(repeat, due.astimezone().replace(tzinfo=None), now.astimezone().replace(tzinfo=None)).astimezone()
    return None if repeats.over(repeat, due) else due


def due_text(row: dict[str, Any], now: datetime | None = None) -> str:
    """What is said when one goes off."""
    now = now or datetime.now().astimezone()
    due = datetime.fromisoformat(row["due_at"])
    late = (now - due).total_seconds() > 120
    kind, label, words = row["kind"], row.get("label") or "", row.get("words") or ""
    if kind == "timer":
        named = f"Your {label} timer" if label else "Your timer"
        text = f"{named} is done: {say_duration(int(row.get('seconds') or 0))} are up."
    elif kind == "alarm":
        text = f"It's {say_time(due, due)}: this is your alarm" + (f" ({label})." if label else ".")
    else:
        # One that comes back is stored anew each time: "you asked at" named the hour it last went off.
        asked = datetime.fromisoformat(row["created_at"])
        text = (f"Reminder: {words}" if words else "This is the reminder you asked for") + \
               (f" ({say_repeat(row['repeat'], now)})." if row.get("repeat") else f" (you asked at {say_time(asked, now)}).")
    if row.get("repeat") and next_due(row, now) is None:
        text += " This was the last one."
    if late:
        text += f" It was due at {say_time(due, now)}, while HAYAT was not running."
    return text


# ------------------------------------------------------------------------------------------------------- the store


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Reminders:
    """Timers, alarms and reminders kept on disk, said when due by one waiting thread."""

    #: The thread never sleeps longer than this, so a clock change or a lost wake-up costs at most a minute.
    LONGEST_SLEEP = 60.0
    LONGEST_TIMER = 7 * 86400

    def __init__(self, path: Path, *, deliver: Callable[[dict[str, Any], str], None] | None = None,
                 events: Any = None, clock: Callable[[], datetime] | None = None,
                 chime: Callable[[], None] | None = None, wait_in_background: bool = True) -> None:
        self.path = Path(path)
        self.deliver = deliver
        self.events = events
        self.clock = clock or _utc_now
        self.chime = chime if chime is not None else _chime
        #: Off only where something else decides when to look (a test driving its own clock calls fire_due()).
        self.wait_in_background = wait_in_background
        self._wake = threading.Condition()
        self._thread: threading.Thread | None = None
        self._stopping = False
        self._init()

    # ------------------------------------------------------------------ storage

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.path), timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def _init(self) -> None:
        with closing(self._connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS reminders (id TEXT PRIMARY KEY, kind TEXT NOT NULL, "
                       "label TEXT NOT NULL DEFAULT '', words TEXT NOT NULL DEFAULT '', due_at TEXT NOT NULL, "
                       "created_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', fired_at TEXT, "
                       "seconds INTEGER, repeat_rule TEXT NOT NULL DEFAULT '')")
            db.execute("CREATE INDEX IF NOT EXISTS reminders_due ON reminders(status, due_at)")

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        import json

        item = dict(row)
        item["repeat"] = json.loads(item.pop("repeat_rule") or "null")
        return item

    def add(self, kind: str, due: datetime, *, label: str = "", words: str = "", seconds: int | None = None,
            repeat: dict[str, Any] | None = None) -> dict[str, Any]:
        import json

        if kind not in {"timer", "alarm", "reminder"}:
            raise ValueError("A reminder is a timer, an alarm or a reminder.")
        if due.tzinfo is None:
            raise ValueError("A due time needs its time zone.")
        now = self.clock()
        if due <= now - timedelta(seconds=1):
            raise ValueError("That time has already passed.")
        row = {"id": f"{kind}-{uuid.uuid4().hex[:8]}", "kind": kind, "label": label[:60], "words": words[:200],
               "due_at": due.astimezone(timezone.utc).isoformat(), "created_at": now.isoformat(),
               "status": "pending", "fired_at": None, "seconds": seconds}
        with closing(self._connect()) as db, db:
            db.execute("INSERT INTO reminders (id, kind, label, words, due_at, created_at, status, fired_at, seconds, "
                       "repeat_rule) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (row["id"], kind, row["label"], row["words"], row["due_at"], row["created_at"], "pending", None,
                        seconds, json.dumps(repeat) if repeat else ""))
        row["repeat"] = repeat
        self._ensure_running()
        with self._wake:
            self._wake.notify_all()
        return row

    def pending(self, kind: str = "") -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM reminders WHERE status = 'pending' ORDER BY due_at").fetchall()
        return [self._row(row) for row in rows if not kind or row["kind"] == kind]

    def matching(self, *, kind: str = "", label: str = "", about: str = "", every: bool = False, ids: list[str] | None = None) -> list[dict[str, Any]]:
        """The pending ones that are meant: these ids, every one of the kind, those that are named, or (with nothing named) the soonest."""
        candidates = self.pending(kind)
        if ids:
            return [row for row in candidates if str(row["id"]) in ids]
        wanted = (label or about).lower().strip()
        if not wanted:
            return candidates if every else candidates[:1]
        return [row for row in candidates if fits({**row, "at": row["due_at"], "repeats": say_repeat(row["repeat"])}, wanted)]

    def cancel(self, *, kind: str = "", label: str = "", about: str = "", every: bool = False, ids: list[str] | None = None) -> list[dict[str, Any]]:
        """Cancel the ones that are meant (``matching``)."""
        matched = self.matching(kind=kind, label=label, about=about, every=every, ids=ids)
        if not matched:
            return []
        with closing(self._connect()) as db, db:
            for row in matched:
                db.execute("UPDATE reminders SET status = 'cancelled' WHERE id = ? AND status = 'pending'",
                           (row["id"],))
        with self._wake:
            self._wake.notify_all()
        return matched

    def snooze(self, seconds: int = 540) -> dict[str, Any] | None:
        """Go off again `seconds` from now: the last one that went off in the past 15 minutes."""
        since = (self.clock() - timedelta(minutes=15)).isoformat()
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM reminders WHERE status = 'fired' AND fired_at >= ? ORDER BY fired_at DESC "
                             "LIMIT 1", (since,)).fetchone()
        if row is None:
            return None
        last = self._row(row)
        return self.add(last["kind"], self.clock() + timedelta(seconds=seconds), label=last["label"],
                        words=last["words"], seconds=last["seconds"])

    # ----------------------------------------------------------------- going off

    def fire_due(self) -> list[dict[str, Any]]:
        """Say every pending one whose time has come; repeating ones are set again for their next time."""
        now = self.clock()
        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM reminders WHERE status = 'pending' AND due_at <= ? ORDER BY due_at",
                              (now.isoformat(),)).fetchall()
        fired = []
        for raw in rows:
            row = self._row(raw)
            with closing(self._connect()) as db, db:
                claimed = db.execute("UPDATE reminders SET status = 'fired', fired_at = ? WHERE id = ? AND "
                                     "status = 'pending'", (now.isoformat(), row["id"])).rowcount
            if not claimed:
                continue                     # cancelled, or said by another waiter, in the meantime
            fired.append(row)
            self._say(row, now)
            if row.get("repeat"):
                self._again(row, now)
        return fired

    def _say(self, row: dict[str, Any], now: datetime) -> None:
        text = due_text(row, now.astimezone())
        try:
            self.chime()
        except Exception:
            log_swallowed(_log, "playing the reminder chime")
        if self.events is not None:
            try:
                self.events.publish("REMINDER_DUE", "reminders", {"id": row["id"], "kind": row["kind"]})
            except Exception:
                log_swallowed(_log, "publishing a reminder that went off")
        if self.deliver is not None:
            try:
                self.deliver(row, text)
            except Exception:
                log_swallowed(_log, "saying a reminder that went off", level=logging.WARNING)

    def _again(self, row: dict[str, Any], now: datetime) -> None:
        due = next_due(row, now)
        if due is None:
            return                                                      # "until 5pm": it has come for the last time
        try:
            self.add(row["kind"], due, label=row["label"], words=row["words"], seconds=row["seconds"],
                     repeat=row["repeat"])
        except ValueError:
            log_swallowed(_log, "setting a repeating reminder again")

    # -------------------------------------------------------------- the waiter

    def start(self) -> None:
        """Say what came due while HAYAT was closed, then wait for the next one."""
        self.fire_due()
        self._ensure_running()

    def _ensure_running(self) -> None:
        if not self.wait_in_background:
            return
        with self._wake:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stopping = False
            self._thread = concurrency.thread(target=self._loop, name="hayat-reminders", daemon=True, context=concurrency.FRESH)
            self._thread.start()

    def _loop(self) -> None:
        while True:
            with self._wake:
                if self._stopping:
                    return
                upcoming = self.pending()
                delay = self.LONGEST_SLEEP
                if upcoming:
                    due = datetime.fromisoformat(upcoming[0]["due_at"])
                    delay = max(0.0, min(delay, (due - self.clock()).total_seconds()))
                if delay > 0:
                    self._wake.wait(timeout=delay)
                if self._stopping:
                    return
            try:
                self.fire_due()
            except Exception:
                log_swallowed(_log, "checking for reminders that are due", level=logging.WARNING)
                time.sleep(1.0)

    def stop(self) -> bool:
        with self._wake:
            self._stopping = True
            self._wake.notify_all()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        return thread is None or not thread.is_alive()


def _chime() -> None:
    """The window's alert sound on Windows; nothing elsewhere, and nothing under tests."""
    if os.name != "nt" or "PYTEST_CURRENT_TEST" in os.environ:
        return
    import winsound

    winsound.MessageBeep(winsound.MB_ICONASTERISK)
