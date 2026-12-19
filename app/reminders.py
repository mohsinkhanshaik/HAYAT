"""Timers, alarms and reminders that really go off: in the chat, in the terminal, aloud, with a chime.

HAYAT used to answer "I can't run a countdown timer: nothing in HAYAT can ring or alert you when the time is up",
and "remind me in 5 minutes" had a route but nothing that could fire at a time (red-team audit 2026-11-22: timers
and alarms UNSUPPORTED, time-based reminders NOT TESTED). Now:

* "Start a timer for 3 minutes called tea", "set a 10 minute timer", "timer 90 seconds" start a countdown;
* "Set an alarm for 7:30", "wake me up at 6am", "set an alarm for 7 every weekday" set an alarm;
* "Remind me in 20 minutes to call Ana", "remind me to take my pills at 5pm", "remind me every day at 9 to drink
  water" set a reminder with the owner's own words;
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
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from app.logging import log_swallowed
from app import concurrency

_log = logging.getLogger(__name__)

# ------------------------------------------------------------------------------------------------- reading requests

_NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
            "forty five": 45, "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90}
_UNITS = {"s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1, "m": 60, "min": 60, "mins": 60, "minute": 60,
          "minutes": 60, "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600}
_AMOUNT = (r"(?:\d+(?:[.,]\d+)?|an?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|"
           r"thirty|forty(?:[- ]five)?|fifty|sixty|ninety)")
_UNIT = r"(?:seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)"
_PART = rf"{_AMOUNT}\s*-?\s*{_UNIT}\b"
DURATION = rf"(?:half\s+an?\s+hour|an?\s+hour\s+and\s+a\s+half|{_PART}(?:\s*(?:,|and)?\s*{_PART})*)"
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
    rf"{_kind('kind2')}\b|how\s+many\s+{_kind('kind3')}\b)")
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
_REMIND = re.compile(rf"(?i){_ASK}remind\s+me\b(?![\s,:;.-]+(?:again[\s,:;.-]+)?(?:(?:what|who|whom|whose|which|why|how|"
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
_DAY_RE = re.compile(rf"(?i)\b{_DAY}\b")
_IN = re.compile(rf"(?i)\b(?:in|after)\s+(?P<duration>{DURATION})")
_EVERY_INTERVAL = re.compile(rf"(?i)\bevery\s+(?P<duration>{DURATION}|hour|minute)\b")
_EVERY_DAY = re.compile(r"(?i)\b(?:every\s+(?:single\s+)?day|daily|each\s+day|every\s+morning|every\s+evening|"
                        r"every\s+night)\b")
_WEEKDAYS_ONLY = re.compile(r"(?i)\b(?:every\s+weekday|on\s+weekdays|weekdays|monday\s+to\s+friday)\b")
_EVERY_WEEKDAY = re.compile(r"(?i)\b(?:every|each)\s+(?P<day>%s)s?\b" % "|".join(_WEEKDAYS))
_WORDS_LEAD = re.compile(r"(?i)^\s*(?:to|that|about|of|for)\s+")


def parse_duration(text: str) -> int | None:
    """Seconds in "3 minutes", "1 hour 30 minutes", "90 seconds", "half an hour", "1.5 hours", "5m"; None if none."""
    value = str(text or "").lower()
    if re.search(r"\bhalf\s+an?\s+hour\b", value):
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
    word = match.group(0).strip().lower()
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


def _next_at(now: datetime, hour: int, minute: int, *, said_ampm: bool, day: str = "") -> datetime:
    """The next time the clock shows hour:minute (on `day` when one is named); "at 7" is the next 7:00, am or pm."""
    day = day.lower().replace("on ", "").replace("next ", "").strip()
    if day.startswith("tomorrow"):
        base = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        if not said_ampm and (day.endswith(("evening", "night")) and hour < 12):
            hour += 12
        return base.replace(hour=hour, minute=minute)
    if day in _WEEKDAYS:
        ahead = (_WEEKDAYS.index(day) - now.weekday()) % 7
        candidate = (now + timedelta(days=ahead)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        if not said_ampm and hour < 12 and candidate <= now:
            candidate = candidate.replace(hour=hour + 12)
        return candidate if candidate > now else candidate + timedelta(days=7)
    if day == "tonight" and not said_ampm and hour < 12:
        hour += 12
    hours = [hour] if said_ampm or hour >= 12 else [hour, hour + 12]
    candidates = []
    for value in hours:
        candidate = now.replace(hour=value % 24, minute=minute, second=0, microsecond=0)
        candidates.append(candidate if candidate > now else candidate + timedelta(days=1))
    return min(candidates)


def _repeat(text: str) -> dict[str, Any] | None:
    if found := _EVERY_INTERVAL.search(text):
        seconds = parse_duration(found["duration"]) or {"hour": 3600, "minute": 60}.get(found["duration"].lower())
        return {"every": "interval", "seconds": max(60, int(seconds or 0))} if seconds else None
    if _WEEKDAYS_ONLY.search(text):
        return {"every": "weekday"}
    if found := _EVERY_WEEKDAY.search(text):
        return {"every": "week", "weekday": _WEEKDAYS.index(found["day"].lower())}
    if _EVERY_DAY.search(text):
        return {"every": "day"}
    return None


def _when(text: str, now: datetime, *, alarm: bool = False) -> tuple[datetime | None, str]:
    """The moment a request names ("in 20 minutes", "at 5pm", "tomorrow at 9", "on friday at 7:30") and the text
    with that phrase removed; (None, text) when it names none."""
    if found := _IN.search(text):
        seconds = parse_duration(found["duration"])
        if seconds:
            return now + timedelta(seconds=seconds), (text[:found.start()] + text[found.end():])
    day_match = _DAY_RE.search(text)
    day = day_match.group(0) if day_match else ""
    at = _AT_TIME.search(text) or (_BARE_TIME.search(text) if alarm else None)
    clock = _clock(at) if at else None
    rest = text
    for span in sorted([m for m in (at, day_match) if m is not None], key=lambda m: -m.start()):
        rest = rest[:span.start()] + rest[span.end():]
    if clock is not None:
        return _next_at(now, clock[0], clock[1], said_ampm=clock[2], day=day), rest
    if day.lower().startswith("tomorrow"):
        hour = 18 if day.lower().endswith(("evening", "night")) else 9
        return _next_at(now, hour, 0, said_ampm=True, day="tomorrow"), rest
    return None, text


@dataclass
class Request:
    """What a message asks of the timers, alarms and reminders."""

    action: str                     # timer | alarm | reminder | cancel | list | left | snooze | clarify
    kind: str = ""                  # timer | alarm | reminder (for cancel/list/left), "" for all
    seconds: int | None = None      # a timer's length, or a snooze's
    at: datetime | None = None      # when an alarm or a reminder goes off (local, aware)
    label: str = ""                 # a timer's or alarm's name ("tea")
    words: str = ""                 # what a reminder says, in the owner's words
    repeat: dict[str, Any] | None = None
    every: bool = False             # cancel every one of the kind
    about: str = ""                 # cancel the one whose words or label contain this
    question: str = ""              # for clarify: what to ask

    def to_dict(self) -> dict[str, Any]:
        return {"action": self.action, "kind": self.kind, "seconds": self.seconds,
                "at": self.at.isoformat() if self.at else None, "label": self.label, "words": self.words,
                "repeat": self.repeat, "every": self.every, "about": self.about, "question": self.question}


def _clean_words(text: str) -> str:
    words = " ".join(str(text or "").split()).strip(" ,.;:!?")
    words = _WORDS_LEAD.sub("", words)
    words = re.sub(r"(?i)^(?:please\s+)", "", words).strip(" ,.;:!?")
    return words[:200]


def _label(text: str) -> str:
    if found := _LABEL_CALLED.search(text):
        return found["label"].strip()
    for found in _LABEL_BEFORE.finditer(text):
        word = found["label"].lower()
        if word not in _NOT_A_LABEL and not word.isdigit():
            return found["label"]
    return ""


def parse(text: str, now: datetime | None = None, *, pending_words: str = "") -> Request | None:
    """What `text` asks of timers, alarms and reminders, or None when it asks something else.

    `pending_words` is a reminder still waiting for its time ("remind me to call Ana" -> "When?"); a bare time
    phrase then sets it ("in 20 minutes", "at 5pm", "tomorrow at 9").
    """
    value = " ".join(str(text or "").split())
    if not value or len(value) > 400:
        return None
    if _WORK.search(value) and re.search(r"(?i)\btimers?\b", value):
        return None                     # a client's work timer: the business tools' own

    now = now or datetime.now().astimezone()
    if found := _LEFT.match(value):
        return Request("left", kind="", label=(found["label"] or "").strip())
    if found := _CANCEL.match(value):
        label = (found["label"] or "").strip()
        if label.lower() in {"the", "my", "all", "every"}:
            label = ""
        return Request("cancel", kind=_KINDS[found["kind"].lower()], label=label, every=bool(found["every"]),
                       about=(found["about"] or "").strip())
    if found := _SNOOZE.match(value):
        return Request("snooze", seconds=parse_duration(found["duration"] or "") or 540)
    if found := _LIST.match(value):
        return Request("list", kind=_KINDS[(found["kind"] or found["kind2"] or found["kind3"]).lower()])
    if _TIMER_START.match(value) and not _ALARM.match(value):
        seconds = parse_duration(value)
        if not seconds:
            return Request("clarify", kind="timer", question="How long should the timer run? For example: a timer "
                                                             "for 10 minutes.")
        return Request("timer", kind="timer", seconds=seconds, label=_label(value))
    if _ALARM.match(value):
        at, _rest = _when(value, now, alarm=True)
        repeat = _repeat(value)
        if at is None:
            return Request("clarify", kind="alarm", question="What time should the alarm go off? For example: "
                                                             "an alarm for 7:30.")
        label = _label(value)
        if not label and (purpose := re.search(r"(?i)\bto\s+(?P<purpose>(?:go|get|leave|catch|start|take|call|"
                                               r"pick|wake)\b[^.!?]{0,40})", value)):
            label = purpose["purpose"].strip()
        return Request("alarm", kind="alarm", at=at, label=label, repeat=repeat)
    if _REMIND.match(value):
        body = re.sub(r"(?i)^.*?\bremind\s+me\b", "", value, count=1)
        repeat = _repeat(body)
        cleaned = _EVERY_INTERVAL.sub(" ", body) if repeat and repeat.get("every") == "interval" else body
        for pattern in (_EVERY_DAY, _WEEKDAYS_ONLY, _EVERY_WEEKDAY):
            cleaned = pattern.sub(" ", cleaned)
        at, rest = _when(cleaned, now)
        if at is None and repeat and repeat.get("every") == "interval":
            at, rest = now + timedelta(seconds=repeat["seconds"]), cleaned
        words = _clean_words(rest)
        if at is None:
            lead = re.match(r"(?i)\s*(about|that)\s", rest)       # "remind me about the dentist" is not "to the dentist"
            joined = f" {lead[1].lower() if lead else 'to'} {words}" if words else ""
            return Request("clarify", kind="reminder", words=words,
                           question=(f"When should I remind you{joined}? For example: in 20 "
                                     "minutes, at 5pm, or tomorrow at 9."))
        return Request("reminder", kind="reminder", at=at, words=words, repeat=repeat)
    if pending_words:
        at, rest = _when(value, now)
        if at is not None and len(_clean_words(rest).split()) <= 2:
            return Request("reminder", kind="reminder", at=at, words=pending_words)
    return None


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
    return f"{clock} on {local.strftime('%A')} {local.day} {local.strftime('%B')}"


def say_duration(seconds: float) -> str:
    """"3 minutes", "2 minutes 10 seconds"; from ten minutes up, to the nearest minute ("in 20 minutes", not
    "in 19 minutes 59 seconds" a moment after it was set)."""
    seconds = max(0, int(round(seconds)))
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


def say_repeat(repeat: dict[str, Any] | None) -> str:
    if not repeat:
        return ""
    every = repeat.get("every")
    if every == "day":
        return "every day"
    if every == "weekday":
        return "every weekday"
    if every == "week":
        return f"every {_WEEKDAYS[int(repeat.get('weekday', 0))].title()}"
    if every == "interval":
        return f"every {say_duration(int(repeat.get('seconds') or 0))}"
    return ""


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
        asked = datetime.fromisoformat(row["created_at"])
        text = (f"Reminder: {words}" if words else "This is the reminder you asked for") + \
               f" (you asked at {say_time(asked, now)})."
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

    def cancel(self, *, kind: str = "", label: str = "", about: str = "", every: bool = False) -> list[dict[str, Any]]:
        """Cancel the matching pending ones: every one of the kind, the one named, or (with nothing named) the soonest."""
        candidates = self.pending(kind)
        wanted = (label or about).lower().strip()
        if wanted:
            matched = [row for row in candidates if wanted in f"{row['label']} {row['words']}".lower()
                       or wanted in say_time(datetime.fromisoformat(row["due_at"])).lower()]
        else:
            matched = candidates if every else candidates[:1]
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
        repeat = row["repeat"]
        due = datetime.fromisoformat(row["due_at"])
        local = due.astimezone(now.astimezone().tzinfo)
        while local <= now:
            if repeat.get("every") == "interval":
                local += timedelta(seconds=int(repeat.get("seconds") or 3600))
            elif repeat.get("every") == "week":
                local += timedelta(days=7)
            else:
                local += timedelta(days=1)
                while repeat.get("every") == "weekday" and local.weekday() >= 5:
                    local += timedelta(days=1)
        try:
            self.add(row["kind"], local, label=row["label"], words=row["words"], seconds=row["seconds"],
                     repeat=repeat)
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
