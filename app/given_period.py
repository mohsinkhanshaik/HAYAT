"""An amount keeps the period it was given for: the difference of two monthly prices is a month's.

"Kestrel is $64.50 a month for 50 GB, and Brisk is $24.60 for 10 GB." was answered "Kestrel costs $39.90 more per year than Brisk" (28 December 2026). Of 90 replies to
amounts with a period, three held this slip, written by two builds of the brain, and nothing else in them was wrong. What is put right is certain: the person named one period only, the
amount is one they gave or the plain difference or sum of two, and it is no amount for a year that was worked out from one for a month.
"""
from __future__ import annotations

import re
from itertools import combinations
from typing import Iterable

_MONEY = r"[$€£₹¥]\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s?(?:[€£₹¥]|(?:dollars?|euros?|pounds?|quid|rupees?|bucks)\b)"
_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_PERIODS = {"day": 1.0, "week": 7.0, "month": 365 / 12, "year": 365.0}
_GIVEN = re.compile(rf"(?i)(?<![\w.,$€£₹¥])(?P<amount>{_MONEY}|{_NUMBER})\s*(?:(?:a|an|per|each|every)\s+|/\s?)(?P<period>day|week|month|year)\b")
_SAID = re.compile(rf"(?i)(?<![\w.,$€£₹¥])(?P<amount>{_MONEY})(?P<between>\**\s*(?:[a-z]+\s+){{0,3}}?(?:(?:a|per|each|every)\s+|/\s?))(?P<period>day|week|month|year)\b(?!['’]s|\s+(?:ago|old|later|earlier|contract|plan|deal|term|ticket|pass))")
#: A year has twelve months or 52 weeks, a week seven days or five working days, a month four weeks, 30 days or 22 working days.
_FACTORS = {frozenset(("month", "year")): (12,), frozenset(("week", "year")): (52,), frozenset(("day", "year")): (365, 250, 260), frozenset(("week", "month")): (4, 4.33, 52 / 12),
            frozenset(("day", "month")): (30, 31, 20, 21, 22, 365 / 12), frozenset(("day", "week")): (7, 5, 6)}
_CODE = re.compile(r"(?ms)^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$")
MOST = 12


def _value(amount: str) -> float:
    return round(float(re.sub(r"[^\d.]", "", amount).rstrip(".") or 0), 2)


def in_its_period(reply: str, said: Iterable[str], seen: str = "") -> str:
    """The reply with a period put right that contradicts the one the amounts were given for. ``said``: the person's own messages; ``seen``: whatever else was read for this reply."""
    texts = [str(text or "") for text in said]
    given = [(_value(match["amount"]), match["period"].lower()) for text in texts for match in _GIVEN.finditer(text)]
    periods = {period for _, period in given}
    if len(periods) != 1:
        return reply
    period = next(iter(periods))
    amounts = {value for value, _ in given} | {_value(match) for text in texts for match in re.findall(rf"(?i){_MONEY}", text)}
    if not 1 <= len(amounts) <= MOST:
        return reply
    plain = amounts | {round(abs(one - other), 2) for one, other in combinations(amounts, 2)} | {round(one + other, 2) for one, other in combinations(amounts, 2)}
    elsewhere = {(_value(match["amount"]), match["period"].lower()) for match in _GIVEN.finditer(str(seen or ""))}

    def put_right(match: re.Match[str]) -> str:
        value, other = _value(match["amount"]), match["period"].lower()
        if other == period or not value or value not in plain or (value, other) in elsewhere:
            return match[0]
        longer = _PERIODS[other] > _PERIODS[period]
        if any(abs((one * factor if longer else one / factor) - value) < .51 for one in plain - {value} for factor in _FACTORS[frozenset((other, period))]):
            return match[0]                                              # 120 a year, from 10 a month, where 120 was given as well
        return f"{match['amount']}{match['between']}{period if match['period'].islower() else period.capitalize()}"

    if _CODE.search(reply):
        return reply
    return _SAID.sub(put_right, reply)
