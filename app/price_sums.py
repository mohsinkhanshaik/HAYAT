"""So many pieces at a price: what 8 walks at 12 euros each bring in a day, a week and a month, and what is left after what each piece costs.

"How much do I earn a day with 8 walks at 12 euros each?" was answered with "Your books are empty so far", and "8 dogs a day at 12 euros a walk, 5
days a week, what do I make in a month?" by the brain with four weeks in a month (found 2026-12-24). Like app/rate_sums.py this module knows one
kind of sum and does it right: as soon as a figure or a word more is in the sentence (tax, a discount, a share), it goes on to the brain and its
tools.
"""
from __future__ import annotations

import math
import re
from typing import Any

from app.own_books import _SUM, _amount
from app.rate_sums import _BY, _DOUBLES, _FOLLOWS, WEEKS_PER_MONTH, _amount_of
from app.table_questions import shown

_PERIOD = r"(?:an?|per|each|every)\s+(?P<{0}>day|week|month|year)\b"
#: "50 GB at $64.50 a month" is one plan, not fifty of something: it came to $41,652 a year (found 2026-12-29).
_MEASURE = r"(?:[kmgt]i?b|gigs?(?!\s+(?:at|for)\s+\S+(?:\s+\w+)?\s+each)|(?:kilo|mega|giga|tera)(?:bytes?|bits?)|[kmg]bps|[kmg]bits?|k?wh?|kilowatts?|watts?|volts?|amps?|hours?|hrs?|h|days?|weeks?|months?|years?|minutes?|mins?|seconds?|percent|per\s?cent|pm|am|km|kms|miles?|met(?:re|er)s?|m|cm|mm|kg|g|kilos?|grams?|lbs?|pounds?|lit(?:re|er)s?|ml|degrees?|euros?|dollars?|rupees?|quid|bucks|usd|eur|gbp|times)\b"
_NO_PIECE = rf"(?:{_MEASURE}|(?:of|or|to|and|at|for|is|are|do|does|did|would|must|will|should|can|could|an?|the|per|each|every|in|with|on|if|that|this|these|those|what|how|i|you|we|my|our|left|more|less)\b)"
_THING = rf"(?!{_NO_PIECE})[a-z][a-z'-]*(?:\s+(?!(?:at|for|an?|per|each|every|and|or|in|with|on|if|would|do|to|of|from|that|which|is|are|costs?|sold|selling|what|how|my|i|must|will|should|can|could|does|did)\b)[a-z][a-z'-]*){{0,2}}"
_ONE = r"(?!(?:hour|hr|day|week|month|year|minute|percent|cent|kilo|kg|gram|mile|km|litre|liter|metre|meter|square|time)\b)[a-z][a-z'-]+"
_EACH = rf"(?:\s*(?:each(?!\s+(?:costs?|day|week|month|year))|apiece|a\s+piece|per\s+(?:piece|unit|item|one)|(?:(?:an?|per)\s+|/\s*)(?P<one>{_ONE})))"
#: The same two once more in one pattern: their groups need names of their own.
_SUM2 = re.sub(r"<(sign|amount|unit)>", r"<\g<1>2>", _SUM)
_EACH2 = _EACH.replace("<one>", "<one2>")
#: "8 walks at 12 euros each", "8 dogs a day at 12 euros a walk", "3 clients at 300 euros a month", "3 cakes for £25 each": a price "for" several stays unclear without "each".
_PAIR = re.compile(rf"(?i)(?<![\d.,$€£₹:/-])\b(?P<n>\d[\d,]*)(?:\s+(?P<thing>{_THING}))?(?:\s+{_PERIOD.format('in')})?,?\s+(?:(?:sold|selling|priced|that\s+(?:sell|go)|going)\s+)?"
                   rf"(?:(?:at|@|×|x|times)\s+(?>{_SUM}){_EACH}?|for\s+(?>{_SUM2}){_EACH2})(?:\s+{_PERIOD.format('rate')}(?:\s+each)?)?(?!\s*(?:%|per\s?cent|k\b|an?\s+hour|per\s+hour|hourly))")
_PRICE = re.compile(rf"(?i)\b(?P<way>sell(?:s|ing)?\s+(?:(?:my\s+|the\s+|an?\s+)?(?P<thing>{_THING})\s+)?(?:at|for)\s+|(?:charg(?:es?|ing)|ask(?:ing)?|tak(?:e|ing)|get(?:ting)?)\s+(?:(?:at|for)\s+)?|prices?\s+(?:(?:is|of|at|to)\s+)+|at\s+|for\s+)(?:only\s+|just\s+|about\s+)?(?>{_SUM}){_EACH}?(?!\s*(?:%|per\s?cent|k\b))")
_NOT_ONCE = rf"(?!\s*(?:%|per\s?cent|k\b|{_PERIOD.format('x').replace('?P<x>', '?:')}))"
#: "If I sell 40 mugs for £400": all of them or each? Nobody can tell.
_TOGETHER = re.compile(rf"(?i)(?<![\d.,$€£₹])\b\d[\d,]*(?:\s+{_THING})?\s+for\s+(?>{_SUM})(?!{_EACH})")
#: "each costs me £6 to make", "a mug costs £6", "materials cost £6 a mug", "I buy them for £6". A stall that costs £200 a month is another sum.
_COST = re.compile(rf"(?i)\b(?:(?:each|every)(?:\s+(?:one|(?P<subject>{_THING}?)))?|it|they|one|that|which|and|(?:an?|the)\s+(?P<subject2>{_THING}?)|making\s+(?:one|them|it|each))\s+costs?\s+(?:me\s+|us\s+)?(?:about\s+|around\s+|only\s+|just\s+)?(?>{_SUM}){_NOT_ONCE}"
                   rf"(?:\s*(?:each|apiece|a\s+piece|per\s+(?:piece|unit|item)|(?:an?|per)\s+{_ONE}))?(?:\s+to\s+(?:make|buy|produce|print|bake|get|source|build|order|prepare))?(?:\s+(?:each|apiece|in\s+materials?))*"
                   rf"|\bcosts?\s+(?:me\s+|us\s+)?(?>{_SUM2})\s*(?:each|apiece|a\s+piece|per\s+(?:piece|unit|item)|(?:an?|per)\s+{_ONE})(?:\s+to\s+(?:make|buy|produce|print|bake|get|source|build|order|prepare))?")
_BOUGHT = re.compile(rf"(?i)\b(?:buy|bought|order|source|make|bake|print|produce)\s+(?:them|it|one|each|(?:an?|the)\s+(?P<subject>{_THING}?))\s+(?:in\s+)?(?:at|for)\s+(?>{_SUM}){_NOT_ONCE}(?:\s*(?:each|apiece|a\s+piece))?")
_DAYS = re.compile(r"(?i)\b(?P<n>[1-7])\s+days\s+(?:an?|per|each|every)\s+week\b")
_GOAL = re.compile(rf"(?i)\b(?:to|and|i\s+(?:want|need)(?:\s+to)?)\s+(?:make|earn|get|reach|bring\s+in|take\s+in|keep|have)\s+(?>{_SUM})(?!\s*k\b)(?:\s+{_PERIOD.format('of')}|\s+(?P<ly>daily|weekly|monthly|yearly))?")
#: "How many tune-ups at 45 euros do I need for 1500 a month?": the sum stands after "for".
_GOAL_FOR = re.compile(rf"(?i)\b(?:need|sell|do)\s+(?:(?:to\s+)?(?:sell|do)\s+)?for\s+(?>{_SUM})(?!\s*k\b)(?!{_EACH})(?:\s+{_PERIOD.format('of')})?")
_COUNTED = re.compile(rf"(?i)(?<![\d.,$€£₹:])\b(?P<n>(?>\d[\d,]*))(?!\.\d)(?!\s+{_MEASURE})(?:\s+(?:of\s+(?:them|those|these)|(?P<thing>{_THING})))?(?:\s+{_PERIOD.format('in')})?")
_HOW_MANY = re.compile(rf"(?i)\bhow\s+many\b(?:\s+(?P<thing>{_THING}))?")
#: What is asked for: what comes in and what is kept, or what it comes to.
_BRINGS = re.compile(r"(?i)\b(?:how\s+much|what(?:'s|\s+is|\s+are|\s+do(?:es)?|\s+would|\s+will|\s+can|\s+could|\s+did|\s+should)?)\b.*?\b(?:earn\w*|mak(?:e|ing)|made|gets?|keep|left|have|tak(?:e|ing)\s+in|bring\w*|profit|income|revenue|turnover|takings|come\s+to|that|it|charge|invoice|bill|total|cost)\b|\bwhat(?:'s|\s+is|\s+are|\s+would)\s+(?=\d)")
_EARNS = re.compile(r"(?i)\b(?:earn\w*|mak(?:e|ing)|made|gets?|keep|left|tak(?:e|ing)\s+in|bring\w*|profit|income|revenue|turnover|takings|sell|selling|sold)\b")
_BUYS = re.compile(r"(?i)\b(?:buy|buying|bought|order|ordered|ordering)\b")
_WHEN = re.compile(rf"(?i)\b(?:in\s+)?{_PERIOD.format('of')}|\b(?P<ly>daily|weekly|monthly|yearly|annual(?:ly)?)\b")
_LONG = {"daily": "day", "weekly": "week", "monthly": "month", "yearly": "year", "annual": "year", "annually": "year"}
_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
_SPELLED = re.compile(rf"(?i)\b(?:{'|'.join(_WORDS)})\b")
#: Something this sum doesn't know: left to the brain. "What can I make for 8 people at 5 euros each?" is about dinner.
_MORE = re.compile(r"(?i)%|\b(?:tax(?:es|ed)?|vat|gross|net|after|expenses?|costs?\s+of|fees?|commissions?|per\s?cent|discounts?|free|holidays?|vacations?|(?:weeks?|months?|days?)\s+off|sick|overtime|bonus|rent|wages?|salary|mortgage|loan|average|usual|compared?|better|worse|than|half|halves|"
                   r"twice|double|except|minus|plus|deposits?|refund\w*|interest|invest\w*|shipping|postage|deliver\w*|hours?|another|extra|other|crypto|bet|odds|calories|kcal|spend|spent|pay|paid|owes?|owed|cook\w*|dinner|lunch|breakfast|meals?|recipes?|eat|food|should\s+i\s+make|k)\b")


def _long(match: re.Match[str] | None, name: str) -> str:
    if match is None:
        return ""
    said = str(match.groupdict().get(name) or match.groupdict().get("ly") or "").lower()
    return _LONG.get(said, said)


def _money_in(match: re.Match[str]) -> tuple[float, str]:
    """The amount and its currency, from whichever of the two places of the pattern was said."""
    parts = match.groupdict()
    if parts.get("amount") is None and parts.get("amount2") is not None:
        again = re.fullmatch(rf"(?i){_SUM}", "".join((parts.get("sign2") or "", parts["amount2"], f" {parts['unit2']}" if parts.get("unit2") else "")))
        if again is not None:
            match = again
    amount, unit = _amount(match)
    return float(amount), unit


def _read(text: str) -> dict[str, Any] | None:
    """{"pairs": [[how many, what, price, "a walk"]], "cost", "in", "days", "asked", "goal", "of", "currency"}, or None when something is left over."""
    rest, units, said = text, [], {"pairs": [], "cost": 0.0, "in": "", "days": 0, "asked": "", "rate": ""}  # type: tuple[str, list[str], dict[str, Any]]

    def without(match: re.Match[str]) -> str:
        return f"{rest[:match.start()]} ; {rest[match.end():]}"

    if match := _DAYS.search(rest):
        said["days"], rest = int(match["n"]), without(match)
    whose = ""
    if match := _COST.search(rest) or _BOUGHT.search(rest):
        said["cost"], unit = _money_in(match)
        whose = " ".join((match.groupdict().get("subject") or match.groupdict().get("subject2") or "").lower().split())
        units.append(unit)
        rest = without(match)
    many = _HOW_MANY.search(rest)
    if many and (match := _GOAL.search(rest) or _GOAL_FOR.search(rest)):
        said["goal"], unit = _money_in(match)
        said["of"] = _long(match, "of")
        units.append(unit)
        rest = without(match)
    sure = bool(re.search(r"(?i)\b(?:sell\w*|sold|charg\w+|prices?|each|apiece)\b", text))      # "3 walks at 5" without a currency may be a time
    for match in reversed(list(_PAIR.finditer(rest)) if not many else []):
        price, unit = _money_in(match)
        units.append(unit)
        said["pairs"].insert(0, [int(match["n"].replace(",", "")), " ".join((match["thing"] or "").lower().split()), price, (match["one"] or match["one2"] or "").lower()])
        if match["in"] and match["rate"] or said["in"] and (match["in"] or match["rate"]) and _long(match, "in") + _long(match, "rate") != said["in"]:
            return None
        said["rate"] = (match["rate"] or "").lower() or said["rate"]
        said["in"] = _long(match, "in") or (match["rate"] or "").lower() or said["in"]
        sure = sure or bool(match["one"] or match["one2"])
        rest = without(match)
    if not said["pairs"]:
        if not many and _TOGETHER.search(rest):
            return None
        prices = list(_PRICE.finditer(rest))
        clear = [match for match in prices if _money_in(match)[1]]
        prices = clear if len(clear) == 1 else prices
        if len(prices) != 1:
            return None
        price, unit = _money_in(prices[0])
        units.append(unit)
        thing, one, rest = prices[0]["thing"] or "", (prices[0]["one"] or "").lower(), without(prices[0])
        if many:
            said["pairs"] = [[0, " ".join((many["thing"] or thing).lower().split()), price, one]]
        else:
            counts = list(_COUNTED.finditer(rest))
            if len(counts) != 1:
                return None
            said["pairs"] = [[int(counts[0]["n"].replace(",", "")), " ".join((counts[0]["thing"] or thing).lower().split()), price, one]]
            said["in"], rest = _long(counts[0], "in"), without(counts[0])
    known = {unit for unit in units if unit}
    if not known and not sure or whose and _alike(whose) not in {_alike(word) for _n, thing, _price, one in said["pairs"] for word in (thing, one)}:
        return None
    if said["days"] and not said["in"] and not many:                     # "8 walks at 12 euros, 5 days a week"
        said["in"] = "day"
    if re.search(r"\d", rest) or _MORE.search(rest) or len(known) > 1 or many and "goal" not in said:
        return None
    if any(price <= 0 for _n, _thing, price, _one in said["pairs"]) or not many and any(n < 1 for n, _thing, _price, _one in said["pairs"]) or said["cost"] and len(said["pairs"]) > 1:
        return None
    said["asked"], said["rest"], said["currency"] = _long(_WHEN.search(rest), "of"), rest, next(iter(known), "")
    return said


def _alike(thing: str) -> str:
    """ "mugs" and "a mug" are the same thing."""
    last = thing.split()[-1] if thing.split() else ""
    return re.sub(r"(?:ies|y)$", "i", last) if re.search(r"(?:ies|y)$", last) else re.sub(r"(?<=[a-z]{2})(?:es|s)$", "", last)


def _a(word: str) -> str:
    return f"{'an' if word[:1] in 'aeiou' else 'a'} {word}"


def _pieces(pair: list[Any], money: Any, period: str = "", rate: str = "") -> str:
    """ "8 dogs a day at €12 a walk", "40 mugs at £18 each", "3 clients at €300 a month each"."""
    n, thing, price, one = pair
    each = f" {_a(one)}" if one and one not in ("one", "piece") else " each" if n > 1 else ""
    if rate:
        return f"{shown(float(n))}{f' {thing}' if thing else ''} at {money(price)} a {rate}{each}"
    return f"{shown(float(n))}{f' {thing}' if thing else ''}{f' a {period}' if period else ''} at {money(price)}{each}"


def _weeks(period: str, days: float) -> float:
    """How often the period comes in a week."""
    return {"day": days, "week": 1.0, "month": 1 / WEEKS_PER_MONTH, "year": 1 / 52}[period]


def _told(sums: dict[str, Any]) -> str:
    money = lambda value: _amount_of(value, sums.get("currency", ""))
    if "goal" in sums:
        return _how_many(sums, money)
    pairs, cost = sums["pairs"], sums["cost"]
    total = sum(n * price for n, _thing, price, _one in pairs)
    kept = total - cost * pairs[0][0] if cost else total
    period = sums["in"] or sums["asked"]
    listed = " and ".join(_pieces(pair, money, period if number == 0 and not cost else "", sums.get("rate", "")) for number, pair in enumerate(pairs)) if len(pairs) < 3 else ", ".join(_pieces(pair, money) for pair in pairs)
    brings = "brings" if len(pairs) == 1 and pairs[0][0] == 1 else "bring"
    if cost:
        keeps = f"you {'keep' if kept >= 0 else 'lose'} {money(abs(kept))}{f' a {period}' if period else ''}"
        first = f"{listed[:1].upper()}{listed[1:]} {brings} {money(total)}{f' a {period}' if period else ''}. {'It costs' if pairs[0][0] == 1 else f'They cost {money(cost * pairs[0][0])}, {money(cost)}'}{f' {money(cost)}' if pairs[0][0] == 1 else ' each'}, so {keeps}"
        first += f": {money(abs(pairs[0][2] - cost))} on each one." if pairs[0][0] > 1 else "."
    else:
        first = f"{listed} {brings} {money(total)}{f' a {period}' if period else ''}."
    if not period:
        return f"{first} That is before tax{' and your other costs' if cost else ' and your costs'}." if not sums.get("neutral") else first.replace(f" {brings} ", " come to " if brings == "bring" else " comes to ", 1)
    days, longer = sums["days"] or 5, {}
    week = kept * _weeks(period, days)
    for name, value in (("day", kept if period == "day" else None), ("week", week), ("month", week * WEEKS_PER_MONTH), ("year", week * 52)):
        if value is not None and name != period:
            longer[name] = f"{money(abs(value))} a {name}"
    if period in ("month", "year"):
        longer = {name: value for name, value in longer.items() if name in ("year", "month")}
    wanted = sums["asked"] if sums["asked"] in longer else ""
    listed_longer = [longer[name] for name in longer if name != wanted]
    by_day = f"with {shown(float(days))} day{'s' if days > 1 else ''} a week" if period == "day" else ""
    rest = " and ".join([", ".join(listed_longer[:-1]), listed_longer[-1]] if len(listed_longer) > 1 else listed_longer)
    left = "leaves" if cost and kept >= 0 else "is"
    if wanted:
        second = f"{f'{by_day[:1].upper()}{by_day[1:]} that' if by_day else 'That'} {left} **{longer[wanted]}**{f', which is {rest}' if rest else ''}."
    else:
        second = f"{f'{by_day[:1].upper()}{by_day[1:]} that' if by_day else 'That'} {left} {rest}." if rest else ""
    asked_days = " Tell me if it is another number of days, and I work it out again." if period == "day" and not sums["days"] and wanted else ""
    return " ".join(part for part in (first, second) if part) + f" All of it before tax and your {'other ' if cost else ''}costs.{asked_days}"


def _how_many(sums: dict[str, Any], money: Any) -> str:
    _n, thing, price, one = sums["pairs"][0]
    cost, goal, of = sums["cost"], sums["goal"], sums["of"] or sums["asked"]
    margin = price - cost
    if margin <= 0:
        return f"No number of them gets you there: each brings {money(price)} and costs {money(cost)}."
    need = math.ceil(goal / margin - 1e-9)
    things = thing or (f"{one}s" if one and one not in ("one", "piece") else "of them")
    if need == 1:
        things = things.removesuffix("s") if thing and not thing.endswith("ss") else things
    first = f"{shown(float(need))} {things}{f' a {of}' if of else ''}: "
    first += f"each brings {money(price)} and costs {money(cost)}, so {shown(float(need))} of them leave {money(need * margin)}" if cost else f"at {money(price)} {_a(one) if one and one not in ('one', 'piece') else 'each'} they bring {money(need * price)}"
    first += f" ({shown(float(need - 1))} {'leave' if cost else 'bring'} {money((need - 1) * margin)})." if need > 1 and need * margin > goal + .005 else "."
    if of in ("month", "year"):
        a_week = need / (WEEKS_PER_MONTH if of == "month" else 52)
        first += f" That is about {shown(round(a_week, 1) if a_week < 20 else float(round(a_week)))} a week" + (f", or {shown(round(a_week / 5, 1))} a day with 5 days a week." if a_week >= 5 else ".")
    elif of == "week" and need >= 5:
        first += f" That is {shown(round(need / 5, 1))} a day with 5 days a week."
    return f"{first} It is before tax and your {'other ' if cost else ''}costs."


def _goes_on(said: str, before: dict[str, Any]) -> dict[str, Any] | None:
    """"And at 15 euros?", "with 10 walks?", "what if each costs me 8?", "and in a year?" after such a sum."""
    if len(before["pairs"]) != 1 or _MORE.search(re.sub(r"(?i)\b(?:per\s?cent|half|double|twice)\b|%", "", said)):
        return None
    now, rest = {**before, "pairs": [list(before["pairs"][0])], "rest": ""}, said
    if (match := _BY.search(rest)) or _DOUBLES.search(rest):
        if not re.search(r"(?i)\bprices?\b|\bcharge\b|\bit\b", rest):
            return None
        if match:
            way, share = (match["way"] or match["how"]).lower(), float(match["n"] or match["m"]) / 100
            factor = 1 - share if re.match(r"(?:lower|reduc|cut|drop|less|down|cheaper)", way) else 1 + share
        else:
            factor = {"double": 2.0, "twice": 2.0, "triple": 3.0}.get(_DOUBLES.search(rest)["how"].lower(), .5)        # type: ignore[index]
        now["pairs"][0][2] = round(now["pairs"][0][2] * factor, 2)
        return now if now["pairs"][0][2] > 0 else None
    changed = False
    if match := _DAYS.search(rest):
        now["days"], rest, changed = int(match["n"]), f"{rest[:match.start()]} {rest[match.end():]}", True
    if match := _COST.search(rest):
        amount, unit = _money_in(match)
        if unit and now["currency"] and unit != now["currency"]:
            return None
        now["cost"], rest, changed = amount, f"{rest[:match.start()]} {rest[match.end():]}", True
    if match := _PRICE.search(rest):
        amount, unit = _money_in(match)
        if amount <= 0 or unit and now["currency"] and unit != now["currency"]:
            return None
        now["pairs"][0][2], now["currency"] = amount, now["currency"] or unit
        rest, changed = f"{rest[:match.start()]} {rest[match.end():]}", True
    if "goal" in now and (match := re.search(rf"(?i)\b(?:make|earn|want|get|reach|keep|have|for)\s+(?>{_SUM})(?!\s*k\b)(?:\s+{_PERIOD.format('of')})?", rest)):
        now["goal"], unit = _money_in(match)
        now["of"], rest, changed = _long(match, "of") or now["of"], f"{rest[:match.start()]} {rest[match.end():]}", True
    if (match := _COUNTED.search(rest)) and "goal" not in now:
        thing = " ".join((match["thing"] or "").lower().split())
        if int(match["n"].replace(",", "")) < 1 or not (thing or re.search(r"(?i)\b(?:with|sell|do|make|only|if\s+i)\b", rest)):
            return None
        now["pairs"][0][0], now["pairs"][0][1] = int(match["n"].replace(",", "")), thing or now["pairs"][0][1]
        now["in"] = _long(match, "in") or now["in"]
        rest, changed = f"{rest[:match.start()]} {rest[match.end():]}", True
    if re.search(r"\d", rest):
        return None
    if period := _long(_WHEN.search(rest), "of"):
        now["in"] = now["in"] or now["asked"]
        now["asked"], changed = period, True
    return now if changed else None


#: "I have 340 euros and buy 3 lamps at 45 euros each. How much do I have left?"
_HAVE = re.compile(rf"(?i)^(?:(?:so|ok|okay|if|say|suppose)[\s,]+)*i(?:'ve\s+got|\s+(?:have|had|got|have\s+got|start(?:ed)?\s+with|pay\s+with|paid\s+with))\s+(?>{_SUM})")
_LEFT = re.compile(r"(?i)\b(?:how\s+much|what)\b[^.?!]*\b(?:left(?:\s+over)?|remains?|remaining|change|still\s+have)\b")
_SPENT = re.compile(rf"(?i)\b(?:spend|spent|pay|paid|give|gave|costs?|for)\s+(?:another\s+|about\s+)?(?>{_SUM2})(?!\s*(?:%|per\s?cent|k\b))")


def _what_is_left(said: str) -> dict[str, Any] | None:
    """What is left of a sum after so many pieces at a price; None as soon as another figure is in the sentence."""
    start = _HAVE.match(said)
    if not start or not _LEFT.search(said) or re.search(r"(?i)\b(?:tax|vat|discount|tip|interest|off|percent|per\s?cent|half|third|quarter)\b|%", said):
        return None
    have, unit = _money_in(start)
    rest, units, costs = said[start.end():], [unit], []
    for match in reversed(list(_PAIR.finditer(rest))):
        if match["in"] or match["rate"]:
            return None
        price, unit = _money_in(match)
        units.append(unit)
        costs.insert(0, (match.start(), [int(match["n"].replace(",", "")), " ".join((match["thing"] or "").lower().split()), price, (match["one"] or match["one2"] or "").lower()]))
        rest = rest[:match.start()] + " " * (match.end() - match.start()) + rest[match.end():]
    for match in reversed(list(_SPENT.finditer(rest))):
        price, unit = _money_in(match)
        units.append(unit)
        costs.append((match.start(), price))
        rest = rest[:match.start()] + " " * (match.end() - match.start()) + rest[match.end():]
    known = {unit for unit in units if unit}
    if not costs or len(known) > 1 or re.search(r"\d", rest) or not have:
        return None
    money = lambda value: _amount_of(value, next(iter(known), ""))
    parts = [cost for _place, cost in sorted(costs, key=lambda item: item[0])]
    total = sum(cost[0] * cost[2] if isinstance(cost, list) else cost for cost in parts)
    listed = " and ".join(_pieces(cost, money) if isinstance(cost, list) else money(cost) for cost in parts)
    left = have - total
    first = f"You have **{money(left)}** left." if left > 0 else "Nothing is left: it comes out even." if not left else f"You are **{money(-left)}** short."
    if len(parts) == 1 and not isinstance(parts[0], list):
        return {"say": f"{first} You had {money(have)}, and {money(total)} goes off it.", "sum": {}}
    return {"say": f"{first} {listed[:1].upper()}{listed[1:]} {'come' if len(parts) > 1 or isinstance(parts[0], list) and parts[0][0] != 1 else 'comes'} to {money(total)}, and you had {money(have)}.", "sum": {}}


def asked(text: str, last: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """{"say": the answer, "sum": {"pieces": its numbers}} for so many pieces at a price, or None. ``last``: the numbers of the message before."""
    said = " ".join(str(text or "").replace("’", "'").split())
    words = len(said.split())
    if not said or words > 45:
        return None
    said = _SPELLED.sub(lambda match: str(_WORDS[match[0].lower()]), said)
    if (left := _what_is_left(said)) is not None:
        return left
    before = dict(last or {}).get("pieces")
    if before and words <= 20 and _FOLLOWS.match(said):
        sums = _goes_on(said, before)
    elif not re.search(r"\d", said) or not (_BRINGS.search(said) or _HOW_MANY.search(said)):
        return None
    else:
        sums = _read(said)
        if sums is not None:
            sums["neutral"] = not _EARNS.search(said) or _BUYS.search(said) is not None and not sums["cost"]
    if sums is None:
        return None
    return {"say": _told(sums), "sum": {"pieces": {key: value for key, value in sums.items() if key != "rest"}}}
