"""How often a reminder or an alarm comes back: "every weekday", "on Mondays and Thursdays", "every other day", "the last Friday
of every month", "every Christmas", "every 90 minutes".

A rule is a small dictionary kept with the reminder: {"every": "day" | "days" | "weekday" | "week" | "month" | "year" | "feast" |
"interval"} with its count, weekdays, day of the month, name or seconds. All but the interval are counted on the wall clock, so nine
in the morning is nine again after the clocks have changed. One that ends has "until": a day (it still comes on that day) or a moment.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from app.moving_days import nth
from app.said_day import add_months, feast_pattern

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAY = "(?:" + "|".join(WEEKDAYS) + ")"
_MORE_DAYS = rf"(?:\s*(?:,\s*(?:and\s+)?|and\s+|&\s*|or\s+)(?:every\s+|on\s+)?{_DAY}s?)*"
_PART = r"(?:morning|afternoon|evening|night)"
_COUNTS = {"other": 2, "second": 2, "third": 3, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10}
_COUNT = r"(?P<n>other|second|third|\d{1,3}|two|three|four|five|six|seven|ten)"
_WHICH = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "last": -1}
_HOURS = r"(?:hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)"
_NTH = re.compile(rf"(?i)\b(?P<lead>(?:every|each|on\s+the|the)\s+)(?:month\s+(?:on\s+)?the\s+)?(?P<which>{'|'.join(_WHICH)})\s+(?P<day>{_DAY})(?:\s+(?:of|in)\s+(?P<of>the|each|every)\s+month)?\b")
_OTHER = re.compile(rf"(?i)\b(?:every|each)\s+(?P<n>other|second|third)\s+(?P<day>{_DAY})\b")
_WEEKLY = re.compile(r"(?i)\b(?:weekly|(?:every|each)\s+week)\b")
_WEEKDAY_ONLY = re.compile(r"(?i)\b(?:(?:every|each)\s+(?:weekday|work(?:ing)?\s?day)|on\s+(?:weekdays|work(?:ing)?\s?days)|weekdays|monday\s+(?:to|through)\s+friday)\b")
_NAMED = re.compile(rf"(?i)\b(?:(?:every|each)\s+{_DAY}s?{_MORE_DAYS}|on\s+{_DAY}s{_MORE_DAYS})(?:\s+(?P<part>{_PART})s?)?\b")
_WEEKEND = re.compile(r"(?i)\b(?:every\s+weekend|(?:at|on)\s+weekends)\b")
_SOME = re.compile(rf"(?i)\b(?:every|each)\s+{_COUNT}\s+(?P<unit>day|week|fortnight|month|year|{_PART})s?\b")
_DAILY = re.compile(rf"(?i)\b(?:(?:every|each)\s+(?:single\s+)?(?:day|(?P<part>{_PART}))|daily)\b")
_EXCEPT = re.compile(rf"(?i)\b(?:except|but\s+not)(?:\s+(?:for|on|at))?\s+(?P<days>(?:the\s+)?weekends?|{_DAY}s?{_MORE_DAYS})\b")
_UNITS = re.compile(r"(?i)\b(?:(?:of\s+)?(?:every|each|per)\s+(?P<unit>week|fortnight|month|year)|(?P<word>weekly|fortnightly|monthly|yearly|annually))\b")
#: "Until the end of the year" is when it stops, not the day it comes.
_LAST_DAY = re.compile(r"(?i)(?<!\buntil )(?<!\btill )(?<!\btil )\b(?:on\s+|at\s+)?the\s+(?:last\s+day|end)\s*(?:of\s+(?:the|each|every)\s+month)?(?=\W|$)")
_INTERVAL = re.compile(rf"(?i)\bevery\s+(?P<duration>(?:\d+(?:[.,]\d+)?|an?|one|two|three|four|five|six|eight|ten|twelve|fifteen|twenty|thirty|forty(?:[- ]five)?|sixty|ninety|half(?:\s+an?)?)\s*-?\s*{_HOURS}(?:\s+and\s+a\s+half)?|hour|minute)\b")
_TIMES = re.compile(r"(?i)\b(?:twice|two\s+times|three\s+times|four\s+times|\d\s+times)\s+(?:a|per|every|each)\s+(?:day|week|month)\b")


@dataclass(frozen=True)
class Said:
    """A repeat found in a text."""

    rule: dict[str, Any] | None
    rest: str                                                           # the text without its words
    part: str = ""                                                      # "every evening": evening


def _weekdays(text: str) -> list[int]:
    return sorted({WEEKDAYS.index(word.lower()) for word in re.findall(rf"(?i){_DAY}", text)})


def _week(days: list[int]) -> dict[str, Any]:
    return {"every": "week", "weekday": days[0], **({"weekdays": days} if len(days) > 1 else {})}


def _feast(text: str) -> re.Match[str] | None:
    return re.search(rf"(?i)\b(?:every|each)\s+(?P<name>{feast_pattern()})(?!\w)", text)


def read(text: str, duration: Any) -> Said:
    """The repeat a text asks for and the text without it; `duration` reads "90 minutes" into seconds."""
    def cut(match: re.Match[str], put: str = " ") -> str:
        return f"{text[:match.start()]} {put} {text[match.end():]}"

    if found := _INTERVAL.search(text):
        said = found["duration"].lower()
        seconds = duration(said) or {"hour": 3600, "minute": 60}.get(said)
        return Said({"every": "interval", "seconds": max(60, int(seconds))}, cut(found)) if seconds else Said(None, text)
    # "The first Monday of the month" comes once unless "every" is said. "Every second Tuesday" without its month is every other one.
    if (found := _OTHER.search(text)) and not re.search(r"(?i)\bmonth", text):
        return Said({"every": "days", "count": 7 * _COUNTS[found["n"].lower()]}, cut(found, f"on {found['day']}"))
    if (found := _NTH.search(text)) and (re.match(r"(?i)every|each", found["lead"]) or (found["of"] or "").lower() in {"each", "every"} or _UNITS.search(text)):
        rest = _UNITS.sub(" ", cut(found))
        return Said({"every": "month", "nth": _WHICH[found["which"].lower()], "weekday": WEEKDAYS.index(found["day"].lower())}, rest)
    if found := _WEEKDAY_ONLY.search(text):
        return Said({"every": "weekday"}, cut(found))
    if found := _NAMED.search(text):
        return Said(_week(_weekdays(found.group(0))), _WEEKLY.sub(" ", cut(found)), (found["part"] or "").lower())
    if found := _WEEKEND.search(text):
        return Said({"every": "week", "weekday": 5}, cut(found))
    if found := _SOME.search(text):
        number = _COUNTS.get(found["n"].lower()) or int(found["n"])
        unit = found["unit"].lower()
        part = unit if re.fullmatch(_PART, unit) else ""
        if unit in {"month", "year"}:
            return Said({"every": unit, "count": number} if number > 1 else {"every": unit}, cut(found))
        days = number * {"week": 7, "fortnight": 14}.get(unit, 1)
        return Said({"every": "days", "count": days} if days > 1 else {"every": "day"}, cut(found), part)
    if found := _feast(text):
        return Said({"every": "feast", "name": " ".join(found["name"].lower().split())}, cut(found))
    if found := _DAILY.search(text):
        if left_out := _EXCEPT.search(text):
            without = [5, 6] if "weekend" in left_out["days"].lower() else _weekdays(left_out["days"])
            text = text[:left_out.start()] + " " * len(left_out.group(0)) + text[left_out.end():]
            return Said(_week([day for day in range(7) if day not in without]), cut(found), (found["part"] or "").lower())
        return Said({"every": "day"}, cut(found), (found["part"] or "").lower())
    if found := _UNITS.search(text):
        unit = (found["unit"] or found["word"]).lower().removesuffix("ly").replace("annual", "year")
        rest = cut(found)
        if unit == "fortnight":
            return Said({"every": "days", "count": 14}, rest)
        if unit == "month" and (last := _LAST_DAY.search(rest)):
            return Said({"every": "month", "day": 31}, rest[:last.start()] + " " + rest[last.end():])
        return Said({"every": unit}, rest)
    return Said(None, text)


def several_times(text: str) -> bool:
    """Whether it asks for more than one time a day or a week at no hour: that takes one reminder for each."""
    return bool(_TIMES.search(text))


def over(rule: dict[str, Any] | None, moment: datetime) -> bool:
    """Whether a repeat has ended before this moment."""
    until = str((rule or {}).get("until") or "")
    if len(until) == 10:
        return moment.astimezone().date() > date.fromisoformat(until)
    return bool(until) and moment > datetime.fromisoformat(until)


def say(rule: dict[str, Any] | None, now: datetime | None = None) -> str:
    """ "every Monday and Thursday", "every 2 days", "on the last Friday of every month", "every 30 minutes until 5:00 PM"."""
    said, until = _say(rule), str((rule or {}).get("until") or "")
    if not said or not until:
        return said
    from app.reminders import say_time

    now = now or datetime.now().astimezone()
    if len(until) > 10:
        end = datetime.fromisoformat(until).astimezone(now.tzinfo)
        midnight = (end.hour, end.minute) == (0, 0) and end.date() == now.date() + timedelta(days=1)
        return f"{said} until {'midnight' if midnight else say_time(end, now)}"
    day = date.fromisoformat(until)
    return f"{said} until " + ("the end of today" if day == now.date() else f"{day:%A} {day.day} {day:%B}" + (f" {day.year}" if day.year != now.year else ""))


def _say(rule: dict[str, Any] | None) -> str:
    if not rule:
        return ""
    every, count = rule.get("every"), int(rule.get("count") or 1)
    if every == "interval":
        from app.reminders import say_duration

        length = say_duration(int(rule.get("seconds") or 0))
        return "every " + {"1 hour": "hour", "1 minute": "minute"}.get(length, length)
    if every == "week":
        days = [WEEKDAYS[int(day)].title() for day in rule.get("weekdays") or [rule.get("weekday", 0)]]
        return "every " + (", ".join(days[:-1]) + " and " + days[-1] if len(days) > 1 else days[0])
    if every == "days":
        return "every week" if count == 7 else f"every {count // 7} weeks" if count % 7 == 0 else f"every {count} days"
    if every == "month" and rule.get("nth"):
        which = {1: "first", 2: "second", 3: "third", 4: "fourth", -1: "last"}[int(rule["nth"])]
        return f"on the {which} {WEEKDAYS[int(rule.get('weekday', 0))].title()} of every month"
    if every in {"month", "year"}:
        return f"every {count} {every}s" if count > 1 else f"every {every}"
    if every == "feast":
        return f"every {str(rule.get('name') or '').title()}".replace("'S", "'s")
    return f"every {every}" if every in {"day", "weekday"} else ""


#: How a repeat is written in a tool call.
HELP = ('Optional repeat: "day", "days:N" (every N days), "weekday", "week:N" (N = 0 for Monday to 6 for Sunday; several: "week:0,3"), "month:D" (on day D; "month:D:N" every '
        'N months), "month:nth:W" (nth = 1 to 4, or -1 for the last, of weekday W), "year", "feast:NAME" or "interval:SECONDS". One that ends has '
        '";until=2026-12-31" or ";until=2026-12-23T17:00" added.')


def to_text(rule: dict[str, Any] | None) -> str:
    """The tool-call form of a rule (the inverse of from_text)."""
    return _to_text(rule) + (f";until={rule['until']}" if rule and rule.get("until") else "")


def _to_text(rule: dict[str, Any] | None) -> str:
    if not rule:
        return ""
    every, count = str(rule.get("every") or ""), int(rule.get("count") or 1)
    if every == "week":
        return "week:" + ",".join(str(int(day)) for day in rule.get("weekdays") or [rule.get("weekday", 0)])
    if every == "interval":
        return f"interval:{int(rule.get('seconds') or 3600)}"
    if every == "days":
        return f"days:{count}"
    if every == "feast":
        return f"feast:{rule.get('name') or ''}"
    if every == "month" and rule.get("nth"):
        return f"month:nth{int(rule['nth'])}:{int(rule.get('weekday', 0))}"
    if every in {"month", "year"}:
        return every + (f":{int(rule.get('day') or 1)}" if rule.get("day") or count > 1 else "") + (f":{count}" if count > 1 else "")
    return every


def from_text(text: str) -> dict[str, Any] | None:
    value, _, until = str(text or "").strip().partition(";")
    rule = _from_text(value)
    if not until.strip():
        return rule
    key, _, moment = until.strip().partition("=")
    try:
        end = datetime.fromisoformat(moment.strip())
    except ValueError:
        end = None
    if rule is None or key.strip().lower() != "until" or end is None:
        raise ValueError(HELP)
    return {**rule, "until": moment.strip() if len(moment.strip()) == 10 else (end if end.tzinfo else end.astimezone()).isoformat()}


def _from_text(text: str) -> dict[str, Any] | None:
    value = " ".join(text.strip().lower().split())
    if not value:
        return None
    if value in {"day", "daily"}:
        return {"every": "day"}
    if value in {"weekday", "weekdays"}:
        return {"every": "weekday"}
    kind, _, given = value.partition(":")
    if kind == "week" and (days := [int(day) for day in re.findall(r"\d+", given)]) and all(0 <= day <= 6 for day in days):
        return _week(sorted(set(days)))
    if kind == "interval" and given.isdigit() and int(given) >= 60:
        return {"every": "interval", "seconds": int(given)}
    if kind == "days" and given.isdigit() and 1 <= int(given) <= 400:
        return {"every": "days", "count": int(given)} if int(given) > 1 else {"every": "day"}
    if kind == "feast" and _feast(f"every {given}"):
        return {"every": "feast", "name": given}
    if kind == "month" and (nth := re.fullmatch(r"nth:?(-1|[1-4]):([0-6])", given)):
        return {"every": "month", "nth": int(nth[1]), "weekday": int(nth[2])}
    if kind.removesuffix("ly") in {"month", "year"}:
        day, _, count = given.partition(":")
        if (not day or day.isdigit() and 1 <= int(day) <= 31) and (not count or count.isdigit() and 1 <= int(count) <= 120):
            return {"every": kind.removesuffix("ly"), **({"day": int(day)} if day else {}), **({"count": int(count)} if count and int(count) > 1 else {})}
    raise ValueError(HELP)


def _month_day(rule: dict[str, Any], first: date, day: int) -> date:
    """The day a monthly rule means in the month beginning at `first`; the 31st is the last day of a shorter one."""
    if rule.get("nth"):
        return nth(first.year, first.month, int(rule.get("weekday", 0)), int(rule["nth"]))
    last = (add_months(first, 1) - timedelta(days=1)).day
    return first.replace(day=min(day, last))


def _feast_day(name: str, on_or_after: date) -> date | None:
    from app.calendar_facts import day_named

    return day_named(name, on_or_after)


def first(rule: dict[str, Any], hour: int, minute: int, now: datetime, start: date | None = None) -> datetime | None:
    """The first time (on the wall clock, without a zone) a rule comes after `now`; None when its day is not known: on which day of
    the week, the month or the year?"""
    here, today = now.replace(tzinfo=None), now.date()
    every, count = rule.get("every"), int(rule.get("count") or 1)

    def at(day: date) -> datetime:
        return datetime(day.year, day.month, day.day, hour, minute)

    if every in {"day", "days", "weekday"} or every == "week" and (rule.get("weekday") is not None):
        allowed = set(range(5)) if every == "weekday" else set(rule.get("weekdays") or [rule["weekday"]]) if every == "week" else set(range(7))
        # "Every other day" begins as soon as it can; "every two weeks", with no day said, in two weeks.
        day = start or (today + timedelta(days=count) if every == "days" and count >= 7 else today)
        step = 7 if every == "days" and count % 7 == 0 and start else 1             # "every other Tuesday", said on a Tuesday at noon
        while at(day) <= here or day.weekday() not in allowed:
            day += timedelta(days=step)
        return at(day)
    if every == "feast":
        day = _feast_day(str(rule.get("name")), today)
        if day is not None and at(day) <= here:
            day = _feast_day(str(rule.get("name")), today + timedelta(days=1))
        return at(day) if day else None
    if every == "month" and (rule.get("nth") or rule.get("day")):
        month = today.replace(day=1)
        while at(_month_day(rule, month, int(rule.get("day") or 1))) <= here:
            month = add_months(month, 1)
        return at(_month_day(rule, month, int(rule.get("day") or 1)))
    if every in {"month", "year"}:
        if start is None and count > 1:
            start = add_months(today, count * (12 if every == "year" else 1))
        if start is not None and at(start) <= here:
            start = add_months(start, 1 if every == "month" else 12)
        return at(start) if start else None
    return None


def following(rule: dict[str, Any], last: datetime, here: datetime) -> datetime:
    """The next time after `here` for a reminder that last came at `last` (both on the wall clock, without a zone)."""
    every, count, wall = rule.get("every"), max(1, int(rule.get("count") or 1)), last
    while wall <= here:
        if every == "week":
            allowed = set(rule.get("weekdays") or [rule.get("weekday", wall.weekday())])
            wall += timedelta(days=1)
            while wall.weekday() not in allowed:
                wall += timedelta(days=1)
        elif every in {"month", "year"}:
            month = add_months(wall.date().replace(day=1), count * (12 if every == "year" else 1))
            wall = datetime.combine(_month_day(rule, month, int(rule.get("day") or wall.day)), wall.time())
        elif every == "feast":
            day = _feast_day(str(rule.get("name")), wall.date() + timedelta(days=1))
            wall = datetime.combine(day, wall.time()) if day else wall + timedelta(days=365)
        else:
            wall += timedelta(days=count if every == "days" else 1)
            while every == "weekday" and wall.weekday() >= 5:
                wall += timedelta(days=1)
    return wall
