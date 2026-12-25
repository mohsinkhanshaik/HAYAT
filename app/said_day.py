"""The day a sentence names: "on 3 March", "the day before Diwali", "next Monday evening", "in two weeks", "on the 15th".

"Remind me on March 3rd at 5pm to pay the tax" was set for that same afternoon, and "the dentist on 14 January at 9:30" for that
night (found 2026-12-22): the reminders knew weekdays and "tomorrow", passed over every other date and used the hour alone. A
reminder on the wrong day is worse than none, so a day is read here in all the ways people say it, and one that can be read two
ways ("03/04") is asked about.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from app.moving_days import nth

_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = {word: number for number, words in enumerate(("january jan", "february feb", "march mar", "april apr", "may", "june jun", "july jul", "august aug",
                                                         "september sept sep", "october oct", "november nov", "december dec"), 1) for word in words.split()}
_MONTH = "(?:" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + ")"
_NUMBERS = {"a": 1, "an": 1, "the": 1, "one": 1, "a couple of": 2, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
            "twelve": 12}
_COUNT = r"(?:\d{1,3}|a\s+couple\s+of|an?|the|one|two|three|four|five|six|seven|eight|nine|ten|twelve)"
#: Hours meant by a part of the day when no time is said.
HOURS = {"morning": 9, "afternoon": 15, "lunchtime": 12, "lunch": 12, "evening": 18, "night": 20, "tonight": 20}
_PART = r"(?P<part>morning|afternoon|evening|night|lunchtime)"
_FIXED_FEASTS = (r"christmas(?:\s+(?:eve|day))?|new\s+year(?:'?s)?(?:\s+(?:eve|day))?|hallowe?'?en|valentine'?s?(?:\s+day)?|boxing\s+day|st\.?\s+patrick'?s\s+day|bonfire\s+night|april\s+fool'?s?\s+day|"
                 r"independence\s+day|republic\s+day|singles'?\s+day|gandhi\s+jayanti")


@dataclass(frozen=True)
class SaidDay:
    """A day found in a text."""

    day: date
    start: int                                                          # where its words stand
    end: int
    hour: int | None = None                                             # "in the evening": 18
    now: bool = False                                                   # "in three days": at the hour it is now
    doubt: str = ""                                                     # a question to ask instead: it could be another day
    either: tuple[date, ...] = ()                                       # the days it could be
    part: str = ""                                                      # "evening"
    implied: bool = False                                               # "in the morning" alone: no day was named


def _count(word: str) -> int:
    low = " ".join(word.lower().split())
    return int(low) if low.isdigit() else _NUMBERS.get(low, 1)


def add_months(day: date, months: int) -> date:
    """The same day some months later; the 31st becomes the last day of a shorter month."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    last = (date(year + (month == 11), (month + 1) % 12 + 1, 1) - timedelta(days=1)).day
    return date(year, month + 1, min(day.day, last))


def _coming(month: int, number: int, today: date, year: int | None) -> date | None:
    """The day of a month, this year or, once it has passed, next year."""
    for candidate in ((year,) if year else (today.year, today.year + 1, today.year + 2, today.year + 4)):
        try:
            found = date(candidate, month, number)
        except ValueError:                                              # 29 February, or no such day at all
            continue
        if year or found >= today:
            return found
    return None


def feast_pattern() -> str:
    """A regular expression for the feasts a sentence can name."""
    from app.calendar_facts import FEAST_WORDS

    return rf"(?:(?:this|next)\s+)?(?:{FEAST_WORDS}|{_FIXED_FEASTS})(?:\s+(?:19|20|21)\d\d)?"


def _parts(text: str, now: datetime) -> Iterator[SaidDay]:
    """Every day named in the text, in no order."""
    from app.calendar_facts import day_named
    from app.dates import parse_date

    today = now.date()
    for match in re.finditer(rf"(?i)\b(?:in|after)\s+(?P<n>{_COUNT})\s+(?P<unit>day|week|fortnight|month|year)s?(?:'s?)?(?:\s+time)?\b|\b(?P<n2>{_COUNT})\s+(?P<unit2>day|week|fortnight|month|year)s?\s+from\s+(?:now|today)\b", text):
        count, unit = _count(match["n"] or match["n2"]), (match["unit"] or match["unit2"]).lower()
        later = today + timedelta(days=count * {"day": 1, "week": 7, "fortnight": 14}[unit]) if unit in {"day", "week", "fortnight"} else add_months(today, count * (12 if unit == "year" else 1))
        yield SaidDay(later, *match.span(), now=True)
    for match in re.finditer(r"(?i)\b(?:on\s+)?(?P<y>20\d\d)-(?P<m>\d\d)-(?P<d>\d\d)\b", text):
        try:
            yield SaidDay(date(int(match["y"]), int(match["m"]), int(match["d"])), *match.span())
        except ValueError:
            continue
    for match in re.finditer(r"(?<![\d/.-])(?:on\s+)?(?P<a>\d{1,2})[/.](?P<b>\d{1,2})(?:[/.](?P<y>(?:20)?\d\d))?(?![\d/])", text):
        first, second, year = int(match["a"]), int(match["b"]), int(match["y"]) % 100 + 2000 if match["y"] else None
        if not match["y"] and "/" not in match.group(0):
            continue                                                    # "at 9.30" is an hour
        ways = [found for number, month in dict.fromkeys(((first, second), (second, first))) if 1 <= month <= 12 and (found := _coming(month, number, today, year))]
        if ways:
            yield SaidDay(ways[0], *match.span(), doubt=f"Do you mean {_said(ways[0])} or {_said(ways[1])}?" if len(ways) > 1 else "", either=tuple(ways) if len(ways) > 1 else ())
    for pattern in (rf"(?i)\b(?:on\s+)?(?:the\s+)?(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m>{_MONTH})\b\.?(?:,?\s+(?P<y>20\d\d)\b)?", rf"(?i)\b(?:on\s+)?(?P<m>{_MONTH})\b\.?\s+(?:the\s+)?(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b(?!\s*(?::|am\b|pm\b|a\.m|p\.m))(?:,?\s+(?P<y>20\d\d)\b)?"):
        for match in re.finditer(pattern, text):
            if found := _coming(_MONTHS[match["m"].lower()], int(match["d"]), today, int(match["y"]) if match["y"] else None):
                yield SaidDay(found, *match.span())
    for match in re.finditer(r"(?i)\b(?:on\s+)?the\s+(?P<d>\d{1,2})(?:st|nd|rd|th)(?:\s+of\s+(?P<which>this|next|the|every|each)\s+month)?\b(?!\s+(?:of|floor|time|hour|minute|day|week|month|year|one|person|row|page|chapter|street|avenue)\b)", text):
        number, first = int(match["d"]), today.replace(day=1)
        for ahead in range(1 if (match["which"] or "").lower() == "next" else 0, 14):
            month = add_months(first, ahead)
            try:
                found = month.replace(day=number)
            except ValueError:
                continue
            if found > today:
                yield SaidDay(found, *match.span())
                break
    for match in re.finditer(r"(?i)\b(?:(?:at|by|on)\s+)?the\s+(?P<edge>end|last\s+day|start|beginning|first\s+day)\s+of\s+(?P<which>the|this|next)\s+(?P<unit>week|month|year)\b", text):
        ahead, first = int(match["which"].lower() == "next"), "end" not in match["edge"].lower() and "last" not in match["edge"].lower()
        unit = match["unit"].lower()
        begins = {"week": today - timedelta(days=today.weekday()) + timedelta(days=7 * ahead), "month": add_months(today.replace(day=1), ahead), "year": date(today.year + ahead, 1, 1)}[unit]
        after = {"week": begins + timedelta(days=5), "month": add_months(begins, 1), "year": date(begins.year + 1, 1, 1)}[unit]             # a week's end: Friday
        found = begins if first else after - timedelta(days=1)
        if found < today:
            found = {"week": found + timedelta(days=7), "month": add_months(begins, 1), "year": date(begins.year + 1, 1, 1)}[unit]
        yield SaidDay(found, *match.span())
    # "On the first Monday of March", "the last Friday of the month", "the last day of February".
    for match in re.finditer(rf"(?i)\b(?:on\s+)?the\s+(?P<which>first|second|third|fourth|last|[1-4](?:st|nd|rd|th))\s+(?P<w>{'|'.join(_WEEKDAYS)}|day)\s+(?:of|in)\s+(?:(?P<m>{_MONTH})\b\.?(?:\s+(?P<y>20\d\d))?|(?P<rel>the|this|next)\s+month\b)", text):
        which = {"first": 1, "second": 2, "third": 3, "fourth": 4, "last": -1}.get(match["which"].lower()) or int(match["which"][0])
        first = add_months(today.replace(day=1), int((match["rel"] or "").lower() == "next")) if match["rel"] else date(int(match["y"] or today.year), _MONTHS[match["m"].lower()], 1)
        for step in range(3):
            month = add_months(first, step if match["rel"] else 12 * step)
            if match["w"].lower() == "day":
                found = month if which == 1 else add_months(month, 1) - timedelta(days=1) if which == -1 else month + timedelta(days=which - 1)
            else:
                found = nth(month.year, month.month, _WEEKDAYS.index(match["w"].lower()), which)
            if found >= today or match["y"]:
                yield SaidDay(found, *match.span())
                break
    for match in re.finditer(r"(?i)\bnext\s+(?P<unit>week|month|year)\b", text):
        unit = match["unit"].lower()
        yield SaidDay({"week": today - timedelta(days=today.weekday()) + timedelta(days=7), "month": add_months(today.replace(day=1), 1), "year": date(today.year + 1, 1, 1)}[unit], *match.span())
    for match in re.finditer(r"(?i)\b(?:(?:at|on|over)\s+)?(?:the|this|(?P<next>next))\s+weekend\b", text):
        saturday = today + timedelta(days=(5 - today.weekday()) % 7 or 7) if today.weekday() != 6 else today + timedelta(days=6)
        yield SaidDay(saturday + timedelta(days=7 * bool(match["next"] and today.weekday() < 5)), *match.span())
    for match in re.finditer(rf"(?i)\b(?:(?:on|this|next|coming)\s+)*(?P<w>{'|'.join(_WEEKDAYS)})\b(?:\s+{_PART})?", text):
        ahead = (_WEEKDAYS.index(match["w"].lower()) - today.weekday()) % 7
        yield SaidDay(today + timedelta(days=ahead), *match.span(), hour=HOURS.get((match["part"] or "").lower()), part=(match["part"] or "").lower())
    for match in re.finditer(rf"(?i)\b(?P<w>the\s+day\s+after\s+tomorrow|tomorrow|today|tonight|this\s+(?=morning|afternoon|evening))(?:\s+{_PART}|(?<=\s){_PART.replace('part', 'part2')})?\b", text):
        word, part = " ".join(match["w"].lower().split()), (match["part"] or match["part2"] or "").lower()
        ahead = 2 if "after" in word else 1 if word == "tomorrow" else 0
        part = "tonight" if word == "tonight" else part
        yield SaidDay(today + timedelta(days=ahead), *match.span(), hour=HOURS.get(part), part=part)
    for match in re.finditer(rf"(?i)\b(?:on\s+|at\s+|for\s+)?(?P<f>{feast_pattern()})(?!\w)", text):
        said = re.sub(r"(?i)^this\s+", "", match["f"])
        if found := parse_date(said, today) or day_named(said, today):
            yield SaidDay(found, *match.span(), hour=20 if re.search(r"(?i)\beve\b", said) else None)
    for match in re.finditer(r"(?i)\bin\s+(?P<m>january|february|march|april|may|june|july|august|september|october|november|december)\b(?!\s+\d{1,2}\b)(?:\s+(?P<y>20\d\d))?", text):
        if found := _coming(_MONTHS[match["m"].lower()], 1, today, int(match["y"]) if match["y"] else None):
            yield SaidDay(found, *match.span())
    for match in re.finditer(r"(?i)\b(?:in\s+the\s+(?P<part>morning|afternoon|evening)|at\s+(?P<part2>night|lunchtime|lunch))\b", text):
        part = (match["part"] or match["part2"]).lower()
        yield SaidDay(today + timedelta(days=HOURS[part] <= now.hour), *match.span(), hour=HOURS[part], part=part, implied=True)


_BEFORE = re.compile(rf"(?i)\b(?:on\s+)?(?:(?P<n>{_COUNT})\s+(?P<unit>day|week|fortnight|month|night|evening|morning)s?\s+(?P<way>before|after)|the\s+(?P<part>morning|afternoon|evening|night)\s+of)\s+(?:the\s+)?$")
_PART_AFTER = re.compile(rf"(?i)^\s+(?:in\s+the\s+|at\s+)?{_PART}\b")


def _said(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def days_in(text: str, now: datetime) -> list[SaidDay]:
    """The days a text names, in the order they stand in it; where two readings overlap the longer one is kept."""
    found: list[SaidDay] = []
    for item in sorted(_parts(text, now), key=lambda item: (item.start - item.end, item.start)):
        if not any(item.start < other.end and other.start < item.end for other in found):
            found.append(item)
    whole = []
    for item in sorted(found, key=lambda item: item.start):
        day, start, end, hour, part = item.day, item.start, item.end, item.hour, item.part
        if before := _BEFORE.search(text[:start]):                      # "a week before Christmas", "the night before the 3rd of March"
            start = before.start()
            if before["part"]:
                hour, part = HOURS[before["part"].lower()], before["part"].lower()
            else:
                count, unit = _count(before["n"]) * (-1 if before["way"].lower() == "before" else 1), before["unit"].lower()
                day = add_months(day, count) if unit == "month" else day + timedelta(days=count * {"week": 7, "fortnight": 14}.get(unit, 1))
                hour, part = HOURS.get(unit, item.hour if unit == "day" and not before["way"].lower() == "before" else None), unit if unit in HOURS else ""
        if not part and (after := _PART_AFTER.match(text[end:])):       # "3 March in the evening"
            end, part = end + after.end(), after["part"].lower()
            hour = HOURS[part]
        whole.append(replace(item, day=day, start=start, end=end, hour=hour, part=part))
    kept: list[SaidDay] = []
    for item in whole:
        if kept and item.start < kept[-1].end:                          # "in the evening" already taken with its day
            continue
        kept.append(item)
    return kept
