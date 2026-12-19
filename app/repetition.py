"""Tell a runaway reply from an answer that repeats on purpose.

A model can fall into a loop: one sentence several hundred times ("I miss you."), the same 400-word block under a new
number fifteen times, a run of words with no full stop for sixty thousand characters. Such a reply is cut where it
stops saying anything new.

Answers repeat on purpose too: closing braces, table rows, "Rest 20 seconds." after every exercise, a code block per
step, "No." under six quiz questions. The guard used to call any line said four times a loop, and any fifty words with
few different ones a spiral (the bars of a table count as words). Of 683 raw answers to worked problems it cut 192,
among them 152 correct ones, and it cut an eleven-day schedule to nothing (measured 2026-12-09).

What separates the two is the rest of the text. After a loop starts, almost every word has been said before, and the
loop goes on until the reply stops. In a table, a program or a set of steps the lines in between keep saying something
new, or something new follows.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

#: Words said over again, with almost nothing new between them, up to the end of the reply, before it counts as a loop.
LOOP_WORDS = 25
#: And when the reply still finds something new to say after all that repeating.
LONG_LOOP_WORDS = 200
#: Of the words since the repeating began, how many may be new. A loop numbers its passes ("3. Data Cleaning").
NEW_SHARE = 0.25
#: Code and table rows repeat far more than prose does ("0, 0, 0, 0,"), so only an endless run of them is a loop.
ROWS_LOOP = 60
#: Sentences in one unbroken paragraph: "No. No. No. No."
SAME_LINE_RUN = 4

_FENCE = re.compile(r"^[ \t]*(```|~~~)")
_MARKER = re.compile(r"^(?:[-*+•>#\s]+|\(?\d{1,3}[.):]\s+|\(?[a-z][.)]\s+)+", re.IGNORECASE)
_SENTENCE = re.compile(r"\S.*?(?:[.!?]+(?=\s|$)|$)")


@dataclass
class _Unit:
    """One sentence of prose, or one line of code or of a table."""

    start: int
    end: int
    key: str
    words: int
    row: bool           # code or a table row
    line: int
    alone: bool         # the only sentence on its line


def _units(text: str) -> list[_Unit]:
    found: list[_Unit] = []
    offset = 0
    fenced = False
    for number, line in enumerate(text.split("\n")):
        if _FENCE.match(line):
            fenced = not fenced
        elif fenced:
            key = " ".join(line.split())
            if re.search(r"\w", key):
                found.append(_Unit(offset + len(line) - len(line.lstrip()), offset + len(line), key, len(key.split()),
                                   True, number, True))
        else:
            row = line.lstrip().startswith("|")
            # "2. Data Cleaning" is one title, not "2." and a sentence after it.
            marker = None if row else _MARKER.match(line)
            skip = marker.end() if marker else 0
            parts = [(offset, line)] if row else [
                (offset + skip + match.start(), match.group(0)) for match in _SENTENCE.finditer(line[skip:])]
            for start, part in parts:
                key = _MARKER.sub("", " ".join(part.lower().split())).strip(" *_`")
                words = len(re.findall(r"\w+", key))
                if words:
                    found.append(_Unit(start, start + len(part), key, words, row, number, len(parts) == 1))
        offset += len(line) + 1
    return found


def loop_start(text: str) -> int | None:
    """Where the text starts saying only what it has already said, or None."""
    units = _units(text)
    seen: set[str] = set()
    began: int | None = None
    again = new = 0
    within: Counter[str] = Counter()
    for index, unit in enumerate(units):
        repeated = unit.key in seen
        seen.add(unit.key)
        if began is None:
            if not repeated:
                continue
            began, again, new = index, 0, 0
            within.clear()
        if repeated:
            again += unit.words
            within[unit.key] += 1
        else:
            new += unit.words
        if new > max(4, NEW_SHARE * (again + new)):
            # Something new is being said. After this much repeating it was a loop all the same.
            if again >= LONG_LOOP_WORDS and not units[began].row:
                return _heading_before(text, units, began)
            began = None
    if began is None:
        return None
    rest, passes = units[began:], max(within.values())
    if rest[0].row:
        # Four equal rows in a table are one thing, sixty equal lines with nothing between them another.
        looping = len(rest) >= ROWS_LOOP and passes >= 8 and new <= 0.05 * again
    elif again < LONG_LOOP_WORDS and rest[-1].key not in within and re.search(r"[.!?]\W*$", text[:rest[-1].end]):
        looping = False         # it came to an end of its own, on something new
    elif not any(unit.alone for unit in rest) and passes >= SAME_LINE_RUN - 1:
        looping = True
    else:
        # A paragraph said over again is a second copy of the answer. Short lines come back on purpose (a chorus, "Rest
        # 20 seconds."), so they have to come round several times.
        looping = again >= LOOP_WORDS and _has_prose(within) and (passes >= 3 or again / sum(within.values()) >= 8)
    return _heading_before(text, units, began) if looping else None


def _has_prose(within: Counter[str]) -> bool:
    """Words are being repeated, not a grid of numbers or of "yes | no" cells."""
    repeated = max(within, key=lambda key: (within[key], len(key)))
    return len(re.findall(r"[^\W\d_]{2,}", repeated)) >= 2


def _heading_before(text: str, units: list[_Unit], index: int) -> int:
    """The place to cut: before the number or title that announces the repeated block, when there is one."""
    start = units[index].start
    line_start = text.rfind("\n", 0, start) + 1
    if not re.search(r"\w{2,}", text[line_start:start]):
        start = line_start      # "3. " and the sentence after it go together
    if index:
        before = units[index - 1]
        source = text[text.rfind("\n", 0, before.start) + 1:units[index].start].strip()
        if (before.line < units[index].line and before.words <= 6 and not before.row and before.alone
                and not re.search(r"[.!?]$", source) and (re.match(r"\W*\d|#|\*\*", source) or source.endswith(":"))):
            start = text.rfind("\n", 0, before.start) + 1
    return start


def spiral_start(text: str, *, window: int = 50, min_unique_ratio: float = 0.35) -> int | None:
    """Where one endless sentence dissolves into the same few words, or None.

    Only a single line with a hundred words and no full stop among them qualifies. A table row, a list of prices or a
    sequence of numbers is not prose, and separators are not words.
    """
    offset = 0
    fenced = False
    for line in text.split("\n"):
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced and not line.lstrip().startswith("|"):
            for sentence in _SENTENCE.finditer(line):
                found = [match for match in re.finditer(r"[^\W\d_][\w'’-]*", sentence.group(0))]
                if len(found) < window * 2:
                    continue
                words = [match.group(0).lower() for match in found]
                for start in range(0, len(words) - window + 1):
                    if len(set(words[start:start + window])) / window < min_unique_ratio:
                        begins = offset + sentence.start()
                        # The whole sentence goes when an answer stands before it: half of one reads as cut off.
                        return begins if len(text[:begins].split()) >= 8 else (
                            begins + _first_pass(found, words, start, window))
        offset += len(line) + 1
    return None


def _first_pass(found: list[re.Match[str]], words: list[str], start: int, window: int) -> int:
    """In the window where the words run out, the point where they begin to come round again."""
    seen: set[str] = set()
    for index in range(start, start + window):
        if words[index] in seen and index > start + 3:
            return found[index].start()
        seen.add(words[index])
    return found[start].start()


def without_runaway(text: str) -> str:
    """The text up to the point where it stops saying anything new; untouched when it never does."""
    if not text:
        return text
    cut = loop_start(text)
    if cut is not None:
        text = text[:cut].rstrip()
    cut = spiral_start(text)
    if cut is not None:
        text = text[:cut].rstrip()
    return text
