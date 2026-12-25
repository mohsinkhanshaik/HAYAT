"""Where a sentence of a web page ends.

``re.split(r"(?<=[.!?])\\s+", text)`` also cuts after the full stop of an abbreviation, so evidence reached the brain in
pieces: "NASA's James Webb Space Telescope launched Dec.", "... discovered in 1928 by Alexander Fleming, working at St.",
"the Challenger Deep near the U.S." (benchmark, 2026-12-09). The date, the hospital and the country were lost, the pieces
were listed as "validated claims", and an explanation made from them failed its own checks.
"""
from __future__ import annotations

import re

#: After these a full stop never ends the sentence: a name follows.
_TITLES = frozenset("dr mr mrs ms mx prof rev fr gen col lt cmdr capt sgt cpl pvt adm maj hon sen rep gov pres supt "
                    "messrs mme mlle".split())
#: After these, written with a capital, a name follows ("St. Mary's", "Mt. Everest", "Ft. Worth"; "29,032 ft." ends).
_PLACES = frozenset("st ste mt mts ft dept univ".split())
#: After these either a name or a figure follows ("Roe v. Wade", "e.g. Canada").
_JOINING = frozenset("vs v viz cf e.g i.e".split())
#: Only before a figure do these continue ("Dec. 25", "No. 4", "c. 1200", "Vaswani et al. (2017)"); "... in Dec. Scientists ..." ends.
_BEFORE_FIGURES = frozenset("no nos vol vols fig figs eq ch sec art pp p pg ca c approx est hwy jan feb mar apr jun "
                            "jul aug sep sept oct nov dec mon tue tues wed thu thur thurs fri sat sun al".split())
#: Written with stops inside. A capital letter after them usually continues the sentence ("U.S. Navy", "7:20 a.m. EST").
_DOTTED = re.compile(r"(?i)^(?:[a-z]\.)+[a-z]$|^ph\.d$")
_INITIAL = re.compile(r"^[A-Z]$")
#: Words that open a sentence far more often than they continue one after an abbreviation.
_OPENERS = frozenset("""the a an it its in on at he she they we i you this that these those there their his her however
but and or so when while after before since as if for from with by to although though because today then now later also
both most many some all each other another one during despite according meanwhile moreover further here what why how who
where which no not our my your once until under over more such see read between through within without about""".split())
#: Nouns that take a letter for a name, so a full stop after the letter is a real one ("vitamin C.", "plan B.").
_LETTERED = frozenset("vitamin plan type grade class group hepatitis section part option category table appendix "
                      "schedule platform block column level model series phase zone gate room unit point step".split())
_BOUNDARY = re.compile(r"(?<=[.!?])\s+|\n+")
_LAST_TOKEN = re.compile(r"(\S+)\.$")
_NEXT_WORD = re.compile(r"[\"'“‘(\[]*([^\W\d_]+)")
#: "iPhone", "eBay", "gRPC": a sentence may open with a name written in small letters first.
_SMALL_LETTER_NAME = re.compile(r"^[a-z]+[A-Z]")


def _ends_here(before: str, after: str) -> bool:
    """Whether the full stop that ends ``before`` ends its sentence, given what follows it."""
    tail = before[-80:]
    token = _LAST_TOKEN.search(tail)
    if token is None:
        return True                                        # "!", "?" or an ellipsis after a space
    word = token.group(1).strip("\"'“”‘’([{").casefold()
    raw = token.group(1).strip("\"'“”‘’([{")
    following = _NEXT_WORD.match(after)
    if following is None:
        # A figure or a symbol: "Dec. 25", "No. 4", "approx. 330 m" continue; "... in 1991. 14 people" does not.
        return not (word in _BEFORE_FIGURES or word in _JOINING or word in _PLACES or word in _TITLES
                    or bool(_DOTTED.match(word)))
    next_word = following.group(1)
    if next_word[0].islower():
        return bool(_SMALL_LETTER_NAME.match(next_word))   # "... a.m. on Friday", "near the U.S. territory"
    if word in _TITLES:
        return False
    if word in _JOINING and not _INITIAL.match(raw):
        return False
    if (word in _PLACES and raw[:1].isupper()) or _DOTTED.match(word):
        return next_word.casefold() in _OPENERS            # "... on Main St. The shop ...", "... the U.S. The ..."
    if _INITIAL.match(raw):
        # "George W. Bush", "by J. K. Rowling"; but "... vitamin C. Oranges ..." and "plan B. Then ..." end.
        earlier = tail[:token.start()].split()
        lettered = bool(earlier) and earlier[-1].strip("\"'“”‘’([{").casefold() in _LETTERED
        return lettered or next_word.casefold() in _OPENERS
    return True


def split_sentences(text: str) -> list[str]:
    """The sentences of ``text``, in order, exactly as written; a line break always ends one."""
    value = str(text or "")
    parts: list[str] = []
    start = 0
    for match in _BOUNDARY.finditer(value):
        if "\n" not in match.group() and not _ends_here(value[start:match.start()], value[match.end():match.end() + 60]):
            continue
        parts.append(value[start:match.start()])
        start = match.end()
    parts.append(value[start:])
    return [part for part in parts if part.strip()]
