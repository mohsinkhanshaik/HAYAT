"""Did a search index answer what was asked, or only one word of it?

22 December 2026: Bing's feed answered "card counting legal in New Jersey casinos" with dictionaries for "card", and
"flight delay compensation EU261 amount" with shops for cheap flights. Eleven of fifteen questions came back with pages
about their first word. HAYAT read those pages and told the owner that "the sources do not say". An index that answers
about something else has not answered: the few results that fit are kept and the next index is asked.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Protocol, TypeVar
from urllib.parse import unquote

#: What is recorded for such an index. It counts as one that did not answer (app/research/search.unreached).
OFF_TOPIC = "its results were about something else"
#: Below this share of results that fit, the list as a whole was not an answer.
ENOUGH = 1 / 3
#: Fewer results with an extract than this say too little about the whole list.
FEWEST = 4

#: Words that say nothing about what a page is about.
_SMALL = frozenset(
    "a an the of for in on to and or is are was were be been do does did has have had can could should would will may might must who whom whose what when where why how "
    "which with without by from at as it its this that these those my your his her their our me you we they he she i not no any some all each every into onto than then "
    "over under about vs versus via per if so such there here also just more most less least very too much many best better good great top latest newest new current recent "
    "today now year years month months week weeks day days official website site page online find search look tell give show list get make com www http https".split())
_WORD = re.compile(r"[^\W_]+")
_OPERATOR = re.compile(r"(?i)(?<!\S)-?\(?(?:site|intitle|inurl|intext|filetype|ext):\S+")
_ASKED_SITE = re.compile(r"(?i)(?<![-\w])site:\*?\.?([\w-]+(?:\.[\w-]+)+)")
_ENDINGS = ("ations", "ation", "ings", "ing", "ies", "ied", "es", "ed", "s")


class Result(Protocol):
    title: str
    url: str
    snippet: str
    domain: str


Item = TypeVar("Item", bound=Result)


def _plain(text: object) -> str:
    value = unicodedata.normalize("NFKD", str(text or "").casefold())
    return "".join(char for char in value if not unicodedata.combining(char))


def _stem(word: str) -> str:
    for ending in _ENDINGS:
        if len(word) > len(ending) + 3 and word.endswith(ending):
            return word[:-len(ending)]
    return word


def subject_words(query: str) -> list[str]:
    """The words a result has to be about: without small words, search operators and years. Nothing for other alphabets,
    whose results may well be written in another one."""
    text = _plain(_OPERATOR.sub(" ", str(query or "")))
    words = [word for word in _WORD.findall(text) if word not in _SMALL and not re.fullmatch(r"(?:19|20)\d\d", word) and (len(word) > 2 or word.isdigit())]
    if any(not word.isascii() for word in words):
        return []
    return list(dict.fromkeys(_stem(word) for word in words))


def _same(wanted: str, word: str) -> bool:
    return wanted == word or min(len(wanted), len(word)) >= 5 and (wanted.startswith(word) or word.startswith(wanted))


def held(words: list[str], item: Result) -> set[str]:
    """Which of the words a result's title, extract and address hold."""
    there = {_stem(word) for word in _WORD.findall(_plain(f"{item.title} {item.snippet} {unquote(str(item.url or ''))}"))}
    return {wanted for wanted in words if any(_same(wanted, word) for word in there)}


def named(words: list[str], item: Result) -> int:
    """How many of the words a result's title, extract and address hold."""
    return len(held(words, item))


def answering(query: str, items: list[Item]) -> tuple[list[Item], bool]:
    """The results that can be used, and whether the index answered what was asked.

    A list that mostly fits stays whole and in its order: a page can be right without repeating the words of the
    question. With "site:" in the query, only pages of that site were asked for.
    """
    sites = [site.casefold() for site in _ASKED_SITE.findall(str(query or ""))]
    if sites:
        items_there = [item for item in items if any(str(item.domain or "").casefold() == site or str(item.domain or "").casefold().endswith("." + site) for site in sites)]
        return items_there, bool(items_there) or not items
    words = subject_words(query)
    if len(words) < 2 or sum(bool(str(item.snippet or "").strip()) for item in items) < FEWEST:
        return items, True
    found = [held(words, item) for item in items]
    fitting = [item for item, there in zip(items, found, strict=True) if len(there) >= 2]
    # "Court cases where card counters sued a casino" was answered with ten pages on what a court is: two of its words in each of them, and
    # none of the others in any.
    whole = len(words) < 4 or len(set().union(*found)) * 2 > len(words)
    if whole and len(fitting) >= ENOUGH * len(items):
        return items, True
    return (fitting if whole else [item for item, there in zip(items, found, strict=True) if len(there) * 2 > len(words)]), False
