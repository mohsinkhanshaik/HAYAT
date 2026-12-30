"""Who saves: a reply that names two costs and then says that the dearer one saves money.

"Over a year, the 50 GB plan costs $774 while the 10 GB plan costs $295.20 — so the bigger plan saves you about $478.80 annually" (live, 29 December 2026): both costs and the
difference are right, and the advice is the wrong way round. So was "you'd save 6 credits with the day pass", which was the dearer way (practice, 28 December). Only what is certain is put
right: the reply names exactly two costs, the claim holds their difference, and what it praises can be told to be the dearer one of the two.
"""
from __future__ import annotations

import re

_AMOUNT = r"[$€£₹]?\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:€|£|₹|euros?|dollars?|pounds?|rupees?|credits?))?"
_COST = re.compile(rf"(?i)(?P<name>(?:\b(?:the|a|an|your|each|\d+)\s+|\b)(?:[\w$€£.'’/-]+\s+){{0,6}}?[\w.'’/-]+)\s+(?:would\s+|will\s+)?(?:costs?|comes?\s+(?:out\s+)?(?:to|at)|totals?|adds?\s+up\s+to|is|are|runs?\s+(?:to|you))\s+"
                   rf"(?:you\s+)?(?:about\s+|around\s+|only\s+|just\s+)?(?P<amount>{_AMOUNT})(?![\w%]|[.,]\d)")
_CLAIM = re.compile(r"(?i)\b(?:save[sd]?|saving|cheaper|costs?\s+(?:you\s+)?less)\b")
#: Where one statement ends and the next begins: a sentence, or what follows a dash, a semicolon or ", so".
_BETWEEN = re.compile(r"(?i)((?<=[.!?])\s+|\n+|\s*[—–;]\s*|,\s+(?=(?:so|which\s+means|meaning|and)\b))")
_SO = re.compile(r"(?i)^((?:so|which\s+means|that\s+means|meaning|and|therefore|thus)\s+(?:that\s+)?)?(.*?)([.!]?)$", re.S)
_BIGGER, _SMALLER = re.compile(r"(?i)\b(?:bigger|larger|biggest|largest|longer)\b"), re.compile(r"(?i)\b(?:smaller|smallest|shorter)\b")
_FIRST, _SECOND = re.compile(r"(?i)\b(?:first|former)\b"), re.compile(r"(?i)\b(?:second|latter)\b")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_LITTLE = frozenset("the a an your each one plan option offer and with for of you it is costs cost month year week day over per so while whereas but that this actually about".split())


def _value(text: str) -> float:
    found = _NUMBER.search(text)
    return float(found[0].replace(",", "")) if found else 0.0


def _words(text: str) -> set[str]:
    return {re.sub(r"['’]s$|s$", "", word) for word in re.findall(r"[\w'’]+", text.lower())} - _LITTLE


def _praised(text: str) -> str:
    """What a claim says it is that saves: before the verb, or behind "with" and "by taking" ("you'd save 6 with the day pass")."""
    if behind := re.search(r"(?i)\b(?:save[sd]?|saving)\b[^.]*?\b(?:with|by\s+(?:taking|choosing|buying|picking|going\s+(?:with|for))|on|if\s+you\s+(?:take|choose|buy|pick|go\s+with))\s+(?P<what>.+)", text):
        return behind["what"]
    return re.split(r"(?i)\b(?:would\s+|will\s+|could\s+)?(?:save[sd]?|saving|is|are|works?\s+out|comes?\s+out|costs?)\b", text)[0]


def _which(praised: str, names: list[str]) -> int | None:
    """The place of the cost that is praised among the two, or None when it cannot be told."""
    first, second = (_words(name) for name in names)
    said = _words(praised)
    hits = [len(said & (first - second)), len(said & (second - first))]
    if hits[0] != hits[1]:
        return 0 if hits[0] > hits[1] else 1
    if _FIRST.search(praised) or _SECOND.search(praised):
        return 0 if _FIRST.search(praised) else 1
    sizes = [_value(name) if _NUMBER.search(name) else None for name in names]
    if None not in sizes and sizes[0] != sizes[1] and (_BIGGER.search(praised) or _SMALLER.search(praised)):
        larger = 0 if sizes[0] > sizes[1] else 1
        return larger if _BIGGER.search(praised) else 1 - larger
    return None


def right_way_round(reply: str) -> str:
    """The reply with a claim put right that praises the dearer of two costs for what it saves."""
    text = str(reply or "")
    if "```" in text or not re.search(r"(?i)\b(?:sav(?:e|es|ed|ing)|cheaper|less)\b", text):
        return text
    costs = {}
    for match in _COST.finditer(text):
        name = re.sub(r"(?i)^.*\b(?:while|whereas|and|but|versus|vs\.?|so|for|over\s+a\s+\w+|a\s+(?:year|month|week))\s+(?=\S)", "", match["name"]).strip()
        costs.setdefault(" ".join(sorted(_words(name))) or name.lower(), (name, _value(match["amount"]), match["amount"].strip()))
    if len(costs) != 2:
        return text
    (one, x, _), (other, y, shown) = costs.values()
    gap = round(abs(x - y), 2)
    if not gap or not x or not y:
        return text
    dearer = 0 if x > y else 1
    pieces = _BETWEEN.split(text)
    for place in range(0, len(pieces), 2):
        lead, claim, stop = _SO.match(pieces[place]).groups()
        if not _CLAIM.search(claim) or re.search(r"(?i)\b(?:not|no|rather|instead|than|if\s+not|unless)\b|n['’]t\b", claim):
            continue
        amounts = [number for number in re.findall(_AMOUNT, claim) if abs(_value(number) - gap) <= max(.011, .005 * gap)]
        if amounts and _which(_praised(claim), [one, other]) == dearer:
            cheaper = (one, other)[1 - dearer]
            said = f"{cheaper} {'are' if re.search(r'(?i)[^s]s$', cheaper) else 'is'} {amounts[0].strip()} cheaper"
            before = pieces[place - 1] if place else ""
            begins = not lead and not re.search(r"[—–;,]", before)
            pieces[place] = f"{lead or ''}{said[:1].upper() + said[1:] if begins else said}{stop}"
    return "".join(pieces)
