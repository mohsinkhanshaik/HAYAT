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
from typing import Any, Callable

from app.compute_sandbox import check_source, run_snippet
from app.models.base import Message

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
_SEQUENCE_MARK = re.compile(r"(?im)\b(?:day|step|round|turn|week|move|stage)\s+\d+\s*[:.)-]|^\s*\d{1,2}[.)]\s")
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
_SCHEDULE = re.compile(r"(?i)\b(?:tasks?|jobs?|activit(?:y|ies)|steps?)\b.*\b\d+\s+(?:days?|hours?|weeks?|minutes?)\b.*"
                       r"\b(?:after|depends?|requires?|prerequisites?|until|before)\b", re.S)
_DATES = re.compile(r"(?i)\bhow\s+many\s+(?:days|weeks|weekdays|working\s+days|business\s+days|mondays?|tuesdays?|"
                    r"wednesdays?|thursdays?|fridays?|saturdays?|sundays?)\b[^.?!\n]{0,60}\b(?:between|from|until|till)\b"
                    r"|\bwhat\s+(?:day\s+of\s+the\s+week|weekday)\b[^?]{0,80}\b\d{4}\b"
                    r"|\b(?:what|which)\s+(?:date|day)\b[^.?!\n]{0,40}\b\d+\s+(?:days?|weeks?|months?)\s+"
                    r"(?:after|before|from|later|earlier)\b")


def kind_of(request: str) -> str:
    """What one program can settle here: "trace", "rule", "steps", "count", "fewest", "logic", "schedule", "numbers"
    or "dates"; "" for everything else, code to read included ("write a function that rotates ...")."""
    text = str(request or "").strip()
    if not text or len(text) > 8000:
        return ""
    if pasted_program(text):
        return "trace"
    value = " ".join(text.split())
    if not _ASKS_A_VALUE.search(value) or _WANTS_CODE.search(value):
        return ""
    pairs, _ = examples_of(text)
    if len(pairs) >= 2 and _ASKS_RULE.search(value):
        return "rule"
    numbers = len(_NUMBER.findall(value))
    if numbers and _WHOLE_NUMBERS.search(value):
        return "numbers"
    if numbers and _DATES.search(value):
        return "dates"
    if len(value.split()) < 12:
        return ""
    steps = len(_STEP.findall(value))
    if (steps >= 4 or len(_SEQUENCE_MARK.findall(text)) >= 3 and steps or bool(_GRID.search(value) and steps)
            or (numbers >= 10 and steps >= 2)):
        return "steps"
    if _LOGIC.search(value):
        return "logic"
    if numbers >= 3 and _SCHEDULE.search(value) and re.search(r"(?i)\b(?:how\s+long|earliest|latest|finish|when|days?)\b",
                                                              value):
        return "schedule"
    if _COUNTING.search(value) and (numbers or value.count(",") >= 3 or re.search(r"\b[A-Z]{4,}\b", value)):
        return "count"
    if (numbers and _FEWEST_STEPS.search(value)) or (numbers >= 4 and _BEST_VALUE.search(value)):
        return "fewest"
    return ""


# ------------------------------------------------------------------------------------ examples of a hidden rule

_ASKS_RULE = re.compile(r"(?i)\b(?:rule|pattern|transform(?:ation|ed|s)?|mapping|what\s+(?:is|does|would|should|comes?|"
                        r"will)\b[^?\n]{0,80}\b(?:output|become|map|give|turn\s+into|for)\b)")
_ARROW = r"(?:-+>|=+>|→|⇒|↦)"


def _pair_lines(between: str) -> re.Pattern:
    return re.compile(r"^[ \t]*(?:[-*•]\s+|\(?\d{1,2}[.)]\s+)?(?:(?:input|in|example)\s*\d*\s*:\s*)?(?P<given>\S.*?)"
                      rf"\s*{between}\s*(?:(?:output|out)\s*:\s*)?(?P<wanted>\S.*?)[ \t]*[.;,]?[ \t]*$", re.M | re.I)


_PAIR, _PAIR_IN_WORDS = _pair_lines(_ARROW), _pair_lines(r"\b(?:becomes|turns\s+into)\b")
_ASKED_FOR = re.compile(r"(?i)\b(?:output|result|answer|become|map(?:\s+to)?|for|of|does|is|give(?:\s+for)?)\b[^\[\](){}\"'\d\n]"
                        r"{0,30}(?P<what>\[[^\]\n]*\]|\([^)\n]*\)|\"[^\"\n]*\"|'[^'\n]*'|-?\d+(?:\.\d+)?)")


def _literal(text: str) -> tuple[bool, Any]:
    try:
        value = ast.literal_eval(text.strip())
        return True, list(value) if isinstance(value, tuple) else value
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return False, text.strip()


def examples_of(text: str) -> tuple[list[tuple[Any, Any]], Any]:
    """The worked examples in the question as (given, wanted), and the input it asks about (None when not found).

    Lists, numbers and quoted text are read as values. When any side is neither, all of them are plain text."""
    text = str(text or "")
    for lines in (_PAIR, _PAIR_IN_WORDS):
        found = list(lines.finditer(text))
        raw = [(m["given"], m["wanted"]) for m in found if "?" not in m["wanted"] and "?" not in m["given"]]
        if raw:
            break
    else:
        return [], None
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
    "Python 3 program that works it out: a single ```python block and nothing else. Model everything the question states "
    "and nothing it does not: each rule, direction and convention, the steps in their order, what changes and what does "
    "not. Let the program compute every value, with no figure of your own in it. Count by going through every case; find "
    "a smallest number of steps by trying every move, breadth first. First print, in at most fifteen short lines, what "
    "shows why the result is right: the state after each step, the route itself and not only its length, the figures a "
    "total is made of. As the last line print('RESULT:', ...) with exactly what is asked for. Calculation modules of the standard "
    "library only (math, itertools, collections, fractions, heapq, functools, datetime, re); no input(), files or "
    "network. If no calculation can answer it, because it needs a fact, an opinion or something the question does not "
    "state, write only: NO PROGRAM")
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
    rule: str = ""                          # the rule the search found, in words
    also: str = ""                          # what else fits the examples, for the reply to mention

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
                f" But other programs for the same question gave {' and '.join(self.others)}: find which of them models "
                "the question as it is stated before you answer." if self.others else "")
        return (f"{what}\n{self.printed.strip()[-2000:]}\n\nWrite the reply from that.{rule} "
                + ("Say what it prints and, briefly, why. " if self.kind == "trace" else
                   "Its answer is what follows RESULT. Show the way there in words and figures, as briefly as the question "
                   "allows, taking every figure from what was printed; show the program only if he asks for code. The "
                   "result is settled, so write no trying out: no wrong turns, no 'wait', no 'let me check'. ")
                + ("" if self.kind == "trace" else
                   "If the program gets something in the question wrong, say what, and give the right answer. ")
                + "Claim no other check than this one.")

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


def work_out(question: str, kind: str, messages: list, ask: Callable[[list, float], str], *,
             runner: Callable[[str], str] = run_snippet, twice: bool = False, seconds: float = 90.0,
             clock: Callable[[], float] = time.monotonic) -> Worked | None:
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
    if kind == "rule":
        return _find_rule(question, messages, ask, runner, until, clock)
    first = _find_result(kind, messages, ask, runner, until, clock, _PROGRAM_TRIES)
    if first is None or not twice:
        return first
    found = [first]
    for temperature in (0.6, 0.8, 0.9, 1.0):
        if clock() > until:
            break
        other = _find_result(kind, messages, ask, runner, until, clock, (temperature,))
        if other is None:
            continue
        agreeing = next((item for item in found if same_result(item.result, other.result)), None)
        if agreeing is not None:
            return replace(agreeing, attempts=agreeing.attempts + len(found), agreed=True)
        found.append(other)
    if len(found) > 1:
        return replace(first, others=tuple(item.result for item in found[1:]))
    return first


def second_look(worked: Worked, messages: list, ask: Callable[[list, float], str], *,
                runner: Callable[[str], str] = run_snippet, seconds: float = 60.0,
                clock: Callable[[], float] = time.monotonic) -> Worked:
    """A second program, written without sight of the first, for a result the writer of the reply will not take.

    The paths on a grid came to 270 by the program and to 240 in the reply, twice (championship, 2026-12-09). One of the
    two is wrong, and another program, not another try in the head, can say which."""
    if worked.kind == "trace" or worked.rule or worked.agreed or worked.others or not worked.solved:
        return worked
    other = _find_result(worked.kind, messages, ask, runner, clock() + seconds, clock, (0.6, 0.8))
    if other is None:
        return worked
    if same_result(worked.result, other.result):
        return replace(worked, agreed=True, attempts=worked.attempts + other.attempts)
    return replace(worked, others=(other.result,), attempts=worked.attempts + other.attempts)


def _find_result(kind: str, messages: list, ask: Callable[[list, float], str], runner: Callable[[str], str],
                 until: float, clock: Callable[[], float], tries: tuple[float, ...]) -> Worked | None:
    """One program that runs and prints a RESULT, its errors sent back for another try."""
    convo = [*messages, Message("system", WRITE_PROGRAM)]
    for attempt, temperature in enumerate(tries, 1):
        said = ask(convo, temperature)
        code = program_in(said)
        if not code:
            return None                             # NO PROGRAM, or prose where a program was asked for
        printed = runner(code)
        result = result_of(printed)
        if result and (attempt > 1 or not _NOTHING.match(result)):
            return Worked(kind, code, printed, result, attempts=attempt)
        if clock() > until:
            break
        if result:
            problem = (f"It printed RESULT: {result}. Either a rule of the question is modelled wrongly, or there really "
                       "is no answer. Read the question again, rule by rule.")
        elif _FAILED.search(printed) or _refused(printed):
            problem = f"That did not work: {printed.strip()[-600:]}"
        else:
            problem = f"It printed no RESULT line, only: {printed.strip()[-400:]}"
        convo = [*messages, Message("system", WRITE_PROGRAM), Message("assistant", f"```python\n{code}\n```"),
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
_VALUE = re.compile(r"(?<![\w.])[-−]?\d[\d,]*(?:\.\d+)?(?:\s*/\s*\d[\d,]*)?(?![\w])")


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


def same_result(one: str, other: str) -> bool:
    """Whether two programs found the same thing, however each worded it."""
    if _squeezed(one) == _squeezed(other):
        return True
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


def disagrees(worked: Worked, reply: str) -> bool:
    """Whether the reply's final answer is something else than what the program worked out."""
    if not worked.solved or not worked.result or worked.others or worked.kind == "trace" and len(worked.result) > 200:
        return False
    lines = _ANSWER_LINE.findall(str(reply or ""))
    final = lines[-1] if lines else re.sub(r"```.*?(?:```|\Z)", " ", str(reply or ""), flags=re.S)
    if _squeezed(worked.result) in _squeezed(final):
        return False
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
