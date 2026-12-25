"""An hour as people say it, written the way a clock shows it: "7 in the evening" becomes "7 pm", "half past seven" "7:30".

"Remind me tomorrow at 7 in the evening to call Ana" was set for seven in the morning, "remind me to call Ana tomorrow at 7 in the evening" for the same
evening, and "at half past seven" was not understood at all: what followed the hour was taken for the beginning of what to do (23 December 2026).
"""
from __future__ import annotations

import re

_HOURS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
_MINUTES = {"half": 30, "quarter": 15, "five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "twenty five": 25, "thirty": 30, "thirty five": 35, "forty": 40,
            "forty five": 45, "fifty": 50, "fifty five": 55, "oh five": 5}
_WORD = "|".join(_HOURS)
_PART = r"(?:in\s+the\s+(?P<part>morning|afternoon|evening|night)|(?P<night>at\s+night))"
#: What may follow an hour that is only a word or two bare numbers: "at seven to call Ana", not "at one of the shops".
_ENDS = (r"(?=\s*(?:$|[,.!?;]|\b(?:to|that|about|on|in|at|tomorrow|today|tonight|this|next|every|each|and|or|please|sharp|then|instead|for|until|till|daily|"
         r"thanks|thank|(?:mon|tues|wednes|thurs|fri|satur|sun)days?)\b))")
#: Half past seven, a quarter to 8, ten past nine.
_AROUND_THE_HOUR = re.compile(
    rf"(?i)(?P<lead>\b(?:at|by|around|about|for|until|till|from|and|@)\s+|^\W*)?(?:a\s+)?\b(?P<minutes>half|quarter|five|ten|twenty(?:[\s-]five)?|5|10|15|20|25)"
    rf"(?:\s+min(?:ute)?s?)?\s+(?P<side>past|after|to|till|before)\s+(?P<hour>{_WORD}|1[0-2]|[1-9])\b(?!\s*[:.]\d|\s+(?:min|sec|hour|day|week|people|times))"
    rf"(?:\s*o['’]?\s?clock)?(?:\s*(?P<ampm>[ap])\.?\s?m\b\.?)?(?:\s+{_PART})?")
_HALF_SEVEN = re.compile(rf"(?i)(?P<lead>\b(?:at|by|around|about|until|till)\s+|^\W*)half\s+(?P<hour>{_WORD}|1[0-2]|[1-9])\b(?:\s+{_PART})?{_ENDS}")
#: Six thirty, 7 30.
_HOUR_AND_MINUTES = re.compile(rf"(?i)\b(?P<lead>(?:at|by|around|until|till)\s+)(?P<hour>{_WORD}|1\d|2[0-3]|[1-9])\s+"
                               rf"(?P<minutes>oh\s+five|(?:twenty|thirty|forty|fifty)(?:[\s-]five)?|ten|fifteen|[0-5]\d)\b(?:\s*(?P<ampm>[ap])\.?\s?m\b\.?)?(?:\s+{_PART})?{_ENDS}")
#: 7 in the evening, seven o'clock, nine at night.
_ON_THE_HOUR = re.compile(
    rf"(?i)(?P<lead>\b(?:at|by|around|about|for|until|till|from|to|between|@)\s*|^\W*)"
    rf"(?P<hour>{_WORD}|\d{{1,2}})(?P<minute>[:.]\d\d)?\b(?P<clock>\s*o['’]?\s?clock\b)?(?:\s*(?P<ampm>[ap])\.?\s?m\b\.?)?(?:\s+{_PART})?")
#: "At 9 am and 9 in the evening": known for an hour by the one before it.
_AND_ANOTHER = re.compile(
    rf"(?i)(?P<lead>\b\d{{1,2}}(?::\d\d)?\s*[ap]m\s*(?:,\s*(?:and\s+)?|and\s+|&\s*|or\s+))(?P<hour>{_WORD}|\d{{1,2}})(?P<minute>[:.]\d\d)?\b"
    rf"(?P<clock>\s*o['’]?\s?clock\b)?(?P<ampm>(?!))?\s+{_PART}")
#: "By five", but not "one by one".
_JUST_A_WORD = re.compile(rf"(?i)(?P<lead>(?:\b(?:at|until|till|around|@)|(?<!one\s)(?<!two\s)(?<!three\s)(?<!four\s)(?<!six\s)\bby)\s+)(?P<hour>{_WORD})\b{_ENDS}")


def _number(word: str) -> int:
    return int(word) if word.isdigit() else _HOURS[word.lower()]


def _half(hour: int, part: str) -> str | None:
    """"am" or "pm" for an hour of one to twelve in that part of the day; None when they do not go together ("2 in the evening")."""
    if part == "morning":
        return "am" if hour < 12 else None
    if part == "afternoon":
        return "pm" if hour == 12 or hour < 7 else None
    if part == "evening":
        return "pm" if 4 <= hour < 12 else None
    return "am" if hour == 12 or hour < 6 else "pm"                    # night: eleven is before midnight, two after it


def _written(hour: int, minute: int, half: str) -> str:
    if half == "am" and hour == 12 and not minute:
        return "midnight"
    return f"{hour}{f':{minute:02}' if minute else ''}{f' {half}' if half else ''}"


def _part_of(match: re.Match) -> str:
    return "night" if match["night"] else (match["part"] or "").lower()


def _beside(match: re.Match) -> str:
    """Half past seven: 7:30."""
    minutes = re.sub(r"[\s-]+", " ", match["minutes"].lower())
    count, hour = int(minutes) if minutes.isdigit() else _MINUTES[minutes], _number(match["hour"])
    lead, before = match["lead"] or "", match["side"].lower() in {"to", "till", "before"}
    if minutes == "half" and before or not lead.strip() and minutes not in {"half", "quarter"} and match.group(0).strip() != match.string.strip():
        return match.group(0)
    if lead.strip().lower() in {"from", "for", "and", "about"} and before and minutes != "quarter":
        return match.group(0)                                           # "from 5 to 7" is two hours, "for ten to twelve people" a number
    part, half = _part_of(match), f"{match['ampm'].lower()}m" if match["ampm"] else ""
    if part and not half:
        if (half := _half(hour, part) or "") == "":
            return match.group(0)
    if before:
        half = {"am": "pm", "pm": "am"}.get(half, "") if hour == 12 and half else half
        hour, count = hour - 1 or 12, 60 - count
    return f"{lead}{_written(hour, count, half)}"


def _half_seven(match: re.Match) -> str:
    part, hour = _part_of(match), _number(match["hour"])
    return f"{match['lead']}{_written(hour, 30, (_half(hour, part) or '') if part else '')}"


def _with_minutes(match: re.Match) -> str:
    minutes, hour = re.sub(r"[\s-]+", " ", match["minutes"].lower()), _number(match["hour"])
    count, part = int(minutes) if minutes.isdigit() else _MINUTES.get(minutes, 0), _part_of(match)
    half = f"{match['ampm'].lower()}m" if match["ampm"] else (_half(hour, part) or "") if part and hour <= 12 else ""
    return f"{match['lead']}{hour}:{count:02}{f' {half}' if half else ''}"


def _on_the_hour(match: re.Match) -> str:
    part, said = _part_of(match), match["ampm"] or match["clock"]
    hour = _number(match["hour"])
    if not part and not match["clock"] or hour > 23:
        return match.group(0)
    if match["lead"].strip().lower() == "to" and not part:
        return match.group(0)                                           # "to one o'clock classes"
    minute = match["minute"] or ""
    if match["ampm"]:
        half = f"{match['ampm'].lower()}m"
    elif hour > 12 or not hour:
        return f"{match['lead']}{match['hour']}{minute}"                # "19:00 in the evening"
    elif part:
        half = _half(hour, part)
        if half is None:
            return match.group(0) if not said else f"{match['lead']}{hour}{minute} {match.group(0)[match.end('clock') - match.start():].strip()}"
    else:
        half = ""
    return f"{match['lead']}{_written(hour, int(minute[1:] or 0), half)}"


def plain_hours(text: str) -> str:
    """The text with every hour that is said in words written as a clock shows it; everything else as it was."""
    value = str(text or "")
    for pattern, write in ((_AROUND_THE_HOUR, _beside), (_HALF_SEVEN, _half_seven), (_HOUR_AND_MINUTES, _with_minutes), (_ON_THE_HOUR, _on_the_hour),
                           (_JUST_A_WORD, lambda found: f"{found['lead']}{_number(found['hour'])}")):
        value = pattern.sub(write, value)
    while (again := _AND_ANOTHER.sub(_on_the_hour, value)) != value:
        value = again
    return value
