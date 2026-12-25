"""A shop's plan in ordinary words: what it sells, what a month costs, what is paid once before the first sale.

"I want to open a small bakery: 3 euros per loaf, 90 loaves a day, 26 days a month, flour and energy 0.80 per loaf, rent 1200, wages 2100, ovens
18000. Play it 4000 times" was asked for its "delivery hours per month" after 38 seconds (2026-12-24): a bakery has customers over the counter,
not leads. app/plan_in_words.py reads the other numbers of a plan, app/business_simulation.py plays it.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from app.own_books import _SUM, _amount

WEEKS_PER_MONTH = 52 / 12
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
         "eighty": 80, "hundred": 100}
N = rf"(?P<n>\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?|{'|'.join(WORDS)})"
IS = r"(?:\s*(?:is|are|of|at|:|=|to|about|around|roughly))*\s*"
SALE = r"(?:sales?|customers?|clients?|projects?|sites?|websites?|shoots?|orders?|jobs?|pieces?|units?|gigs?|logos?|bookings?|sessions?|commissions?|deals?|contracts?|items?|products?|buyers?|lessons?|articles?|repairs?|cakes?|visits?|videos?|designs?|products?q)"
EACH = rf"(?:\s*(?:each|apiece|(?:per|for\s+(?:each|every|one|an?)|an?)\s+{SALE}))"
#: What is sold, once its own name ("loaf", "mugs") has been taken out of the sentence.
A_THING, THINGS = "productq", "productsq"

#: The days a shop is open in a month when they say "90 a day" and no days: six a week.
OPEN_DAYS = 26
_PER = r"(?:a|an|per|each|every|/)\s*"
_PERIOD, _NO_PERIOD = rf"{_PER}(?P<per>day|week|month|year)\b", rf"(?!\s*{_PER}(?:day|week|month|year|hour)\b)"
_DIGITS = r"(?!\d|[.,]\d)"                                                    # the whole figure and not its first half
_WHOLE = rf"{_DIGITS}(?!{EACH})"                                              # and none "per loaf"
_COSTS = r"(?:\s+(?:will\s+)?costs?(?:\s+(?:me|us))?)?"
_FEW = r"(?:(?:about|around|roughly|some|maybe|only|up\s+to|the|my|our|an?|new|of|in|for|on)\s+)*"
_MONTHLY = r"(?:rents?|leases?|wages?|salar(?:y|ies)|payroll|staff|employees?|helpers?|electricity|power|energy|gas|water|utilities|heating|insurance|internet|phone|software|subscriptions?|accountant|accounting|bookkeeping|cleaning|loans?|hosting|studio|office|overheads?|(?:fixed|running|monthly)\s+(?:costs?|expenses))"
_ONCE = r"(?:ovens?|(?:coffee\s+|espresso\s+)?machines?|machinery|equipment|kiln|furniture|fittings|fit-?out|renovation|refurbishment|set-?up|(?:start-?up|starting|opening|initial|one-?time|one-?off)\s+(?:costs?|money|stock)|investment|van|truck|vehicle|trailer|cart|fridges?|freezers?|counter|deposit|first\s+stock|permits?|licen[cs]es?)"
_ADS = r"(?:ads?|advertising|marketing)"
_NO_COST = rf"(?:price|fee|earn\w*|makes?|making|wants?|needs?|like|target|goal|profit|income|revenue|sell\w*|sold|turnover|gets?|got|have|has|had|charg\w*|for|at|i|we|you|he|she|they|it|that|this|which|with|about|around|leads?|hours?|days?|clear|keep|take|bring\w*|plan|model|is|are|of|to|and|or|so|then|expect\w*|{SALE})"
_CREW = r"(?:employees?|helpers?|workers?|people|staff|assistants?|bakers?|baristas?|cooks?|drivers?|cleaners?)"
_EVERY_MONTH = tuple(re.compile(f"(?i){pattern}") for pattern in (
    rf"\b(?P<count>\d{{1,2}}|{'|'.join(WORDS)})\s+(?P<what>{_CREW})\s+(?:at|for|with|paid|earning|on|getting|who\s+get|costs?(?:\s+me)?)\s+(?:each\s+)?{_SUM}{_DIGITS}(?!\s*(?:each\s+)?(?:an?|per|/)\s*hour)(?:\s*(?:each|apiece))?(?:\s*{_PERIOD})?",
    rf"\b(?P<what>{_MONTHLY}|{_ONCE}|{_ADS}){_COSTS}{IS}{_SUM}{_WHOLE}\s*{_PERIOD}",
    rf"{_SUM}{_WHOLE}\s*{_PERIOD}\s*{_FEW}(?P<what>{_MONTHLY}|{_ONCE}|{_ADS})\b",
    rf"\b(?P<what>{_MONTHLY}){_COSTS}{IS}{_SUM}{_WHOLE}{_NO_PERIOD}",
    rf"{_SUM}{_WHOLE}\s+{_FEW}(?P<what>{_MONTHLY})\b(?!\s+(?:per|for\s+each|\d))",
    rf"(?:^|(?<=[;,.:])|\band\b)\s*(?:(?:the|my|our|an?)\s+)?(?P<what>(?!{_NO_COST}\b)[a-z][\w'-]*(?:\s+(?!{_NO_COST}\b)[a-z][\w'-]*)?){_COSTS}{IS}{_SUM}{_WHOLE}\s*{_PER}(?P<per>week|month|year)\b"))
_AT_THE_START = tuple(re.compile(f"(?i){pattern}") for pattern in (
    rf"(?:\b(?:\d{{1,2}}|{'|'.join(WORDS)}|the|my|an?|new)\s+)*\b{_ONCE}(?:\s+(?:and|&)\s+{_ONCE})?{_COSTS}{IS}{_SUM}{_WHOLE}{_NO_PERIOD}",
    rf"{_SUM}{_WHOLE}\s+{_FEW}{_ONCE}\b", rf"{_SUM}{_WHOLE}\s+(?:once|one-?time|up\s*front|(?:in\s+order\s+)?to\s+(?:start|open|set\s+up|begin|get\s+started))\b"))
_DAYS = re.compile(rf"(?i)\b(?:open\s+|on\s+|for\s+)*{N}\s*(?:(?:working|open|opening|business|trading|market)\s+)?days?\s*(?:{_PER}|in\s+a\s+|of\s+(?:the|each|every)\s+)(?P<per>month|week)\b")
_ANY_DAY = ((re.compile(r"(?i)\b(?:open\s+)?(?:every\s+(?:single\s+)?day|daily|all\s+week)\b"), 7), (re.compile(r"(?i)\b(?:closed\s+(?:on\s+)?(?:sundays?|mondays?|one\s+day\s+a\s+week)|except\s+(?:on\s+)?sundays?)\b"), 6),
            (re.compile(r"(?i)\b(?:on\s+)?(?:weekdays(?:\s+only)?|(?:from\s+)?monday\s+to\s+friday|closed\s+(?:on|at)\s+(?:the\s+)?weekends?)\b"), 5))
_SOLD = tuple(re.compile(f"(?i){pattern}") for pattern in (
    rf"\b(?:sell(?:ing|s)?|sold|bak(?:e|es|ing)|serv(?:e|es|ing))\s+{_FEW}{N}(?:\s+{SALE})?\s*{_PERIOD}", rf"{N}\s+(?:{SALE}|sold|portions?|cups?|meals?|guests?|haircuts?)(?:\s+sold)?\s*{_PERIOD}",
    rf"\b(?:sales|sold)(?:\s+of)?{IS}{N}(?:\s+{SALE})?\s*{_PERIOD}", rf"(?:^|[,;:]\s*|\band\s+)(?:about\s+|around\s+|roughly\s+)?{N}\s*{_PER}(?P<per>day)\b(?=\s*(?:[,;.]|$|and\b|on\b|for\b))",
    rf"(?:{EACH}|\b{SALE})\s*[,;]?\s*(?:and\s+)?(?:about\s+|around\s+|roughly\s+)?{N}\s*{_PER}(?P<per>week|month)\b(?=\s*(?:[,;.]|$|and\b))"))
_HOURS = re.compile(rf"(?i){N}\s*(?:hours?|hrs?|h)\s*{_PER}day\b")
_NOT_STUFF = rf"(?:price|fee|at|for|is|are|of|about|around|roughly|only|sells?|selling|sold|charg\w+|ask\w*|makes?|making|gets?|earn|to|from|with|plus|or|and|then|them|it|an?|the|my|our|each|one|every|win\w*|acquisition|costs?|{_ADS}|{SALE})"
#: "Flour and energy 0.80 per loaf", "0.60 per cup for beans": what goes into one, by any name; "0.80 each to make" says so itself.
_INTO_ONE = tuple(re.compile(f"(?i){pattern}") for pattern in (
    rf"\b(?!{_NOT_STUFF}\b)[a-z][\w'-]*(?:\s+(?:and|&|or)\s+(?!{_NOT_STUFF}\b)[a-z][\w'-]*)?(?:\s+costs?(?:\s+(?:me|us))?)?{IS}{_SUM}{_DIGITS}{EACH}",
    rf"{_SUM}{_DIGITS}{EACH}\s+(?:of|for|in|on)\s+(?:the\s+|my\s+)?(?!{_NOT_STUFF}\b)[a-z][\w'-]*(?:\s+(?:and|&)\s+[a-z][\w'-]*)?"))
_MADE = r"\s+to\s+(?:make|produce|bake|buy|cook|roast|print)\b(?:\s+(?:each|one|it)\b)?"
_TO_MAKE = tuple(re.compile(f"(?i){pattern}") for pattern in (
    rf"\b{SALE}\s+costs?\s+(?:me\s+|us\s+)?(?:about\s+|around\s+)?{_SUM}{_DIGITS}{_MADE}", rf"\b(?:it\s+)?costs?\s+(?:me\s+|us\s+)?(?:about\s+|around\s+)?{_SUM}{_DIGITS}{_MADE}",
    rf"{_SUM}{_DIGITS}(?:\s+(?:each|apiece))?{_MADE}"))
_PRICED = tuple(re.compile(f"(?i){pattern}") for pattern in (rf"(?:^|[;,.:]|\band\b)\s*(?:each\s+|all\s+)?(?:at|for)\s+{_SUM}{_DIGITS}{_NO_PERIOD}", rf"\bproductsq?\s*[:=,-]?\s*{_SUM}{_DIGITS}{_NO_PERIOD}"))
_ANY_EACH = re.compile(rf"(?i)(?:\b[a-z][\w'-]*\s+)?{_SUM}{_DIGITS}{EACH}")
_MY_HOUR = re.compile(rf"(?i)\b(?:at|for|worth)\s+{_SUM}\s*(?:an?|per|/)\s*hour\b")


def number(said: str) -> float:
    return float(WORDS[said.lower()]) if said.lower() in WORDS else float(said.replace(",", ""))


def a_month(value: float, per: str | None, days: float = OPEN_DAYS) -> float:
    return value * {"day": days, "week": WEEKS_PER_MONTH, "year": 1 / 12}.get(str(per or "month").lower(), 1)


def open_days(text: str) -> float:
    """The days a month they are open, as they say it; 0 when they don't."""
    if match := _DAYS.search(text):
        return number(match["n"]) * (WEEKS_PER_MONTH if match["per"].lower() == "week" else 1)
    return next((days * WEEKS_PER_MONTH for said, days in _ANY_DAY if said.search(text)), 0.0)


class ShopWords:
    """The numbers of a shop in a sentence, and the sentence without them."""

    def __init__(self, text: str, percent: bool = False) -> None:
        self.rest, self.currency = text, ""
        self.found: dict[str, float] = {}
        #: Every monthly cost by its name, for "what if the rent is 900?": the wages stay.
        self.parts: dict[str, float] = {}
        said = open_days(text)
        self.days, self.guessed_days = said or OPEN_DAYS, False
        for pattern in _EVERY_MONTH:
            self._take(pattern, self._monthly)
        for pattern in _AT_THE_START:
            self._take(pattern, self._once)
        if self.parts:
            self.found["fixed_cost"] = round(sum(self.parts.values()), 2)
        for pattern in _SOLD:
            if match := pattern.search(self.rest):
                self.found["monthly_sales"] = float(round(a_month(number(match["n"]), match["per"], self.days)))
                self.guessed_days = match["per"].lower() == "day" and not said
                self.rest = f"{self.rest[:match.start('n')]} ; {self.rest[match.end():]}"
                break
        self.into_one: list[float] = []
        self.to_make: list[float] = []
        self.counts = "monthly_sales" in self.found and not percent             # "40 customers a day, 10 percent buy" are people who come by
        if not self.counts:
            return
        if match := _HOURS.search(self.rest):
            self.found["capacity_hours"] = round(number(match["n"]) * self.days, 1)
            self.rest = f"{self.rest[:match.start()]} ; {self.rest[match.end():]}"
        self.rest = _DAYS.sub(" ; ", self.rest, count=1)
        for pattern in _PRICED:                                                 # "12 haircuts a day at 30 euros"
            if match := pattern.search(self.rest):
                self.found["price"] = self._money(match)[0]
                self.rest = f"{self.rest[:match.start()]} ; {self.rest[match.end():]}"
                break
        for patterns, amounts in ((_TO_MAKE, self.to_make), (_INTO_ONE, self.into_one)):
            for pattern in patterns:
                self._take(pattern, lambda match, amounts=amounts: self._sum(match, amounts))

    def _take(self, pattern: re.Pattern[str], use: Callable[[re.Match[str]], bool]) -> None:
        self.rest = pattern.sub(lambda match: " ; " if use(match) else match[0], self.rest)

    def _money(self, match: re.Match[str]) -> tuple[float, bool]:
        """(the amount, whether it is surely money and not "3 employees" or "1 oven")."""
        amount, unit = _amount(match)
        self.currency = self.currency or unit
        return float(amount), bool(unit) or float(amount) >= 20

    def _monthly(self, match: re.Match[str]) -> bool:
        said = match.groupdict()
        value, sure = self._money(match)
        if not (sure or said.get("per")):
            return False
        name = " ".join(said["what"].lower().split())
        self.parts[name] = self.parts.get(name, 0.0) + a_month(value, said.get("per"), self.days) * (number(said["count"]) if said.get("count") else 1)
        return True

    def _once(self, match: re.Match[str]) -> bool:
        value, sure = self._money(match)
        if sure:
            self.found["start_cost"] = self.found.get("start_cost", 0.0) + value
        return sure

    def _sum(self, match: re.Match[str], amounts: list[float]) -> bool:
        amounts.append(self._money(match)[0])
        return True

    def finish(self, found: dict[str, str], rest: str, as_said: Callable[[float], str]) -> str:
        """Price and cost of one piece, from what is left when the plain ways of saying them have been read."""
        def take(pattern: re.Pattern[str]) -> float | None:
            nonlocal rest
            if (match := pattern.search(rest)) is None:
                return None
            rest = f"{rest[:match.start()]} ; {rest[match.end():]}"
            return self._money(match)[0]

        costs = list(self.into_one)
        while "price" in found and (other := take(_ANY_EACH)) is not None:       # the price is known, so another sum per piece is a cost
            costs.append(other)
        if "price" not in found and costs:                                      # "coffee 3 euros each, beans 0.60 per cup": the larger is the price
            found["price"] = as_said(max(costs))
            costs.remove(max(costs))
        elif len(costs) == 1 and "price" in found and costs[0] > float(found["price"]):
            costs, found["price"] = [float(found["price"])], as_said(costs[0])
        if spent := sum(costs) + sum(self.to_make):
            found["direct_cost"] = as_said(round(spent + float(found.get("direct_cost") or 0), 2))
        if "hourly_value" not in found and (worth := take(_MY_HOUR)) is not None:
            found["hourly_value"] = as_said(worth)
        return rest


def fixed_after(plan: dict[str, Any], before: dict[str, float], said: dict[str, float]) -> float:
    """A month's costs after "what if the rent is 900?": the rent changes, the wages stay; "fixed costs 3000" is all of them."""
    whole = [value for name, value in said.items() if re.search(r"cost|expens|overhead", name)]
    if whole or not before:
        return sum(said.values())
    return round(float(plan.get("fixed_cost") or 0) + sum(value - before.get(name, 0.0) for name, value in said.items()), 2)
