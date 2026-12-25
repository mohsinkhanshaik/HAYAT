"""Search phrases the brain writes itself, beside the ones made from the question's words.

A question is not a search. "What court cases decided whether casinos can throw out card counters?" found nothing on 23
December 2026: one index met it with a bot check, the next answered with pages on what a court is. The brain's "card
counting casino ban court cases" found the rulings, and for "Why did the Boeing 737 MAX crash twice?" it named the two
flights. It writes them while the first search runs, so they cost no time.

What it writes is only searched for. A name it got wrong finds nothing; nothing here reaches the answer.
"""
from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

#: Longer lines are talk, not a search.
MOST_WORDS = 9
#: The first search is over by then or has failed; the research does not wait longer for the brain's.
PATIENCE = 6.0

_SYSTEM = (
    "You write web searches. Today is {today}. For the question, write {most} different searches, one on each line. Each is 3 to 7 words, as one types them "
    "into a search engine: the words that stand on a page that answers it, with the names of the laws, cases, studies, products, places or people it is about. "
    "Use a name only when you are sure that it exists. No question words, no quotation marks, no numbering, nothing else.")
_LEAD = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s*")
#: A sentence, an address or data. "Uston v. Resorts" is a name.
_TALK = re.compile(r"[{}\[\]<>|=]|(?<!\bv)(?<!\bvs)[.!?:;]\s|https?:")


def read(reply: str, most: int, *, most_words: int = MOST_WORDS) -> list[str]:
    """The searches in the brain's reply, without a line that is talk or too long; none when it wrote an answer."""
    lines = [_LEAD.sub("", line).strip(" \t\"“”'`*.,?") for line in str(reply or "").splitlines()]
    lines = [line for line in lines if line]
    if len(lines) > most + 2:
        return []
    searches = [line for line in lines if not _TALK.search(line + " ") and 2 <= len(line.split()) <= most_words]
    return list(dict.fromkeys(searches))[:most]


def search_words(model: Any, question: str, today: date, *, most: int = 2) -> list[str]:
    """Up to ``most`` searches for the question, as somebody who knows the subject would type them."""
    from app.models.base import Message
    from app.research.explain import spoken_date

    if model is None or len(str(question or "").split()) < 4:
        return []
    try:
        reply = model.generate([Message("system", _SYSTEM.format(today=spoken_date(today), most=most)), Message("user", f"Question: {question}")],
                               temperature=0.0, max_tokens=26 * most)
    except Exception:
        log_swallowed(_log, "asking the brain for search phrases")
        return []
    return read(getattr(reply, "content", ""), most)
