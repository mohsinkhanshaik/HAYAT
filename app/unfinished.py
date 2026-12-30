"""A message that stops halfway: ask how it ends, then carry on with the whole sentence.

The owner types fast and sometimes sends before finishing ("find me the", "compare bitcoin and", "what's
better, a laptop or"). Read as a whole request, "find me the" sent HAYAT searching for "the". A person would ask
"the what?" and then hear the rest as part of the same sentence. That is what this does:

* :func:`unfinished` -- the message ends on a word that cannot end a sentence: an article or possessive ("the",
  "my", "your"), a joining word ("and", "or", "but", "because", "than", "vs"), or "a"/"an" right after a verb or
  preposition ("find me a", "write it for an"), a preposition right after a number ("680 on flights and 260 on"), or a colon that
  announces something ("can you add these up for me:"). "Vitamin A", "plan a" and "what is this for" are left alone.
* :func:`breaks_off` -- it may stop halfway, but only the reader can tell ("ok so for the trip budget I have"): the brain is told, and asks
  for the rest as a listener would. It answered "I don't see any previous conversation about a trip budget" (28 December 2026).
* :func:`ending_question` -- the short question that asks for the rest.
* :func:`combine` -- the next message joined onto the start; if the owner retyped the whole sentence, theirs is
  used as typed; "never mind" drops it.

Nothing here runs a tool: it only decides that a message should wait for the rest of the sentence.
"""
from __future__ import annotations

import re

#: How long a half-sentence waits for its ending before the next message is read on its own.
FRESH_SECONDS = 600

#: Words that never end a finished sentence.
_DANGLING = frozenset("the my your our their its and or but because than vs versus".split())
#: "a"/"an" ends a sentence after a noun ("vitamin a", "plan a") but not after these.
_BEFORE_ARTICLE = frozenset(
    "find get make write buy need want show give send book order build create draw generate pick choose "
    "recommend suggest is was be me us him for with about of in on into like as from at by to it's "
    "there's what's".split())
_WORDS = re.compile(r"[a-z']+")
_CANCEL = re.compile(r"(?i)^\s*(?:never\s*mind|nevermind|nvm|cancel|forget\s+(?:it|that)|stop|scratch\s+that|ignore\s+(?:it|that))"
                     r"\s*[.!]*\s*$")


_PREPOSITIONS = frozenset("on for of with to at from in by about".split())
#: "can you add these up for me:" -- and nothing below it.
_ANNOUNCES = re.compile(r"(?i)\b(?:this|these|those|the\s+following|following|here|them|it|below)\b")
_OPEN_END = re.compile(r"(?i)\b(?:i|we|he|she|they|it|there)\s+(?:(?:already|also|only|just|still)\s+)?(?:have|had|need|want|wanted|spent|paid|got|bought|owe|am|are|is|was|were|will|would|could|should)$"
                       r"|\b(?:thing|problem|question|plan|idea|point|reason|total|budget|price|date|address|name)\s+(?:is|are|was|were)$")
_POINTS_BACK = re.compile(r"(?i)\b(?:what|whatever|which|who|whom|whose|where|when|why|how|that|than|as|if|all|everything|anything|nothing|so|yes|no|do|does|did|is|are|can|could|the\s+way)\b")


def breaks_off(text: str) -> bool:
    """Whether a message seems to stop before its end without a word that proves it."""
    value = " ".join(str(text or "").split())
    found = _OPEN_END.search(value)
    if found is None or len(value.split()) < 5 or "\n" in str(text or "").strip():
        return False
    before = re.sub(r"(?i)^(?:(?:ok(?:ay)?|so|well|and|but|hey|hi|alright|now)[,\s]+)+", "", value[:found.start()])
    return _POINTS_BACK.search(before) is None                    # "tell me what I have", "that's how they are" are whole


def _words(text: str) -> list[str]:
    return _WORDS.findall(str(text or "").lower().replace("’", "'"))


def _tokens(text: str) -> list[str]:
    """Whitespace-separated pieces with their punctuation trimmed, numbers kept ("9.9", "30")."""
    pieces = (piece.strip(".,!?;:…()[]{}%$*-") for piece in str(text or "").replace("’", "'").split())
    return [piece for piece in pieces if piece]


def unfinished(text: str) -> bool:
    """Whether the message stops on a word no finished sentence ends with."""
    value = str(text or "").strip()
    if not value or re.search(r"[\"“”`]", value):
        return False  # quoted content is reproduced as written
    if value.endswith(("?", "!")):
        # "okay and?" asks "and then?": a sentence with its question mark is finished (asked "…and what?", 2026-12-08).
        return False
    tokens = _tokens(value)
    if len(tokens) < 2:
        return False  # "and?" on its own means "go on", not half a request
    if value.endswith(":"):
        return len(tokens) <= 14 and "\n" not in value and _ANNOUNCES.search(value) is not None
    last = tokens[-1]
    if not re.fullmatch(r"[A-Za-z']+", last):
        return False  # "9.11 or 9.9?", "less than 30%": it ends on a number, so it is finished
    lower = last.lower()
    if lower in _DANGLING or lower in _PREPOSITIONS and re.fullmatch(r"\d[\d.,]*", tokens[-2]):
        return True
    # "about A", "option A": a capital A after the first word is a label, not the article.
    return lower in {"a", "an"} and last != "A" and tokens[-2].lower() in _BEFORE_ARTICLE


def ending_question(text: str) -> str:
    """'…the what?' with the owner's own last words, so it is clear which message is meant."""
    value = str(text or "").strip().rstrip(".…!?, ")
    if value.endswith(":"):
        return "Sure, send it over. (Or say “never mind”.)"
    tail = " ".join(value.split()[-5:])
    last = _words(value)[-1] if _words(value) else ""
    ask = "…because of what?" if last == "because" else f"…{last} what?"
    return (f"Your message stopped at “{tail}” {ask} Send the rest and I'll read it together with the start. "
            "(Or say “never mind”.)")


def combine(start: str, follow_up: str) -> str | None:
    """The whole sentence: the start plus the rest; the follow-up alone if it was retyped; None if dropped."""
    rest = str(follow_up or "").strip()
    if _CANCEL.match(rest):
        return None
    begin = str(start or "").strip().rstrip(".…!?, ")
    head = _words(begin)[:-1]
    typed = _words(rest)
    if head and typed[: len(head)] == head:
        return rest  # the owner sent the whole sentence again
    return f"{begin} {rest.lstrip('.… ')}".strip()
