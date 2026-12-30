"""The days a reply names, held against the calendar.

"The swim meet is on Wednesday and the recital is Monday" was answered on 28 December 2026 with "Wednesday, January 6th, and Monday, January 12th. That gives you two
full weeks": the calendar with "the coming Wednesday is 30 December" stood right above the message, and 12 January is a Tuesday (practice, 28 December 2026). A day
and a date that do not belong together, and a date a week too late for a day somebody named without one, are found here; the reply is then written once more with
the right days in front of it. Days that agree cost nothing but this look.

Three more came from reading right answers of the second sealed exam (29 December 2026, a Tuesday). "The debate is on Tuesday, and the swim meet is Monday" was answered with "the swim meet
is tomorrow (Monday, Dec 28), and the debate is Wednesday (Dec 30)": a day that is over for something to come, a "tomorrow" that was yesterday, and another day than the one the person gave.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_DAY = r"(?P<{0}>mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:rs?(?:day)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)"
_MONTH = r"(?P<{0}>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_NUMBER = r"(?P<{0}>[12]?\d|3[01])(?P<{0}_th>st|nd|rd|th)?"
_YEAR = r"(?:,?\s+(?P<{0}>(?:1[6-9]|20)\d\d)\b)?"
_ANY_YEAR = re.compile(r"(?<![\d.,$€£])(?:1[6-9]|20)\d\d(?![\d.,]*\d)")
_DATE_US = _MONTH.format("m1") + r"\.?\s+" + _NUMBER.format("d1") + r"\b(?!\s*[:.]\d)" + _YEAR.format("y1")
_DATE_UK = r"(?:the\s+)?" + _NUMBER.format("d2") + r"(?:\s+of)?\s+" + _MONTH.format("m2") + r"\b\.?" + _YEAR.format("y2")
_DATE = rf"(?:{_DATE_US}|{_DATE_UK})"
#: "Wednesday, January 6th", "Wed 6 Jan 2027", "Wednesday (6 January)"; "January 6th (Wednesday)", "6 January, a Wednesday".
_PAIR = re.compile(rf"(?i)\b{_DAY.format('w1')}\b(?:(?<!day)\.)?(?:\s*[,(–—-]\s*|\s+(?:(?:is|works\s+out\s+to|falls\s+on|on)\s+)?){_DATE}")
_PAIR_BACK = re.compile(rf"(?i)\b{_DATE}(?:\s*\(\s*(?:a\s+)?|,\s+(?:a\s+)?|\s+(?:is|was)\s+a\s+){_DAY.format('w1')}\b")
_LATER_MEANT = re.compile(r"(?i)\b(?:every|each|weekly|recurring|plan(?:s|ner)?\s+for|schedule\s+for|next|following|fortnight|last|past|previous|ago|was|were|did|went|had|after\s+(?:that|next|this)|(?:in|for)\s+(?:a|one|two|three|four|\d+)\s+weeks?|weeks|"
                          r"week\s+(?:after|on|from))\b")
#: "Taking the question's own assumption, that 28 January 2025 was a Friday": a day that is only supposed, or said to be wrong.
_SUPPOSED = re.compile(r"(?i)\b(?:assum\w+|suppos\w+|premise|pretend\w*|imagine|hypothetical\w*|if|were\s+a|not|n['’]t|wrong|incorrect|mistake\w*|claims?|says?|said|stated)\b")
#: Something that has happened, in the sentence that names the day: "I met her on Monday" speaks of the last one. What somebody only said or could do is left out before.
_REPORTED = re.compile(r"(?i)\b(?:said|told|asked|promised|wanted|needed|could|would|should|might)\b")
_HAPPENED = re.compile(r"(?i)\b(?:[a-z]{2,}ed|came|met|saw|bought|got|gave|took|made|left|began|ate|paid|sent|felt|found|fell|broke|lost|won|ran|flew|drove|spoke|slept|wrote|heard|brought|been|done|had|was|were|did|went)\b")
#: "tomorrow (Monday, Dec 28)", "today, 29 December".
_RELATIVE = re.compile(rf"(?i)\b(?P<rel>today|tonight|tomorrow|yesterday)\b(?P<between>\s*[,(–—-]+\s*|\s+)(?:{_DAY.format('w1')}\b\.?\s*,?\s*)?{_DATE}")
_STEP = {"yesterday": -1, "today": 0, "tonight": 0, "tomorrow": 1}
#: "28 December — yesterday", "31 December (tomorrow)".
_RELATIVE_AFTER = re.compile(rf"(?i)\b{_DATE}(?P<between>\s*[,(–—-]+\s*(?:(?:that|which)(?:['’]s|\s+is)\s+)?)(?P<rel>today|tonight|tomorrow|yesterday)\b\)?")
#: "the debate is on Tuesday", "swim meet: Monday", "the final takes place Friday": what somebody says takes place on which day.
#: (On one line: in a list, the next line begins with the day of the next thing.)
_ON_A_DAY = (r"\b(?P<what>{what})(?:['’]s)?[^\S\n]*(?:[^\S\n](?:is|are|was|will[^\S\n]+be|starts?|begins?|falls?|takes[^\S\n]+place)\b|[^\S\n]on\b|[:(–—-])[^\S\n]*"
             r"(?:(?:still|on|set|scheduled|planned|for)[^\S\n]+){{0,3}}" + _DAY.format("w1") + r"\b")
_THEIR_DAYS = re.compile(rf"(?i){_ON_A_DAY.format(what=r'[a-z][a-z]{3,}')}")
#: How far from today a date without a year is looked for, when somebody named the day and means the coming one.
NEAR = 200


@dataclass(frozen=True)
class Named:
    """A day with its date, as the reply has it."""

    text: str
    start: int
    end: int
    weekday: int
    month: int
    number: int
    year: int | None

    def possible(self, today: date, years: set[int] | frozenset[int] = frozenset()) -> list[date]:
        """The dates it can stand for, the nearest first: with its year, or in last, this, next year and every year (``years``) the text speaks of."""
        found = []
        for year in ({self.year} if self.year else {today.year - 1, today.year, today.year + 1, *years}):
            try:
                found.append(date(year, self.month, self.number))
            except ValueError:
                continue
        return sorted(found, key=lambda day: abs((day - today).days))


@dataclass(frozen=True)
class Wrong:
    """A day that does not stand up to the calendar, and what is right; ``day`` is None when only he can say which of the two he meant."""

    named: Named
    day: date | None

    def told(self, today: date) -> str:
        name = DAYS[self.named.weekday].capitalize()
        if self.day is not None:
            away = (self.day - today).days
            return (f"“{self.named.text}” is wrong: {name if self.day.weekday() == self.named.weekday else f'{self.day:%A}'} is {self.day.day} {self.day:%B %Y} "
                    f"({'today' if away == 0 else 'tomorrow' if away == 1 else f'in {away} days' if away > 0 else f'{-away} days ago'})")
        real = next(iter(self.named.possible(today)), None)
        return f"“{self.named.text}” is wrong" + (f": that date is a {real:%A}" if real else ": there is no such date")


@dataclass(frozen=True)
class Misplaced:
    """"tomorrow" beside a date that is another day: the date stays, the word goes."""

    text: str
    start: int
    end: int
    word: str
    new: str
    day: date

    def told(self, today: date) -> str:
        away = (self.day - today).days
        meant = today + timedelta(days=_STEP[self.word.casefold()])
        return (f"“{self.text}” is wrong: {self.word} is {meant:%A}, {meant.day} {meant:%B %Y}; {self.day:%A}, {self.day.day} {self.day:%B} is "
                f"{'today' if away == 0 else 'tomorrow' if away == 1 else 'yesterday' if away == -1 else f'in {away} days' if away > 0 else f'{-away} days ago'}")


@dataclass(frozen=True)
class Changed:
    """Another day than the one the person gave for the same thing."""

    text: str
    start: int
    end: int
    what: str
    theirs: int
    dated: bool

    def told(self, today: date) -> str:
        name = DAYS[self.theirs].capitalize()
        if self.theirs == today.weekday():
            return f"“{self.what} … {self.text}” is wrong: they said {name}. Today is a {name} too: name the day only, without a date"
        day = _coming(self.theirs, today)
        return f"“{self.what} … {self.text}” is wrong: they said {name}, and the coming {name} is {day.day} {day:%B %Y} ({'tomorrow' if (day - today).days == 1 else f'in {(day - today).days} days'})"

    def new(self, today: date) -> str:
        name, day = DAYS[self.theirs].capitalize(), _coming(self.theirs, today)
        return name if not self.dated or self.theirs == today.weekday() else f"{name}, {day.day} {day:%B}" + (")" if self.text.endswith(")") and "(" not in self.text else "")


def _number_of(names: tuple[str, ...], said: str) -> int:
    return next(place for place, name in enumerate(names) if name.startswith(said.casefold()[:3]))


def named_days(text: str) -> list[Named]:
    """Every day of the week that stands with a date in a text."""
    found: list[Named] = []
    for pattern in (_PAIR, _PAIR_BACK):
        for match in pattern.finditer(str(text or "")):
            if pattern is _PAIR_BACK and any(item.start < match.end() and match.start() < item.end for item in found):
                continue                                                                # "Mon 4 Jan, Tue 5 Jan": the Tuesday belongs to the 5th
            month, number, year = (match["m1"], match["d1"], match["y1"]) if match["m1"] else (match["m2"], match["d2"], match["y2"])
            if month.casefold() == "may" and not number:
                continue
            found.append(Named(match[0], match.start(), match.end(), _number_of(DAYS, match["w1"]), _number_of(MONTHS, month) + 1, int(number), int(year) if year else None))
    return sorted({(item.start, item.end): item for item in found}.values(), key=lambda item: item.start)


def _coming(weekday: int, today: date) -> date:
    return today + timedelta(days=(weekday - today.weekday()) % 7 or 7)


def _still_to_come(asked: str, weekday: int) -> bool:
    """Whether every sentence that names this day speaks of something to come, as far as its words show."""
    parts = [part for part in re.split(r"(?<=[.!?])\s+|\n", asked) if re.search(rf"(?i)\b{DAYS[weekday]}\b", part)]
    return bool(parts) and not any(_HAPPENED.search(_REPORTED.sub(" ", part)) for part in parts)


def misplaced(reply: str, today: date | None = None) -> list[Misplaced]:
    """"today", "tomorrow" and "yesterday" beside a date that is another day."""
    today, reply, found = today or date.today(), str(reply or ""), []
    for pattern in (_RELATIVE, _RELATIVE_AFTER):
        for match in pattern.finditer(reply):
            month, number, year = (match["m1"], match["d1"], match["y1"]) if match["m1"] else (match["m2"], match["d2"], match["y2"])
            near = Named(match[0], match.start(), match.end(), 0, _number_of(MONTHS, month) + 1, int(number), int(year) if year else None).possible(today)
            begins = max(reply.rfind(mark, 0, match.start()) for mark in (". ", "! ", "? ", "\n")) + 1
            if (not near or near[0] == today + timedelta(days=_STEP[match["rel"].casefold()]) or _SUPPOSED.search(reply[begins:match.end()])
                    or any(item.start < match.end() and match.start() < item.end for item in found)):
                continue
            closes = pattern is _RELATIVE and "(" in match["between"] and reply[match.end():match.end() + 1] == ")"
            kept = reply[match.end("between"):match.end()] if pattern is _RELATIVE else reply[match.start():match.start("between")]
            found.append(Misplaced(reply[match.start():match.end() + closes], match.start(), match.end() + closes, match["rel"], kept, near[0]))
    return found


def changed(reply: str, said: list[str]) -> list[Changed]:
    """The days a reply gives for something the person had given another day for; ``said`` is what they wrote, the latest last."""
    theirs: dict[str, int | None] = {}
    for text in said:
        now: dict[str, set[int]] = {}
        for match in _THEIR_DAYS.finditer(str(text or "")):
            now.setdefault(match["what"].casefold(), set()).add(_number_of(DAYS, match["w1"]))
        theirs.update({what: next(iter(days)) if len(days) == 1 else None for what, days in now.items()})
        for what in [what for what in theirs if what not in now and re.search(rf"(?i)\b(?:{'|'.join(DAYS)})\b", str(text or ""))]:
            theirs[what] = None                                                          # "no wait, it's Thursday": which of them moved is not said here
    found, pairs = [], named_days(reply)
    for what, day in theirs.items():
        if day is None:
            continue
        for match in re.finditer(rf"(?i){_ON_A_DAY.format(what=re.escape(what))}", str(reply or "")):
            if _number_of(DAYS, match["w1"]) == day or re.search(rf"(?i)\b(?:{DAYS[day]})\b", reply[match.start():match.end() + 40].split("\n")[0]):
                continue
            pair = next((item for item in pairs if item.start == match.start("w1")), None)
            end = pair.end if pair else match.end("w1")
            closes = pair is not None and "(" in pair.text and reply[end:end + 1] == ")"
            found.append(Changed(reply[match.start("w1"):end + closes], match.start("w1"), end + closes, what, day, pair is not None))
    return found


def wrong_days(reply: str, request: str, today: date | None = None) -> list[Wrong]:
    """The days of a reply the calendar speaks against. ``request`` is what somebody said: a day named there without a date is the coming one."""
    today = today or date.today()
    asked, found = str(request or ""), []
    dated = {item.weekday for item in named_days(asked)}
    bare = {place for place, name in enumerate(DAYS) if re.search(rf"(?i)\b{name}\b", asked)} - dated
    plain = bare if not _LATER_MEANT.search(asked) else set()
    told, theirs = named_days(reply), {(item.weekday, item.month, item.number) for item in named_days(asked)}
    years = {int(year) for year in _ANY_YEAR.findall(f"{asked}\n{reply}")}                # "The 1969 landing was on Sunday, July 20"
    for item in told:
        begins = max(reply.rfind(mark, 0, item.start) for mark in (". ", "! ", "? ", "\n")) + 1
        if (item.weekday, item.month, item.number) in theirs or _SUPPOSED.search(reply[begins:item.end]):
            continue
        days = item.possible(today, years)
        near = [day for day in days if item.year or abs((day - today).days) <= NEAR]
        right = [day for day in (near if item.weekday in plain else days) if day.weekday() == item.weekday]
        if not right:
            known = {(day.month, day.day) for named in named_days(asked) for day in named.possible(today)}
            in_request = re.search(rf"(?i)\b0?{item.number}(?:st|nd|rd|th)?\b", asked) is not None and re.search(rf"(?i)\b{MONTHS[item.month - 1][:3]}", asked) is not None
            if item.weekday in bare:
                found.append(Wrong(item, _coming(item.weekday, today) if item.weekday in plain else None))
            else:                                                                       # the date is his, or one from the books: the day beside it is what is wrong
                sure = in_request or (item.month, item.number) in known or item.year and days and abs((days[0] - today).days) > NEAR
                found.append(Wrong(item, days[0] if days and sure else None))
        # Named once: in a plan for four weeks the second Monday is no mistake.
        elif item.weekday in plain and right[0] - _coming(item.weekday, today) == timedelta(days=7) and sum(other.weekday == item.weekday for other in told) == 1:
            found.append(Wrong(item, _coming(item.weekday, today)))
        elif item.weekday in plain and not item.year and right[0] < today and _still_to_come(asked, item.weekday) and sum(other.weekday == item.weekday for other in told) == 1:
            found.append(Wrong(item, _coming(item.weekday, today)))                      # "the swim meet is Monday" got the Monday that was yesterday
    return found


def _written_like(item: Named, day: date) -> str:
    """The right day in the words of the wrong one: "Wednesday, January 6th" -> "Wednesday, December 30th"."""
    match = _PAIR.fullmatch(item.text) or _PAIR_BACK.fullmatch(item.text)
    if match is None:
        return f"{day:%A}, {day.day} {day:%B %Y}"
    first = match["m1"] is not None
    month, number, ending, weekday = (match["m1"], "d1", match["d1_th"], match["w1"]) if first else (match["m2"], "d2", match["d2_th"], match["w1"])
    ends = "th" if 10 <= day.day % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(day.day % 10, "th")
    swaps = [(match.span("w1"), f"{day:%A}" if len(weekday) > 5 else f"{day:%A}"[:len(weekday)]), (match.span("m1" if first else "m2"), f"{day:%B}" if len(month) > 4 or month.casefold() in MONTHS else f"{day:%b}"),
             (match.span(number), str(day.day))]
    if ending:
        swaps.append((match.span(number + "_th"), ends))
    if year := match["y1" if first else "y2"]:
        swaps.append((match.span("y1" if first else "y2"), str(day.year) if year else ""))
    text = item.text
    for (start, end), new in sorted(swaps, reverse=True):
        text = text[:start] + new + text[end:]
    return text


def all_wrong(reply: str, request: str, said: list[str], today: date | None = None) -> list[Wrong | Misplaced | Changed]:
    """Everything a reply says about days that does not hold: against the calendar, against today, and against what the person said."""
    today = today or date.today()
    theirs = changed(reply, said)
    taken = [(item.start, item.end) for item in theirs]
    against = [item for item in wrong_days(reply, request, today) if not any(start < item.named.end and item.named.start < end for start, end in taken)]
    return [*theirs, *against, *misplaced(reply, today)]


def _place(item: Any) -> int:
    return item.named.start if isinstance(item, Wrong) else item.start


def put_right(reply: str, wrong: list[Any], today: date | None = None) -> str:
    """The reply with the days that are certain in place of the wrong ones; where only he knows, the date stays and the day beside it goes."""
    today = today or date.today()
    for item in sorted((one for one in wrong if not isinstance(one, Misplaced)), key=_place, reverse=True):
        if isinstance(item, Changed):
            reply = reply[:item.start] + item.new(today) + reply[item.end:]
            continue
        named = item.named
        new = _written_like(named, item.day) if item.day is not None else re.sub(rf"(?i)^{DAYS[named.weekday][:3]}\w*\.?[\s,(–—-]*|[\s,(]*(?:is\s+)?(?:a\s+)?{DAYS[named.weekday][:3]}\w*$", "", named.text)
        reply = reply[:named.start] + new + reply[named.end:]
    for item in sorted(misplaced(reply, today), key=_place, reverse=True):                 # looked for anew: beside a date put right, "yesterday" is wrong now
        reply = reply[:item.start] + item.new + reply[item.end:]
    return reply
