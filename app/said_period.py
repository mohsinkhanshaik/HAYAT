"""The stretch of time a question about records names: "this week", "in March", "since June", "in the last 30 days", "in Q3 2026".

A period of the past: "in March" said in December is this year's March, said in February last year's. A period that is still going on
ends today, and its label says how far it goes only where that matters.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from app.said_day import _MONTHS, add_months

_LONG = {word: number for word, number in _MONTHS.items() if len(word) > 3 or word == "may"}
_NAME = ("", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_ANY = "|".join(sorted(_MONTHS, key=len, reverse=True))
_NUMBER = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "couple of": 2, "few": 3}
_PLACE = ("", "first", "second", "third", "fourth")
_FIRST = {"first": 1, "second": 2, "third": 3, "fourth": 4, "last": 4}
_BEFORE = r"(?:\b(?:in|for|during|over|within|of|from|on)\s+)?"
ALL = ("0001-01-01", "9999-12-31")


@dataclass(frozen=True)
class Period:
    """From the first day to the day after the last one, as ISO dates."""

    start: str
    end: str
    label: str                                                          # "in March 2026", "this week", "" for all of the time
    words: str                                                          # as they stand in the question

    @property
    def everything(self) -> bool:
        return (self.start, self.end) == ALL


def _month(year: int, month: int) -> tuple[str, str]:
    first = date(year, month, 1)
    return first.isoformat(), add_months(first, 1).isoformat()


def _quarter(year: int, quarter: int) -> tuple[str, str]:
    first = date(year, 3 * quarter - 2, 1)
    return first.isoformat(), add_months(first, 3).isoformat()


def _relative(which: str, unit: str, today: date) -> tuple[str, str]:
    back = 0 if which in ("this", "current") else 1
    if unit == "week":
        first = today - timedelta(days=today.weekday() + 7 * back)
        return first.isoformat(), (first + timedelta(days=7)).isoformat()
    if unit == "month":
        return _month(*(add_months(today.replace(day=1), -back).timetuple()[:2]))
    if unit == "quarter":
        first = add_months(date(today.year, 3 * ((today.month - 1) // 3) + 1, 1), -3 * back)
        return _quarter(first.year, (first.month + 2) // 3)
    return f"{today.year - back}-01-01", f"{today.year - back + 1}-01-01"


def _latest(month: int, today: date) -> int:
    """The year of the latest such month that has begun."""
    return today.year if month <= today.month else today.year - 1


def _said_year(text: str | None, otherwise: int) -> int:
    return int(text) if text else otherwise


_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
#: One day as people say it: "3 December", "March 1st", "the 5th", "Monday", "yesterday", "the end of June", "2026-11-03".
_ONE_DAY = re.compile(
    rf"(?i)(?P<iso>20\d\d-\d\d-\d\d)\b|(?:the\s+)?(?:(?P<day>\d{{1,2}})(?:(?P<th>st|nd|rd|th)\b)?(?:\s+(?:of\s+)?(?P<month>{_ANY})\b\.?)?|"
    rf"(?P<first>{_ANY})\b\.?\s+(?:the\s+)?(?P<after>\d{{1,2}})(?:st|nd|rd|th)?\b)(?:,?\s+(?P<year>20\d\d)\b)?|"
    rf"(?:(?P<last>last)\s+|this\s+)?(?P<weekday>{'|'.join(_WEEKDAYS)})\b|(?P<word>today|yesterday|now)\b|"
    rf"(?:the\s+)?(?P<edge>beginning|start|end)\s+of\s+(?:(?P<of>{_ANY})\b\.?(?:\s+(?P<its>20\d\d)\b)?|(?P<which>the|this|last)\s+(?P<unit>week|month|quarter|year)\b)")


def _day_of(found: re.Match[str], today: date, near: date | None = None) -> date | None:
    """The day a match names. Without a year the latest one that has begun; a bare number takes the month of ``near``."""
    try:
        if found["iso"]:
            return date.fromisoformat(found["iso"])
        if found["word"]:
            return today - timedelta(days=found["word"].lower() == "yesterday")
        if found["weekday"]:
            until = near or today
            back = (until.weekday() - _WEEKDAYS.index(found["weekday"].lower())) % 7
            return until - timedelta(days=back or 7 * bool(found["last"]))
        if found["edge"]:
            if found["of"]:
                month = _MONTHS[found["of"].lower()]
                start, end = _month(_said_year(found["its"], _latest(month, today)), month)
            else:
                start, end = _relative("last" if found["which"].lower() == "last" else "this", found["unit"].lower(), today)
            return date.fromisoformat(end) - timedelta(days=1) if found["edge"].lower() == "end" else date.fromisoformat(start)
        number, named = int(found["day"] or found["after"]), found["month"] or found["first"]
        if named:
            month = _MONTHS[named.lower()]
            if found["year"]:
                return date(int(found["year"]), month, number)
            day = date(today.year, month, number)
            return day if day <= today else date(today.year - 1, month, number)
        if near is not None:
            return near.replace(day=number)
        return today.replace(day=number) if number <= today.day else add_months(today.replace(day=1), -1).replace(day=number)
    except ValueError:                                                     # 31 February
        return None


def _told(day: date, other: date | None = None) -> str:
    """"3 November 2026", without what the other end of the range says too."""
    same_year = other is not None and day.year == other.year
    return f"{day.day}" + ("" if same_year and day.month == other.month else f" {_NAME[day.month]}") + ("" if same_year else f" {day.year}")


def _named_days(said: str, today: date) -> Period | None:
    """A period told by its days: "between 3 and 14 November", "since Monday", "until the end of June", "on 3 December", "last weekend"."""
    sure = lambda match: any(match[name] for name in ("iso", "month", "first", "weekday", "edge", "word"))
    for start in re.finditer(r"(?i)\b(?P<how>between|from)\s+", said):
        one = _ONE_DAY.match(said, start.end())
        joint = one and re.compile(r"(?i)\s+and\s+" if start["how"].lower() == "between" else r"(?i)\s*(?:\b(?:to|until|till|through|up\s+to)\b|[-–])\s*").match(said, one.end())
        two = joint and _ONE_DAY.match(said, joint.end())
        if not two or not (sure(one) or sure(two)):                        # "between 3 and 14 hours"
            continue
        if sure(two):
            last = _day_of(two, today)
            first = last and _day_of(one, today, last if one["weekday"] or not sure(one) else None)
        else:                                                              # "from 3 November to the 14th"
            first = _day_of(one, today)
            last = first and _day_of(two, today, first)
        if first and last and first > last and not (one["year"] or one["iso"]):
            first = date(first.year - 1, first.month, min(first.day, 28) if first.month == 2 else first.day)
        if first and last and first <= last:
            return Period(first.isoformat(), (last + timedelta(days=1)).isoformat(), f"from {_told(first, last)} to {_told(last)}", said[start.start():two.end()])
    for start in re.finditer(r"(?i)\b(?P<how>since|until|till|up\s+to|before)\s+(?:and\s+including\s+)?", said):
        one, how = _ONE_DAY.match(said, start.end()), start["how"].lower().split()[0]
        if not one or not (sure(one) or one["th"]) or how != "since" and one["word"] or how == "since" and one["unit"] and one["edge"].lower() != "end":
            continue                                                       # "since the start of the year" is "this year", below
        if day := _day_of(one, today):
            words = said[start.start():one.end()]
            if how == "since":
                return Period(day.isoformat(), ALL[1], f"since {_told(day)}", words)
            return Period(ALL[0], (day + timedelta(days=how != "before")).isoformat(), f"{'before' if how == 'before' else 'until'} {_told(day)}", words)
    if match := re.search(r"(?i)\b(?:(?:on|over|during|at)\s+)?(?:the\s+)?(?P<which>last|past|this)\s+weekend\b", said):
        saturday = today - timedelta(days=(today.weekday() - 5) % 7)
        if today.weekday() >= 5 and match["which"].lower() != "this":
            saturday -= timedelta(days=7)
        return Period(saturday.isoformat(), (saturday + timedelta(days=2)).isoformat(), "this weekend" if today.weekday() >= 5 and match["which"].lower() == "this" else "last weekend", match[0])
    for start in re.finditer(r"(?i)\b(?:on|for|of|at)\s+", said):
        one = _ONE_DAY.match(said, start.end())
        if one and (one["iso"] or one["weekday"] or one["month"] or one["first"] and one["after"] or one["th"]) and (day := _day_of(one, today)):
            return Period(day.isoformat(), (day + timedelta(days=1)).isoformat(), f"on {_told(day)}", said[start.start():one.end()])
    return None


def said_period(text: str, today: date | None = None) -> Period | None:
    """The period named in the text, the first that fits, or None."""
    today = today or date.today()
    said = str(text or "")
    if by_days := _named_days(said, today):
        return by_days
    if match := re.search(rf"(?i)\bsince\s+(?:the\s+)?(?:(?:beginning|start|first\s+day)\s+of\s+(?:the|this)\s+(?P<unit>week|month|quarter|year)|(?P<month>{_ANY})\.?(?:\s+(?P<year>20\d\d))?|(?P<bare>20\d\d))\b", said):
        if match["unit"]:
            start, label = _relative("this", match["unit"].lower(), today)[0], f"this {match['unit'].lower()}"
        elif match["month"]:
            month = _MONTHS[match["month"].lower()]
            year = _said_year(match["year"], _latest(month, today))
            start, label = _month(year, month)[0], f"since {_NAME[month]} {year}"
        else:
            start, label = f"{match['bare']}-01-01", f"since {match['bare']}"
        return Period(start, ALL[1], label, match[0])
    if match := re.search(rf"(?i){_BEFORE}(?:the\s+)?(?:last|past|previous)\s+(?P<n>\d{{1,3}}|(?:a\s+)?(?:{'|'.join(_NUMBER)}))\s+(?P<unit>day|week|month|quarter|year)s\b", said):
        many = match["n"].lower().removeprefix("a ").strip()
        count, unit = int(many) if many.isdigit() else _NUMBER[many], match["unit"].lower()
        first = today - timedelta(days=count * {"day": 1, "week": 7}[unit] - 1) if unit in ("day", "week") else add_months(today, -count * {"month": 1, "quarter": 3, "year": 12}[unit]) + timedelta(days=1)
        return Period(first.isoformat(), (today + timedelta(days=1)).isoformat(), f"in the last {count} {unit}s", match[0])
    if match := re.search(rf"(?i)(?:\bso\s+far\s+)?{_BEFORE}(?:the\s+)?(?P<which>this|current|last|previous|past)\s+(?P<unit>week|month|quarter|year)\b(?:\s+so\s+far)?|\b(?P<todate>year|month)\s+to\s+date\b", said):
        which, unit = ("this", match["todate"].lower()) if match["todate"] else (match["which"].lower(), match["unit"].lower())
        start, end = _relative("this" if which in ("this", "current") else "last", unit, today)
        year, month = int(start[:4]), int(start[5:7])
        if unit == "week":
            label = "this week" if which in ("this", "current") else "last week"
        elif unit == "quarter":
            label = f"in the {_PLACE[(month + 2) // 3]} quarter of {year}"
        else:
            label = f"in {_NAME[month]} {year}" if unit == "month" else f"in {year}"
        return Period(start, end, label, match[0])
    if match := re.search(rf"(?i){_BEFORE}(?:\bQ(?P<q>[1-4])\b|\b(?:the\s+)?(?P<word>first|second|third|fourth|last)\s+quarter\b)(?:\s+(?:of\s+)?(?P<year>20\d\d)\b)?", said):
        quarter = int(match["q"]) if match["q"] else _FIRST[match["word"].lower()]
        year = _said_year(match["year"], today.year if 3 * quarter - 2 <= today.month else today.year - 1)
        return Period(*_quarter(year, quarter), f"in the {_PLACE[quarter]} quarter of {year}", match[0])
    # "May" and "March" are words too: a month needs a word before it or a year after it.
    if match := re.search(rf"(?i)\b(?:in|for|during|over|of|from)\s+(?:last\s+)?(?P<month>{_ANY})\.?(?:,?\s+(?P<year>20\d\d))?\b(?!\s+\d{{1,2}}\b)|\b(?P<alone>{'|'.join(sorted(_LONG, key=len, reverse=True))})\s+(?P<its>20\d\d)\b", said):
        month = _MONTHS[(match["month"] or match["alone"]).lower()]
        year = _said_year(match["year"] or match["its"], _latest(month, today))
        return Period(*_month(year, month), f"in {_NAME[month]} {year}", match[0])
    if match := re.search(r"(?i)\b(today|yesterday)\b", said):
        day = today if match[1].lower() == "today" else today - timedelta(days=1)
        return Period(day.isoformat(), (day + timedelta(days=1)).isoformat(), match[1].lower(), match[0])
    if match := re.search(rf"(?i){_BEFORE}\b(20\d\d)\b", said):
        return Period(f"{match[1]}-01-01", f"{int(match[1]) + 1}-01-01", f"in {match[1]}", match[0])
    if match := re.search(r"(?i)\b(?:of\s+all\s+time|all\s+time|in\s+total|altogether|overall|all\s+together|ever|so\s+far|until\s+now|in\s+all)\b", said):
        return Period(*ALL, "", match[0])
    return None


def past_day(text: str, now: date | None = None) -> tuple[date, str] | None:
    """The day something happened and its words: "yesterday", "on Monday", "3 days ago", "on 3 December"; a day that is still to come this year was last year's."""
    from datetime import datetime

    from app.said_day import days_in

    today = now or date.today()
    if match := re.search(r"(?i)\b(?:(?P<before>the\s+day\s+before\s+yesterday)|(?P<named>today|yesterday|this\s+(?:morning|afternoon|evening)|tonight|last\s+night|just\s+now)|(?P<n>\d{1,3}|a|an|two|three|four|five|six|seven|ten)\s+(?P<unit>day|week|month)s?\s+ago)\b", text):
        if match["before"]:
            return today - timedelta(days=2), match[0]
        if match["named"]:
            return today - timedelta(days=1 if match["named"].lower().split()[0] in ("yesterday", "last") else 0), match[0]
        count = int(match["n"]) if match["n"].isdigit() else _NUMBER.get(match["n"].lower(), 1)
        return add_months(today, -count) if match["unit"].lower() == "month" else today - timedelta(days=count * (7 if match["unit"].lower() == "week" else 1)), match[0]
    if match := re.search(r"(?i)\b(?:on\s+|last\s+|this\s+)*(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", text):
        weekday = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday").index(match[1].lower())
        back = (today.weekday() - weekday) % 7
        return today - timedelta(days=back or (7 if "last" in match[0].lower() else 0)), match[0]
    for found in days_in(text, datetime(today.year, today.month, today.day, 12)):
        if found.doubt or found.implied or found.now:
            continue
        day = found.day
        if day > today and not re.search(r"\b(?:19|20)\d\d\b", text[found.start:found.end]):
            day = add_months(day, -12)
        return (day, text[found.start:found.end]) if day <= today else None
    return None
