"""Money per hour, money per month and hours per week: two of them are said, the third is worked out.

"Is 45 pounds an hour enough if I want 2500 a month?" was answered with "139 billable hours" (it is 55.6, about 13 a week), and "what if I raise
my prices by 10 percent?" took four calls of the brain (found 2026-12-23). A sum like that is exact here and takes no time. A month is a twelfth
of a year of 52 weeks. As soon as tax, costs, time off, a commission or a second rate comes into it, or a figure isn't understood, the sentence
goes on to the brain and its tools: this module knows one sum and does it right.
"""
from __future__ import annotations

import re
from typing import Any

from app.own_books import _SIGN, _SUM, _amount
from app.table_questions import shown

WEEKS_PER_MONTH = 52 / 12
_PER = r"\s*(?:an?|per|each|every|/)\s*"
_RATE = (re.compile(rf"(?i){_SUM}(?:{_PER}(?P<per>hour|hr|h|day)\b|\s+(?P<ly>hourly|daily)\b)"), re.compile(rf"(?i)\b(?P<ly>hourly|daily|day)\s+rate(?:\s+(?:is|of|at|to|:))*\s+{_SUM}"))
_WANTED = (re.compile(rf"(?i){_SUM}(?:{_PER}(?P<of>week|month|year)\b|\s+(?P<ly>weekly|monthly|yearly|annually)\b)"), re.compile(rf"(?i)\b(?P<ly>monthly|yearly|annual|weekly)\s+(?:income|salary|earnings|pay|goal|target)(?:\s+(?:is|of|:))*\s+{_SUM}"))
_TIME = re.compile(rf"(?i)(?P<n>\d+(?:\.\d+)?)\s*(?:billable\s+|working\s+|paid\s+)?(?P<unit>hours?|hrs?|h|days?)(?:\s+of\s+work)?(?:{_PER}(?P<in>week|month|day)\b|\s+(?P<ly>weekly|monthly|daily)\b)")
#: "How long does it take to earn 2500 at 45 an hour?": a sum wanted once.
_ONCE = re.compile(rf"(?i)\b(?:earn|make|reach|get(?:\s+to)?)\s+{_SUM}(?!{_PER}(?:week|month|year|hour|day)\b)")
_IN_A = re.compile(r"(?i)\b(?:an?|per|each|in\s+a)\s+(?:year|month|week)\b|\b(?:yearly|annual(?:ly)?|monthly|weekly|salary)\b")
FULL_WEEK = {"hour": 40.0, "day": 5.0}
_LONG = {"hourly": "hour", "daily": "day", "day": "day", "hr": "hour", "h": "hour", "hour": "hour", "weekly": "week", "monthly": "month", "yearly": "year", "annually": "year", "annual": "year"}
#: Something the one sum doesn't know: left to the brain.
_MORE = re.compile(r"(?i)\b(?:tax(?:es|ed)?|vat|gross|net|after|costs?|expenses?|fees?|commissions?|percent\s+(?:of|to|for)|holidays?|vacations?|(?:weeks?|months?|days?)\s+off|sick|overtime|bonus|rent|mortgage|loan|minimum|average|typical|usual|market|compared?|better|worse|than|"
                   r"pay(?:s|ing)?\s+off|should\s+(?:i|we)|take\s+on|second|another|extra|on\s+top|or\s+(?:should|is|a\b|\d|[$€£₹])|clients?|customers?|employees?|team|people|sav(?:e|ing)|invest\w*|interest|km|miles?|per\s+(?:person|page|word|item|sale|project)|visa|legal|worth|fair|reasonable|competitive|good|bad)\b")
#: "Calculate my hourly rate for 2000 dollars a month at 20 hours a week": the rate calculator asks for costs, tax and unpaid hours too.
_FOR_THE_CALCULATOR = re.compile(r"(?i)\b(?:calculate|work\s+out|compute|figure\s+out)\s+(?:my|our|a|the)\s+(?:\w+\s+)?rate\b")
_ASKS = re.compile(r"(?i)\?\s*$|\b(?:how\s+(?:much|many|long)|what(?:'s|\s+is|\s+do|\s+would|\s+will)?|is|are|would|will|do|does|can|enough|calculate|work\s+out|tell\s+me)\b")
_FOLLOWS = re.compile(r"(?i)^\W*(?:(?:hayat|ok(?:ay)?|hm+|and|or|but|so|then|now)[\s,]+)*(?:what\s+(?:if|about|happens\s+(?:if|when))|how\s+about|suppos(?:e|ing)|if|with|at|for|only|and|say)\b")
_BY = re.compile(r"(?i)\b(?P<way>rais\w*|increas\w*|put\s+up|higher|more|up|lower\w*|reduc\w*|cut\w*|drop\w*|less|down|cheaper)\b.*?\b(?P<n>\d+(?:\.\d+)?)\s*(?:%|per\s?cent)|\b(?P<m>\d+(?:\.\d+)?)\s*(?:%|per\s?cent)\s+(?P<how>higher|more|up|lower|less|down|cheaper|raise|increase|cut)")
_OF_THE_RATE = re.compile(r"(?i)\b(?:prices?|rates?|charge|fees?|it)\b")
_DOUBLES = re.compile(r"(?i)\b(?P<how>double|twice|half|halve|triple)\b")


def _found(patterns: tuple[re.Pattern[str], ...], text: str) -> list[re.Match[str]]:
    matches: list[re.Match[str]] = []
    for pattern in patterns:
        matches += [match for match in pattern.finditer(text) if not any(match.start() < old.end() and old.start() < match.end() for old in matches)]
    return matches


def _read(text: str) -> dict[str, Any] | None:
    """{"rate", "per", "wanted", "of", "time", "unit", "in", "currency"}, whichever are said; None when there is a figure or a word more."""
    plain = " ".join(str(text or "").replace("’", "'").split())
    if len(plain) > 500:
        return None                                                              # one short question is read here; a list of 2,000 numbers took 15 seconds
    rates, wanted, times = _found(_RATE, plain), _found(_WANTED, plain), list(_TIME.finditer(plain))
    if rates and not wanted and not times:
        wanted = [match for match in _ONCE.finditer(plain) if not any(match.start() < rate.end() and rate.start() < match.end() for rate in rates)]
    if len(rates) > 1 or len(wanted) > 1 or len(times) > 1 or _MORE.search(plain):
        return None
    rest = plain
    for match in sorted([*rates, *wanted, *times], key=lambda one: -one.start()):
        rest = f"{rest[:match.start()]} {rest[match.end():]}"
    if re.search(r"\d", rest):
        return None
    said: dict[str, Any] = {}
    units = set()
    if rates:
        amount, unit = _amount(rates[0])
        groups = rates[0].groupdict()
        said.update(rate=float(amount), per=_LONG[(groups.get("per") or groups.get("ly")).lower()])
        units.add(unit)
    if wanted:
        amount, unit = _amount(wanted[0])
        groups = wanted[0].groupdict()
        name = (groups.get("of") or groups.get("ly") or "").lower()
        said.update(wanted=float(amount), of=_LONG.get(name, name))
        units.add(unit)
    if times:
        groups = times[0].groupdict()
        said.update(time=float(groups["n"]), unit="day" if groups["unit"].lower().startswith("d") else "hour")
        said["in"] = _LONG.get(name := (groups["in"] or groups["ly"]).lower(), name)
    units.discard("")
    if len(units) > 1 or any(said.get(name) == 0 for name in ("rate", "wanted", "time")):
        return None
    if units:
        said["currency"] = units.pop()
    return said


def _a_month(value: float, of: str) -> float:
    return value * WEEKS_PER_MONTH if of == "week" else value / 12 if of == "year" else value


def _amount_of(value: float, currency: str) -> str:
    sign = _SIGN.get(currency, currency)
    return shown(float(round(value)) if value >= 1000 else round(value, 2), sign)


def _count(value: float, unit: str) -> str:
    said = shown(round(value, 1))
    return f"{said} {unit}{'' if said == '1' else 's'}"


def _worked_out(sums: dict[str, Any], before: dict[str, Any] | None = None, enough: bool = False) -> str:
    """The missing one of rate, money and time, in sentences."""
    currency = sums.get("currency", "")
    money = lambda value: _amount_of(value, currency)
    if "rate" in sums and "wanted" in sums and "time" not in sums and not sums["of"]:
        need, unit = sums["wanted"] / sums["rate"], sums["per"]
        return f"{_count(need, unit)[:1].upper()}{_count(need, unit)[1:]} you can bill: {money(sums['wanted'])} at {money(sums['rate'])} {'an' if unit == 'hour' else 'a'} {unit}" + (f", which is {_count(need / 8, 'day')} of 8 hours" if unit == "hour" and need > 12 else "") + ". That is before tax and your costs."
    if "rate" in sums and "wanted" in sums and "time" not in sums:
        month = _a_month(sums["wanted"], sums["of"]) / sums["rate"]
        week, unit = month / WEEKS_PER_MONTH, sums["per"]
        had = _a_month(before["wanted"], before["of"]) / before["rate"] if before and "rate" in before and "wanted" in before and before["per"] == unit else None
        first = f"At {money(sums['rate'])} {'an' if unit == 'hour' else 'a'} {unit}, {money(sums['wanted'])} a {sums['of']} takes {_count(week, unit) if sums['of'] == 'week' else _count(month, unit)} you can bill each {'week' if sums['of'] == 'week' else 'month'}"
        first += "" if sums["of"] == "week" else f", about {shown(round(week, 1))} a week"
        first += f" (it was {_count(had / WEEKS_PER_MONTH if sums['of'] == 'week' else had, unit)})." if had is not None and abs(had - month) > 0.05 else "."
        lines = [first]
        most = FULL_WEEK[unit]
        if week > most * 1.05:
            lines.append(f"That is more than a full week of {_count(most, unit)}: this rate alone won't get you there.")
        else:
            steps = [value for value in ((5, 10, 15, 20, 25, 30, 35, 40) if unit == "hour" else (1, 2, 3, 4, 5))]
            below, above = [value for value in steps if value < week - 0.05][-1:], [value for value in steps if value > week + 0.05][:2]
            told = [f"{_count(value, unit) + ' a week' if number == 0 else shown(value)} {'brings' if value == 1 else 'bring'} {money(value * sums['rate'] * WEEKS_PER_MONTH)}{' a month' if number == 0 else ''}" for number, value in enumerate([*below, *above])]
            lines += ["So it is enough if you can bill that much."] if enough else []
            lines += [f"{', '.join(told)}."] if told else []
        return " ".join([*lines, "All of it before tax and your costs."])
    if "rate" in sums and "time" in sums:
        rate_unit, unit = sums["per"], sums["unit"]
        if rate_unit != unit:
            return ""
        week = sums["time"] / WEEKS_PER_MONTH if sums["in"] == "month" else sums["time"] * 5 if sums["in"] == "day" else sums["time"]
        month = week * WEEKS_PER_MONTH * sums["rate"]
        said = f"{_count(sums['time'], unit)} a {sums['in']} at {money(sums['rate'])} {'an' if unit == 'hour' else 'a'} {unit} {'brings' if sums['time'] == 1 else 'bring'} {money(week * sums['rate'])} a week, {money(month)} a month and {money(month * 12)} a year"
        said += " (five days a week)" if sums["in"] == "day" else ""
        if "wanted" in sums:
            goal = _a_month(sums["wanted"], sums["of"])
            said += f": {money(abs(month - goal))} a month {'more' if month >= goal else 'less'} than the {money(sums['wanted'])} a {sums['of']} you want" if abs(month - goal) >= 0.5 else ", just what you want"
        return f"{said}. All of it before tax and your costs."
    if "wanted" in sums and "time" in sums:
        week = sums["time"] / WEEKS_PER_MONTH if sums["in"] == "month" else sums["time"] * 5 if sums["in"] == "day" else sums["time"]
        rate = _a_month(sums["wanted"], sums["of"]) / (week * WEEKS_PER_MONTH)
        unit = sums["unit"]
        said = f"{money(sums['wanted'])} a {sums['of']} with {_count(sums['time'], unit)} a {sums['in']} takes {money(rate)} {'an' if unit == 'hour' else 'a'} {unit}"
        return f"{said}{' (five days a week)' if sums['in'] == 'day' else ''}. That is before tax and your costs, and every one of those {unit}s has to be billed."
    return ""


def _full_week(sums: dict[str, Any], said: str) -> dict[str, Any] | None:
    """"What is 45 an hour in a year?", "60000 a year per hour?": no hours are said, so they are named in the answer."""
    if "rate" in sums and _IN_A.search(said):
        unit = sums["per"]
    elif "wanted" in sums and sums["of"] and (match := re.search(r"(?i)\b(?:an?|per)\s+(?P<hour>hour|day)\b|\bhourly\b", said)):
        unit = (match["hour"] or "hour").lower()
    else:
        return None
    whole = {**sums, "time": FULL_WEEK[unit], "unit": unit, "in": "week"}
    text = _worked_out(whole)
    return {"say": f"{text} I took a full week of {_count(FULL_WEEK[unit], unit)}; tell me your own {unit}s a week, and I work it out again.", "sum": whole}


def _answer(sums: dict[str, Any], before: dict[str, Any] | None = None, enough: bool = False) -> dict[str, Any] | None:
    text = _worked_out(sums, before, enough)
    return {"say": text, "sum": sums} if text else None


def asked(text: str, last: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """{"say": the answer, "sum": its numbers} for a question that this one sum answers, or None.

    ``last``: the numbers of the message before, for "and at 50 an hour?" and "what if I raise my prices by 10 percent?"."""
    said = " ".join(str(text or "").replace("’", "'").split())
    words = len(said.split())
    if not said or words > 45:
        return None
    before = {key: value for key, value in dict(last or {}).items() if key in ("rate", "per", "wanted", "of", "time", "unit", "in", "currency")}
    if before and words <= 20 and _FOLLOWS.match(said) and (goes_on := _goes_on(said, before)) is not None:
        return goes_on
    sums = _read(said)
    if sums is None or not _ASKS.search(said) or _FOR_THE_CALCULATOR.search(said):
        return None
    if len({"rate", "wanted", "time"} & sums.keys()) == 1:
        return _full_week(sums, said) if "time" not in sums else None
    return _answer(sums, None, re.search(r"(?i)\benough\b", said) is not None) if len({"rate", "wanted", "time"} & sums.keys()) == 2 else None


#: "and at 70?" after "at 60 euros an hour ...", "and with 30 hours?" after "... 25 hours a week": the unit is the one before.
_BARE_RATE = re.compile(rf"(?i)\b(?:at|for|of|charge|charged|is)\s+{_SUM}\s*(?:then|instead)?\W*$")
_BARE_TIME = re.compile(r"(?i)\b(?P<n>\d+(?:\.\d+)?)\s*(?P<unit>hours?|hrs?|h|days?)\s*(?:then|instead)?\W*$")


#: "What if I raise my rate to 50?": a rate, also where the rate was the answer before and not said.
_RATE_TO = re.compile(rf"(?i)\b(?:prices?|rates?|charge|fees?)\b[^?.!\d]*?\s{_SUM}\s*(?:(?:an?|per|/)\s*(?P<per>hour|day))?\W*$")


def _goes_on(said: str, before: dict[str, Any]) -> dict[str, Any] | None:
    if _MORE.search(re.sub(r"(?i)\bpercent\s+(?:of|to|for)\b", "", said)):
        return None
    if "rate" in before and _OF_THE_RATE.search(said) and ((match := _BY.search(said)) or _DOUBLES.search(said)):
        if match:
            way, share = (match["way"] or match["how"]).lower(), float(match["n"] or match["m"]) / 100
            factor = 1 - share if re.match(r"(?:lower|reduc|cut|drop|less|down|cheaper)", way) else 1 + share
        else:
            how = _DOUBLES.search(said)["how"].lower()                   # type: ignore[index]
            factor = {"double": 2.0, "twice": 2.0, "triple": 3.0}.get(how, 0.5)
        if factor <= 0:
            return None
        return _answer({**before, "rate": round(before["rate"] * factor, 2)}, before)
    now = _read(said)
    if not now and "rate" in before and (match := _BARE_RATE.search(said)) and not re.search(r"\d", said[:match.start()]):
        amount, unit = _amount(match)
        now = {"rate": float(amount), "per": before["per"], **({"currency": unit} if unit else {})} if float(amount) else {}
    if not now and (match := _RATE_TO.search(said)):
        amount, unit = _amount(match)
        now = {"rate": float(amount), "per": (match["per"] or before.get("per") or before.get("unit") or "hour").lower(), **({"currency": unit} if unit else {})} if float(amount) else {}
    if not now and "time" in before and (match := _BARE_TIME.search(said)) and not re.search(r"\d", said[:match.start()]):
        now = {"time": float(match["n"]), "unit": "day" if match["unit"].lower().startswith("d") else "hour", "in": before["in"]} if float(match["n"]) else {}
    if not now or not {"rate", "wanted", "time"} & now.keys() or now.get("currency") and before.get("currency") and now["currency"] != before["currency"]:
        return None
    whole = {**before, **now}
    if "time" in now and {"rate", "wanted"} <= before.keys():            # both were known: the money of these hours, against what is wanted
        return _answer(whole)
    if len({"rate", "wanted", "time"} & whole.keys()) == 3:              # a new rate or a new sum: the hours stay what was asked for last
        whole = {key: value for key, value in whole.items() if key not in ("time", "unit", "in")} if "wanted" in now else whole
    return _answer(whole, before)
