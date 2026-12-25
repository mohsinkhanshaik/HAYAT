"""What is said about a timer, an alarm or a reminder that is set already: another time for it, "cancel that", which of several is meant.

"At 9 in the morning", said right after "remind me every month on the 1st to pay the rent" had been set for nine, made the brain think up a daily "Good
morning!", and "cancel the water reminder" cancelled two of them (23 December 2026). A message is read this way only when it follows directly on the one that set
the reminder or asked which one, or when it names a reminder itself ("move my dentist reminder to Friday at 3").

A row here is one as the tools show it (app/tools/reminders.py): "id", "kind", "label", "words", "at" (ISO), "goes_off", "repeat" (the tools' form), "repeats".
"""
from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from app import repeats
from app.reminders import (_BARE_TIME, _DAY_RE, _IN, _JUST_WHEN, _NUMBERS, _WEEKDAYS, DURATION, Doubt, Request, _answered, _clock, _on_the_wall, parse_duration,
                           say_duration)
from app.said_day import add_months
from app.said_hour import plain_hours

_LEAD = r"^\W*(?:(?:no|nope|actually|sorry|oops|wait|ok(?:ay)?|hmm+|and|but|i\s+mean(?:t)?|rather|better|hayat|please|(?:can|could|would)\s+you)[,\s]+)*"
_VERB = r"(?P<verb>make|change|move|set|push|bring|switch|put|shift|reschedule|postpone|delay|extend|update)"
_MANNERS = r"(?:[,\s]+(?:instead|please|then|rather|thanks|thank\s+you))*\W*$"
#: "My reminders" are all of them, not the one that was just set.
_ONE_OF_THEM = r"(?:it|that|this|them|(?:the|my|that|this)\s+(?:last\s+)?(?:reminder|alarm|timer)|(?:those|these|both)(?:\s+(?:reminders|alarms|timers))?)\b"
_SOME_DAYS = r"(?:(?P<count>an?|one|two|three|four|five|six|\d{1,3})\s+(?P<unit>day|week|month)s?)"
#: "Actually at 6", "make it Friday", "push it back an hour": about the one that was just set.
_CHANGE = re.compile(rf"(?i){_LEAD}(?:{_VERB}\s+{_ONE_OF_THEM}\s+)?(?P<when>\S.*?){_MANNERS}")
_ADD = re.compile(rf"(?i){_LEAD}(?:add|give\s+(?:it|me))\s+(?:another\s+)?(?P<duration>{DURATION})(?:\s+(?:more|to\s+it|longer))?{_MANNERS}")
_SHIFT = re.compile(rf"(?i)^(?:(?P<side>back|forwards?|ahead|on|up|out)\s+)?(?:by\s+|for\s+)?(?:another\s+)?(?:(?P<duration>{DURATION})|{_SOME_DAYS})(?:\s+(?P<way>later|earlier|sooner|back|forwards?|"
                    r"longer|more|less|shorter|before|after))?$")
_DROP = re.compile(
    rf"(?i){_LEAD}(?:(?:cancel|delete|remove|scrap|drop|undo|forget(?:\s+about)?|stop|clear|turn\s+off|take\s+back)\s+(?:{_ONE_OF_THEM}|(?:that|the)\s+(?:last\s+)?one)|"
    rf"never\s*mind(?:\s+{_ONE_OF_THEM})?|i\s+(?:don['’]?t|do\s+not)\s+need\s+(?:{_ONE_OF_THEM}|one)(?:\s+any\s*more)?){_MANNERS}")
#: "Move my dentist reminder to Friday at 3", "postpone the 7 am alarm by half an hour", "change the reminder about Ana to 6 pm".
_NAMED = re.compile(rf"(?i){_LEAD}(?:{_VERB}|(?:add\s+(?P<more>{DURATION})\s+to))\s+(?:the|my|that)\s+(?:(?P<label>[\w:.'’-]+(?:\s+[\w:.'’-]+){{0,3}}?)\s+)?"
                    rf"(?P<kind>alarm|reminder|timer)\b(?P<rest>.*?){_MANNERS}")
_A_TIME_BEGINS = re.compile(rf"(?i)(?:^|\s)(?=(?:to|by|for|on|at|back|forwards?|until|every|in|{DURATION}|{_SOME_DAYS.replace('?P<count>', '?:').replace('?P<unit>', '?:')})\b)")
_LATER, _EARLIER = {"later", "longer", "more", "after", "back"}, {"earlier", "sooner", "less", "shorter", "before"}


def _shifted(verb: str, when: str, due: datetime) -> datetime | None:
    """The moment "back an hour" or "30 minutes earlier" means; None when the words are no such thing. Raises ``Doubt`` for "forward an hour"."""
    found = _SHIFT.match(when)
    if found is None:
        return None
    side, way, verb = (found["side"] or "").lower().rstrip("s"), (found["way"] or "").lower().rstrip("s"), verb.lower()
    if not (side or way or verb in {"push", "move", "shift", "postpone", "delay", "bring", "extend"}):
        return None                                                     # "make it 15 minutes": a new length
    count = 0 if found["duration"] else int(found["count"]) if found["count"].isdigit() else _NUMBERS[found["count"].lower()]
    if verb != "bring" and "forward" in {side, way} or side == "ahead":
        # Half of those who hear "moved forward" think of later, half of earlier.
        length = f"{count} {found['unit'].lower()}{'s' * (count != 1)}" if count else say_duration(parse_duration(found["duration"]) or 0)
        raise Doubt(f"Do you mean {length} earlier or {length} later?")
    sign = -1 if way in _EARLIER or verb == "bring" or side == "up" else 1
    if not count:
        return due + timedelta(seconds=sign * (parse_duration(found["duration"]) or 0))
    # Days keep the hour on the wall, also over a change of the clocks.
    day = add_months(due.date(), sign * count) if found["unit"].lower() == "month" else due.date() + timedelta(days=sign * count * (7 if found["unit"].lower() == "week" else 1))
    return due.replace(tzinfo=None, year=day.year, month=day.month, day=day.day).astimezone() if due.utcoffset() == due.astimezone().utcoffset() else due + (day - due.date())


def _another(rule: dict[str, Any], now: datetime) -> Doubt:
    return Doubt(f"That one comes {repeats.say(rule, now)}. Tell me all of it again, for example “remind me every month on the 5th at 9 to pay the rent”, and cancel this one.")


def changed(text: str, row: dict[str, Any], now: datetime | None = None) -> Request | None:
    """The one in ``row`` at the time this message gives it instead; None when the message is about something else."""
    now = now or datetime.now().astimezone()
    value = " ".join(plain_hours(text).split())
    said = _CHANGE.match(value)
    if said is None or len(said["when"]) > 60:
        return None
    due, kind, rule = datetime.fromisoformat(row["at"]).astimezone(now.tzinfo), str(row["kind"]), repeats.from_text(row.get("repeat") or "")
    asked = Request("change", kind=kind, words=row.get("words") or "", label=row.get("label") or "", repeat=rule, ids=[str(row["id"])])
    when = re.sub(r"(?i)^(?:to|for)\s+(?=\S)", "", said["when"])
    try:
        if more := _ADD.match(value):
            moment = due + timedelta(seconds=parse_duration(more["duration"]) or 0)
        else:
            moment = _shifted(said["verb"] or "", when, due)
        if moment is not None:
            if moment <= now:
                raise Doubt("That would be in the past. When should it go off?")
            if rule and moment.date() != due.date() and rule["every"] not in {"day", "interval"}:
                raise _another(rule, now)
            return replace(asked, at=_on_the_wall(moment, now), seconds=int((moment - now).total_seconds()) + 1)
        length = re.fullmatch(rf"(?i)(?:in\s+)?(?P<duration>{DURATION})(?:\s+timer)?", when)
        if kind == "timer" or length and rule and rule["every"] == "interval":
            seconds = parse_duration(length["duration"]) if length else None
            if rule and seconds:                                        # "every hour", then "make it 30 minutes"
                asked = replace(asked, repeat={**rule, "seconds": seconds})
            return replace(asked, seconds=seconds, at=now + timedelta(seconds=seconds)) if seconds else None
        if length and not when.lower().startswith("in "):
            when = f"in {when}"                                         # "in 2 hours", then "make it 3 hours"
        return _at_another_time(asked, when, due, now)
    except Doubt as doubt:
        return replace(asked, action="clarify", question=str(doubt))


def _at_another_time(asked: Request, when: str, due: datetime, now: datetime) -> Request | None:
    """An alarm or a reminder at the hour, on the day or with the repeat that ``when`` names."""
    from app.said_day import days_in

    rule, new = asked.repeat, repeats.read(when, parse_duration)
    if new.rule and new.rule["every"] != "interval" and _JUST_WHEN.match(new.rest) and not days_in(new.rest, now) and not _BARE_TIME.search(new.rest):
        # "Make it every week": at its hour, from its day on.
        if not {"weekday", "weekdays", "day", "nth"} & set(new.rule):
            new.rule.update({"week": {"weekday": due.weekday()}, "month": {"day": due.day}}.get(new.rule["every"], {}))
        first = repeats.first(new.rule, due.hour, due.minute, now.replace(tzinfo=None), start=due.date())
        return replace(asked, at=_on_the_wall(first.replace(tzinfo=now.tzinfo), now), repeat=new.rule) if first else None
    days = [day for day in days_in(when, now) if not day.implied]
    without = when[:days[0].start] + " " * (days[0].end - days[0].start) + when[days[0].end:] if days else when
    hour = _BARE_TIME.search(without)
    if not (days or hour or _IN.search(when) or _DAY_RE.search(when) or new.rule):
        return None                                                     # "thanks"
    if hour and not _IN.search(when) and (clock := _clock(hour)) and not clock[2] and clock[0] <= 12 and not re.search(r"(?i)\b(?:morning|afternoon|evening|night|tonight)\b", when):
        # "Make it 10", said about nine in the evening, is ten in the evening: the hour nearest to the one it had.
        nearest = min((clock[0] % 12, clock[0] % 12 + 12), key=lambda value: abs(value - due.hour - due.minute / 60))
        nearest += 12 if asked.kind != "alarm" and nearest < 7 else 0
        written = f"{nearest % 12 or 12}:{clock[1]:02} {'pm' if nearest >= 12 else 'am'}"
        when = when[:hour.start()] + written + " " + when[hour.end():]
        without = without[:hour.start()] + written + " " + without[hour.end():]
        hour = _BARE_TIME.search(without)
    waiting = {"kind": asked.kind, "words": asked.words or asked.label, "repeat": rule, "clock": f"{due:%H:%M}"}
    if rule and days and _JUST_WHEN.match(without.replace(hour.group(0) if hour else "\0", " ")):
        if rule["every"] == "month" and rule.get("day") and re.search(r"(?i)\bthe\s+\d{1,2}(?:st|nd|rd|th)\b", when):
            waiting["repeat"] = {**rule, "day": days[0].day.day}        # every month on the 5th instead of the 1st
        elif rule["every"] == "week" and "weekday" in rule and re.search(rf"(?i)\b(?:{'|'.join(_WEEKDAYS)})\b", when):
            waiting["repeat"] = {**rule, "weekday": days[0].day.weekday()}
        else:
            raise _another(rule, now)
        when = f"at {hour.group(0)}" if hour else f"at {due:%H:%M}"
    elif not days and not _IN.search(when) and not rule and not new.rule and due.date() > now.date():
        when = f"on {due.date().isoformat()} " + (when if re.match(r"(?i)(?:at|by|around)\b", when) else f"at {when}")      # another hour of the same day
    try:
        found = _answered(when, now, waiting)
    except Doubt:
        return None
    return replace(asked, at=found.at, repeat=found.repeat) if found is not None and found.at is not None else None


def dropped(text: str) -> bool:
    """"Cancel that", "never mind", "I don't need it any more", said right after one was set."""
    return bool(_DROP.match(" ".join(str(text or "").split())))


def moved(text: str, now: datetime | None = None) -> Request | None:
    """A change that names what it is about: "move my dentist reminder to Friday at 3"; None for every other message."""
    now = now or datetime.now().astimezone()
    value = " ".join(plain_hours(text).split())
    found = _NAMED.match(value)
    if found is None or len(value) > 200:
        return None
    kind, about, rest = found["kind"].lower(), found["label"] or "", found["rest"].strip()
    if (about.lower().split() or [""])[0] in {"new", "sound", "volume", "work", "client"}:
        return None
    if found["more"]:
        return Request("change", kind=kind, about=about or re.sub(r"(?i)^(?:about|for|called|named|to)\s+", "", rest), said=f"extend it by {found['more']}")
    trial = {"id": "", "kind": kind, "label": "", "words": "x", "at": (now + timedelta(days=1)).isoformat(), "repeat": ""}
    for start in _A_TIME_BEGINS.finditer(f" {rest}"):
        when = f" {rest}"[start.end():].strip()
        request = f"{found['verb']} it {when}"
        try:
            fits = changed(request, trial, now) is not None
        except Doubt:
            fits = True
        if fits:
            before = re.sub(r"(?i)^(?:about|for|called|named|to|at)\s+", "", f" {rest}"[:start.start()].strip())
            return Request("change", kind=kind, about=about or before, said=request)
    return None


def chosen(text: str, rows: list[dict[str, Any]], now: datetime | None = None) -> list[str] | None:
    """The ids an answer to "Which one?" picks ("the first one", "both", "the plants"), none of them for "keep them"; None when it is no answer to it."""
    value = " ".join(re.sub(r"[^\w\s:'’-]", " ", str(text or "").lower()).split())
    if not rows or not value or len(value.split()) > 9:
        return None
    if re.fullmatch(r"(?:cancel |delete |remove |change )?(?:all|both|every one|everything|all of them|both of them|all (?:two|three|four|five))(?: please)?", value):
        return [str(row["id"]) for row in rows]
    if re.fullmatch(r"(?:none|neither|no|nothing|never ?mind|keep (?:them|both|all)|forget it)(?: of them)?(?:,? (?:please|thanks|thank you))?", value):
        return []
    order = {"first": 0, "1st": 0, "1": 0, "former": 0, "second": 1, "2nd": 1, "2": 1, "third": 2, "3rd": 2, "3": 2, "fourth": 3, "4th": 3, "4": 3,
             "last": len(rows) - 1, "latter": len(rows) - 1}
    picked = [order[word] for word in value.split() if word in order]
    if len(picked) == 1 and picked[0] < len(rows) and re.fullmatch(r"(?:(?:cancel|delete|remove|change|the|number|no|one|please|just) )*[\w-]+(?: (?:one|please|then))*", value):
        return [str(rows[picked[0]]["id"])]
    from app.reminders import fits

    named = re.sub(r"^(?:(?:cancel|delete|remove|change|the|that|my|just|only|about|for|to) )+", "", value)
    named = re.sub(r"(?: (?:one|reminder|alarm|timer|please|then))+$", "", named)
    held = [row for row in rows if named and fits(row, named, now)]
    return [str(held[0]["id"])] if len(held) == 1 else None


def after(text: str, state: Any, now: datetime | None = None) -> Request | None:
    """The request a message makes about the one that was just set, or about the ones HAYAT just listed to choose from; None for any other message."""
    before = " ".join(str(getattr(state, "last_user_input", "") or "").split())
    which, last = getattr(state, "which_reminder", None) or {}, getattr(state, "last_reminder", None) or {}
    if before and which.get("asked") == before and (picked := chosen(text, which["rows"], now)) is not None:
        return Request(which["action"] if picked else "keep", kind=str(which["rows"][0]["kind"]), ids=picked, said=str(which.get("said") or ""))
    if not before or before not in {last.get("asked"), last.get("asked_again")} or not last.get("rows"):
        return None
    rows = last["rows"]
    from app.answers import is_acknowledgement

    if is_acknowledgement(text):                                        # "thanks", and then "oh, make it 3"
        last["asked_again"] = " ".join(str(text).split())
        return None
    if dropped(text):
        return Request("cancel", kind=str(rows[0]["kind"]), ids=[str(row["id"]) for row in rows])
    found = changed(text, rows[0], now)
    if found is not None and found.action == "clarify":                 # the answer to this question is about the same one
        last["asked_again"] = " ".join(str(text).split())
    elif found is not None and len(rows) > 1:                           # "every day at 9 and 21", then "make it 10": which of the two?
        return Request("change", kind=found.kind, ids=[str(row["id"]) for row in rows], said=" ".join(str(text).split()))
    return found
