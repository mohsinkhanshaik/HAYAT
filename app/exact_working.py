"""A question with one exact result is worked out by a program before it is answered.

Counting, long tracking, shortest paths, a rule hidden behind examples: in the head the brain loses its place and is
sure of the wrong number (field exam and red-team runs, 2026-12-09: 119 committees for 79, "matching the brute-force
count"; 63 crates for 81; a knight's path for which no length came out). Offering it the calculation tool with the
question helped only when it was used: a stock question was still answered from the head, and a grid question's program
came back inside an open code block and was shown as part of the reply, never run.

So the program comes first, on its own. The brain writes it, the sandbox runs it (app/compute_sandbox.py), and an error
goes back for another try. A rule behind examples is a function, so the examples themselves test it: one that fails is
sent back with what it gave for each. A program he pasted to ask what it prints is simply run. The reply is then written
from what was printed, and its final answer compared with that (``disagrees``).
"""
from __future__ import annotations

import ast
import inspect
import re
import time
from dataclasses import dataclass, field, replace
from fractions import Fraction
from functools import cache
from pathlib import Path
from typing import Any, Callable

from app import places_time
from app.compute_sandbox import READY, check_source, run_snippet
from app.models.base import Message
from app.pasted import apart

# ---------------------------------------------------------------------------------------------- which questions

_ASKS_A_VALUE = re.compile(r"(?i)\?|\b(?:what|which|where|how\s+many|how\s+much|how\s+long|who|find|compute|calculate|"
                           r"determine|work\s+out)\b")
_WANTS_CODE = re.compile(r"(?i)\b(?:write|implement|code|script|function|program|class|refactor|debug|fix\s+(?:this|my|the))"
                         r"\b|```")
_NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")

#: One state change in a sequence: a move, a turn, stock in or out, money in or out, a swap.
_STEP = re.compile(
    r"(?i)\b(?:turn(?:s|ed)?\s+(?:left|right|around)|(?:moves?|go(?:es)?|walks?|steps?|forward|backward|back)\s+\d+|"
    r"rotat(?:e|es|ed|ing)|flip(?:s|ped)?|swap(?:s|ped)?|pour(?:s|ed)?|fill(?:s|ed)?|empt(?:y|ies|ied)|"
    r"receiv(?:e|es|ed)|ship(?:s|ped)|sold|sells?|bought|buys?|spoil(?:s|ed)?|return(?:s|ed)|deposit(?:s|ed)?|"
    r"withdr(?:aw|aws|ew)|transferr?(?:s|ed)?|delivered|remov(?:e|es|ed)|add(?:s|ed)?|gives?|gave|spends?|spent|"
    r"doubles?|halves)\b")
_SEQUENCE_MARK = re.compile(r"(?im)\b(?:day|step|round|turn|week|move|stage)\s+\d+\s*[:.)-]|^[ \t]*\d{1,2}[.)]\s")
_GRID = re.compile(r"(?i)\brow\s*1\b.*\brow\s*2\b")
_COUNTING = re.compile(
    r"(?i)\bhow\s+many\s+(?:(?:different|distinct|possible|unique|valid|separate)\s+)*(?:ways|arrangements|orders|"
    r"orderings|combinations|permutations|paths|routes|outcomes|subsets|teams|groups|committees|pairs|handshakes|"
    r"games|matches|codes|passwords|numbers|words|strings|triangles|squares|rectangles|schedules|seatings)\b"
    r"|\bnumber\s+of\s+(?:(?:different|distinct|possible|unique|valid)\s+)*(?:ways|arrangements|orderings|combinations|"
    r"permutations|paths|routes|subsets|committees)\b"
    r"|\b(?:probability|odds|chances?)\s+(?:that|of|is|are)\b|\bexpected\s+(?:value|number|total|sum)\b")
_EXTREME = r"(?:smallest|fewest|least|minimum|minimal|lowest|shortest|cheapest|quickest|fastest|largest|greatest|" \
           r"maximum|maximal|highest|longest|earliest|latest|most)"
_FEWEST_STEPS = re.compile(rf"(?i)\b{_EXTREME}\b[^.?!\n]{{0,40}}\b(?:moves?|steps?|turns?|trips?|crossings?|weighings?|"
                           r"coins?|notes?|bills?|cuts?|rolls?|draws?|hops?|presses|swaps?|pours?)\b")
_BEST_VALUE = re.compile(rf"(?i)\b{_EXTREME}\b[^.?!\n]{{0,40}}\b(?:routes?|paths?|way|cost|total|time|sum|product|value|"
                         r"number|amount|distance|score|profit|day|finish)\b")
_WHOLE_NUMBERS = re.compile(
    r"(?i)\b(?:sum|product|number|count|total|many|all|every|largest|smallest)\b[^.?!\n]{0,40}\b(?:primes?|multiples|"
    r"divisors?|factors|integers|digits|palindromes?|palindromic|perfect\s+squares?|perfect\s+cubes?|"
    r"(?:whole|natural|even|odd|prime|square|triangular|fibonacci)\s+numbers?)\b"
    r"|\b\d+(?:st|nd|rd|th)\s+(?:\w+\s+)?(?:prime|fibonacci|triangular|number|term)\b|\bremainder\s+(?:when|of|if)\b"
    r"|\blast\s+(?:(?:two|three|four|\d+)\s+)?digits?\s+of\b|\bdivisible\s+by\b|\bleap\s+years?\b")
_LOGIC = re.compile(
    r"(?i)\b(?:exactly|only|just)\s+(?:one|two|three|four|\d+)\s+of\s+(?:them|these|the|those)\b[^.?!\n]{0,40}\b"
    r"(?:true|false|lying|liars?|telling|lies|truth|wrong|correct)\b|\bno\s+two\s+(?:of\s+\w+\s+)?\w+\s+(?:share|have|"
    r"are|is|of)\b|\b(?:knights?\s+and\s+knaves?|always\s+lies?|always\s+tells?\s+the\s+truth)\b")
#: "Ana sits next to Ben", "the baker lives directly to the left of Tom": two such clues make an arrangement.
_PLACED = re.compile(
    r"(?i)\b(?:sits?|sat|lives?|stands?|speaks?|works?|plays?|comes?|goes|parks?|runs?|finish(?:es|ed)?|arrives?|is|are|was)\s+(?:not\s+)?(?:directly\s+|immediately\s+|right\s+|somewhere\s+|just\s+|exactly\s+)?"
    r"(?:next\s+(?:to|door)|to\s+the\s+(?:left|right)\s+of|(?:left|right)\s+of|between\s+[A-Z]|before\s+[A-Z]|after\s+[A-Z]|opposite|beside|two\s+(?:places|seats|houses)\s+from)\b")
#: "Ana is older than Ben": four of them make a chain that is followed by a program, not by eye.
_COMPARED = re.compile(r"\b[A-ZÀ-Þ][\w'’-]+\s+(?:is|was|runs|ran|came|comes|finished|finishes|arrived|arrives|earns|earned|weighs|scored|has|stands|sits)\s+(?:(?:much|far|also|even|slightly|a\s+(?:bit|little))\s+)?"
                       r"(?:(?:more|less|fewer)\s+\w+\s+than|\w{2,}er\s+than|less\s+than|more\s+than|ahead\s+of|behind|before|after|above|below)\s+[A-ZÀ-Þ][\w'’-]+")
#: "Ana sits between Ben and Cem", "exactly two places lie between them": an arrangement, for the solver.
_BETWEEN_THEM = re.compile(r"\bbetween\s+[A-Z]|\b(?:next\s+to|exactly|two\s+places|directly|immediately|adjacent)\b")
_ORDER_ASKED = re.compile(r"(?i)\b(?:who|which|whom|whose)\b|\border\b|\brank\w*|\b(?:all|both)\b[^.?!\n]{0,40}\btrue\b|\bcontradict\w*|\binconsistent\b")
_SCHEDULE = re.compile(r"(?i)\b(?:tasks?|jobs?|activit(?:y|ies)|steps?)\b.*\b\d+\s+(?:days?|hours?|weeks?|minutes?)\b.*"
                       r"\b(?:after|depends?|requires?|prerequisites?|until|before)\b", re.S)
_DATES = re.compile(r"(?i)\bhow\s+many\s+(?:days|weeks|weekdays|working\s+days|business\s+days|mondays?|tuesdays?|"
                    r"wednesdays?|thursdays?|fridays?|saturdays?|sundays?)\b[^.?!\n]{0,60}\b(?:between|from|until|till)\b"
                    r"|\bwhat\s+(?:day\s+of\s+the\s+week|weekday)\b[^?]{0,80}\b\d{4}\b"
                    r"|\b(?:what|which)\s+(?:date|day)\b[^.?!\n]{0,40}\b\d+\s+(?:days?|weeks?|months?)\s+"
                    r"(?:after|before|from|later|earlier)\b")
#: "Whose turn is it 171 days from now?", "which shift do I have in 40 days?": asked of a list that starts again after its end.
#: A clock time that follows from others: "I want to be there two hours before it leaves, and the drive takes 55 minutes. When should I leave?" was worked out in
#: the head as 10:35 for a flight at 12:10 (sealed exam, 28 December 2026).
_LASTS = re.compile(r"(?i)\b(?:\d+(?:[.,]\d+)?|an?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|forty-five|fifty|ninety|half|quarter)"
                    r"(?:[\s-]+(?:and\s+an?\s+(?:half|quarter)|an?|of\s+an?))?[\s-]*(?:hours?|hrs?|h|minutes?|mins?)\b")
_CLOCK = re.compile(r"(?i)\b\d{1,2}[:.]\d{2}\b(?:\s*[ap]\.?m\b)?|\b\d{1,2}\s*[ap]\.?m\b|\b(?:at|by|from|until|till)\s+\d{1,2}\b(?!\s*(?:%|percent|euros?|dollars?|pounds?|people|km|miles?|days?|weeks?))"
                    r"|\b(?:noon|midnight)\b")
_CLOCK_ASKED = re.compile(r"(?i)\b(?:(?:what|which)\s+time|when\s+(?:should|shall|must|do|does|did|will|would|can|could|is|are|am|was|were|have|has|to))\b[^.?!\n]{0,70}\b(?:leave|set\s+(?:off|out)|depart|head\s+(?:off|out)|start|begin|get\s+(?:up|there|home|back)|wake|"
                          r"go|be\s+(?:there|done|ready|finished|back|home|over|free)|arrive|finish|end|over|land|put|switch|turn)\b")
_ROUND_ASKED = re.compile(
    r"(?i)\b(?:what|which|who|whose)\b[^.?!\n]{0,60}(?:\b(?:in|after)\s+\d+\s+(?:days?|nights?|weeks?|months?|turns?|rounds?|steps?|places?|stops?|seats?)\b|"
    r"\b\d+\s+(?:days?|nights?|weeks?|months?|turns?|rounds?|steps?|places?|stops?|seats?)\s+(?:from|after|before|later|earlier|on|further|ago)\b)")
_GOES_ROUND = re.compile(
    r"(?i)\b(?:rota|roster|rotation|rotat\w+|take\s+turns|takes?\s+it\s+in\s+turns?|goes?\s+(?:a)?round|in\s+a\s+(?:circle|ring|loop)|cycles?|repeats?|"
    r"(?:then|and)\s+(?:back\s+to\s+)?(?:it\s+)?(?:starts?\s+)?(?:from\s+the\s+(?:start|beginning|top|first)|over|\w+)\s+again|starts?\s+(?:again|over))\b")

#: One rule that puts an amount on something: "costs 4 credits plus 2 credits for each zone", "25% more", "a 50 credit fee".
_RATE = re.compile(
    r"(?i)\b(?:costs?|charges?|charged|pays?|paid|earns?|scores?|worth|priced\s+at|fee|fine|fare|bonus|deposit|discount|surcharge|"
    r"commission|penalty|refund(?:ed)?)\b[^.;?!\n]{0,40}?\d|\d[\d,.]{0,24}\s*(?:%|percent|per\s+cent)\s*(?:more|less|off|extra|cheaper|"
    r"higher|lower|discount|surcharge|commission|tax|interest|fee|on\s+top|of\s+the)\b|"
    r"\d[\d,.]{0,24}\s*[\w$€£]{0,30}(?:\s+(?:metres?|meters?|feet|foot|yards?|inch(?:es)?|miles?|(?:kilo|centi)met(?:re|er)s?))?"      # "8 square metres per coat"
    r"\s+(?:per|for\s+(?:each|every)|each|every|a)\s+\w+")
_ASKS_AMOUNT = re.compile(
    r"(?i)\bhow\s+(?:much|many)\b|\bwhat(?:['’]s|\s+is|\s+are|\s+do|\s+does|\s+did|\s+will|\s+would|\s+should)\b[^.?!\n]{0,60}\b(?:cost|costs|total|sum|"
    r"price|fare|fares|fee|bill|pay|paid|earn|owe|charge|score|due|come\s+to|left|worth|difference|average)\b|\bwork\s+out\b|\bcalculate\b")
#: A follow-up that asks for another figure of the same question: "would the day pass be cheaper? by how many credits?"
_ANOTHER_FIGURE = re.compile(
    r"(?i)\b(?:how\s+(?:many|much|long|far|soon)|by\s+how|cheaper|dearer|more\s+expensive|better\s+off|worth\s+it|more|less|fewer|longer|shorter|"
    r"sooner|later|earlier|total|altogether|difference|left\s+over|left|instead|what\s+if|and\s+if|if\s+i|which\s+(?:day|date|one)|"
    r"what\s+(?:day|date|time)|when|(?:and|what\s+about|how\s+about)\s+(?:this|that|these|those|the\s+(?:next|second|other)|for|with|on|from))\b")


def goes_on_with(request: str, earlier: list[str]) -> str:
    """The kind of exact question a short follow-up asks another figure of, "" when it does not. In the head it was
    answered against itself: "Yes, the day pass would save 5 credits. The fares total 20 credits, while the day pass
    costs 25" (field exam, 2026-12-21)."""
    value = " ".join(str(request or "").split())
    if (not value or len(value.split()) > 30 or not _ASKS_A_VALUE.search(value) or _WANTS_CODE.search(value)
            or not _ANOTHER_FIGURE.search(value)):
        return ""
    kind = next((found for said in reversed((earlier or [])[-2:]) if (found := kind_of(said))), "")
    return "" if kind in ("trace", "rule") else kind


def kind_of(request: str) -> str:
    """What one program can settle here: "trace", "rule", "steps", "count", "fewest", "logic", "schedule", "numbers",
    "dates", "zones" (clocks of several places), "order" (who is faster than whom), "rates" or "figures" (of a table in the message); "" for everything else, code to read included ("write a function that rotates ...")."""
    text = str(request or "").strip()
    if not text:
        return ""
    if len(text) > 8000:                                                    # a long table is where a reader misses the most; of any other long text the parts below say nothing
        return "figures" if _of_a_table(text) else ""
    if pasted_program(text):
        return "trace"
    value = " ".join(text.split())
    if _WANTS_CODE.search(value):
        return ""
    if _examples_inside(text)[1] is not None:                                # "f(2) = 7, f(5) = 16, f(9) = 28. What is f(12)?"
        return "rule"
    if not _ASKS_A_VALUE.search(value):
        return ""
    pairs, _ = examples_of(text)
    if len(pairs) >= 2 and _ASKS_RULE.search(value):
        return "rule"
    numbers = len(_NUMBER.findall(value))
    if numbers and _WHOLE_NUMBERS.search(value):
        return "numbers"
    if numbers and places_time.asks(value):
        return "zones"
    if numbers and (_DATES.search(value) or _ROUND_ASKED.search(value) and _GOES_ROUND.search(value) and (value.count(",") >= 2 or " then " in value)):
        return "dates"
    if _CLOCK_ASKED.search(value) and len(_LASTS.findall(value)) + len(_CLOCK.findall(value)) >= 2 and _LASTS.search(value):
        return "dates"
    if len(value.split()) < 12:
        return "figures" if _of_a_table(text) else ""                       # "lamp;2;30" is one word
    if len(_COMPARED.findall(value)) >= 4 and _ORDER_ASKED.search(value) and not _BETWEEN_THEM.search(value):
        return "order"
    placed = len(_PLACED.findall(value))
    if placed >= 3 or placed >= 2 and _LOGIC.search(value):
        return "logic"                                                                # its numbered clues are no steps
    steps = len(_STEP.findall(value))
    if (steps >= 4 or len(_SEQUENCE_MARK.findall(text)) >= 3 and steps or bool(_GRID.search(value) and steps)
            or (numbers >= 10 and steps >= 2)):
        return "steps"
    if _LOGIC.search(value) or placed >= 2:
        return "logic"
    if numbers >= 3 and _SCHEDULE.search(value) and re.search(r"(?i)\b(?:how\s+long|earliest|latest|finish|when|days?)\b",
                                                              value):
        return "schedule"
    if _COUNTING.search(value) and (numbers or value.count(",") >= 3 or re.search(r"\b[A-Z]{4,}\b", value)):
        return "count"
    if (numbers and _FEWEST_STEPS.search(value)) or (numbers >= 4 and _BEST_VALUE.search(value)):
        return "fewest"
    # Stated rates applied to several things: from zone 2 to zone 5 was counted as two boundaries, and the total was
    # wrong with it (field exam, 2026-12-21). Three shirts at 20 with 15% off stays with the brain and its calculator.
    if numbers >= 5 and len(_RATE.findall(value)) >= 2 and _ASKS_AMOUNT.search(value):
        return "rates"
    return "figures" if _of_a_table(text) else ""


#: In a table these ask for a row or a figure that a program finds and a reader misses: "the dearest", "more than 50", "who is in it twice".
_IN_A_TABLE = re.compile(
    r"(?i)\b(?:most|least|highest|lowest|largest|smallest|biggest|longest|shortest|cheapest|dearest|earliest|latest|oldest|newest|more\s+than|less\s+than|fewer\s+than|"
    r"at\s+least|at\s+most|rank\w*|sort\w*|difference|duplicates?|twice|missing|unique|distinct)\b")


def _of_a_table(text: str) -> bool:
    """Whether a message holds a table of at least four rows and asks for a figure of it. Read with the eye, "Sabine" was a name from A to M, and 500 stood there for 24, given as 95 %
    certain (a new task of the exam's kind, 29 December 2026)."""
    from app.reading import asks_to_work_out

    found = table_in(text)
    return found is not None and (asks_to_work_out(found[0]) or _IN_A_TABLE.search(found[0]) is not None) and sum(any(map(str.isdigit, line)) for line in found[1].splitlines()[1:]) >= 4


def table_in(message: str) -> tuple[str, str] | None:
    """(the words around it, the table) of a message that holds a table of at least four rows. ``apart`` tells somebody's own words from a pasted text by what they say about it, and a
    question like "What is the total of all quantities?" says nothing about it; a table is known by its form. Up to two lines between the rows may be none."""
    lines = str(message or "").replace("\r\n", "\n").split("\n")
    best: tuple[int, int, int] | None = None
    for mark in "|;\t,":
        counts = [line.count(mark) for line in lines]
        start = 0
        while start < len(lines):
            many, end, rows = counts[start], start, 1
            if not many:
                start += 1
                continue
            for place in range(start + 1, len(lines)):
                if counts[place] == many:
                    end, rows = place, rows + 1
                elif counts[place] or place - end > 2:
                    break
            if rows >= 5 and (best is None or rows > best[2]):
                best = (start, end, rows)
            start = end + 1
    if best is None:
        return None
    around = "\n".join([*lines[:best[0]], *lines[best[1] + 1:]]).strip()
    return (around, "\n".join(lines[best[0]:best[1] + 1])) if len(around) > 2 else None


# ------------------------------------------------------------------------------------ examples of a hidden rule

_ASKS_RULE = re.compile(r"(?i)\b(?:rule|pattern|transform(?:ation|ed|s)?|mapping|what\s+(?:is|does|would|should|comes?|"
                        r"will)\b[^?\n]{0,80}\b(?:output|become|map|give|turn\s+into|for|yield|return|make(?:\s+(?:of|out\s+of|from))?|come\s+out)\b)")
_ARROW = r"(?:-+>|=+>|→|⇒|↦)"


def _pair_lines(between: str) -> re.Pattern:
    return re.compile(r"^[ \t]*(?:[-*•]\s+|\(?\d{1,2}[.)]\s+)?(?:(?:input|in|example)\s*\d*\s*:\s*)?(?P<given>\S.*?)"
                      rf"\s*{between}\s*(?:(?:output|out)\s*:\s*)?(?P<wanted>\S.*?)[ \t]*[.;,]?[ \t]*$", re.M | re.I)


_NUMBER_HERE = r"-?\d+(?:\.\d+)?"
#: Examples within a sentence: "If 2 gives 7, 5 gives 16 and 9 gives 28, what does 12 give?", "f(2) = 7, f(5) = 16". Numbers only: words would make an example of any sentence.
_PAIR_INSIDE = re.compile(rf"(?i)(?<![\w.,$€£%-])(?:f\(\s*)?(?P<given>{_NUMBER_HERE})\s*\)?\s*(?:gives?|becomes?|makes?|yields?|returns?|(?:is\s+turned|turns?|goes)?\s*into|goes\s+to|maps?\s+to|"
                          rf"comes\s+out\s+as|{_ARROW}|=)\s*(?P<wanted>{_NUMBER_HERE})(?!\w|[.,]\d|\s*[%$€£:x×*/+]|\s+(?:people|euros?|dollars?|pounds?|hours?|days?|minutes?|km|kg|g|m|cm)\b)")
_PAIR, _PAIR_IN_WORDS = _pair_lines(_ARROW), _pair_lines(r"\b(?:becomes|turns\s+into)\b")
_ASKED_FOR = re.compile(r"(?i)\b(?:output|result|answer|become|map(?:\s+to)?|for|of|does|is|give(?:\s+for)?)\b[^\[\](){}\"'\d\n]"
                        r"{0,30}(?P<what>\[[^\]\n]*\]|\([^)\n]*\)|\"[^\"\n]*\"|'[^'\n]*'|-?\d+(?:\.\d+)?)")


def _literal(text: str) -> tuple[bool, Any]:
    try:
        value = ast.literal_eval(text.strip())
        return True, list(value) if isinstance(value, tuple) else value
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return False, text.strip()


def _examples_inside(text: str) -> tuple[list[tuple[Any, Any]], Any]:
    """The examples a sentence gives, as (given, wanted) numbers, and the one number it asks about after them.

    "If 1 gives 4, 6 gives 19 and 10 gives 31, what does 20 give?" went to a program of the brain's own, whose rule failed two of the three examples: 60, for 61 (29 December 2026)."""
    found = list(_PAIR_INSIDE.finditer(text))
    pairs = [(_literal(m["given"])[1], _literal(m["wanted"])[1]) for m in found]
    if len(pairs) < 2 or len({given for given, _ in pairs}) < len(pairs):
        return [], None
    rest = text[found[-1].end():]
    asked = re.findall(rf"(?<![\w.]){_NUMBER_HERE}(?![\w]|\.\d)", rest)
    if len(set(asked)) != 1 or "?" not in rest and not re.search(r"(?i)\bwhat\b", rest):
        return [], None
    return pairs, _literal(asked[0])[1]


def examples_of(text: str) -> tuple[list[tuple[Any, Any]], Any]:
    """The worked examples in the question as (given, wanted), and the input it asks about (None when not found).

    Lists, numbers and quoted text are read as values. When any side is neither, all of them are plain text."""
    text = str(text or "")
    for lines in (_PAIR, _PAIR_IN_WORDS):
        found = list(lines.finditer(text))
        raw = [(m["given"], m["wanted"]) for m in found if "?" not in m["wanted"] and "?" not in m["given"]]
        if raw and not (lines is _PAIR_IN_WORDS and any("," in a for a, _ in raw)):       # "2 becomes 6, 3 becomes 12, ..." is one line with several
            break
    else:
        return _examples_inside(text)
    last = found[-1].end()
    read = [(_literal(a), _literal(b)) for a, b in raw]
    plain = not all(a[0] and b[0] for a, b in read)
    if plain and any(len(a) > 60 or len(b) > 60 for a, b in raw):
        return [], None                 # sentences with an arrow in them, not examples of a rule
    pairs = raw if plain else [(a[1], b[1]) for a, b in read]
    asked = None
    unknown = re.search(rf"(?m)^[ \t]*(?P<what>\S.*?)\s*{_ARROW}\s*\?", text)
    question = unknown or _ASKED_FOR.search(text, last) or _ASKED_FOR.search(text)
    if question:
        ok, value = _literal(question["what"])
        if ok or plain:
            asked = value if not plain else str(value)
            if not plain and type(asked) is not type(pairs[0][0]):
                asked = None
    return pairs, asked


# --------------------------------------------------------------------------------- a program pasted to be traced

_ASKS_OUTPUT = re.compile(
    r"(?i)\bwhat\b[^?\n]{0,60}\b(?:print|output|return|display|log|evaluate|result|value)s?\b|\boutput\s+of\b|"
    r"\b(?:trace|step\s+through)\b[^.\n]{0,40}\b(?:program|code|script|snippet|function)\b")
_PYTHON_BLOCK = re.compile(r"```[ \t]*(?:python3?|py)?[ \t]*\r?\n(.*?)\n[ \t]*```", re.S | re.I)
#: What a traced program may call on its values. A program he pasted can come from anywhere, so it is held to more than
#: the sandbox's own check: every method it names is on this list or one it defines itself.
_PLAIN_METHODS = frozenset((
    "append extend insert pop popleft appendleft popitem remove clear index count sort reverse copy get keys values "
    "items update setdefault add discard union intersection difference symmetric_difference issubset issuperset isdisjoint "
    "upper lower title capitalize swapcase casefold strip lstrip rstrip split rsplit splitlines join replace find rfind "
    "rindex startswith endswith isdigit isalpha isalnum isupper islower isspace isnumeric isdecimal zfill center ljust "
    "rjust partition rpartition removeprefix removesuffix encode decode hex bit_length bit_count conjugate real imag "
    "numerator denominator as_integer_ratio is_integer most_common elements total subtract move_to_end rotate maxlen "
    "extendleft fromkeys send close throw value name add_note args sqrt floor ceil gcd lcm factorial comb perm prod pow "
    "log log2 log10 exp pi e inf isqrt hypot sin cos tan radians degrees fabs trunc copysign fsum dist isclose isnan "
    "combinations permutations product combinations_with_replacement accumulate chain cycle islice repeat groupby count "
    "takewhile dropwhile starmap zip_longest pairwise batched tee from_iterable compress filterfalse reduce partial "
    "lru_cache cache wraps Counter defaultdict deque OrderedDict namedtuple ChainMap heappush heappop heapify heappushpop "
    "heapreplace nlargest nsmallest merge bisect bisect_left bisect_right insort itemgetter attrgetter mul sub truediv "
    "mean median mode stdev variance quantize Fraction Decimal __init__ __name__").split())


def pasted_program(text: str) -> str:
    """The Python program he pasted to ask what it prints, when it is plain enough to run; "" otherwise."""
    blocks = _PYTHON_BLOCK.findall(str(text or ""))
    if len(blocks) != 1 or not _ASKS_OUTPUT.search(_PYTHON_BLOCK.sub(" ", str(text))):
        return ""
    code = blocks[0]
    if re.search(r"(?i)\b(?:fix|bug|wrong|fails?|failing|rewrite|improve|refactor|convert|translate|add)\b",
                 _PYTHON_BLOCK.sub(" ", str(text))) or len(code.splitlines()) > 150:
        return ""
    if "print" not in code or check_source(code):
        return ""
    tree = ast.parse(code)
    own = {node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
    own |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)}
    own |= {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}
    named = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    return code if named <= own | _PLAIN_METHODS else ""


# ------------------------------------------------------------------------------------------------ working it out

WRITE_PROGRAM = (
    "Do not answer yet. The question has one exact result, and that is easy to get wrong in the head. Write one short "
    "Python 3 program that works it out: a single ```python block and nothing else, thirty lines or fewer, no comments, no "
    "function that is used once. Model everything the question states "
    "and nothing it does not: each rule, direction and convention, the steps in their order, what changes and what does "
    "not. Let the program compute every value, with no figure of your own in it. Count by going through every case; find "
    "a smallest number of steps by trying every move, breadth first. First print, in at most fifteen short lines, what "
    "shows why the result is right: the state after each step, the route itself and not only its length, the figures a "
    "total is made of. Something that goes round (a calendar, a week, a rota, a timetable, places in a circle): write out "
    "one whole round as a list, every part of it in order, and walk along it one step at a time, going on at its start "
    "after its end. If you turn a date or a place into a number and the number back into a date or a place, first assert "
    "that the start comes back as itself. What lies between two points is counted as pairs of neighbours: from zone 2 to zone 5 the borders "
    "crossed are 2|3, 3|4 and 4|5, three of them, and from zone 2 to its neighbour zone 3 there is one; from the 3rd to the "
    "7th the nights are 3-4, 4-5, 5-6 and 6-7, four. Before the last line, assert that the result is one the question "
    "allows: a day its month or period has, a name from its lists, a number within the limits it states. "
    "As the last line print('RESULT:', ...) with exactly what is asked for: the value and its unit, no sentence. Does the question ask whether "
    "something is so, the program decides that too and prints yes or no before the value: 'no, 6 credits'. "
    "Calculation modules of the standard "
    "library only (math, itertools, collections, fractions, heapq, functools, datetime, re); no input(), files or "
    "network. If no calculation can answer it, because it needs a fact, an opinion or something the question does not "
    "state, write only: NO PROGRAM")
#: For "logic": who lives where, who sits next to whom, which of the statements are true. The long prompt had the brain write the whole search
#: itself, a thousand words of program, wrong four times in a row, and the name in the reply was then a guess (exam, 2026-12-28). With ``solve``
#: (app/solver_kit.py) it only states the clues.
WRITE_LOGIC = (
    "Do not answer yet. The question describes an arrangement: who or what goes where, or which statements are true. That is easy to get wrong in "
    "the head, and a program finds it at once. Write one short Python 3 program: a single ```python block and nothing else, built exactly like this one "
    "for another question (\"What does Ida drink?\"). Copy its first line as it is; write none of those functions yourself, and no loops over permutations.\n"
    "```python\n"
    "from hayat_tools import solve, next_to, places_between, lies_between, partner\n"
    "persons, drinks = ['Ida', 'Jon', 'Kim'], ['tea', 'milk', 'cola']\n"
    "found = solve({name: [1, 2, 3] for name in persons + drinks}, [\n"
    "    lambda v: v['Ida'] + 1 == v['milk'],  # Ida lives directly to the left of the milk drinker\n"
    "    lambda v: next_to(v['Kim'], v['cola']),  # Kim lives next door to the cola drinker\n"
    "    lambda v: v['Kim'] == v['tea'] or v['Jon'] == v['tea'],  # the tea drinker is Kim or Jon: the same place\n"
    "    lambda v: v['Jon'] != 3,  # Jon does not live in house 3\n"
    "], different=[persons, drinks], most=5)\n"
    "print(len(found), 'solutions', found[:2])\n"
    "# asked: What does Ida drink? One of the drinks, the one that belongs to Ida. (\"Who drinks tea?\" would be partner(found, 'tea', persons).)\n"
    "print('RESULT:', partner(found, 'Ida', drinks))\n"
    "```\n"
    "solve gives every assignment that keeps all rules: one lambda for each clue, in the order of the question, none left out. places_between(a, b) == 2 "
    "means that two places lie between them, lies_between(c, a, b) that c is somewhere between a and b. Every name in v stands for its place, so \"the dog "
    "owner is Ana\" is v['dog'] == v['Ana'], and \"the dog owner lives in house 2\" is v['dog'] == 2. partner is for the last line only, never for a clue: "
    "partner(found, one, group) is the member of the group at the same place as one (or at that place, when one is a number); it says by itself when there "
    "is no solution or when the solutions differ. "
    "For speakers who lie or tell the truth the values are True and False: lambda v: v['Ana'] == (not v['Ben']) for \"Ana says that Ben is lying\". Before the "
    "last line copy the question itself as a comment, say which group its answer comes from, and print a member of that group. If the question gives words for \"no solution\" or \"cannot be told\", print "
    "those in that case. If the question is no such arrangement, write only: NO PROGRAM")
#: For "order": the whole program is one pair for each statement and one call.
WRITE_ORDER = (
    "Do not answer yet. The statements compare several names, and a chain of them is easily overlooked by eye. Write one short Python 3 program that follows them: a single ```python block and nothing else, "
    "no function, no comments. Two functions are ready:\n"
    "```python\n"
    "from hayat_tools import who_is_ahead, whole_order\n"
    "pairs = [('Ida', 'Jon'), ('Kim', 'Ida')]\n"
    "print('RESULT:', who_is_ahead(pairs, 'Jon', 'Kim'))\n"
    "print('RESULT:', whole_order(pairs))\n"
    "```\n"
    "pairs has one pair for each statement, in the order of the text, none left out, always with the same side first: the one that is more of what is asked for (faster, older, earlier). \"A is faster than B\" is "
    "('A', 'B'), and \"A is slower than B\" is ('B', 'A'). who_is_ahead gives the name of the one of the two that stands first, 'cannot be told' or 'contradiction'; whole_order gives all of them in their order, "
    "or says what is open. Use only the one that is asked for. If the question gives words for a contradiction or for what cannot be told, print those instead. If the statements compare no names in this "
    "way, write only: NO PROGRAM")
#: For "dates": measured on made-up calendars, where the long prompt gave long programs whose own checks held a figure from the
#: head ("assert steps == 44", for 42) and threw a right program away (2026-12-23).
WRITE_DATES = (
    "Do not answer yet. The question has one exact result, and that is easy to get wrong in the head. Write one short "
    "Python 3 program that works it out: a single ```python block and nothing else, twelve lines or fewer, no comments, no "
    "assertion, no function. Every name and number in it stands in the question; none is worked out in your head.\n"
    "Real dates: from datetime import date, timedelta. Days of one kind (working days, Mondays, days off) are counted by "
    "going through them one by one.\n"
    "Everything else that goes round, such as a made-up calendar, a rota, a timetable or a week without dates: the class "
    "Round is already defined, so neither write nor import it. It walks along the round, checks every name and number and "
    "prints the way.\n"
    "year = Round([(name, count), (name, count), ...]) is one whole round: every part in its order with how many places it has, "
    "days that belong to no month as a part of their own.\n"
    "name, number = year.move((name, number), n) is the place n steps on, with -n the one before.\n"
    "n = year.steps((name, number), (name, number)) counts the steps from the first place on to the second.\n"
    "week = Round([name, name, ...]) has one place for each name: week.move(name, n). Where a name comes again, (name, 2) is "
    "its second place.\n"
    "Every further rule the question states is modelled too. As the last line print('RESULT:', ...) with exactly what is asked "
    "for: the value and its unit, or the date the way the question writes dates, no sentence; before it yes or no, decided by the program, when the "
    "question asks whether something is so. If no calculation can answer "
    "it, because it needs a fact, an opinion or something the question does not state, write only: NO PROGRAM")
WRITE_RULE = (
    "Do not answer yet. The question gives examples of one hidden rule. Write the rule as a Python function rule(x): a "
    "single ```python block and nothing else. HAYAT runs it on every example. First compare each output with its input: "
    "what is missing, moved, changed or added, and at which positions. The rule can be two or three simple steps, one "
    "after another. It treats every input alike: no case for one example, no example copied in.")
_AGAIN = "Write the whole corrected program again, in one ```python block, ending in print('RESULT:', ...)."
#: How warm each try at a rule is: the same cold try gives the same wrong rule again. Three: by then every short
#: sequence of ordinary operations has been tried (app/rule_search.py).
_RULE_TRIES = (0.2, 0.7, 1.0)
_PROGRAM_TRIES = (0.1, 0.3, 0.5)


_ONE_SOLUTION = re.compile(r"(?m)^\W*1\s+solutions?\b")


@dataclass(frozen=True)
class Worked:
    """What the sandbox printed for this question, and the program that printed it."""

    kind: str
    program: str
    printed: str
    result: str
    attempts: int = 1
    solved: bool = True
    tried: tuple[str, ...] = field(default=())
    agreed: bool = False                    # a second program, written afresh, gave the same result
    others: tuple[str, ...] = field(default=())     # ... or a different one
    doubted: bool = False                   # it broke a check that held a figure from its writer's head, or can stop before its last step
    rule: str = ""                          # the rule the search found, in words
    also: str = ""                          # what else fits the examples, for the reply to mention

    @property
    def only_one(self) -> bool:
        """Whether the solver went through every arrangement and exactly one keeps all the clues it was given."""
        return self.kind == "logic" and self.solved and bool(self.result) and _ONE_SOLUTION.search(self.printed) is not None

    def note(self) -> str:
        """For the writer of the reply, right before the question."""
        if not self.solved:
            return ("HAYAT tried rules for these examples in its calculation sandbox, and each one fails an example:\n"
                    + "\n".join(f"- {item}" for item in self.tried[-3:])
                    + "\nSay plainly that you found no rule that fits all the examples, name the closest and the example it "
                      "fails, and mark anything you give for the new input as a guess.")
        if self.rule:
            return (f"HAYAT tried every short sequence of ordinary operations on the examples just now, in its calculation "
                    f"sandbox. This rule gives every example's output: {self.rule}.\nStep by step, input first:\n"
                    f"{self.printed.strip()[-2000:]}\n\nWrite the reply from that: the rule in plain words"
                    + (", the new input taken through it step by step, and the result." if self.result else ".")
                    + (f" {self.also}" if self.also else "")
                    + " It is settled, so write no trying out and name no rule that failed. Claim no other check than this.")
        what = ("This is what the program in the question prints, run just now in HAYAT's calculation sandbox:"
                if self.kind == "trace" else
                "HAYAT worked this out just now with this program, run in its calculation sandbox:\n```python\n"
                f"{self.program.strip()[:3000]}\n```\nIt printed:")
        rule = (" The rule fits every example in the question." if self.kind == "rule" else
                " A second program, written afresh, gives the same." if self.agreed else
                " Every arrangement was tried, and this is the only one that keeps all the clues." if self.only_one else
                f" But other programs for the same question gave {' and '.join(self.others)}: find which of them models "
                "the question as it is stated before you answer." if self.others else "")
        return (f"{what}\n{self.printed.strip()[-2000:]}\n\nWrite the reply from that.{rule} "
                + ("Say what it prints and, briefly, why. " if self.kind == "trace" else
                   "Its answer is what follows RESULT. Show the way there in words and figures, as briefly as the question "
                   "allows, taking every figure from what was printed; show the program only if he asks for code. The "
                   "result is settled, so call no function to check it and write no trying out: no wrong turns, no 'wait', no 'let me check'. "
                   + ("" if _yes_or_no(self.result) else "Where the question wants a yes or a no, look at the figures first and open with the one they show. "))
                + ("" if self.kind == "trace" else
                   "If the program gets something in the question wrong, say what, and give the right answer. ")
                + "Claim no other check than this one.")

    def carried(self) -> str:
        """For the program of a follow-up question: this one and what it printed. Written afresh, the next program lost a
        rule of the first (single fares of 60 became 44, field exam, 2026-12-21)."""
        return ("The user's last question was settled by this program, run in the calculation sandbox:\n```python\n"
                f"{self.program.strip()[:3500]}\n```\nIt printed:\n{self.printed.strip()[-1200:]}\n\nEvery rule, list and figure "
                "in it holds for what they ask now. Start the new program from it, change only what they changed, and print the "
                "earlier result too when they compare with it. Check it against their first message: a rule that changed nothing "
                "for the last question (a bonus nobody had, a colour that did not occur) may be missing from it, and belongs in "
                "the new one.")

    def record(self) -> dict[str, Any]:
        said = {"kind": self.kind, "result": self.result[:300], "attempts": self.attempts, "solved": self.solved,
                "program": self.program[:4000], "printed": self.printed[-1500:]}
        if self.rule:
            said["rule"] = self.rule
        if self.agreed or self.others:
            said["second_program"] = "agrees" if self.agreed else f"gives {', '.join(self.others)[:200]}"
        return said


_BLOCK = re.compile(r"```[ \t]*(?:python3?|py)?[ \t]*\r?\n(.*?)(?:\n[ \t]*```|\Z)", re.S | re.I)
_FAILED = re.compile(r"(?:^|\n)\w*(?:Error|Exception|Interrupt|Exit|Iteration)\b:?[^\n]*\s*\Z")
_RESULT = re.compile(r"(?m)^[ \t]*RESULT:[ \t]*(\S.*?)[ \t]*$")
_NOTHING = re.compile(r"(?i)^(?:none|null|nan|\[\]|\{\}|not\s+found|no\s+(?:solution|answer|path)(?:\s+found)?|-1|inf)\.?$")


#: What a note says of a result that needs no further look.
_SETTLED = ("A second program, written afresh, gives the same.", "this is the only one that keeps all the clues.", "The rule fits every example in the question.")


def settled_in(note: str) -> str:
    """The result that a note for the reply (Worked.note) hands over as settled, "" for any other text."""
    if not str(note or "").startswith("HAYAT worked this out just now") or not any(mark in note for mark in _SETTLED):
        return ""
    found = _RESULT.findall(note)
    return found[-1] if found else ""


def program_in(text: str) -> str:
    """The program in a reply that was asked for one: its last fenced block that parses, or the whole reply as code."""
    value = str(text or "")
    for block in [*reversed(_BLOCK.findall(value)), value]:
        try:
            tree = ast.parse(block)
        except (SyntaxError, ValueError, RecursionError):
            continue
        if any(isinstance(node, (ast.Call, ast.FunctionDef)) for node in ast.walk(tree)):
            return block.strip()
    return ""


def result_of(printed: str) -> str:
    """What the program printed after its last RESULT:, or "" when it failed or printed none."""
    found = _RESULT.findall(str(printed or ""))
    return "" if not found or _FAILED.search(printed) else found[-1]


#: Asked when a program ran well and printed its answer, but not on a line of its own.
WHICH_LINE = ("A program worked the question out and printed:\n{printed}\n\nWrite one line and nothing else: RESULT: and then what in this output answers the question, the value and its unit. "
              "Take it from the output as it stands and work nothing out yourself. When the answer is not in there, write RESULT: not there")


_SAYS_FINAL = re.compile(r"(?i)\b(?:final(?:ly)?|total|answer|result|therefore|in\s+all|altogether|lowest|minimum|maximum|sum)\b|=>")


#: A last line about the search itself, not about what it found: "checked 4096 cases".
_TALLY = re.compile(r"(?i)\b(?:check(?:ed|s)?|tried|tries|tested|iterations?|cases|candidates|combinations|possibilities|seconds|elapsed|explored|visited)\b")


def _comes_to(result: str, printed: str, asked: str = "") -> bool:
    """Whether what another program printed ends in this result, though it has no RESULT line: "Total cost: 26 coins" for "26 coins". The same number from a program written afresh is no
    accident; five programs all came to 107, and each was sent back for another (practice, 28 December 2026). In "Umar: 107, Zuzana: 97" it is the number of the one ``asked`` about."""
    wanted = _values(result)
    lines = [line for line in str(printed or "").splitlines() if line.strip()]
    if len(wanted) != 1 or not lines or _FAILED.search(printed) or _refused(printed) or _TALLY.search(lines[-1]) or _yes_or_no(result):
        return False                                                                             # the number says nothing about a yes or no before it
    names = [name for name in re.findall(r"\b[A-Z][^\W\d_]{2,}", result) if not _SAYS_FINAL.search(name)]
    if not all(_holds(lines[-1], name) for name in names):                                       # "1 Tesnokex" is not "day 1 of Kellinen"
        return False
    last = _values(lines[-1])
    if len(last) > 1 and (question := re.findall(r"[^.?!\n]*\?", asked)):
        pairs = re.findall(rf"([^\W\d_]{{2,}})['\"]?\s*(?::|=|has|have|is|->|→)\s*({_VALUE.pattern})", lines[-1], re.I)
        last = [found for name, number in pairs if _holds(question[-1], name) for found in _values(number)]
    return len(last) == 1 and abs(float(last[0][0]) - float(wanted[0][0])) <= 1e-6 * max(1.0, abs(float(wanted[0][0])))


def _named_afterwards(printed: str, messages: list, ask: Callable[[list, float], str]) -> str:
    """The answer in what a program printed without a RESULT line, "" when it is not there.

    "Cost: 16" and the route were right at the first try. For want of the word RESULT a whole new program was asked for, up to six for one question, 16 seconds each
    (sealed exam, 28 December 2026). To say which of a few lines is the answer takes the brain a second; every number of it has to stand in the output."""
    shown = str(printed or "").strip()
    if not shown or _FAILED.search(shown) or _refused(shown):
        return ""
    if "\n" not in shown and len(shown) <= 60 and len(_values(shown)) <= 1:                    # "Umar: 107, Zuzana: 97, Sabine: 11" is four results
        return shown.rstrip(".")
    result = result_of(str(ask([*messages, Message("system", WHICH_LINE.format(printed=shown[-1800:]))], 0.0) or ""))
    if not result:                                                                              # it wrote something else, once a whole new program: a last line that says "final" says it itself
        last = shown.splitlines()[-1].strip().rstrip(".")
        return last if len(last) <= 80 and len(_values(last)) == 1 and _SAYS_FINAL.search(last) else ""
    if _NOTHING.match(result) or "not there" in result.casefold() or len(result) > 300:
        return ""
    if _values(short := re.split(r"\s+[—–-]{1,2}\s+|\s*\((?=[^\d)]{3})|,?\s+(?:via|because|since|as|which)\b", result, maxsplit=1)[0]):
        result = short.strip()                                                                  # "26 coins — the lowest total cost of a trip from Ironmoor (via Thornbury)"
    there = {value for value, _places in _values(shown)}
    words = set(re.findall(r"[^\W\d_]{3,}", shown.casefold()))
    numbers = [value for value, _places in _values(result)]
    return result if all(number in there for number in numbers) and (numbers or words & set(re.findall(r"[^\W\d_]{3,}", result.casefold()))) else ""


def work_out(question: str, kind: str, messages: list, ask: Callable[[list, float], str], *,
             runner: Callable[[str], str] = run_snippet, twice: bool = False, seconds: float = 90.0,
             clock: Callable[[], float] = time.monotonic, at_hand: str = "") -> Worked | None:
    """Work the question out in the sandbox. None when no program settled it: the question is then answered as usual.

    ``ask(messages, temperature)`` is one call to the brain that returns its text. ``messages`` is the turn's own
    prompt, so a program for "and with seven people?" sees what it follows on. ``twice`` (DEEP turns) has a second
    program, written afresh, agree with the first; where it does not, more are written until two agree, five at most.
    One program counted the squares of a knight's route without its start and printed one move too few (live,
    2026-12-09)."""
    if kind == "trace":
        code = pasted_program(question)
        printed = runner(code) if code else ""
        if not code or _refused(printed):
            return None
        return Worked("trace", code, f"{printed.rstrip()}{passes_of(code, runner)}", printed.strip())
    until = clock() + seconds
    if kind == "zones":
        earlier = "\n".join(str(getattr(item, "content", "") or "") for item in messages if getattr(item, "role", "") == "user")[-4000:]
        at_hand = " ".join(filter(None, [places_time.how(question, earlier=earlier), at_hand]))
    if kind == "rule":
        return _find_rule(question, messages, ask, runner, until, clock)
    first = _find_result(kind, messages, ask, runner, until, clock, _PROGRAM_TRIES, at_hand)
    if first is None or not (twice or first.doubted) or first.only_one and not first.doubted:
        return first                                                             # exactly one arrangement keeps every clue: a second program never found another (2026-12-28)
    found = [first]
    for temperature in (0.6, 0.8, 0.9, 1.0):
        if clock() > until:
            break
        other = _find_result(kind, messages, ask, runner, until, clock, (temperature,), at_hand, tuple(item.result for item in found))
        if other is None:
            continue
        agreeing = next((item for item in found if same_result(item.result, other.result, names_of(other.program))), None)
        if agreeing is not None:
            # The one that kept more of the question is carried to the next one: of two programs that gave 23 points, the
            # first left out "red cards count double", because that hand had no red card (field exam, 2026-12-22).
            fuller = max((agreeing, other), key=lambda item: _kept(question, item.program))
            return replace(fuller, attempts=agreeing.attempts + len(found), agreed=True)
        found.append(other)
    if len(found) > 1:
        return replace(first, others=tuple(item.result for item in found[1:]))
    return first


def _kept(question: str, program: str) -> int:
    """How many of the question's own words and numbers a program uses."""
    words = lambda text: set(re.findall(r"[^\W\d_]{3,}|\d+", str(text).casefold()))
    return len(words(question) & words(program))


def second_look(worked: Worked, messages: list, ask: Callable[[list, float], str], *,
                runner: Callable[[str], str] = run_snippet, seconds: float = 60.0,
                clock: Callable[[], float] = time.monotonic, reply_gives: Callable[[str], bool] | None = None, at_hand: str = "") -> Worked:
    """A second program, written without sight of the first, for a result the writer of the reply will not take.

    The paths on a grid came to 270 by the program and to 240 in the reply, twice (championship, 2026-12-09). One of the
    two is wrong, and another program, not another try in the head, can say which. ``reply_gives(result)`` says whether the
    reply gives that result; where the second program gives neither, up to two more are written until one of them agrees
    with the first, with the reply (then the first of ``others`` is the reply's result) or with one another."""
    if worked.kind == "trace" or worked.rule or worked.agreed or worked.others or not worked.solved:
        return worked
    until, seen, written = clock() + seconds, [], worked.attempts
    for temperature in (0.6, 0.8, 1.0):
        other = _find_result(worked.kind, messages, ask, runner, until, clock, (temperature, min(1.0, temperature + 0.2)), at_hand, (worked.result, *(item.result for item in seen)))
        if other is None:
            break
        written += other.attempts
        if same_result(worked.result, other.result, names_of(other.program)):
            return replace(worked, agreed=True, attempts=written)
        if reply_gives is not None and reply_gives(other.result):
            return replace(worked, others=(other.result,), attempts=written)
        twin = next((item for item in seen if same_result(item.result, other.result, names_of(other.program))), None)
        if twin is not None:
            return replace(twin, agreed=True, attempts=written)
        seen.append(other)
        if reply_gives is None or clock() > until:
            break
    return replace(worked, others=tuple(item.result for item in seen), attempts=written) if seen else worked


# ------------------------------------------------------------------------------------ a program held to its question

#: "What date is 146 days after 3 Rennokane?": a place some steps away from a start of the same kind.
_A_SHIFT = re.compile(
    r"(?i)\b(?:what|which)\s+(?:date|day|weekday|month|week|year|floor|level|stop|station|seat|place|position|house|page|zone|"
    r"player|person|note|letter)\b[^.?!\n]{0,40}?\b(?P<n>\d{1,6})\s+(?P<unit>[a-z]+)\s+(?:after|before|past|on\s+from|from|"
    r"(?:later|earlier|further(?:\s+on)?)\s+than|above|below)\s+(?P<start>[^.?!\n,;]{1,60})")


#: "In 41 days", "171 days from now": a number of steps the question states.
_STEPS_STATED = re.compile(r"(?i)\b(?:in|after)\s+(\d{1,6})\s+(days?|nights?|turns?|rounds?|steps?|places?|stops?|seats?)\b|"
                           r"\b(\d{1,6})\s+(days?|nights?|turns?|rounds?|steps?|places?|stops?|seats?)\s+(?:from|after|before|later|earlier|on|further|ago)\b")


def _counted_in_the_head(tree: ast.AST, said: list[str]) -> str:
    """What to say when a program moves 40 places for the 41 days of the question, "" when it doesn't.

    "Today is the first night of the round. Which shift do I have in 41 days?" was worked out with 40 in 4 of 14 programs: the
    brain had taken today for the first of the 41 (2026-12-23). The number that stands in the question belongs in the program."""
    if not said:
        return ""
    numbers = {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and type(node.value) is int}
    stated = {int(value) for text in said for value in re.findall(r"(?<![\w.])\d{1,6}(?![\w.]*\d)", text)}
    for match in _STEPS_STATED.finditer(" ".join(said[-1].split())):
        count, unit = int(match[1] or match[3]), (match[2] or match[4]).rstrip("s")
        near = next((other for other in (count - 1, count + 1) if other in numbers and other not in stated), None)
        if count > 4 and count not in numbers and near is not None:
            return (f"The question says {count} {unit}s, and this program moves {near}. Nothing is counted in the head: {count} itself belongs in "
                    f"the program. One {unit} on from today is the next one in the round, so {count} {unit}s on is {count} steps from today's place.")
    return ""


def _stops_early(program: str, said: list[str]) -> bool:
    """Whether a program can leave its walk before the number of steps the question states: a second program has to agree with it.

    "while day < 41: ... if shifts[day % 8] == 'night': break" gave night after three days instead of 41 (2026-12-23)."""
    return bool(said and _STEPS_STATED.search(" ".join(said[-1].split())) and any(isinstance(node, ast.Break) for node in ast.walk(ast.parse(program))))


#: "Today is a Friday", "suppose today is 3 March 2031": the question names its own today. Not "how many days from today is Easter?".
_ITS_OWN_TODAY = re.compile(r"(?i)(?<!from )(?<!after )(?<!before )(?<!than )(?<!and )(?<!until )\btoday(?:['’]s\s+date)?\s+(?:is|was|were)\s+(?!it\b|the\s+day\b)\w")
_READS_THE_CLOCK = {"date": ("today",), "datetime": ("today", "now", "utcnow"), "time": ("time", "localtime", "gmtime")}


def _by_the_clock(tree: ast.AST) -> bool:
    """Whether a program asks the computer for today's date: "date.today()", "datetime.now()", "time.time()"."""
    return any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, (ast.Name, ast.Attribute))
               and node.func.attr in _READS_THE_CLOCK.get(ast.unparse(node.func.value).split(".")[-1], ()) for node in ast.walk(tree))


def _hollow(tree: ast.AST) -> bool:
    """Whether an assertion cannot fail: "assert back == (month, day) or True", written once the check had failed."""
    return any(isinstance(node, ast.Assert) and isinstance(node.test, ast.BoolOp) and isinstance(node.test.op, ast.Or)
               and any(isinstance(part, ast.Constant) and part.value for part in node.test.values) for node in ast.walk(tree))


def _of_another_question(program: str, said: list[str]) -> str:
    """What to say when the program works with the names of another question of the conversation, "" when it doesn't.

    Two made-up calendars had been talked about, and "what date is 102 days after 20 Mirlysium?" was worked out in the other
    one, which has no Mirlysium (field exam, 2026-12-23)."""
    if len(said) < 2:
        return ""
    question = " ".join(said[-1].split())
    lists = names_of(program)
    for match in re.finditer(r"(?<=[^.!?:] )[A-Z][^\W\d_]{3,}\b", question):
        name = match[0]
        home = next((text for text in reversed(said[:-1]) if _holds(text, name)), "")
        others = " ".join(text for text in said[:-1] if text != home) if home else ""
        strange = [names for names in lists if sum(_holds(others, one) and not _holds(home, one) and not _holds(question, one) for one in names) >= 2]
        if home and strange and not _holds(program, name):
            return (f"The question is about {name}, and this program never names it: {', '.join(strange[0][:4])} belong to another "
                    f"question. These are the rules that hold here:\n{home.strip()[:1800]}\n")
    return ""


def fault_in(program: str, messages: list, runner: Callable[[str], str]) -> str:
    """What is wrong with a program that ran, in words for its writer; "" when nothing is, or it cannot be told.

    Moved by nothing, the start has to come back. "What date is 146 days after 3 Rennokane?" was worked out as 8 Torlysite
    for 7: the start was numbered from 1 and read back from 0, and the program's own check of that ended in "or True"
    (field exam, 2026-12-23). So the program is run once more with 0 in place of the 146."""
    try:
        tree = ast.parse(program)
    except (SyntaxError, ValueError, RecursionError):
        return ""
    said = [str(getattr(item, "content", "") or "") for item in messages if getattr(item, "role", "") == "user"]
    if strange := _of_another_question(program, said):
        return strange
    if said and _ITS_OWN_TODAY.search(" ".join(said[-1].split())) and _by_the_clock(tree):
        # "Today is a Friday. What day is it 382 days from now?" was counted from the real day, a Wednesday (2026-12-23).
        return ("The question says what day today is, and this program takes the computer's date instead. Start from the day the "
                "question names, with no today() and no now().")
    if miscounted := _counted_in_the_head(tree, said):
        return miscounted
    asked = _A_SHIFT.search(" ".join(said[-1].split())) if said else None
    if asked is not None and len(re.findall(rf"(?<![\w.]){asked['n']}(?![\w.]*\d)", " ".join(said[-4:]))) == 1:
        moved = [node for node in ast.walk(tree) if isinstance(node, ast.Constant) and type(node.value) is int and node.value == int(asked["n"])]
        for node in moved:
            node.value = 0
        back = result_of(runner(ast.unparse(tree))) if moved and int(asked["n"]) else ""
        for node in moved:
            node.value = int(asked["n"])
        start, wanted, given = asked["start"].strip(), *([value for value, _ in _values(text)] for text in (asked["start"], back))
        name = next((name for names in names_of(program) for name in names if _holds(start, name)), "")
        off = (not _holds(back, name) or bool(wanted) and wanted[0] not in given) if name else (
            len(wanted) == len(given) and sum(abs(one - other) for one, other in zip(wanted, given)) == 1)
        if back and off:
            return (f"With 0 {asked['unit']} in place of {asked['n']} this program gives {back}, and {start} has to come back. "
                    "The start is turned into a number one way and the number is read back another way: count from 0 in both.")
    if _hollow(tree):
        return ("An assertion that ends in \"or True\" checks nothing. Leave the check as it is, and correct the program where "
                "it fails.")
    return ""


def _checks_told(code: str) -> str:
    """The program with the values behind every assertion that says nothing of its own. "AssertionError: (line 21)" told the
    brain so little that it sent the same program back, word for word, twice (field exam, 2026-12-23)."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return code
    lines = code.encode("utf-8").split(b"\n")                             # an offset counts bytes
    silent = [node for node in ast.walk(tree) if isinstance(node, ast.Assert) and node.msg is None]
    for node in sorted(silent, key=lambda item: (item.end_lineno, item.end_col_offset), reverse=True):
        sides, waiting = [], [node.test]
        while waiting:
            part = waiting.pop(0)
            if isinstance(part, ast.BoolOp):
                waiting += part.values
            elif isinstance(part, ast.UnaryOp):
                waiting.append(part.operand)
            elif isinstance(part, ast.Compare):
                sides += [side for side in (part.left, *part.comparators) if not isinstance(side, ast.Constant)]
        shown = list(dict.fromkeys(ast.unparse(side) for side in sides))[:4]
        if shown:
            row, told = node.end_lineno - 1, ", ".join(f"{text!r}, lambda: ({text})" for text in shown)
            lines[row] = lines[row][:node.end_col_offset] + f", _seen({told})".encode() + lines[row][node.end_col_offset:]
    return b"\n".join(lines).decode("utf-8")


def _from_the_head(test: ast.expr, given: set[float]) -> bool:
    """Whether an assertion wants a figure that nobody stated: "assert steps == 44", "assert total == 17 + 4 * 34"."""
    for part in ast.walk(test):
        if not isinstance(part, ast.Compare) or not any(isinstance(sign, ast.Eq) for sign in part.ops):
            continue
        for side in (part.left, *part.comparators):
            inside = list(ast.walk(side))
            if any(isinstance(node, (ast.Name, ast.Call, ast.Attribute, ast.Subscript)) for node in inside):
                continue
            if any(isinstance(node, ast.Constant) and type(node.value) in (int, float) and abs(node.value) > 2 and float(node.value) not in given
                   for node in inside):
                return True
    return False


def _run_past_guesses(code: str, said: list[str], runner: Callable[[str], str]) -> tuple[str, str, bool]:
    """What the program prints, the program as it ran, and whether a check with a figure from the head was passed over.

    "assert steps == 44" stood in a right program that gave 42, and the program was thrown away for it, 12 seconds each time
    (made-up calendars, 2026-12-23). Such a check knows no more than the head does. What it is worth is a second program."""
    printed, guessed = runner(code), False
    given = {float(value) for text in said for value, _ in _values(text)}
    for _ in range(4):
        failed = re.search(r"AssertionError\b.*\(line (\d+)\)\s*\Z", printed, re.S)
        if not failed:
            break
        node = next((node for node in ast.walk(ast.parse(code)) if isinstance(node, ast.Assert) and node.lineno <= int(failed[1]) <= node.end_lineno), None)
        if node is None or not _from_the_head(node.test, given):
            break
        lines = code.encode("utf-8").split(b"\n")
        first, last = node.lineno - 1, node.end_lineno - 1
        kept = lines[first][:node.col_offset] + b"pass" + lines[last][node.end_col_offset:]
        code = b"\n".join([*lines[:first], kept, *[b""] * (last - first), *lines[last + 1:]]).decode("utf-8")
        printed, guessed = runner(code), True
    return printed, code, guessed


def _with_the_ready_class(code: str) -> str:
    """The program without an import of ``Round`` or a class of that name written again: it is there already.

    One the brain wrote itself moved through the parts instead of the places, and "off" became "night" (2026-12-23)."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return code
    lines = code.split("\n")
    for node in tree.body:
        if (isinstance(node, ast.ImportFrom) and [alias.name for alias in node.names] == ["Round"]
                or isinstance(node, ast.Import) and [alias.name for alias in node.names] == ["Round"]
                or isinstance(node, ast.ClassDef) and node.name == "Round" and {"move", "steps"} & {
                    part.name for part in node.body if isinstance(part, ast.FunctionDef)}):
            lines[node.lineno - 1:node.end_lineno] = [""] * (node.end_lineno - node.lineno + 1)      # the lines keep their numbers
    return "\n".join(lines)


#: What is ready in a program under ``hayat_tools``, with how many arguments it takes at least: a function of the same name with fewer is another one.
READY_FUNCTIONS = {"solve": 2, "next_to": 2, "places_between": 2, "lies_between": 3, "partner": 3, "held": 2, "months": 2, "same_ones": 2}


def ended_badly(printed: str) -> bool:
    """Whether a program was refused or stopped with an error."""
    return _refused(printed) or _FAILED.search(printed) is not None


def weekday_without_a_date(code: str) -> bool:
    """Whether a program asks for the weekday of something that was read as a clock time only.

    strptime("09:00", "%H:%M") is nine o'clock on 1 January 1900, a Monday: no shift was on a Sunday, and the 50 % on top were missing (29 December 2026)."""
    if not re.search(r"\.(?:iso)?weekday\(|%[Aa]\b", code):
        return False
    formats = re.findall(r"""strptime\([^()]*?,\s*[rf]?(["'])(?P<form>[^"'\n]*)\1""", code)
    clocks = [form for _quote, form in formats if "%H" in form or "%I" in form]
    return bool(clocks) and not any(re.search(r"%[djxcuU]", form) for _quote, form in formats) and not re.search(r"\bdate\(|\bdatetime\(\s*\w+\s*,|fromisoformat\(|\.today\(|\.now\(|\bcombine\(", code)


def never_used(code: str) -> list[str]:
    """What a program works out or writes down at its top level and then never reads.

    A bill came out wrong in eight programs because the later number of visits stood in a list of its own that nothing used (sealed exam, 28 December 2026)."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    targets = [target for node in tree.body if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None
               for target in (node.targets if isinstance(node, ast.Assign) else [node.target])]
    read = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)}
    return list(dict.fromkeys(target.id for target in targets if isinstance(target, ast.Name) and target.id not in read and not target.id.startswith("_")))


def without_own_copies(code: str) -> str:
    """The program without the import of ``hayat_tools`` and without the brain's own versions of what is ready there.

    Told that ``solve`` is ready, it wrote one of its own on top, half as long as the program, which failed on the first clue about somebody who had
    no place yet; every clue was right (exam, 28 December 2026)."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return code
    lines = code.split("\n")
    for node in tree.body:
        imported = isinstance(node, ast.ImportFrom) and node.module == "hayat_tools" or isinstance(node, ast.Import) and any(alias.name == "hayat_tools" for alias in node.names)
        own = isinstance(node, ast.FunctionDef) and len(node.args.args) >= READY_FUNCTIONS.get(node.name, 99)
        if imported or own:
            first = min([node.lineno, *(item.lineno for item in getattr(node, "decorator_list", []))])
            lines[first - 1:node.end_lineno] = [""] * (node.end_lineno - first + 1)               # the lines keep their numbers
    return re.sub(r"\bhayat_tools\.", "", "\n".join(lines))


@cache
def _solver() -> str:
    """The ready class and ``solve`` in one source, for the sandbox."""
    return READY + "\n\n" + (Path(__file__).with_name("solver_kit.py")).read_text(encoding="utf-8")


#: The text of a message with a pasted text in it, as a program finds it, and what the brain is told about it. It used to type the pasted figures into its
#: program, 200 numbers at 33 tokens a second and twice over: 45 seconds for an average, and a longer list did not fit at all (2026-12-28).
PASTED = "pasted.txt"
AT_HAND = (f"The text they pasted stands beside your program as a file: open('{PASTED}') gives it line by line, rows('{PASTED}') the rows of a table with a heading as "
           f"dictionaries (numbers are numbers already), open('{PASTED}').read() all of it. Read the data from there and never type it into the program. It begins like this:\n"
           f"import re\ntext = open('{PASTED}').read()\nfound = re.findall(r'(...) ... (...)', text)")
_OPENS = re.compile(r"(?<![\w.])open(?=\s*\()")


def pasted_files(message: str) -> dict[str, str]:
    """{"pasted.txt": the text} for a message with a longer pasted text that has something to count in it, else {}."""
    found = apart(message) or table_in(message)
    if found is None or len(found[1]) < 300 and not table_in(message) or sum(map(str.isdigit, found[1])) < 40 and found[1].count("\n") < 10 and not table_in(message):
        return {}
    return {PASTED: found[1]}


_USES_THE_KIT = re.compile(r"\b(?:solve|who_is_ahead|whole_order|held|months|later|first_end|stands_in|ways_through|what_to_order|hours_within|same_ones|one_form|still_open|hours_in_common|time_there|time_between)\s*\(")


def run_program(code: str, files: dict[str, str] | None = None) -> str:
    """Run a program the brain wrote for a question, the ready class ``Round`` at its hand, ``solve`` where it calls it, and the pasted text as a file."""
    code = without_own_copies(code)
    if files and re.search(r"\b(?:open|rows)\s*\(", code):
        ready = _solver().replace("\nFILES: dict = {}\n", "\n").replace("\nCUT: dict = {}\n", "\n")
        return run_snippet(_checks_told(_with_the_ready_class(_OPENS.sub("opened", code))), ready=ready, data={"FILES": files, "CUT": {}})
    return run_snippet(_checks_told(_with_the_ready_class(code)), ready=_solver() if _USES_THE_KIT.search(code) and "def solve" not in code else True)


def _find_result(kind: str, messages: list, ask: Callable[[list, float], str], runner: Callable[[str], str],
                 until: float, clock: Callable[[], float], tries: tuple[float, ...], at_hand: str = "", known: tuple[str, ...] = ()) -> Worked | None:
    """One program that runs and prints a RESULT, its errors sent back for another try. ``at_hand``: what it finds beside it, said last. ``known``: what programs before it came to; one that
    ends in the same number without the word RESULT needs no question about it."""
    runner = run_program if runner is run_snippet else runner
    how = " ".join(filter(None, [{"dates": WRITE_DATES, "logic": WRITE_LOGIC, "order": WRITE_ORDER, "zones": ""}.get(kind, WRITE_PROGRAM), at_hand]))
    convo, seen, problem = [*messages, Message("system", how)], set(), ""
    user_said = [str(getattr(item, "content", "") or "") for item in messages if getattr(item, "role", "") == "user"]
    for attempt, temperature in enumerate(tries, 1):
        said = ask(convo, temperature)
        code = program_in(said)
        if not code:
            return None                             # NO PROGRAM, or prose where a program was asked for
        written = _squeezed(code)
        if written in seen:                         # it copies what stands before it: the next one is written without sight of it
            convo = [*messages, Message("system", f"{how}\n\nA first program went wrong. {problem} Write yours another way.")]
            if clock() > until:
                break
            continue
        printed, code, guessed = _run_past_guesses(code, user_said, runner)
        result = result_of(printed)
        if not result and "RESULT:" not in printed and (result := next((one for one in known if _comes_to(one, printed, user_said[-1] if user_said else "")), "") or _named_afterwards(printed, messages, ask)):
            printed = f"{printed.rstrip()}\nRESULT: {result}"
        fault = fault_in(code, messages, runner) if result else _of_another_question(code, user_said)
        if result and not fault and (attempt > 1 or not _NOTHING.match(result)):
            return Worked(kind, code, printed, result, attempts=attempt, doubted=guessed or kind == "dates" and _stops_early(code, user_said))
        if clock() > until:
            break
        if fault or not result:
            seen.add(written)                       # "no answer" may be right, and is believed when it comes again
        if fault:
            problem = fault
            if not result:                          # written afresh: with the wrong names before it, it would keep them
                convo = [*messages, Message("system", f"{how}\n\nA first program went wrong. {problem}")]
                continue
        elif result:
            problem = (f"It printed RESULT: {result}. Either a rule of the question is modelled wrongly, or there really "
                       "is no answer. Read the question again, rule by rule.")
        elif _FAILED.search(printed) or _refused(printed):
            problem = f"That did not work: {printed.strip()[-600:]}"
        else:
            problem = f"It printed no RESULT line, only: {printed.strip()[-400:]}"
        convo = [*messages, Message("system", how), Message("assistant", f"```python\n{code}\n```"),
                 Message("system", f"{problem}\n{_AGAIN}")]
    return None


def _refused(printed: str) -> bool:
    return printed.startswith(("Refused before running", "Stopped: the code ran longer"))


def _find_rule(question: str, messages: list, ask: Callable[[list, float], str], runner: Callable[[str], str],
               until: float, clock: Callable[[], float]) -> Worked | None:
    """A rule that gives every example's output, tried on them in the sandbox; at most five tries."""
    pairs, asked = examples_of(question)
    if found := _searched_rule(pairs, asked, runner):
        return found
    tried: list[str] = []
    code, table = "", ""
    for attempt, temperature in enumerate(_RULE_TRIES, 1):
        convo = [*messages, Message("system", WRITE_RULE)]
        if tried:
            convo += [Message("assistant", f"```python\n{code}\n```"), Message("system", (
                f"Run on the examples, that gives:\n{table}\nIt is not the rule."
                + (f" Nor were these: {'; '.join(tried[:-1])}." if len(tried) > 1 else "")
                + " Look at every example again, the failing ones first, and write a different rule(x): one ```python "
                  "block and nothing else."))]
        code = program_in(ask(convo, temperature))
        if not code or "rule" not in {node.name for node in ast.walk(ast.parse(code))
                                      if isinstance(node, ast.FunctionDef)}:
            return None
        copied = [wanted for _, wanted in pairs if len(repr(wanted)) > 6 and repr(wanted) in code]
        check = (f"{code}\n\nfor given, wanted in {pairs!r}:\n    try:\n        got = rule(given)\n"
                 "    except Exception as error:\n        got = type(error).__name__ + ': ' + str(error)\n"
                 "    got = list(got) if isinstance(got, tuple) else got\n"
                 "    print(given, '->', got, '(right)' if got == wanted else f'(wrong: the example says {wanted})')\n"
                 + (f"print('RESULT:', rule({asked!r}))\n" if asked is not None else ""))
        table = runner(check).strip()
        fits = not copied and table.count("(right)") == len(pairs) and "(wrong:" not in table
        if fits and (asked is None or result_of(table)):
            return Worked("rule", code, table, result_of(table), attempts=attempt)
        if copied:
            table += "\n(it copies an example's output instead of working it out)"
        failing = next((line for line in table.splitlines() if "(wrong:" in line), table.splitlines()[-1] if table else "")
        tried.append(f"{_described(code)}: {failing[:200]}")
        if clock() > until:
            break
    return Worked("rule", code, table, "", attempts=len(tried), solved=False, tried=tuple(tried)) if tried else None


def _searched_rule(pairs: list[tuple[Any, Any]], asked: Any, runner: Callable[[str], str]) -> Worked | None:
    """The shortest sequence of ordinary operations that gives every example's output (app/rule_search.py), or None."""
    if len(pairs) < 2:
        return None
    from app import rule_search

    call = f"search({pairs!r}, {asked!r})"
    printed = runner(f"{inspect.getsource(rule_search)}\n\nprint('FOUND', {call})")
    found = next((line[6:] for line in printed.splitlines() if line.startswith("FOUND ")), "")
    try:
        rules = ast.literal_eval(found) if found else []
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return None
    if not rules:
        return None
    best, others = rules[0], rules[1:]
    shown = "\n".join(" -> ".join(map(repr, path)) for path in best["shown"])
    ties = tuple(repr(rule["answer"]) for rule in others if rule["cost"] <= best["cost"])
    also = ""
    if others:
        other = others[0]
        also = (f"The examples allow another rule too: {', then '.join(other['steps'])}, which gives {other['answer']!r}. "
                + ("Say that both fit and that the examples do not settle it." if ties else
                   "Mention it in one short sentence; the first is the simpler one."))
    result = repr(best["answer"]) if asked is not None and isinstance(best["answer"], (list, bool)) else (
        str(best["answer"]) if asked is not None else "")
    return Worked("rule", call, shown + (f"\nRESULT: {result}" if result else ""), result, others=ties,
                  rule=", then ".join(best["steps"]), also=also)


def passes_of(code: str, runner: Callable[[str], str], most: int = 40) -> str:
    """What each pass of the program's loops leaves in its variables, for the reply that explains its output.

    With only the output in front of it the brain still traced the loop in its head, took "ch.upper() + r" for a
    reset and gave its own answer (field exam, 2026-12-09)."""
    tree = ast.parse(code)
    if "passes_seen" in code:
        return ""

    def names(nodes: list[ast.stmt]) -> list[str]:
        found: list[str] = []
        for node in (inner for stmt in nodes for inner in ast.walk(stmt)):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                found.append(node.id)
            elif isinstance(node, (ast.Subscript, ast.Attribute)) and isinstance(node.ctx, ast.Store):
                found += [node.value.id] if isinstance(node.value, ast.Name) else []
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                  and isinstance(node.func.value, ast.Name) and node.func.attr in _CHANGING_METHODS):
                found.append(node.func.value.id)
        return list(dict.fromkeys(found))

    class Watched(ast.NodeTransformer):
        def _loop(self, node: Any) -> Any:
            self.generic_visit(node)
            targets = names([ast.Expr(node.target)]) if isinstance(node, ast.For) else []
            shown = targets + [name for name in names(node.body) if name not in targets]
            if shown:
                parts = " + ', ' + ".join(f"'{name}=' + repr({name})[:70]" for name in shown[:6])
                note = ast.parse(f"if len(passes_seen) < {most}:\n    passes_seen.append({parts})").body
                node.body = [ast.Try(body=node.body, handlers=[], orelse=[], finalbody=note)]
            return node

        visit_For = visit_While = _loop

    watched = ast.unparse(ast.fix_missing_locations(Watched().visit(tree)))
    if "passes_seen" not in watched:
        return ""
    printed = runner(f"passes_seen = []\n{watched}\nprint('AFTER EACH PASS')\nprint('\\n'.join(passes_seen))")
    passes = printed.partition("AFTER EACH PASS\n")[2].rstrip()
    if not passes or _FAILED.search(printed):
        return ""
    cut = "\n..." if passes.count("\n") + 1 >= most else ""
    return f"\n\nThe variables after each pass of its loop{'s' if code.count('for ') + code.count('while ') > 1 else ''}:\n{passes}{cut}"


#: Methods that change the list, dictionary or set they are called on.
_CHANGING_METHODS = frozenset("append extend insert remove pop clear sort reverse add discard update setdefault popitem "
                              "appendleft popleft rotate".split())


def _described(code: str) -> str:
    """A rule in one line: what its function returns."""
    body = [line.strip() for line in code.splitlines() if line.strip() and not line.strip().startswith(("#", "def ", '"'))]
    return " / ".join(body)[:160]


# ---------------------------------------------------------------------------------- the reply against the result

_ANSWER_LINE = re.compile(r"(?im)^\W*(?:final\s+)?answer\b\W*[:=]\s*(.+?)\s*$")
_VALUE = re.compile(r"(?<![\w.])[-−]?\d[\d,]*(?:\.\d+)?(?:\s*/\s*\d[\d,]*)?(?!(?!(?:st|nd|rd|th)\b)\w)", re.I)      # "the 13th" is 13


def _values(text: str) -> list[tuple[Fraction, int]]:
    """The numbers in a text, each with how many decimals it is written to."""
    found = []
    for match in _VALUE.finditer(str(text or "")):
        token = match.group(0).replace(",", "").replace("−", "-").replace(" ", "")
        try:
            top, _, bottom = token.partition("/")
            value = Fraction(top) / Fraction(bottom) if bottom else Fraction(token)
        except (ValueError, ZeroDivisionError):
            continue
        found.append((value, len(token.partition(".")[2]) if not bottom else 12))
    return found


def _same(wanted: Fraction, shown: Fraction, places: int) -> bool:
    """The computed value as a person writes it: rounded to the places shown, or as a percentage."""
    for value in (wanted, wanted * 100):
        if value == shown:
            return True
        if places < 12 and (places or not value.denominator == 1):
            if abs(value - shown) <= Fraction(1, 2 * 10 ** places) and not (shown == 0 and value != 0):
                return True
    return False


def _squeezed(text: str) -> str:
    return re.sub(r"[\s*_`'\"\\$]+", "", str(text)).casefold()


def names_of(program: str) -> list[tuple[str, ...]]:
    """The lists of names a program picks its result from: the months of a calendar, the players, the stops."""
    try:
        tree = ast.parse(program)
    except (SyntaxError, ValueError, RecursionError):
        return []
    found = []
    for node in ast.walk(tree):
        items = node.elts if isinstance(node, (ast.List, ast.Tuple, ast.Set)) else node.keys if isinstance(node, ast.Dict) else []
        if items and all(isinstance(item, (ast.List, ast.Tuple)) and item.elts for item in items):
            items = [item.elts[0] for item in items]                       # [("Mon", 3), ("Tue", 5)]
        said = [item.value for item in items if isinstance(item, ast.Constant) and isinstance(item.value, str)]
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "split"
                and isinstance(node.func.value, ast.Constant) and isinstance(node.func.value.value, str) and not node.args):
            said = node.func.value.value.split()
        names = tuple(dict.fromkeys(name for name in said if re.search(r"[^\W\d_]{2}", name)))
        if len(names) >= 2:
            found.append(names)
    return found


def names_its_parts(worked: Worked, request: str) -> bool:
    """Whether a message names something of the lists the last program worked with: "20 Mirlysium" of its months."""
    return any(_holds(request, name) for names in names_of(worked.program) for name in names)


def _holds(text: str, name: str) -> bool:
    return bool(name) and re.search(rf"(?i)(?<!\w){re.escape(name)}(?!\w)", str(text or "")) is not None


def _misnamed(worked: Worked, reply: str) -> bool:
    """Whether the reply names another one of the program's list than its result does. "13 Dranokium" passed for "13
    Cornokane", because both hold 13 (field exam, 2026-12-23)."""
    numbers = re.findall(r"\d+", worked.result)
    for names in names_of(worked.program):
        chosen = [name for name in names if _holds(worked.result, name)]
        others = [name for name in names if name not in chosen and _holds(reply, name)]
        if len(chosen) != 1 or not others:
            continue
        if not _holds(reply, chosen[0]):
            return True
        if len(numbers) == 1:                                              # both are named: which one stands with the number?
            beside = [name for name in (chosen[0], *others) if re.search(
                rf"(?i)(?<![\w.]){numbers[0]}(?:st|nd|rd|th)?\W+(?:of\s+)?{re.escape(name)}(?!\w)|"
                rf"(?<!\w){re.escape(name)}\W+(?:the\s+|day\s+)?{numbers[0]}(?!\w)", reply)]
            if beside and chosen[0] not in beside:
                return True
    return False


def _yes_or_no(text: str) -> str:
    """"yes" or "no" when a result or a reply opens with one. "By how many credits is the day pass cheaper?" had printed 6 and nothing of the direction, and the reply
    began "Yes — the day pass would be cheaper by 6 credits", over figures that showed the opposite (practice, 28 December 2026)."""
    found = re.match(r"(?i)[\W_]*(yes|yep|yeah|no|nope)\b(?![-.]?\s*(?:one|of|\d))", str(text or ""))
    return "" if found is None else "yes" if found[1].casefold().startswith("y") else "no"


def same_result(one: str, other: str, names: list[tuple[str, ...]] | tuple = ()) -> bool:
    """Whether two programs found the same thing, however each worded it. ``names``: the lists one of them picks from."""
    if _squeezed(one) == _squeezed(other):
        return True
    if any(_holds(one, name) != _holds(other, name) for group in names for name in group):
        return False
    if (said := _yes_or_no(one)) and (against := _yes_or_no(other)) and said != against:
        return False
    ours, theirs = [value for value, _ in _values(one)], [value for value, _ in _values(other)]
    return bool(ours) and len(ours) == len(theirs) and all(
        abs(float(a) - float(b)) <= 1e-6 * max(1.0, abs(float(a))) for a, b in zip(ours, theirs))


def settled(worked: Worked, reply: str) -> str:
    """The reply when the writer will not take the result, or cannot show the way to it without a mistake: what was worked
    out, said plainly, above its "Answer:" lines. An explanation that leads to another result is left out.

    It replaces another result only when the program is the question's own, two programs agree or a rule was tested on
    every example."""
    body, labelled = _closing_lines(reply)
    shown = worked.result if len(worked.result) <= 400 else worked.result[:400] + "..."
    if worked.kind == "trace":
        passes = worked.printed.partition("The variables after each pass")[2]
        said = f"It prints:\n\n```\n{shown}\n```"
        if passes:
            lines = passes.partition("\n")[2].strip().splitlines()
            said += "\n\nAfter each pass of the loop:\n\n" + "\n".join(f"- `{line}`" for line in lines[:20])
    elif worked.rule:
        steps = worked.printed.splitlines()
        said = (f"The rule that fits every example: {worked.rule}.\n\nFor the new input: {steps[-2]}\n\nSo the output is "
                f"{shown}." if len(steps) > 1 else f"The rule that fits every example: {worked.rule}.")
    else:
        said = (f"{shown}.\n\nI worked this out with a short program that goes through it case by case"
                + (", and a second one, written separately, gives the same." if worked.agreed else "."))
    if not labelled:
        return said
    first = re.sub(r"(?i)^(\W*(?:final\s+)?answer\b\W*?[:=]\s*)(.+?)(\s*\**)\s*$",
                   lambda match: match[1] + worked.result.replace("\n", " ") + match[3], labelled[0])
    return said + "\n\n" + "\n".join([first, *labelled[1:]])


def _closing_lines(reply: str) -> tuple[str, list[str]]:
    """The reply and its closing "Answer: ..." line with any labelled line after it ("Confidence: 90")."""
    lines = str(reply or "").rstrip().splitlines()
    for count in (1, 2, 3):
        if len(lines) > count and re.match(r"(?i)^\W*(?:final\s+)?answer\b\W*[:=]", lines[-count].strip()):
            if all(not line.strip() or re.match(r"^\W*[A-Za-z][\w ]{0,24}\W*[:=]", line) for line in lines[-count:]):
                return "\n".join(lines[:-count]).rstrip(), [line.strip() for line in lines[-count:] if line.strip()]
    return str(reply or "").rstrip(), []


def before_closing_lines(reply: str, note: str) -> str:
    """The reply with a note added, above a closing "Answer: ..." or "CONFIDENCE: 90" line it was asked to end with."""
    body, labelled = _closing_lines(reply)
    if not labelled:
        lines = body.splitlines()
        if len(lines) > 1 and re.match(r"^\W*[A-Z][A-Z ]{2,24}:\s*\S.{0,60}$", lines[-1].strip()):
            body, labelled = "\n".join(lines[:-1]).rstrip(), [lines[-1].strip()]
    return "\n\n".join(part for part in (body, note, "\n".join(labelled)) if part)


def with_result_noted(worked: Worked, reply: str) -> str:
    """The reply with what the program gives added, above a closing "Answer: ..." line."""
    shown = worked.result if len(worked.result) <= 200 else worked.result[:200] + "..."
    return before_closing_lines(reply, f"The program I ran for this gives: {shown}")


_FIGURE = r"(?P<figure>[-−]?\d[\d,]*(?:\.\d+)?)(?![\d:.,]*\d)\s*(?P<unit>[^\W\d_]{3,})?"
_OPENS_WITH = re.compile(r"(?i)^\W*(?:(?:that|it|this|the\s+(?:\w+\s+){1,4}?)(?:['’]s|is|takes|needs|costs|comes\s+to)\s+|(?:that|it)\s+(?:is|takes|needs|costs|comes\s+to)\s+|"
                         r"you\s+(?:need|pay|get|have)\s+|there\s+are\s+)?(?:exactly\s+|only\s+)?\W*" + _FIGURE)


def _opens_otherwise(worked: Worked, reply: str) -> bool:
    """Whether the reply begins with another figure than the one worked out, for the same thing. "8 steps. The search found a 10-step path, but that's not optimal", and as its
    last line the right 10: whoever reads it takes the first (practice, 28 December 2026)."""
    own, first = re.fullmatch(r"\W*" + _FIGURE + r"\W*", worked.result.strip()), next((line for line in str(reply or "").splitlines() if line.strip()), "")
    said = _OPENS_WITH.match(first)
    if own is None or said is None:
        return False
    (wanted, _), (shown, places) = _values(own["figure"])[0], _values(said["figure"])[0]
    if _same(wanted, shown, places):
        return False
    ends = re.match(r"\W*(?:[.!:]|\*|\s[—–-]\s|$)", first[said.end():]) is not None                     # "8 steps." and no more is said to be the answer
    if own["unit"] and said["unit"]:
        return own["unit"][:4].casefold() == said["unit"][:4].casefold() and (ends or len(first.split()) <= 12)
    return ends


def disagrees(worked: Worked, reply: str) -> bool:
    """Whether the reply's final answer is something else than what the program worked out."""
    if not worked.solved or not worked.result or worked.others or worked.kind == "trace" and len(worked.result) > 200:
        return False
    if _opens_otherwise(worked, reply) or (wanted_word := _yes_or_no(worked.result)) and (said_word := _yes_or_no(reply)) and said_word != wanted_word:
        return True
    lines = _ANSWER_LINE.findall(str(reply or ""))
    final = lines[-1] if lines else re.sub(r"```.*?(?:```|\Z)", " ", str(reply or ""), flags=re.S)
    if _squeezed(worked.result) in _squeezed(final):
        return False
    if _misnamed(worked, final):
        return True
    if (worked.kind == "zones" or re.fullmatch(r"\W*\d{1,2}:\d{2}\W*", worked.result)) and (otherwise := places_time.left_out(worked.result, final)) is not None:
        return otherwise                                                              # "from 3 to 5 pm" says what "15:00 to 17:00" does
    wanted = _values(worked.result)
    if wanted:
        shown = _values(final)
        return not all(any(_same(value, other, places) for other, places in shown) for value, _ in wanted[:20])
    spoken = {"true": ("true", "yes"), "false": ("false", "no")}
    words = re.findall(r"[^\W\d_]+", worked.result.casefold())
    if not words:
        return False
    said = set(re.findall(r"[^\W\d_]+", final.casefold()))
    return not any(word in said for word in spoken.get(words[-1], (words[-1],)))
