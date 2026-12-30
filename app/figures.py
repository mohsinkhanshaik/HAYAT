"""Figures in an answer that stand in nothing the answer rests on.

A program printed 2425 and the reply said 2,495; the formula beside it was right (exam, 28 December 2026). A slip like that cannot be seen by
reading the answer, and a language model asked to check itself does not see it either. It is found by comparing: every figure of an answer that
rests on results has to stand in one of them, in the request, or follow from a sum the answer shows.

Only figures of some length are compared (from three digits on, or with decimals); years, times, dates, small counts and round figures said as
"about" are left alone. What is found is no proof of a mistake, so the brain is shown the figures and looks again with the results in view.
"""
from __future__ import annotations

import re
from fractions import Fraction

_FIGURE = re.compile(r"(?<![\w.,/:#-])(?P<sign>[-−])?(?:US\$|[$€£₹¥])?\s?(?P<number>\d{1,3}(?:[, \u202f]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?P<scale>\s?(?:%|k\b|m\b|bn\b|million\b|billion\b|thousand\b))?(?![\w/:]|[.,]\d|-\d)")
_ANY = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_ABOUT = re.compile(r"(?i)(?:\b(?:about|around|roughly|approximately|nearly|almost|over|under|some|more\s+than|less\s+than|up\s+to|at\s+least)|[~≈<>])\s*$")
_CODE = re.compile(r"(?ms)^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$|`[^`\n]*`")
#: "All amounts are in thousands": 315 there is 315,000 in the reply (practice, 28 December 2026).
_SCALES = ((re.compile(r"(?i)\bin\s+(?:units\s+of\s+)?(?:\w+\s+)?hundreds?\b"), 100), (re.compile(r"(?i)\bin\s+(?:units\s+of\s+)?(?:\w+\s+)?thousands?\b|\b000s\b"), 1_000),
           (re.compile(r"(?i)\bin\s+(?:units\s+of\s+)?(?:\w+\s+)?millions?\b"), 1_000_000))
_EQUATION = re.compile(r"=\s*(?:US\$|[$€£₹¥])?\s?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)")


def _value(text: str) -> Fraction:
    return Fraction(re.sub(r"[^\d.]", "", text))


def _known(sources: list[str]) -> set[Fraction]:
    found: set[Fraction] = set()
    for source in sources:
        for number in _ANY.findall(source):
            try:
                found.add(_value(number))
            except (ValueError, ZeroDivisionError):
                continue
    return found


def unfounded(reply: str, sources: list[str], *, most: int = 6) -> list[str]:
    """The figures of a reply that none of the sources holds, as they are written, in order."""
    text = _CODE.sub(" ", str(reply or ""))
    known, shown = _known(sources), _known(_EQUATION.findall(text))                 # what follows an "=" is worked out by app/sums.py
    if not known:
        return []
    known |= {one * times for said, times in _SCALES if any(said.search(source) for source in sources) for one in list(known)}
    listed = [_value(match["number"]) for match in _FIGURE.finditer(text)]
    found: list[str] = []
    for match in _FIGURE.finditer(text):
        number = match["number"]
        digits, value = re.sub(r"\D", "", number), _value(number)
        decimals = len(number.partition(".")[2])
        if len(digits.lstrip("0")) < 3 or match["scale"] and not match["scale"].strip() == "%" or re.fullmatch(r"(?:19|20)\d\d", number) or _ABOUT.search(text[:match.start()]):
            continue
        slack = Fraction(1, 2 * 10 ** decimals)
        if any(abs(one - value) <= (slack if one.denominator != 1 or decimals else 0) for one in known | shown):
            continue
        if any(abs(one * 100 - value) <= slack for one in known) or value.denominator == 1 and any(one != value and abs(one - value) < Fraction(1, 2) for one in known):
            continue                                                                 # a share written as a percentage; 2,425.4 told as 2,425
        others = [one for one in listed if one != value]
        if len(others) >= 2 and (sum(others) == value or any(a + b == value or a - b == value for i, a in enumerate(others[:40]) for b in others[:40][i + 1:]) or any(b - a == value for i, a in enumerate(others[:40]) for b in others[:40][i + 1:])):
            continue                                                                 # it follows from two other figures of the reply
        found.append(match[0].strip())
    return list(dict.fromkeys(found))[:most]


#: "What does a new filter cost?", "how much is the delivery", "the price of a visit": a question for the price of one thing.
_PRICE_ASKED = re.compile(
    r"(?i)\b(?:what|how\s+much)\s+(?:does|do|did|will|would|is|are)\s+(?P<costs>[^?.!,;\n]{2,60}?)\s+(?:cost|come\s+to|charged?(?:\s+at)?)\b|\bhow\s+much\s+(?:is|are|was|were|for)\s+(?P<much>[^?.!,;\n]{2,60}?)(?=[?.!,;\n]|\s+(?:and|or|in|if|when|at|there)\b|$)|"
    r"\b(?:price|cost|fee|charge)s?\s+(?:of|for)\s+(?P<price>[^?.!,;\n]{2,60}?)(?=[?.!,;\n]|\s+(?:and|or|in|if|when|at|is|are)\b|$)|\b(?:what|how\s+much)\s+(?:do|did|will|would)\s+(?:i|we|they|you)\s+(?:pay|charge|ask)\s+for\s+(?P<pay>[^?.!,;\n]{2,60}?)(?=[?.!,;\n]|\s+(?:and|or|in|if|when|at)\b|$)")
_NO_THING = {"the", "a", "an", "new", "next", "one", "two", "single", "another", "this", "that", "these", "those", "our", "my", "your", "their", "his", "her", "its", "it", "them", "each", "every", "per", "all", "any", "whole",
             "extra", "more", "second", "first", "other", "same", "such", "some", "altogether", "total", "missing", "left", "everything", "both", "still", "of", "for", "with", "from", "to", "in", "on", "and"}


_DENIED = re.compile(r"(?i)\b(?:no|not|none|nothing|nowhere|never|neither|without|unknown|cannot|unclear|missing)\b|n['’]t\b")
_NUMBERED = re.compile(r"(?i)\b(?:model|type|number|no\.?|nr\.?|every|each|after|in|page|room)\s*$")


def _stem(word: str) -> str:
    word = re.sub(r"['’]s$", "", word.casefold())
    return re.sub(r"(?:ies|es|s)$", "", word)[:6] if len(word) > 3 else word


def price_of_another(reply: str, request: str, texts: dict[str, str]) -> tuple[str, str, str] | None:
    """(the thing, its price in the reply, the line that price stands in), when a reply gives the price of something else for the thing that was asked about.

    "What does a new filter cost?" was answered with 389.00, the price of the whole machine; the papers named none for a filter (practice, 29 December 2026). The figure stood in a paper, so no other
    check saw it. A price counts as the thing's own when its line, the heading above it or the file's name speaks of the thing."""
    for asked in _PRICE_ASKED.finditer(str(request or "")):
        thing = " ".join(next(filter(None, asked.groups()), "").split())
        words = [_stem(word) for word in re.findall(r"[^\W\d_]{3,}(?:['’]s)?", thing) if word.casefold() not in _NO_THING]
        if not words:
            continue
        for said in re.split(r"(?<=[.!?])\s+|\n+", _CODE.sub(" ", str(reply or ""))):
            if words[-1] not in {_stem(word) for word in re.findall(r"[^\W\d_]{3,}(?:['’]s)?", said)} or _DENIED.search(said):
                continue                                                              # "the papers give no price for a filter; 389.00 is the machine's"
            for match in _FIGURE.finditer(said):
                value, lines, own = _value(match["number"]), [], False
                if len(re.sub(r"\D", "", match["number"]).lstrip("0")) < 2 or match["scale"] or re.fullmatch(r"(?:19|20)\d\d", match["number"]) or _NUMBERED.search(said[:match.start()]):
                    continue
                for name, text in texts.items():
                    heading, rows = "", [line for line in str(text).splitlines() if line.strip()]
                    for place, line in enumerate(rows):
                        heading = line if not place or line.rstrip().endswith(":") or line.lstrip().startswith("#") else heading
                        if value not in _known([line]):
                            continue
                        part = next((one for one in re.split(r"(?<=[.!?])\s+", line) if value in _known([one])), line)
                        lines.append(part.strip())
                        around = " ".join([name, line, heading, rows[place - 1] if place else ""])
                        own = own or any(word in {_stem(one) for one in re.findall(r"[^\W\d_]{3,}", around)} for word in words)
                if lines and not own:
                    return thing, match["number"], lines[0][:300]
    return None
