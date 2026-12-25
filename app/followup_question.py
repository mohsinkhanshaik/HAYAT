"""A follow-up that changes one part of the last question, read as that question with the part changed.

"How much can a translator earn?" and then "and in Germany?" asks how much a translator can earn in Germany. Read as the
topic's title with the new word put into it ("and in Germany: Google still sell the Germany tablet?"), it was a sentence
nobody asked, so neither the search nor the brain had the question (measured on ordinary talk, 2026-12-21).

A part is changed only for one of its own kind: a place for a place, a day for a day, a coin for a coin, a number for a
number. A part the question does not have yet is added to its end. Everything else returns "": the brain has the
conversation in view and reads it there.
"""

from __future__ import annotations

import re
from functools import lru_cache

_PREPOSITION = r"in|at|for|with|without|on|from|near|during|by|to|of|under|over|after|before|around"
#: Words that open a follow-up and add nothing to it.
_OPENING = (r"(?:(?:and|but|so|also|ok(?:ay)?|then|hmm+|plus|now|alright|right|cool|nice|great|thanks|thank\s+you|good|"
            r"aur|phir|y|und|et|e)[,\s]+)*")
_SWAP = re.compile(
    rf"(?i)^\s*(?P<opening>{_OPENING})"
    rf"(?P<about>(?:what|how)\s+about\s+|same\s+(?:thing\s+|question\s+)?(?=(?:{_PREPOSITION})\b))?"
    rf"(?:(?P<prep>{_PREPOSITION})\s+)?(?P<part>[^?.!;:]+?)"
    r"(?:[,\s]+(?:then|though|instead|please|too|as\s+well|also))*\s*[?.!]*\s*$")
#: A part that is a clause, a pointer at something said, or about the two people talking is not a swap.
_NOT_A_PART = re.compile(
    r"(?i)^(?:what|which|who|whom|whose|when|where|why|how|is|are|was|were|do|does|did|will|would|can|could|should|has|have|if|"
    r"not|more|less|else|again|that|then|there|here|short|general|detail|total|fact|case|example|now)\b|"
    r"\b(?:it|its|this|that|these|those|they|them|their|he|she|him|her|his|one|ones|you|your|i|me|my|we|us|our|"
    r"is|are|was|were|do|does|did|will|would|can|could|should|has|have|if|because|same|other|others|another)\b")
_WEEKDAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?"
_MONTH = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
_YEAR = r"(?:19[5-9]\d|20\d\d|21\d\d)"
_TIME_WORDS = (rf"(?:right\s+now|at\s+the\s+moment|now|today|tonight|tomorrow(?:\s+(?:morning|afternoon|evening|night))?|yesterday|"
               rf"(?:this|next|last|the\s+next|the\s+last)\s+(?:morning|afternoon|evening|night|week(?:end)?|month|year|"
               rf"summer|winter|spring|autumn|fall|{_WEEKDAY}|{_MONTH})|{_WEEKDAY}|{_MONTH}|{_YEAR})")
_TIME = re.compile(rf"(?i)\b(?:(?:in|on|for|by|during|at)\s+)?(?:the\s+)?{_TIME_WORDS}\b")
_NUMBER = re.compile(r"(?i)^[$€£₹]?\d[\d,.]*\s*(?:%|percent|k|m|million|thousand|billion)?$")
_NUMBER_IN = re.compile(r"[$€£₹]?\b\d[\d,.]*\d\b(?:\s*(?:%|percent\b|k\b|m\b|million\b|thousand\b|billion\b))?|[$€£₹]?\b\d\b(?:\s*%)?")
#: A name as written: one or more capitalised words, with the number that belongs to it ("Pixel 10", "New York").
_NAME = re.compile(r"(?:\b(?:[A-Z][\w'’&.-]*|i(?:Phone|Pad|Mac|OS))(?:\s+(?:of\s+(?=[A-Z])|the\s+(?=[A-Z]))?(?:[A-Z][\w'’&.-]*|\d+))*)")
_PLACE_BEFORE = re.compile(r"(?i)\b(?:in|at|near|to|from|around|of)\s+(?:the\s+)?$")
#: The last phrase of a question that starts with a preposition: "... of men", "... in an egg".
_LAST_PHRASE = re.compile(rf"(?i)\b(?P<prep>{_PREPOSITION})\s+(?P<object>(?:(?!\b(?:{_PREPOSITION}|and|or|than|that|when|if)\b)[^\s]+\s*){{1,4}})$")
_NOT_NAMES = {"i", "i'm", "i’m", "what", "which", "who", "when", "where", "why", "how", "is", "are", "do", "does", "did", "was",
              "were", "can", "could", "will", "would", "should", "has", "have", "the", "a", "an", "tell", "show", "give", "ok",
              "okay", "hi", "hey", "hello", "hayat", "please", "in", "on", "at", "for", "and", "if"}


@lru_cache(maxsize=1)
def _zone_cities() -> frozenset[str]:
    """City names of the time-zone database ("tokyo", "new york"): places everyone knows, with no list to keep."""
    try:
        from zoneinfo import available_timezones
    except ImportError:  # pragma: no cover - every supported Python has it
        return frozenset()
    return frozenset(zone.rsplit("/", 1)[-1].replace("_", " ").lower() for zone in available_timezones()
                     if "/" in zone and not zone.startswith(("Etc/", "SystemV/", "US/")))


def is_place(phrase: str) -> bool:
    """Whether the words are a city or country HAYAT knows without looking anything up."""
    from app.intelligence.gazetteer import CITIES, COUNTRIES

    name = re.sub(r"(?i)^the\s+", "", phrase.strip()).lower()
    return bool(name) and (name in COUNTRIES or name in CITIES or name in _zone_cities()
                           or name in {"us", "usa", "uk", "uae", "eu", "europe", "asia", "africa", "america", "south america",
                                       "north america", "latin america", "australia", "scandinavia", "england", "scotland",
                                       "wales", "london", "new york", "california", "texas", "florida"})


def _is_market(phrase: str) -> bool:
    from app.markets import COIN_ALIASES, STOCK_ALIASES

    return phrase.strip().lower() in COIN_ALIASES or phrase.strip().lower() in STOCK_ALIASES


#: Programming languages: names that are typed small as often as not ("... to learn Rust in a month?", "and for python?").
_CODE = frozenset("python rust java javascript typescript kotlin ruby php perl scala haskell julia lua sql bash powershell html css dart elixir clojure fortran cobol zig golang go swift "
                  "matlab r c c++ c# node.js nodejs react assembly".split())
#: Those that are ordinary words too: in a question they are the language only when written as a name.
_CODE_AND_WORD = frozenset("rust ruby perl scala julia dart go swift r c bash assembly react zig".split())


def _code_spots(question: str) -> list[re.Match[str]]:
    return [match for match in re.finditer(r"(?<![\w.])[A-Za-z][A-Za-z.]*(?:\+\+|#)?(?![\w+#])", question)
            if (word := match.group().rstrip(".")).lower() in _CODE and (word.lower() not in _CODE_AND_WORD or word[0].isupper())]


def kind_of(phrase: str) -> str:
    """"time", "number", "place", "market", "code" (a programming language), "name", or "" for ordinary words."""
    value = phrase.strip()
    if _TIME.fullmatch(value):
        return "time"
    if _NUMBER.fullmatch(value):
        return "number"
    if is_place(value):
        return "place"
    if _is_market(value):
        return "market"
    if value.lower() in _CODE:
        return "code"
    bare = re.sub(r"(?i)^(?:the|a|an)\s+", "", value)
    return "name" if _NAME.fullmatch(bare) else ""


def _names(question: str) -> list[re.Match[str]]:
    """Capitalised names in a question; its first word is capitalised for another reason."""
    found = []
    for match in _NAME.finditer(question):
        words = match.group().split()
        if match.start() == 0 and words[0].lower() in _NOT_NAMES:
            continue
        if words[0].lower().rstrip("'s’") in _NOT_NAMES or _TIME.fullmatch(match.group()):
            continue
        found.append(match)
    return found


def _put(question: str, start: int, end: int, part: str) -> str:
    return question[:start] + part + question[end:]


def _replace_place(question: str, part: str) -> str:
    """The question about another place, or "" when it names none."""
    spots: list[tuple[int, int]] = [(match.start(), match.end()) for match in _names(question)
                                    if is_place(match.group()) or _PLACE_BEFORE.search(question[:match.start()])]
    words = list(re.finditer(r"[A-Za-zÀ-ÿ'’-]+(?:\s+[A-Za-zÀ-ÿ'’-]+)?", question))
    for match in words + list(re.finditer(r"[A-Za-zÀ-ÿ'’-]+", question)):
        if is_place(match.group()) and not any(start < match.end() and match.start() < end for start, end in spots):
            spots.append((match.start(), match.end()))
    if not spots:
        return ""
    start, end = max(spots)
    if article := re.search(r"(?i)\bthe\s+$", question[:start]):
        start = article.start()                         # "of the Netherlands" -> "of Spain", not "of the Spain"
    return _put(question, start, end, part)


def swapped(question: str, message: str) -> str:
    """`question` with the one part changed that `message` asks about, or "" when the message is not that."""
    body = " ".join(str(question or "").split()).rstrip(" ?.!")
    found = _SWAP.match(" ".join(str(message or "").split()))
    if not body or len(body) > 220 or found is None or not (found["opening"] or found["about"] or found["prep"]):
        return ""
    prep, part = (found["prep"] or "").lower(), found["part"].strip(" ,")
    bare = re.sub(r"(?i)^(?:the|a|an)\s+", "", part)
    if not part or len(part.split()) > 5 or _NOT_A_PART.search(bare):
        return ""
    whole = f"{prep} {part}".strip()
    kind = "time" if _TIME.fullmatch(whole) else kind_of(part)
    reading = ""
    if kind == "time":
        times = list(_TIME.finditer(body))
        year = re.fullmatch(_YEAR, part)
        if year and (years := list(re.finditer(rf"\b{_YEAR}\b", body))):
            reading = _put(body, years[-1].start(), years[-1].end(), part)     # "in 2026" stays "in 2028"
        elif times:
            on = "on " if re.fullmatch(rf"(?i){_WEEKDAY}", part) and not prep else ""
            reading = _put(body, times[-1].start(), times[-1].end(), on + whole)
        else:
            lead = "" if prep or not re.fullmatch(rf"(?i){_WEEKDAY}|{_MONTH}|{_YEAR}", part) else (
                "on " if re.fullmatch(rf"(?i){_WEEKDAY}", part) else "in ")
            reading = f"{body} {lead}{whole}"
    elif kind == "place" or (kind == "name" and prep in {"in", "at", "near", "from", "to", "around"}):
        reading = _replace_place(body, part) or f"{body} {prep or 'in'} {part}"
    elif kind == "number":
        numbers = list(_NUMBER_IN.finditer(body))
        if numbers and not prep:
            reading = _put(body, numbers[-1].start(), numbers[-1].end(), part)
    elif kind == "market" and not prep:
        words = [match for match in re.finditer(r"[A-Za-z0-9&.'-]+(?:\s+[A-Za-z0-9&.'-]+)?", body) if _is_market(match.group())]
        words += [match for match in re.finditer(r"[A-Za-z0-9&.'-]+", body) if _is_market(match.group())]
        if words:
            match = max(words, key=lambda item: item.start())
            reading = _put(body, match.start(), match.end(), part)
    elif kind == "code" and (spots := _code_spots(body)):
        # "And for python?" after a question about Rust is the same question about Python, not one about Rust for Python.
        reading = _put(body, spots[-1].start(), spots[-1].start() + len(spots[-1].group().rstrip(".")), part)
    if not reading and prep and kind != "time":
        same = [match for match in re.finditer(
            rf"(?i)\b{prep}\s+(?:(?!\b(?:{_PREPOSITION}|and|or|than|that|when|if)\b)\S+\s*){{1,4}}", body)]
        if same and prep != "of":
            reading = _put(body, same[-1].start(), same[-1].end(),
                           whole + (" " if same[-1].group().endswith(" ") else ""))
        elif prep == "for" and re.match(r"(?i)an?\s", part) and (reading := _replace_ordinary(body, part)):
            pass                                      # "how much can a translator earn?" "and for a nurse?": what a nurse can earn
        else:
            reading = f"{body} {whole}"
    if not reading and kind in {"name", "code"}:
        names = [match for match in _names(body) if not is_place(match.group())]
        if names:
            start = names[-1].start()
            if (article := re.search(r"(?i)\bthe\s+$", body[:start])) and re.match(r"(?i)the\s", part):
                start = article.start()
            reading = _put(body, start, names[-1].end(), part)
    if not reading and not kind and not re.match(r"(?i)the\s", part):
        reading = _replace_ordinary(body, part)
    reading = " ".join(reading.split())
    return f"{reading}?" if reading and reading.lower() != body.lower() and len(reading) <= 260 else ""


def _replace_ordinary(body: str, part: str) -> str:
    """"and a cat?" for "how long does a dog live", "and women?" for "the average height of men"."""
    trailing = _TIME.search(body)
    head, tail = (body[:trailing.start()].rstrip(), body[trailing.start():]) if trailing and trailing.end() == len(body) else (body, "")
    if re.match(r"(?i)an?\s", part):
        things = list(re.finditer(r"(?i)\ban?\s+[\w'’-]+", head))
        if len(things) == 1:
            return f"{_put(head, things[0].start(), things[0].end(), part)} {tail}".strip()
        return ""
    last = _LAST_PHRASE.search(head)
    if last is None or len(part.split()) > 3:
        return ""
    thing = last["object"].strip()
    # An ordinary word takes the place of an ordinary word or of a name typed small, never of a day or a price.
    if kind_of(thing) in {"time", "number", "market"} or re.match(r"(?i)(?:the|my|your|his|her|their|our|this|that|it|you|me)\b", thing):
        return ""
    if kind_of(thing) == "place":
        return ""
    return f"{_put(head, last.start('object'), last.start('object') + len(thing), part)} {tail}".strip()
