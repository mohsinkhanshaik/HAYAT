"""A word's letters counted exactly, for the questions a language model answers by miscounting them.

"How many distinct arrangements are there of the letters of the word ASSESS?" was answered 120: "S appears 3 times"
(it appears 4 times; the answer is 6!/4! = 30), and STATISTICS 12,600 with "S (4)" for its three (50,400). The brain
and its DEEP advisor both counted wrong, the same way, on 22 and 29 November (red-team audit R-arrange-3/4). A model
reads a word as pieces of words, not as letters; the letters are counted here and the count is given to it.
"""
from __future__ import annotations

import math
import re
from collections import Counter

#: "the letters of (the word) ASSESS", "the letters in 'banana'", "anagrams of MISSISSIPPI", "anagrams does BANANA have".
_NAMED_WORD = re.compile(
    r"(?i)\b(?:letters\s+(?:of|in)|anagrams?\s+(?:of|for|does|do|can\s+you\s+make\s+(?:of|from)))\s+"
    r"(?:the\s+word\s+)?[\"'“‘]?(?P<word>[A-Za-z]{2,30})(?![\w-])(?!['’]\w)[\"'”’]?")
_ARRANGING = re.compile(r"(?i)\b(?:arrange(?:ment)?s?|arranged|arranging|rearrange[ds]?|permutations?|anagrams?|"
                        r"orderings?|ways?\s+(?:to|can|could)\b)")
#: "How many r's are in strawberry?", "How many times does the letter s appear in Mississippi?". The letter stands
#: alone: "How many letters are in strawberry?" asks for its length, not for its s's.
_QUOTE, _UNQUOTE = r"[\"'“‘]?", r"[\"'”’]?"
_LETTER_COUNT = re.compile(
    rf"(?i)\bhow\s+many\s+(?:times\s+does\s+(?:the\s+letter\s+)?{_QUOTE}(?P<one>[a-z]){_UNQUOTE}\s+(?:appear|occur|come\s+up)"
    rf"|(?:the\s+)?(?:letter\s+)?{_QUOTE}(?P<two>[a-z]){_UNQUOTE}(?:['’]?s)?\s+(?:are\s+(?:there\s+)?|is\s+there\s+)?)"
    rf"\s*(?:in|within)\s+(?:the\s+word\s+)?{_QUOTE}(?P<word>[A-Za-z]{{2,30}})(?![\w-])(?!['’]\w){_UNQUOTE}")
#: Words that a sentence names instead of a word to count: "the letters of the alphabet", "anagrams of your name".
_NOT_A_WORD = frozenset("the a an this that these those my your his her its our their each every some any word words "
                        "following alphabet english name names sentence phrase team it".split())


def _letters(word: str) -> str:
    counts = Counter(word.upper())
    order = sorted(counts, key=lambda letter: (-counts[letter], word.upper().index(letter)))
    return ", ".join(f"{letter} × {counts[letter]}" for letter in order)


def arrangement_note(text: str) -> str | None:
    """The exact count of a named word's distinct arrangements, as a note for the brain, or None."""
    value = " ".join(str(text or "").split())
    if len(value) > 400 or not _ARRANGING.search(value):
        return None
    found = _NAMED_WORD.search(value)
    if found is None or found.group("word").lower() in _NOT_A_WORD:
        return None
    word = found.group("word")
    counts = Counter(word.upper())
    total = math.factorial(len(word))
    repeated = [count for count in counts.values() if count > 1]
    distinct = total
    for count in repeated:
        distinct //= math.factorial(count)
    over = " × ".join(f"{count}!" for count in sorted(repeated, reverse=True))
    working = (f"{len(word)}! / ({over}) = {total:,} / {total // distinct:,} = {distinct:,}" if repeated
               else f"{len(word)}! = {total:,}, every letter being different")
    return (f"Counted exactly, letter by letter: {word.upper()} has {len(word)} letters: {_letters(word)}. Its distinct "
            f"arrangements: {working}. Give this number; do not count the letters again.")


def letter_count_note(text: str) -> str | None:
    """The exact number of times a letter occurs in a named word, as a note for the brain, or None."""
    value = " ".join(str(text or "").split())
    if len(value) > 300:
        return None
    found = _LETTER_COUNT.search(value)
    if found is None:
        return None
    letter = (found.group("one") or found.group("two") or "").lower()
    word = found.group("word")
    if not letter or word.lower() in _NOT_A_WORD:
        return None
    times = word.lower().count(letter)
    places = [index + 1 for index, character in enumerate(word.lower()) if character == letter]
    where = f" (letters {', '.join(map(str, places))})" if places else ""
    return (f"Counted exactly, letter by letter: '{letter}' occurs {times} time{'s' if times != 1 else ''} in "
            f"\"{word}\"{where}. Give this number; do not count again.")


def letters_note(text: str) -> str | None:
    """Whichever exact letter count the message asks for, or None."""
    return arrangement_note(text) or letter_count_note(text)
