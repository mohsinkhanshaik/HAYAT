"""Exact answers a model gets wrong: dates from this computer's clock, letters counted in a word.

"What date will it be 45 days from today?" was sent to web search because it
mentions today, and came back as snippets about a "Days From Today
Calculator". A date is arithmetic on the local calendar: exact, instant and
offline. Only whole questions of these shapes are answered; anything else
returns None and goes through the normal path.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

_UNITS = {"day": 1, "days": 1, "week": 7, "weeks": 7, "fortnight": 14, "fortnights": 14}
_NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                 "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
                 "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90, "hundred": 100}
_AMOUNT = r"(?P<n>\d{1,5}|" + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True)) + r")\s+(?P<unit>days?|weeks?|fortnights?)"
_LEAD = r"(?i)^\s*(?:hey\s+|so\s+|and\s+|ok(?:ay)?\s+|please\s+|hayat[,\s]+)*"

_FORWARD = re.compile(
    _LEAD + r"(?:what(?:'s|’s| is)?\s+(?:the\s+)?(?:date|day(?:\s+of\s+the\s+week)?|weekday)\s+(?:will\s+it\s+be\s+|is\s+it\s+|is\s+)?)?(?:in\s+)?"
    + _AMOUNT + r"\s+(?:from\s+(?:today|now)|after\s+today|later|from\s+now)?\s*(?:,?\s*what(?:'s|’s| is)\s+the\s+date)?[?.!]*\s*$")
_FORWARD_2 = re.compile(
    _LEAD + r"what\s+(?:date|day(?:\s+of\s+the\s+week)?|weekday)\s+(?:will\s+it\s+be|is\s+it|is)\s+(?:in\s+)?" + _AMOUNT
    + r"(?:\s+(?:from\s+(?:today|now)|after\s+today|later))?[?.!]*\s*$")
_BACKWARD = re.compile(
    _LEAD + r"what\s+(?:date|day(?:\s+of\s+the\s+week)?|weekday)\s+(?:was\s+it|was)\s+" + _AMOUNT + r"\s+ago[?.!]*\s*$")
_WEEKDAY = re.compile(
    _LEAD + r"(?:what|which)\s+(?:day\s+(?:of\s+the\s+week\s+)?|weekday\s+)(?:was|is|will\s+be|will|falls\s+on|fell\s+on|did|does)\s+"
    r"(?P<when>.+?)"
    r"(?:\s+(?:fall\s+on|be|on))?[?.!]*\s*$")
_UNTIL = re.compile(
    _LEAD + r"how\s+many\s+days\s+(?:are\s+there\s+|is\s+it\s+|left\s+)?(?:until|till|til|to|before)\s+(?P<when>.+?)[?.!]*\s*$")

_BETWEEN = re.compile(
    _LEAD + r"(?:how\s+many\s+|(?:what(?:'s|’s|\s+is)\s+)?the\s+number\s+of\s+|number\s+of\s+|count\s+(?:the\s+)?)?"
    r"(?P<span>days|weeks)\s+(?:are\s+there\s+|is\s+it\s+|passed\s+|have\s+passed\s+)?(?:from|between)\s+"
    r"(?P<start>.+?)\s+(?:to|and|until|till)\s+(?P<end>.+?)[?.!]*\s*$")
_SINCE = re.compile(
    _LEAD + r"how\s+(?:many\s+days|long)\s+(?:has\s+it\s+been\s+|is\s+it\s+|have\s+passed\s+|ago\s+was\s+)?(?:since|after)\s+"
    r"(?P<when>.+?)[?.!]*\s*$")

_FORMATS = ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%B %d", "%d %B", "%b %d", "%d %b")


def _count(raw: str) -> int:
    return int(raw) if raw.isdigit() else _NUMBER_WORDS[raw.lower()]


def parse_date(text: str, today: date) -> date | None:
    value = re.sub(r"(?i)\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", " ".join(str(text).replace(",", " ").split()))
    value = re.sub(r"(?i)^(?:the\s+|on\s+)", "", value).strip(" .?!")
    relative_year = re.search(r"(?i)\s+(this|next|last)\s+year$", value)
    if relative_year:
        year = today.year + {"this": 0, "next": 1, "last": -1}[relative_year[1].lower()]
        value = value[:relative_year.start()] + f" {year}"
    if value.lower() in {"today", "now"}:
        return today
    if value.lower() == "tomorrow":
        return today + timedelta(days=1)
    if value.lower() == "yesterday":
        return today - timedelta(days=1)
    # Holidays on a fixed date: this year's, or next year's once this year's has passed ("next christmas" too).
    holiday = re.fullmatch(r"(?i)(?:(this|next)\s+)?(christmas(?:\s+day)?|new\s+year(?:'s|’s)?(?:\s+day)?|halloween|"
                           r"valentine(?:'s|’s)?(?:\s+day)?|christmas\s+eve|new\s+year(?:'s|’s)?\s+eve)(?:\s+(\d{4}))?", value)
    if holiday:
        name = holiday.group(2).lower()
        month, day = ((12, 24) if "eve" in name and "christmas" in name else (12, 31) if "eve" in name else (12, 25) if "christmas" in name
                      else (1, 1) if "new" in name else (10, 31) if "halloween" in name else (2, 14))
        year = int(holiday.group(3)) if holiday.group(3) else today.year
        found = date(year, month, day)
        if not holiday.group(3) and (found < today or (holiday.group(1) or "").lower() == "next" and found <= today):
            found = date(year + 1, month, day)
        return found
    for pattern in _FORMATS:
        # A date without a year is this year's; parsed with the year attached
        # so 29 February works and nothing is ambiguous.
        source, form = (value, pattern) if "%Y" in pattern else (f"{value} {today.year}", f"{pattern} %Y")
        try:
            return datetime.strptime(source, form).date()
        except ValueError:
            continue
    return None


def _long(day: date) -> str:
    return f"{day:%A}, {day.day} {day:%B %Y}"


def date_answer(text: str, today: date | None = None) -> str | None:
    """A plain answer to a date question, or None when the text is not one."""
    today = today or date.today()
    value = " ".join(str(text or "").split())
    if not value or len(value) > 160:
        return None
    for pattern, sign in ((_FORWARD_2, 1), (_FORWARD, 1), (_BACKWARD, -1)):
        match = pattern.match(value)
        if match and match.group("n"):
            days = _count(match.group("n")) * _UNITS[match.group("unit").lower()]
            target = today + timedelta(days=sign * days)
            span = f"{days} day{'s' if days != 1 else ''}"
            when = "from today" if sign > 0 else "ago"
            return f"{span} {when} is {_long(target)}.\nWorked out from this computer's calendar (today is {_long(today)})."
    match = _BETWEEN.match(value)
    if match:
        start, end = parse_date(match.group("start"), today), parse_date(match.group("end"), today)
        if start is not None and end is not None:
            gap = abs((end - start).days)
            first, last = sorted((start, end))
            if match.group("span").lower() == "weeks":
                weeks, days = divmod(gap, 7)
                return (f"{weeks} week{'s' if weeks != 1 else ''}" + (f" and {days} day{'s' if days != 1 else ''}" if days else "")
                        + f" from {_long(first)} to {_long(last)} ({gap} days).\nWorked out from the calendar.")
            # "How many days from A to B" is read two ways; give the difference and say the other.
            return (f"{gap} day{'s' if gap != 1 else ''} from {_long(first)} to {_long(last)} "
                    f"({gap + 1} if both of those days are counted).\nWorked out from the calendar.")
    match = _SINCE.match(value)
    if match:
        day = parse_date(match.group("when"), today)
        if day is not None and day <= today:
            gap = (today - day).days
            return (f"{gap} day{'s' if gap != 1 else ''} since {_long(day)}.\n"
                    f"Worked out from this computer's calendar (today is {_long(today)}).")
    match = _WEEKDAY.match(value)
    if match:
        day = parse_date(match.group("when"), today)
        if day is not None:
            tense = "was" if day < today else "is" if day == today else "will be"
            return f"{day.day} {day:%B %Y} {tense} a {day:%A}.\nWorked out from the calendar."
    match = _UNTIL.match(value)
    if match:
        day = parse_date(match.group("when"), today)
        if day is not None:
            if day < today and not re.search(r"(?i)\d{4}|\b(?:this|next|last)\s+year\b", match.group("when")):
                day = day.replace(year=today.year + 1)
            gap = (day - today).days
            if gap >= 0:
                return (f"{gap} day{'s' if gap != 1 else ''} until {_long(day)}.\n"
                        f"Worked out from this computer's calendar (today is {_long(today)}).")
    return None


_COUNT_ASKED = re.compile(r"(?i)\bhow\s+(?:many\s+(?P<unit>days|weeks)|long)\b")
_PAST = re.compile(r"(?i)\b(?:ago|since)\b")
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
          r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
#: A date written out in a sentence: "3 March 2027", "the 3rd of March", "March 3, 2027", "2027-03-03".
_DATE_IN_TEXT = re.compile(
    rf"(?i)\b(?:\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}\.?(?:,?\s+\d{{4}})?|{_MONTH}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?"
    rf"(?:,?\s+\d{{4}})?|\d{{4}}-\d{{1,2}}-\d{{1,2}})\b")
#: What the count is about: something of his ("my exam", "my brother's birthday") or of someone named ("Esra's birthday").
_THING = re.compile(
    r"\b(?i:my|our)\s+(?:(?i:next|upcoming|coming)\s+)?(?P<thing>[A-Za-z]{3,20})(?:['’]s\s+(?P<of>[A-Za-z]{3,20}))?"
    r"|(?<![\w'’])(?P<name>[A-Z][a-z]{1,20})['’]s\s+(?P<named>[a-z]{3,20})")


def _found_date(raw: str, today: date) -> date | None:
    cleaned = re.sub(r"(?i)\bsept\b", "Sep", re.sub(r"(?i)\s+of\s+", " ", raw).replace(".", ""))
    return parse_date(cleaned, today)


def _nearest(day: date, other: date, past: bool) -> date:
    """A date said without a year: its next one from `other` (or, asked "since"/"ago", its last one)."""
    candidates = []
    for year in (other.year - 1, other.year, other.year + 1):
        try:
            candidates.append(day.replace(year=year))
        except ValueError:                      # 29 February in a year without one
            continue
    if past:
        earlier = [candidate for candidate in candidates if candidate <= other]
        return max(earlier) if earlier else day
    later = [candidate for candidate in candidates if candidate >= other]
    return min(later) if later else day


def recalled_date_note(question: str, statements: list[str], today: date | None = None) -> str | None:
    """The exact day count for "how many days before my exam is 1 March 2027?" when the exam's date was said before.

    M17 (red-team audit, 2026-11-22): the exam's date, said in another conversation, was found, and the brain counted
    9 days for 2. Only a count asked about something of the owner's ("my exam") or of someone named ("Esra's
    birthday") whose date a statement gives; the newest such statement wins, and questions are not statements. A
    date in the question is the other end; without one, today is. None when anything is missing, or when the question
    has two dates of its own (date_answer counts those).
    """
    today = today or date.today()
    value = " ".join(str(question or "").split())
    asked, reference = _COUNT_ASKED.search(value), _THING.search(value)
    if not value or len(value) > 200 or not asked or not reference:
        return None
    from app.memory.database import word_stem

    if reference.group("name"):
        keys = [reference.group("name"), reference.group("named")]
        label = f"{reference.group('name')}'s {reference.group('named').lower()}"
    else:
        keys = [reference.group("thing")] + ([reference.group("of")] if reference.group("of") else [])
        label = "his " + reference.group("thing").lower() + (
            f"'s {reference.group('of').lower()}" if reference.group("of") else "")
    patterns = [re.compile(rf"(?i)(?<!\w){re.escape(word_stem(key))}") for key in keys]
    event = said = None
    yearless = False
    for line in statements:
        text = " ".join(str(line or "").split())
        if not text or text.endswith("?") or not all(pattern.search(text) for pattern in patterns):
            continue
        found = [(match.group(0), _found_date(match.group(0), today)) for match in _DATE_IN_TEXT.finditer(text)]
        days = {day for _, day in found if day}
        if len(days) == 1:
            event, said = days.pop(), text
            yearless = not any(re.search(r"\d{4}", raw) for raw, day in found if day)
    if event is None:
        return None
    in_question = {day for day in (_found_date(match.group(0), today) for match in _DATE_IN_TEXT.finditer(value)) if day}
    if len(in_question) > 1:
        return None
    asked_date = next(iter(in_question), None)
    other = asked_date or today
    if yearless:
        event = _nearest(event, other, bool(_PAST.search(value)))
    gap = (event - other).days
    count = abs(gap)
    if (asked.group("unit") or "").lower() == "weeks":
        weeks, rest = divmod(count, 7)
        span = (f"{weeks} week{'s' if weeks != 1 else ''}" + (f" and {rest} day{'s' if rest != 1 else ''}" if rest else "")
                + f" ({count} day{'s' if count != 1 else ''})")
    else:
        span = f"{count} day{'s' if count != 1 else ''}"
    relation = "the same day as" if gap == 0 else f"{span} {'before' if gap > 0 else 'after'}"
    start = _long(other) if asked_date else f"today, {_long(today)},"
    # In figures, as here: "It's two days before your exam" was right, and read as no number at all by a check that
    # looks for one (red-team audit M17, M17h, live 2026-11-29).
    say = (f"Give this count in figures, as it is written here ({span}); do not work it out again." if gap else
           "Say it is the same day; do not work it out again.")
    return (f"Worked out exactly from the calendar: {start} is {relation} {_long(event)}, the date he gave for {label} "
            f"(“{said}”). {say}")


def _add_months(day: date, months: int) -> date:
    """The same day `months` calendar months later, on the month's last day when it has no such day."""
    import calendar

    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _calendar_span(start: date, end: date) -> str:
    """How long from `start` to a later `end` reads on a calendar: "3 months and 3 days", "2 years and 1 month"."""
    months = (end.year - start.year) * 12 + end.month - start.month
    if end.day < start.day:
        months -= 1
    rest = (end - _add_months(start, months)).days
    years, months = divmod(max(0, months), 12)
    if not years and not months:
        weeks, rest = divmod(rest, 7)
        parts = [(weeks, "week"), (rest, "day")]
    else:
        parts = [(years, "year"), (months, "month"), (rest, "day")]
    named = [f"{count} {unit}{'s' if count != 1 else ''}" for count, unit in parts if count]
    return " and ".join(named) if len(named) <= 2 else ", ".join(named[:-1]) + " and " + named[-1]


def stated_date_note(text: str, today: date | None = None) -> str | None:
    """How far a date the owner states is from today, counted on the calendar, as a note for the brain, or None.

    Told "My exam is on 3 March 2027.", the brain answered "That's about four months away" on 29 November 2026: it was
    94 days (red-team audit M17, live rerun 2026-11-29). A distance he did not ask for is the same arithmetic as one he
    did, so it is not left to estimation. Questions are left to recalled_date_note and the date answers.
    """
    today = today or date.today()
    value = " ".join(str(text or "").split())
    if not value or len(value) > 300 or value.endswith("?") or _COUNT_ASKED.search(value):
        return None
    found = [(match.group(0), _found_date(match.group(0), today)) for match in _DATE_IN_TEXT.finditer(value)]
    days = {day for _, day in found if day}
    if len(days) != 1:
        return None
    event = days.pop()
    if not any(re.search(r"\d{4}", raw) for raw, day in found if day):
        event = _nearest(event, today, bool(_PAST.search(value)))
    gap = (event - today).days
    if gap == 0:
        return f"Counted on the calendar: {_long(event)} is today. If you say when it is, say today."
    span = _calendar_span(*sorted((today, event)))
    where = f"from today ({_long(today)})" if gap > 0 else f"before today ({_long(today)})"
    mention = "how far away it is" if gap > 0 else "how long ago it was"
    return (f"Counted on the calendar: {_long(event)} is {abs(gap):,} day{'s' if abs(gap) != 1 else ''} {where}, "
            f"which is {span}. If you mention {mention}, use this; do not estimate it.")


_LETTERS_IN = re.compile(
    r"(?i)^\s*how\s+many\s+(?P<what>letters|characters|vowels|consonants)\s+(?:are\s+)?(?:there\s+)?in\s+"
    r"(?:the\s+word\s+|the\s+name\s+)?[\"'“‘]?(?P<word>[a-z][a-z'-]{0,40})[\"'”’]?[?.!]*\s*$")
_LETTER_TIMES = re.compile(
    r"(?i)^\s*how\s+many\s+(?:times\s+does\s+(?:the\s+)?(?:letter\s+)?[\"'“‘]?(?P<a>[a-z])[\"'”’]?\s+(?:appear|occur|show\s+up)|"
    r"[\"'“‘]?(?P<b>[a-z])[\"'”’]?(?:'?s)?(?:\s+are)?(?:\s+there)?)\s+in\s+(?:the\s+word\s+)?[\"'“‘]?(?P<word>[a-z][a-z'-]{0,40})"
    r"[\"'”’]?[?.!]*\s*$")


_COUNT_THE = re.compile(
    r"(?i)^\s*count\s+(?:the\s+)?(?:letter\s+)?[\"'“‘]?(?P<a>[a-z])[\"'”’]?(?:'?s)?\s+in\s+(?:the\s+word\s+)?"
    r"[\"'“‘]?(?P<word>[a-z][a-z'-]{0,40})[\"'”’]?[?.!]*\s*$")
_NTH = re.compile(
    r"(?i)^\s*(?:what(?:'s|’s|\s+is)\s+)?the\s+(?P<n>\d{1,2})(?:st|nd|rd|th)?\s+letter\s+(?:of|in)\s+(?:the\s+word\s+)?"
    r"[\"'“‘]?(?P<word>[a-z][a-z'-]{0,40})[\"'”’]?[?.!]*\s*$|"
    r"^\s*(?:what(?:'s|’s|\s+is)\s+)?the\s+(?P<which>first|last|second|third)\s+letter\s+(?:of|in)\s+(?:the\s+word\s+)?"
    r"[\"'“‘]?(?P<word2>[a-z][a-z'-]{0,40})[\"'”’]?[?.!]*\s*$")
_BACKWARDS = re.compile(
    r"(?i)^\s*(?:(?:please\s+)?(?:spell|write|say|type|print)\s+(?:out\s+)?(?:the\s+word\s+)?)?[\"'“‘]?(?P<word>[a-z][a-z'-]{0,40})"
    r"[\"'”’]?\s+(?:spelled\s+|written\s+)?(?:backwards?|in\s+reverse)(?:,?\s+letter\s+by\s+letter)?[?.!]*\s*$|"
    r"^\s*reverse\s+(?:the\s+(?:word|letters\s+(?:of|in))\s+)?[\"'“‘]?(?P<word2>[a-z][a-z'-]{0,40})[\"'”’]?[?.!]*\s*$")


def _ordinal(number: int) -> str:
    suffix = "th" if 10 <= number % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def letter_count_answer(text: str) -> str | None:
    """Counting letters in a word, done exactly ("strawberry" has three r's); a letter's place; a word backwards."""
    value = " ".join(str(text or "").split())
    match = _COUNT_THE.match(value)
    if match:
        letter, word = match.group("a").lower(), match.group("word").strip("'-")
        count = word.lower().count(letter)
        return (f"The letter “{letter}” appears {count} time{'s' if count != 1 else ''} in “{word}”: "
                + "-".join(word) + ".")
    match = _NTH.match(value)
    if match:
        word = (match.group("word") or match.group("word2")).strip("'-")
        which = (match.group("which") or "").lower()
        position = {"first": 1, "second": 2, "third": 3}.get(which) or (len(word) if which == "last" else int(match.group("n") or 0))
        if 1 <= position <= len(word):
            return f"The {which or _ordinal(position)} letter of “{word}” is “{word[position - 1]}”: " + "-".join(word) + "."
        return f"“{word}” has only {len(word)} letters."
    match = _BACKWARDS.match(value)
    if match:
        word = (match.group("word") or match.group("word2")).strip("'-")
        return f"“{word}” backwards is “{word[::-1]}”: " + "-".join(word[::-1]) + "."
    match = _LETTER_TIMES.match(value)
    if match:
        letter, word = (match.group("a") or match.group("b")).lower(), match.group("word").strip("'-")
        count = word.lower().count(letter)
        return (f"The letter “{letter}” appears {count} time{'s' if count != 1 else ''} in “{word}”: "
                + "-".join(word) + ".")
    match = _LETTERS_IN.match(value)
    if match:
        word, what = match.group("word").strip("'-"), match.group("what").lower()
        letters = [char for char in word.lower() if char.isalpha()]
        vowels = [char for char in letters if char in "aeiou"]
        count = {"letters": len(letters), "characters": len(word), "vowels": len(vowels),
                 "consonants": len(letters) - len(vowels)}[what]
        return f"“{word}” has {count} {what if count != 1 else what[:-1]}: " + "-".join(word) + "."
    return None
