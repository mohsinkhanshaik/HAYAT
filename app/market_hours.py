"""When the stock exchanges trade: open or closed right now, and when that changes next.

"Is the stock market open today?" went to a web search. The times are fixed and the holidays of New York and London follow rules, so this
needs no network. Checked on 2026-12-22 on the exchanges' own pages: nyse.com (closures and early closes of 2026 and 2027),
londonstockexchange.com (business days), cashmarket.deutsche-boerse.com (Xetra's hours and closed days), jpx.co.jp, hkex.com.hk and
nseindia.com (hours); Dubai's on mediaoffice.ae, the government's media office. For Tokyo, Hong Kong, Mumbai and Dubai the reply says that public
holidays are not checked.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

TOOL_NAMES = ("market_hours",)


def easter(year: int) -> date:
    """Easter Sunday in the Gregorian calendar (the anonymous computus)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    h = (19 * a + b - d - (b - f + 1) // 3 + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


def _nth(year: int, month: int, weekday: int, number: int) -> date:
    """The third Monday, or with -1 the last one."""
    if number > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (number - 1))
    last = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def new_york_closed(year: int) -> dict[date, str]:
    """The days the New York Stock Exchange and Nasdaq stay shut: a holiday on a Saturday moves to Friday, on a Sunday to Monday."""
    found = {_nth(year, 1, 0, 3): "Martin Luther King Jr. Day", _nth(year, 2, 0, 3): "Washington's Birthday", easter(year) - timedelta(days=2): "Good Friday", _nth(year, 5, 0, -1): "Memorial Day", _nth(year, 9, 0, 1): "Labor Day",
             _nth(year, 11, 3, 4): "Thanksgiving"}
    for day, name in ((date(year, 1, 1), "New Year's Day"), (date(year, 6, 19), "Juneteenth"), (date(year, 7, 4), "Independence Day"), (date(year, 12, 25), "Christmas Day")):
        if day.weekday() == 5:
            if name == "New Year's Day":                                # the exchange does not close on the last day of a year for it
                continue
            day -= timedelta(days=1)
        elif day.weekday() == 6:
            day += timedelta(days=1)
        found[day] = name
    return found


def new_york_early(year: int) -> dict[date, str]:
    """The days with a close at 13:00."""
    closed = new_york_closed(year)
    days = {_nth(year, 11, 3, 4) + timedelta(days=1): "the day after Thanksgiving", date(year, 12, 24): "Christmas Eve", date(year, 7, 3): "the day before Independence Day"}
    return {day: name for day, name in days.items() if day.weekday() < 5 and day not in closed}


def london_closed(year: int) -> dict[date, str]:
    """The bank holidays of England and Wales; one on a weekend moves to the next weekday."""
    found = {easter(year) - timedelta(days=2): "Good Friday", easter(year) + timedelta(days=1): "Easter Monday", _nth(year, 5, 0, 1): "the early May bank holiday", _nth(year, 5, 0, -1): "the spring bank holiday",
             _nth(year, 8, 0, -1): "the summer bank holiday"}
    for day, name in ((date(year, 1, 1), "New Year's Day"), (date(year, 12, 25), "Christmas Day"), (date(year, 12, 26), "Boxing Day")):
        while day.weekday() > 4 or day in found:
            day += timedelta(days=1)
        found[day] = name
    return found


def london_early(year: int) -> dict[date, str]:
    return {day: name for day, name in ((date(year, 12, 24), "Christmas Eve"), (date(year, 12, 31), "New Year's Eve")) if day.weekday() < 5}


def frankfurt_closed(year: int) -> dict[date, str]:
    return {date(year, 1, 1): "New Year's Day", easter(year) - timedelta(days=2): "Good Friday", easter(year) + timedelta(days=1): "Easter Monday", date(year, 5, 1): "Labour Day", date(year, 12, 24): "Christmas Eve", date(year, 12, 25): "Christmas Day",
            date(year, 12, 26): "Boxing Day", date(year, 12, 31): "New Year's Eve"}


@dataclass(frozen=True)
class Exchange:
    name: str
    city: str
    zone: str
    sessions: tuple[tuple[time, time], ...]
    closed: Callable[[int], dict[date, str]] | None = None
    early: Callable[[int], dict[date, str]] | None = None
    early_close: time = time(13)


EXCHANGES = {
    "new york": Exchange("the New York Stock Exchange and Nasdaq", "New York", "America/New_York", ((time(9, 30), time(16)),), new_york_closed, new_york_early),
    "london": Exchange("the London Stock Exchange", "London", "Europe/London", ((time(8), time(16, 30)),), london_closed, london_early, time(12, 30)),
    "frankfurt": Exchange("the Frankfurt exchange (Xetra)", "Frankfurt", "Europe/Berlin", ((time(9), time(17, 30)),), frankfurt_closed),
    "tokyo": Exchange("the Tokyo Stock Exchange", "Tokyo", "Asia/Tokyo", ((time(9), time(11, 30)), (time(12, 30), time(15, 30)))),
    "hong kong": Exchange("the Hong Kong exchange", "Hong Kong", "Asia/Hong_Kong", ((time(9, 30), time(12)), (time(13), time(16)))),
    "mumbai": Exchange("the Indian exchanges NSE and BSE", "Mumbai", "Asia/Kolkata", ((time(9, 15), time(15, 30)),)),
    "dubai": Exchange("the Dubai Financial Market", "Dubai", "Asia/Dubai", ((time(10), time(15)),)),
}
_NAMES = {
    "new york": r"nyse|nasdaq|new\s+york\s+stock\s+exchange|(?:the\s+)?wall\s+street|(?:us|u\.s\.|american|new\s+york)\s+(?:stock\s+|share\s+)?(?:markets?|exchange)|stock\s+markets?|share\s+market|stock\s+exchange|markets?",
    "london": r"lse|london\s+stock\s+exchange|(?:uk|british|london)\s+(?:stock\s+|share\s+)?(?:markets?|exchange)|ftse", "frankfurt": r"xetra|dax|(?:german|frankfurt)\s+(?:stock\s+|share\s+)?(?:markets?|exchange)|frankfurt\s+stock\s+exchange",
    "tokyo": r"nikkei|tse|(?:japanese|tokyo|japan)\s+(?:stock\s+|share\s+)?(?:markets?|exchange)|tokyo\s+stock\s+exchange", "hong\x20kong": r"hkex|hang\s+seng|hong\s+kong\s+(?:stock\s+|share\s+)?(?:markets?|exchange)",
    "mumbai": r"nse|bse|nifty|sensex|(?:indian|india|mumbai|bombay)\s+(?:stock\s+|share\s+)?(?:markets?|exchange)|(?:bombay|national)\s+stock\s+exchange", "dubai": r"dfm|(?:dubai|uae)\s+(?:stock\s+|share\s+|financial\s+)?(?:markets?|exchange)",
}
_WHERE = "|".join(f"(?P<{name.replace(' ', '_')}>{pattern})" for name, pattern in _NAMES.items() if name != "new york") + f"|(?P<new_york>{_NAMES['new york']})"
_LEAD = r"(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:please\s+)?(?:(?:tell\s+me|do\s+you\s+know)\s+)?"
_DAY = r"(?:\s+(?:on\s+)?(?P<day>today|tomorrow|tonight|now|right\s+now|at\s+the\s+moment|currently|this\s+(?:morning|afternoon|evening)|(?:this\s+|next\s+)?(?:mon|tues|wednes|thurs|fri|satur|sun)day|christmas(?:\s+(?:day|eve))?|boxing\s+day|new\s+year['’]?s(?:\s+(?:day|eve))|thanksgiving|good\s+friday|easter\s+monday))?"
_ASK = tuple(re.compile(_LEAD + pattern + r"\s*[?.!]*$", re.I) for pattern in (
    rf"(?:is|are|was|will)\s+(?:the\s+)?(?:{_WHERE})\s+(?:be\s+)?(?:still\s+|already\s+)?(?P<state>open|closed|shut|trading)(?:\s+(?:yet|again))?{_DAY}",
    rf"(?:when|what\s+time|at\s+what\s+time)\s+(?:does|do|will|is|are)\s+(?:the\s+)?(?:{_WHERE})\s+(?:be\s+)?(?P<state>open(?:ing)?|clos(?:e|ing)|start|end|shut)(?:\s+(?:again|next))?{_DAY}",
    rf"(?:when|what\s+time)\s+(?P<state>opens|closes)\s+(?:the\s+)?(?:{_WHERE}){_DAY}",
    rf"(?:what\s+are\s+)?(?:the\s+)?(?:{_WHERE})(?:['’]s)?\s+(?P<state>(?:trading|opening|market)\s+(?:hours|times)|hours){_DAY}",
    rf"(?:what\s+are\s+)?(?:the\s+)?(?P<state>(?:trading|opening)\s+(?:hours|times))\s+(?:of|for|on|at)\s+(?:the\s+)?(?:{_WHERE}){_DAY}",
    rf"(?:does|do)\s+(?:the\s+)?(?:{_WHERE})\s+(?P<state>trade|open|close(?:\s+early)?){_DAY}",
))


def _that_day(words: str, today: date) -> date | None:
    low = " ".join(words.casefold().replace("’", "'").split())
    if low == "tomorrow":
        return today + timedelta(days=1)
    if match := re.search(r"(mon|tues|wednes|thurs|fri|satur|sun)day$", low):
        if low not in ("good friday", "easter monday"):
            wanted = ("mon", "tues", "wednes", "thurs", "fri", "satur", "sun").index(match[1])
            return today + timedelta(days=(wanted - today.weekday()) % 7 + (7 if low.startswith("next") and wanted == today.weekday() else 0))
    for year in (today.year, today.year + 1):
        named = {"christmas": date(year, 12, 25), "christmas day": date(year, 12, 25), "christmas eve": date(year, 12, 24), "boxing day": date(year, 12, 26), "new year's eve": date(year, 12, 31), "new year's day": date(year, 1, 1),
                 "thanksgiving": _nth(year, 11, 3, 4), "good friday": easter(year) - timedelta(days=2), "easter monday": easter(year) + timedelta(days=1)}
        if low in named and named[low] >= today:
            return named[low]
    return None


def hours_request(text: str, *, today: date | None = None) -> dict[str, Any] | None:
    """"Is the stock market open?", "when does the London Stock Exchange close?": the arguments for market_hours, or None."""
    value = " ".join(str(text or "").split())
    if not value or len(value) > 140:
        return None
    for pattern in _ASK:
        if match := pattern.match(value):
            parts = match.groupdict()
            place = next(name for name in EXCHANGES if parts.get(name.replace(" ", "_")))
            # "Is the market open?" is the stock market; "are the markets closed on Christmas?" too. A street market has a town or a name.
            state = " ".join((parts["state"] or "").casefold().split())
            day = _that_day(parts["day"] or "", today or datetime.now().astimezone().date())
            asked = "hours" if "hours" in state or "times" in state else "close" if re.match(r"clos|shut|end", state) and not value.casefold().startswith(("is ", "are ", "was ", "will ")) else "opens" if re.match(r"(?i)" + _LEAD + r"(?:when|what|at\s+what)", value) else "open"
            if re.search(r"(?i)\b(?:closed|shut)\b", value) and asked == "open":
                asked = "closed"
            return {"exchange": place, "asked": asked, **({"date": str(day)} if day else {})}
    return None


# ---------------------------------------------------------------------- open or closed
def sessions_on(exchange: Exchange, day: date) -> tuple[tuple[tuple[time, time], ...], str]:
    """The trading sessions of a day and why it differs from a normal one ("" when it does not)."""
    if day.weekday() > 4:
        return (), "the weekend"
    if exchange.closed and (reason := exchange.closed(day.year).get(day)):
        return (), reason
    if exchange.early and (reason := exchange.early(day.year).get(day)):
        return tuple((start, min(end, exchange.early_close)) for start, end in exchange.sessions if start < exchange.early_close), reason
    return exchange.sessions, ""


def state(place: str, now: datetime | None = None) -> dict[str, Any]:
    """Whether an exchange trades now, and the moment that changes."""
    exchange = EXCHANGES[place]
    zone = ZoneInfo(exchange.zone)
    here = (now or datetime.now(UTC)).astimezone(zone)
    day, moments = here.date(), []
    for step in range(12):
        that_day = day + timedelta(days=step)
        for start, end in sessions_on(exchange, that_day)[0]:
            moments.append((datetime.combine(that_day, start, zone), datetime.combine(that_day, end, zone)))
        if any(start > here for start, _end in moments):
            break
    running = next(((start, end) for start, end in moments if start <= here < end), None)
    following, until = next(((start, end) for start, end in moments if start > here), (None, None))
    return {"open": running is not None, "closes": running[1] if running else None, "opens": following, "until": until, "here": here, "pause": bool(running is None and following and following.date() == day and any(end <= here for start, end in moments if start.date() == day))}


class MarketHours:
    def __init__(self, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.now = now

    def check(self, exchange: str = "new york", asked: str = "open", date: str = "") -> dict[str, Any]:
        place = exchange if exchange in EXCHANGES else "new york"
        chosen, now = EXCHANGES[place], self.now()
        found = state(place, now)
        value: dict[str, Any] = {"market_hours": True, "exchange": place, "name": chosen.name, "city": chosen.city, "asked": asked, "open": found["open"], "pause": found["pause"], "there": found["here"].isoformat(),
                                 "closes": found["closes"].isoformat() if found["closes"] else "", "opens": found["opens"].isoformat() if found["opens"] else "", "until": found["until"].isoformat() if found["until"] else "",
                                 "sessions": [[f"{start:%H:%M}", f"{end:%H:%M}"] for start, end in chosen.sessions], "holidays_known": chosen.closed is not None}
        today = found["here"].date()
        _sessions, value["today_is"] = sessions_on(chosen, today)
        if date:
            day = datetime.fromisoformat(date).date()
            sessions, reason = sessions_on(chosen, day)
            value["day"] = {"date": str(day), "sessions": [[datetime.combine(day, start, ZoneInfo(chosen.zone)).isoformat(), datetime.combine(day, end, ZoneInfo(chosen.zone)).isoformat()] for start, end in sessions], "reason": reason}
        return value


def _clock(moment: str, now: datetime) -> str:
    """"14:30 today", "15:30 on Thursday": on this computer's clock."""
    here, today = datetime.fromisoformat(moment).astimezone(), now.astimezone().date()
    days = (here.date() - today).days
    return f"{here:%H:%M} " + ("today" if days == 0 else "tomorrow" if days == 1 else f"on {here:%A}" if days < 7 else f"on {here.day} {here:%B}")


def _in(moment: str, now: datetime) -> str:
    minutes = max(1, round((datetime.fromisoformat(moment) - now).total_seconds() / 60))
    hours, rest = divmod(minutes, 60)
    if hours >= 48:
        return f"in {hours // 24} days"
    return "in " + " and ".join(part for part in (f"{hours} hour{'s' if hours != 1 else ''}" if hours else "", f"{rest} minute{'s' if rest != 1 else ''}" if rest else "") if part)


def report_lines(value: dict[str, Any]) -> str:
    now = datetime.fromisoformat(value["there"])
    name, city, asked, lines = value["name"], value["city"], value["asked"], []
    same = datetime.now().astimezone().utcoffset() == now.utcoffset()
    there = lambda moment: "" if same else f" ({datetime.fromisoformat(moment):%H:%M} in {city})"
    usual = " and ".join(f"{start} to {end}" for start, end in value["sessions"])
    many = " and " in name and "exchanges" not in name or "exchanges" in name
    are, open_, stay = ("are", "open", "stay") if many else ("is", "opens", "stays")
    title = name[:1].upper() + name[1:]
    if day := value.get("day"):
        when = datetime.fromisoformat(day["date"])
        said = f"{when:%A}, {when.day} {when:%B %Y}"
        if not day["sessions"]:
            yes = "Yes" if asked == "closed" else "No"
            lines.append((f"{yes}: " if asked in ("open", "closed") else "") + f"{name} {stay} closed on {said}: " + ("it is a weekend." if day["reason"] == "the weekend" else f"{day['reason']}."))
        else:
            start, end = day["sessions"][0][0], day["sessions"][-1][1]
            yes = "No" if asked == "closed" else "Yes"
            lines.append((f"{yes}: " if asked in ("open", "closed") else "") + f"{name} {'trade' if many else 'trades'} on {said}, from {datetime.fromisoformat(start).astimezone():%H:%M} to {datetime.fromisoformat(end).astimezone():%H:%M} on your clock"
                         + ("" if same else f" ({datetime.fromisoformat(start):%H:%M} to {datetime.fromisoformat(end):%H:%M} in {city})") + (f". {'They close' if many else 'It closes'} early: {day['reason']}." if day["reason"] else "."))
    elif value["open"]:
        yes = {"open": "Yes: ", "closed": "No: "}.get(asked, "")
        lines.append(f"{yes}{name} {are} open now and close{'' if many else 's'} at {_clock(value['closes'], now)}{there(value['closes'])}, {_in(value['closes'], now)}." + (f" It is a short day: {value['today_is']}." if value["today_is"] else ""))
        if asked == "opens" and value["opens"]:
            lines.append(f"After that {'they open' if many else 'it opens'} again at {_clock(value['opens'], now)}.")
    else:
        yes = {"open": "No: ", "closed": "Yes: "}.get(asked, "")
        why = " for the midday break" if value["pause"] and len(value["sessions"]) > 1 else "" if not value["today_is"] else " for the weekend" if value["today_is"] == "the weekend" else f" for {value['today_is']}"
        lines.append(f"{yes}{name} {are} closed{why}. " + (f"{'They' if many else 'It'} {open_} at {_clock(value['opens'], now)}{there(value['opens'])}, {_in(value['opens'], now)}" + (f", and close{'' if many else 's'} at {_clock(value['until'], now)}{there(value['until'])}." if asked == "close" else ".") if value["opens"] else ""))
    lines[0] = lines[0][:1].upper() + lines[0][1:]
    lines.append(f"Normal hours: Monday to Friday, {usual} in {city}; it is {now:%H:%M} there now." if asked == "hours" or not day else f"It is {now:%H:%M} in {city} now.")
    if not value["holidays_known"]:
        lines.append(f"I count weekends, not the public holidays in {city}.")
    if asked == "hours":
        lines[0], lines[1] = f"{title} {'trade' if many else 'trades'} Monday to Friday, {usual} in {city}.", lines[0]
    return "\n".join(lines)


def register_market_hours_tools(registry: Any, hours: MarketHours | None = None) -> None:
    registry.register("market_hours", "Whether a stock exchange is open now or on a day, and when it opens or closes, on the owner's clock: New York (NYSE, Nasdaq), London, Frankfurt, Tokyo, Hong Kong, Mumbai, Dubai. Knows weekends, and the holidays of "
                      "New York, London and Frankfurt.",
                      {"type": "object", "properties": {"exchange": {"enum": list(EXCHANGES)}, "asked": {"enum": ["open", "closed", "opens", "close", "hours"]}, "date": {"type": "string", "maxLength": 10}}, "additionalProperties": False},
                      "low", "system_read", (hours or MarketHours()).check)
