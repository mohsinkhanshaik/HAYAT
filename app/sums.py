"""Check the sums written in a reply: "8100 - 180 + 1 = 7032" is 7921.

The brain works sums out in its head and is sometimes wrong, and the sum it shows is then the evidence. Of 4,203 live
replies kept from earlier runs, nine hold a sum that is false, five of them in wrong answers (2026-12-09). Working one
out again is exact, instant and free, so a false one need never reach the owner unremarked.

Only plain numbers joined by plain signs are judged, with both sides in full view. Everything that can be read two ways
is left alone: units, variables, ranges ("10-12"), remainders, other number bases, rounded figures, and a wrong sum
quoted to say it is wrong.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction

_TOKEN = re.compile(
    r"(?P<num>[$€£₹]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s?%|[$€£₹])?)|(?P<op>\*\*|[-+−–*×x·÷/^])|(?P<open>\()|(?P<close>\))|"
    r"(?P<space>\s+)|(?P<other>.)", re.DOTALL)
_EQUALS = re.compile(r"(?<![=<>!≠≤≥:~])=(?![=>])")
_FENCED = re.compile(r"(?ms)^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$")
#: Arithmetic that does not follow the everyday rules, or is not decimal.
_OTHER_RULES = re.compile(
    r"(?i)\b[pb]?mod(?:ulo|ular)?(?:\b|\d)|≡|\bremainder|\bwrap(?:s|ping)?\s+around\b|\bclock\s+arithmetic\b|\bbinary\b|\bhex\w*\b|"
    r"\boctal\b|\bbase\s*-?\s*\d+\b|\bbitwise\b|\bxor\b|\bdigit(?:al)?\s+(?:arithmetic|root)\b|\bconcatenat\w*")
#: A sentence that shows a wrong sum in order to say so.
_SAID_TO_BE_WRONG = re.compile(
    r"(?i)\b(?:wrong|incorrect|false|mistake\w*|error\w*|not|isn['’]t|never|instead|tempting|trap|naive(?:ly)?|misread\w*|"
    r"claims?|claimed|would\s+(?:give|get|be)|if\s+you|misleading|fallacy|joke|supposedly)\b|≠|n['’]t\b")
#: A line that quotes a paper, and one that puts the quoted sum right: "Invoice says: 7 × 71.43 = 510.01", "Correct amount: 7 × 71.43 = 500.01". The reply had found the mistake; it was
#: asked again, and "Checked by calculation: 7 × 71.43 is 500.01, not 510" stood below it (office tasks, 28 December 2026).
_QUOTES = re.compile(r"(?i)\b(?:says|states?|stated|shows?|shown|lists?|listed|charge[sd]?|billed|writes?|written|printed|invoice|bill|receipt|quote|sheet|document|file|statement)\b")
_PUTS_RIGHT = re.compile(r"(?i)\b(?:correct(?:ed|ly)?|should|actual(?:ly)?|really|right|true|in\s+fact|properly|recalculated)\b")
_SCALE = re.compile(r"(?i)^\s*(?:thousand|million|billion|trillion|hundred|dozen|lakh|crore|k|mn?|bn|e[+-]?\d)\b")
_SUPERSCRIPT = str.maketrans({"²": "^2 ", "³": "^3 "})


@dataclass(frozen=True)
class FalseSum:
    """One equation that does not hold: what was written on the left, what it was said to be, what it is."""

    written: str
    stated: str
    actual: str

    def __str__(self) -> str:
        return f"{self.written} is {self.actual}, not {self.stated}"


def _tokens(text: str) -> list[tuple[str, str, int, int]]:
    return [(match.lastgroup or "other", match.group(0), match.start(), match.end()) for match in _TOKEN.finditer(text)]


def _number(text: str) -> Fraction:
    value = Fraction(re.sub(r"[^\d.]", "", text))
    return value / 100 if text.rstrip().endswith("%") else value


def _value(tokens: list[tuple[str, str, int, int]]) -> Fraction:
    """The exact value of a full expression; ValueError when it is not one."""
    items = [(kind, text) for kind, text, _, _ in tokens if kind != "space"]
    position = 0

    def peek() -> tuple[str, str]:
        return items[position] if position < len(items) else ("end", "")

    def take() -> tuple[str, str]:
        nonlocal position
        position += 1
        return items[position - 1]

    def expression() -> Fraction:
        value = product()
        while peek()[0] == "op" and peek()[1] in "+-−–":
            sign = take()[1]
            # "200 + 10%" means ten per cent of the 200: not a plain sum.
            if peek()[0] == "num" and peek()[1].rstrip().endswith("%") and position >= 2:
                percent = items[position - 2][1].rstrip().endswith("%")
                if not percent:
                    raise ValueError("a percentage added to a number")
            value = value + product() if sign == "+" else value - product()
        return value

    def product() -> Fraction:
        value = power()
        while True:
            kind, text = peek()
            if kind == "op" and text in {"*", "×", "x", "·"}:
                take()
                value *= power()
            elif kind == "op" and text in {"/", "÷"}:
                take()
                value /= power()
            elif kind == "open":
                value *= power()
            else:
                return value

    def power() -> Fraction:
        value = atom()
        if peek()[0] == "op" and peek()[1] in {"^", "**"}:
            take()
            exponent = power()
            if exponent.denominator != 1 or not 0 <= exponent <= 64:
                raise ValueError("an exponent out of range")
            value = value ** int(exponent)
        return value

    def atom() -> Fraction:
        kind, text = take() if position < len(items) else ("end", "")
        if kind == "num":
            return _number(text)
        if kind == "op" and text in "-−–":
            return -atom()
        if kind == "open":
            value = expression()
            if position >= len(items) or take()[0] != "close":
                raise ValueError("an open bracket")
            return value
        raise ValueError("not a number")

    result = expression()
    if position != len(items):
        raise ValueError("something is left over")
    return result


def _left(segment: str) -> list[tuple[str, str, int, int]]:
    """The full expression that ends a piece of text, or nothing when part of it is out of sight."""
    tokens = _tokens(segment)
    while tokens and tokens[-1][0] == "space":
        tokens.pop()
    start = len(tokens)
    while start and tokens[start - 1][0] != "other":
        start -= 1
    before = tokens[start - 1] if start else None
    run = tokens[start:]
    depth = 0
    # "1) 3 + 4": the bracket belongs to the number of the step.
    for index in range(len(run) - 1, -1, -1):
        depth += {"close": 1, "open": -1}.get(run[index][0], 0)
        if depth < 0:
            run, before, depth = run[index + 1:], run[index], 0
            break
    while depth > 0:
        index = next(i for i, token in enumerate(run) if token[0] == "close")
        run, before, depth = run[index + 1:], run[index], depth - 1
    spaced = not run or run[0][0] == "space" or before is None
    while run and run[0][0] == "space":
        run = run[1:]
    if not run:
        return []
    # "√(16) + 3", "x2 + 1", "x_5", "10:30 + 2", "C(9, 3)": what stands right before it belongs to it.
    if not spaced and before is not None and before[1] not in "(;—>→\"'“‘*≈":
        return []
    if run[0][0] == "op":
        # "-5 + 3" starts with a negative number, "|A| - 32 - 80" with something out of sight.
        if before is None and len(run) > 2 and run[1][0] == "space":
            if any(kind == "op" and sign in "-−–" for kind, sign, _, _ in run[2:]):
                return []               # "- 32 - 80": a list, or the second line of a longer sum
            run = run[2:]               # the dash of a list
        elif not (run[0][1] in "-−–" and len(run) > 1 and run[1][0] in {"num", "open"}):
            return []
    return _whole(run)


def _right(segment: str) -> list[tuple[str, str, int, int]]:
    """The full expression that opens a piece of text, or nothing when it runs on into something else."""
    tokens = _tokens(segment)
    while tokens and tokens[0][0] == "space":
        tokens = tokens[1:]
    end = 0
    while end < len(tokens) and tokens[end][0] != "other":
        end += 1
    run, after = tokens[:end], segment[tokens[end][2]:] if end < len(tokens) else ""
    while run and run[-1][0] == "space":
        run = run[:-1]
        after = " " + after
    if not run or run[-1][0] in {"op", "open"}:
        return []
    depth = 0
    for index, token in enumerate(run):
        depth += {"open": 1, "close": -1}.get(token[0], 0)
        if depth < 0:                   # "(3 + 4 = 7) is": the bracket closes around the whole sum
            run, after = run[:index], ""
            while run and run[-1][0] == "space":
                run = run[:-1]
            break
    # "7.5k", "31.5 million", "3:30", "12,5", "5x", "2 r 1", "3!", "4…"
    if _SCALE.match(after) or re.match(r"[.,:]\d|[a-zA-Z](?![a-zA-Z])|!|…|\.\.|\s*r\s*\d|\s*±|\s*\^", after):
        return []
    return _whole(run)


def _whole(run: list[tuple[str, str, int, int]]) -> list[tuple[str, str, int, int]]:
    """Two numbers side by side ("Step 2 3 + 4", "1 1/2") and "x" used as a letter cannot be read one way."""
    previous = ""
    for kind, _, _, _ in run:
        if kind == "space":
            continue
        if kind == "num" and previous in {"num", "close"}:
            return []
        previous = kind
    return run


def _text(run: list[tuple[str, str, int, int]]) -> str:
    text = " ".join("".join(token[1] for token in run).split())
    return re.sub(r"(?<=\d)\$", "", text)       # the end of a formula typeset between dollar signs


def _operators(run: list[tuple[str, str, int, int]]) -> int:
    return sum(kind == "op" for kind, _, _, _ in run[1:])


def _close(actual: Fraction, stated: Fraction, left: str, right: str) -> bool:
    """Whether the stated figure is the actual one as it would be written down: rounded, cut, or in per cent."""
    if actual == stated or actual * 100 == stated or actual == stated * 100 or actual == stated * 1000:
        return True
    places = len(re.sub(r"[^\d.]", "", right).partition(".")[2]) + (2 if "%" in right else 0)
    # 7832 for 88 x 89, or 14 for 45 / 3, is right or wrong; 31 for 221 / 7, or 27 for 8.99 x 3, is rounded.
    slack = Fraction(1, 10 ** places) if places or actual.denominator != 1 else Fraction(0)
    if any(abs(actual * scale - stated) <= slack for scale in (1, 100, Fraction(1, 100))):
        return True
    digits = re.sub(r"\D", "", right)
    return bool(re.search(r"00$", digits)) and abs(actual - stated) <= abs(actual) / 50


def _thousands(tokens: list[tuple[str, str, int, int]]) -> list[tuple[str, str, int, int]]:
    """"1.234 + 1" the way much of Europe writes it: one thousand two hundred and thirty-four, plus one."""
    return [(kind, re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", text) if kind == "num" else text, start, end)
            for kind, text, start, end in tokens]


def _written(value: Fraction) -> str:
    if value.denominator == 1:
        return f"{int(value):,}"
    return f"{float(value):,.4f}".rstrip("0").rstrip(".")


_A_NUMBER = r"(?<![\w.,])[$€£₹]?((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
#: "3433 ÷ 90", "1573 Wh ÷ 42 Wh", "514 divided by 12".
_DIVISION = re.compile(_A_NUMBER + r"(?:\s?[a-zA-Z²³°/·-]{1,12}){0,2}\s*(?:÷|/|\bdivided\s+by\b)\s*" + _A_NUMBER + r"(?![\d/])")
_UP = re.compile(
    r"(?i)\bround(?:ed|ing|s)?\s+(?:it\s+|that\s+|this\s+)?up\b(?!\s+(?:from|to\s+(?:\w+\s+)?decimal))|"
    r"\bnext\s+(?:whole|full)\b|\b(?:can['’]?t|cannot|can\s+not)\s+(?:\w+\s+){1,3}(?:a\s+)?(?:fraction|part|half)\b")
#: "9.07 m², rounded up": a measure need not be whole.
_A_MEASURE = (
    r"(?:hours?|minutes?|seconds?|days?|weeks?|months?|years?|(?:square\s+|cubic\s+)?(?:kilo|centi|milli)?"
    r"(?:met(?:re|er)s?|lit(?:re|er)s?|grams?|watts?)|miles?|feet|foot|inches|acres?|hectares?|tonnes?|tons?|pounds?|"
    r"ounces?|cups?|calories|kcal|gallons?|percent|degrees|times)\b")
_HOW_MUCH_OF_A_MEASURE = re.compile(r"(?i)\bhow\s+many\s+" + _A_MEASURE)
#: "How many cells would I need": whole things, so a part of one means one more. Not a share of each.
_HOW_MANY_NEEDED = re.compile(
    r"(?i)\bhow\s+many\s+(?!" + _A_MEASURE + r")(?P<things>(?:[\w'’-]+\s+){1,5}?)(?:would|will|do|must|should|are|have)\s+"
    r"(?:(?:i|we|you|they|he|she)\s+)?(?:need|needed|required|have\s+to\s+(?:buy|order|get))\b.*")


def false_roundings(reply: str, question: str = "") -> list[FalseSum]:
    """A division said to be rounded up that was not: "38 cells: 3433 ÷ 90 = 38.1, rounded up to the next whole cell".

    Found in the field exam (2026-12-09): the count came first and the working after it, and they disagreed. Only a
    division shown in the reply counts, whose whole number below stands in it and the one above does not.
    """
    text = _FENCED.sub(" ", str(reply or ""))
    whole = {int(found.replace(",", "")) for found in
             re.findall(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+)(?![\d%]|[.,]\d)", text)}
    question = " ".join(str(question or "").split())
    asked = _HOW_MANY_NEEDED.search(question)
    if not asked and _HOW_MUCH_OF_A_MEASURE.search(question):
        return []
    if asked and re.search(r"(?i)\b(?:each|per|every|a\s+(?:day|week|month|year|person))\b", asked.group()):
        asked = None                                                      # a share of each is not a count of things
    things = re.escape(asked["things"].split()[-1].rstrip("s")) if asked else ""
    found = []
    for match in _DIVISION.finditer(text):
        top, bottom = _number(match[1]), _number(match[2])
        if not bottom or (top / bottom).denominator == 1 or top / bottom < 1:
            continue
        below = (top / bottom).__floor__()
        if below + 1 in whole or below not in whole:
            continue
        near = text[max(0, match.start() - 160):match.end() + 160]
        if _UP.search(near) or things and re.search(rf"(?i)(?<![\d.,]){below:,}\s+(?:[\w'’-]+\s+){{0,3}}?{things}", text):
            found.append(FalseSum(f"{match[1]} ÷ {match[2]} rounded up to a whole one", str(below), str(below + 1)))
    return list(dict.fromkeys(found))


#: The answer given first: "36 points.", "That's **45 points**:", "You need 38 cells."
_OPENING = re.compile(
    r"(?i)^\W*(?:(?:so|well|ok(?:ay)?|right)[,:]?\s+)?"
    r"(?:(?:that|it|this)(?:['’]s|\s+(?:is|was|comes\s+to|makes|scores?|costs?))\s+|"
    r"(?:you|he|she|they|we)(?:['’](?:d|ll))?\s+(?:(?:would|will)\s+)?(?:need|get|have|pay|owe|score)s?\s+|"
    r"(?:the|this|your|that)\s+(?:[\w'’-]+\s+){1,4}(?:is|was|scores?|comes\s+to|costs?|makes)\s+|there\s+(?:are|would\s+be)\s+)?"
    r"(?:exactly\s+)?\**\s*(?P<figure>[$€£₹]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?P<percent>\s?%)?"
    r"(?:\s+(?P<unit>[^\W\d_][\w'’-]*))?(?P<rest>[^.!?:;\n]{0,40})(?:[.!?:;](?=\W|$)|\s+[—–]\s|\n|$)")
#: "289 isn't prime", "2 of the 5 are wrong", "12 and 8": the figure is what is talked about, not the answer.
_NOT_AN_ANSWER = re.compile(r"(?i)\b(?:is|are|was|were|has|have|had|can|does|do|plus|minus|times|divided|and|or|of|to|than)\b|n['’]t\b")
#: The line the working ends in: "Total: 36 + 9 + 9 = 54.", "**Final score: 54 points**". Not "Answer: 2": a reply that
#: ends in one has its answer there, and opens with a step.
_LAST_TOTAL = re.compile(
    r"(?i)^[^\w(]*(?:(?:the|so|in|your|grand|final|overall)[,\s]+){0,3}(?:total|sum|score)\b(?P<rest>.*)$")


def disagrees_with_itself(reply: str) -> FalseSum | None:
    """An opening answer that the reply's own working contradicts: "36 points. ... Total: 36 + 9 + 9 = 54."

    Found in the field exam (2026-12-09): the answer is written before the working, and the working comes to something
    else. Only a bare figure given as the answer is set against the one total the reply ends in, in the same unit.
    """
    text = _FENCED.sub(" ", str(reply or "")).strip()
    opening = _OPENING.match(text)
    if opening is None or re.search(r"\d|[=()$\\]|[-+*×x÷/]\s", opening["rest"]) \
            or _NOT_AN_ANSWER.search(f"{opening['unit'] or ''} {opening['rest']}") \
            or re.match(r"\W*\d+[.)]\s+\S", text.split("\n", 1)[0]):         # "1. Fill the jug", the first of a list
        return None
    lines = [line.strip() for line in text[opening.end():].split("\n") if line.strip()]
    totals = [match["rest"] for line in lines if (match := _LAST_TOTAL.match(line))]
    if len(totals) != 1:
        return None
    figures = re.findall(_A_NUMBER + r"(?P<percent>\s?%)?(?:\**\s+([^\W\d_][\w'’-]*))?", totals[0].rsplit("=", 1)[-1])
    if len(figures) != 1:
        return None
    (total, percent, unit), first = figures[0], opening["figure"]
    stated, worked = _number(first), _number(total)
    unit, named = unit.lower().rstrip("s"), (opening["unit"] or "").lower().rstrip("s")
    if bool(percent) != bool(opening["percent"]) or unit and named and unit != named:
        return None
    if _close(worked, stated, total, first) or _close(stated, worked, first, total):
        return None
    return FalseSum("the total of the working above", first, total)


def false_sums(reply: str, question: str = "") -> list[FalseSum]:
    """The equations in a reply that do not hold, each once, in order."""
    text = str(reply or "")
    if "=" not in text or _OTHER_RULES.search(text) or _OTHER_RULES.search(str(question or "")):
        return []
    from app.speech_text import plain_math

    text = plain_math(_FENCED.sub("", text))
    if _OTHER_RULES.search(text):
        return []
    text = re.sub(r"\*\*(?=\S)([^*\n]+?)(?<=\S)\*\*(?!\d)", r"\1", text).replace("`", "").translate(_SUPERSCRIPT)
    asked = " ".join(str(question or "").split())
    found: list[tuple[FalseSum, str]] = []
    holds: dict[str, str] = {}                                                       # left sides whose right value stands in the reply too, and the line it stands in
    for line in text.split("\n"):
        if line.count("=") > 12:
            continue
        for sentence in re.split(r"(?<=[.!?;])\s+(?=[A-Z])", line):
            pieces = _EQUALS.split(sentence)
            if len(pieces) < 2 or _SAID_TO_BE_WRONG.search(sentence):
                continue
            for first, second in zip(pieces, pieces[1:], strict=False):
                left, right = _left(first), _right(second)
                if left and not right and _operators(left) and (bare := _right(re.split(r"\s\((?=[^\W\d])", second)[0])):
                    # "= 500.01 (overstated by 10)": a remark in brackets may say "rounded up", so it is never held against the sum, only counted for it.
                    try:
                        if _close(_value(left), _value(bare), _text(left), _text(bare)):
                            holds[_text(left)] = holds.get(_text(left), "") + " " + line
                    except (ValueError, ZeroDivisionError, IndexError):
                        pass
                    continue
                if not left or not right or not (_operators(left) or _operators(right)):
                    continue
                # "Divisible by 11 or 6 = 1705 + 3126 - 284": the words are the left side, not the 6.
                if not _operators(left) and re.sub(r"\W", "", first[:first.rfind(left[0][1])]):
                    continue
                written, stated = _text(left), _text(right)
                try:
                    actual, claimed = _value(left), _value(right)
                    leading = _value(right[:1]) if right[0][0] == "num" else claimed
                except (ValueError, ZeroDivisionError, IndexError):
                    continue
                # "5 + 3 = 8 - 2 = 6": a run of equals signs as people write it.
                if _close(actual, claimed, written, stated) or _close(actual, leading, written, right[0][1]):
                    holds[written] = holds.get(written, "") + " " + line
                    continue
                if re.fullmatch(r"\d+[-–−]\d+", written) or f"{written} = {stated}" in asked:
                    continue
                if re.search(r"\d\.\d{3}(?!\d)", written + " " + stated) and \
                        _value(_thousands(left)) == _value(_thousands(right)):
                    continue
                if _operators(left):
                    found.append((FalseSum(written, stated, _written(actual)), line))
                else:
                    found.append((FalseSum(stated, written, _written(claimed)), line))
    kept = [one for one, line in found if not (one.written in holds and (_QUOTES.search(line) or _PUTS_RIGHT.search(holds[one.written])))]
    return list(dict.fromkeys(kept))[:5]


# ----------------------------------------------------------------------------------------- two amounts side by side

@dataclass(frozen=True)
class SaidOfTwo:
    """What is wrong with what a reply says of two amounts, in words that can stand as they are."""

    said: str

    def __str__(self) -> str:
        return self.said


_PER = {"gigabyte": "gb", "gigabytes": "gb", "gig": "gb", "gigs": "gb", "mo": "month", "months": "month", "mth": "month", "hr": "hour", "hrs": "hour",
        "hours": "hour", "h": "hour", "wk": "week", "weeks": "week", "yr": "year", "years": "year", "days": "day", "kilo": "kg", "kilogram": "kg", "kilograms": "kg",
        "kilos": "kg", "litre": "l", "liter": "l", "litres": "l", "liters": "l", "people": "person", "head": "person", "items": "item", "pieces": "piece",
        "nights": "night", "miles": "mile", "kilometre": "km", "kilometer": "km", "each": "one", "unit": "one", "piece": "one", "item": "one"}
#: "$1.17/GB", "$2.13 per GB", "£40 a month", "€1,250".
_SUM_OF_MONEY = re.compile(
    r"(?<![\w.,+−-])(?P<sign>US\$|[$€£₹¥])\s?(?P<number>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?![\d%])(?!\s?(?:k|m|bn|million|billion|trillion|thousand)\b)"
    r"(?:\s*(?:/\s?|\bper\s+|\ban?\s+(?=(?:gb|gig|month|week|day|year|hour|night|kg|kilo|mile|person|head|litre|liter|piece)\w*\b)|\b(?=each\b))(?P<per>[A-Za-z]+)\b)?", re.I)


@dataclass(frozen=True)
class _Money:
    text: str
    sign: str
    value: Fraction
    per: str
    start: int
    end: int


def _money_in(text: str) -> list[_Money]:
    found = []
    for match in _SUM_OF_MONEY.finditer(text):
        per = (match["per"] or "").lower()
        found.append(_Money(match[0].strip(), match["sign"].upper(), Fraction(match["number"].replace(",", "")), _PER.get(per, per.rstrip("s") if len(per) > 3 else per),
                            match.start(), match.end()))
    return found


_DEARER = r"(?:more\s+expensive|pricier|dearer|costlier|costs?\s+(?:you\s+)?more|costing\s+(?:you\s+)?more|a\s+higher\s+(?:price|cost|rate))"
_CHEAPER = r"(?:cheaper|less\s+expensive|costs?\s+(?:you\s+)?less|costing\s+(?:you\s+)?less|a\s+lower\s+(?:price|cost|rate))"
_NOT_PLAIN = re.compile(r"(?i)\b(?:not|never|no|nor|neither|if|unless|whether|would\s+have|used\s+to|rather|instead|only)\b|n['’]t\b")


def turned_round(reply: str) -> list[SaidOfTwo]:
    """Comparisons of two prices that are the wrong way round: "Nimbus costs more per gigabyte ($1.17/GB) than Lumo ($2.13/GB)".

    Found in the field exam (2026-12-23). Only a sentence with one amount on each side of its "than", both in the same money
    and for the same unit, is judged. "$5 more than the $20 of the other" names a difference and stays."""
    text = re.sub(r"[*_`]", "", _FENCED.sub(" ", str(reply or "")))
    found = []
    for sentence in re.split(r"(?<=[.!?;])\s+|\n+", text):
        if len(re.findall(r"(?i)\bthan\b", sentence)) != 1:
            continue
        before, after = re.split(r"(?i)\bthan\b", sentence)
        words = [(match, True) for match in re.finditer(rf"(?i)\b{_DEARER}\b", before)] + [(match, False) for match in re.finditer(rf"(?i)\b{_CHEAPER}\b", before)]
        first, second = _money_in(before), _money_in(after)
        if len(words) != 1 or len(first) != 1 or not second or second[0].start > 60 or _NOT_PLAIN.search(before):
            continue
        (said, dearer), one, two = words[0], first[0], second[0]
        between = before[said.end():one.start] if one.start > said.end() else before[one.end:said.start()]
        told = between.rstrip().endswith("(") if one.start > said.end() else re.search(r"\)|\b(?:is|are|was|were|comes?|works?)\b", between) is not None
        if not told or one.sign != two.sign or one.per != two.per or one.value == two.value or re.match(r"\s*[-+−–×*/÷]|\s*(?:to|plus)\b", after[two.end:]):
            continue
        if (one.value > two.value) != dearer:
            less = one.value < two.value
            found.append(SaidOfTwo(f"{one.text} is {'less' if less else 'more'} than {two.text}, so it is the {'cheaper' if less else 'dearer'} one of the two"))
    return list(dict.fromkeys(found))[:3]


#: "What's the difference per GB?", "the price difference", "how much cheaper is it?", "by how much?": a difference of two amounts.
_ASKS_DIFFERENCE = re.compile(
    r"(?i)\bwhat(?:['’]s|\s+is|\s+would\s+be|\s+will\s+be)?\s+the\s+(?:difference\s+(?:per\s+(?P<per>[a-z]+)|in\s+(?:price|cost|rent|pay|salary))|(?:price|cost|rent|pay)\s+difference)\b|"
    r"\bhow\s+much\s+(?:cheaper|dearer|pricier|more\s+expensive|less\s+expensive)\b")


def difference_left_out(reply: str, question: str) -> SaidOfTwo | None:
    """The difference that was asked for, when the reply gives both amounts and leaves it to be worked out.

    "What's the difference per GB between them then?" was answered with $1.10 per GB, $2.13 per GB and "about 94 % more"
    (field exam, 2026-12-23)."""
    asked = _ASKS_DIFFERENCE.search(" ".join(str(question or "").split()))
    if asked is None:
        return None
    text = re.sub(r"[*_`]", "", _FENCED.sub(" ", str(reply or "")))
    per = (asked["per"] or "").lower()
    per = _PER.get(per, per)
    amounts = [one for one in _money_in(text) if not asked["per"] or one.per == per]
    values = list(dict.fromkeys(one.value for one in amounts))
    if len(values) != 2 or len({one.sign for one in amounts}) != 1 or len({one.per for one in amounts}) != 1:
        return None
    apart = abs(values[0] - values[1])
    figures = [_number(found) for found in re.findall(_A_NUMBER, text)]
    if any(abs(figure - apart) <= Fraction(1, 100) or abs(figure - apart * 100) < 1 for figure in figures):
        return None
    if any(abs(abs(one - two) - value) < Fraction(1, 200) for value in values for one in figures for two in figures if value not in (one, two)):
        return None                                                        # "$2.13 − $1.10 = $1.03 per GB": one of the two is the difference
    if not asked["per"] and re.search(r"\d\s?%", text):                       # "how much cheaper?": a share answers that too
        return None
    high, low = (next(one.text for one in amounts if one.value == value) for value in (max(values), min(values)))
    unit = f" per {asked['per']}" if asked["per"] else ""
    return SaidOfTwo(f"the difference between {high} and {low} is {amounts[0].sign}{float(apart):,.2f}{unit}")


_ITEM = re.compile(r"^\s*(?:[-*•–]|\d{1,2}[.)])\s+(?P<said>.+?)\s*$")
#: "The total from April to September is 10,990:", "That makes 1,160 in all.", "Total: 54".
_SAYS_TOTAL = re.compile(r"(?i)\b(?:grand\s+total|sub\s?total|total(?:s|ling|led)?|in\s+all|altogether|(?:adds?|comes?)\s+(?:up\s+)?to|sum)\b")
#: Items that are not simply added: a part of another item, something taken off, a choice between them, or only some of them.
_NOT_ADDED = re.compile(r"(?i)\b(?:minus|less|discount\w*|refund\w*|deduct\w*|off|saves?|saving\w*|credit\w*|paid|includ\w+|incl|of\s+which|or|either|instead|per|each|average|mean|such\s+as|for\s+example|e\.g|"
                        r"among|mostly|mainly|largest|biggest|top|remaining|left|before|after|ago|since|until|vat|tax\w*|percent\w*|share)\b|%|[<>≈~]")
#: "2 towels": a number of things, not an amount; "1,300 for April" is one.
_THINGS = re.compile(r"(?i)\d[\d,.]*\s+(?!(?:for|in|from|on|at|to|by)\b)[a-z]")
_AMOUNT = re.compile(r"(?<![\w.,/:-])(?P<sign>US\$|[$€£₹¥])?\s?(?P<number>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?!\d|[.,:/-]\d|\s?%)")


def _amount_of(line: str) -> tuple[str, Fraction] | None:
    """The one amount a line stands for: what follows its last "=", or the only figure in it. A year beside another figure is a year."""
    side = line.rsplit("=", 1)[-1] if "=" in line else line
    found = [(match["sign"] or "", match["number"]) for match in _AMOUNT.finditer(side)]
    if len(found) > 1:
        found = [(sign, number) for sign, number in found if sign or not re.fullmatch(r"(?:19|20)\d\d", number)]
    return (found[0][0], Fraction(found[0][1].replace(",", ""))) if len(found) == 1 else None


def total_off(reply: str) -> FalseSum | None:
    """A total beside the parts it was made of, when the parts add up to something else.

    "The total is 10,990: April 4 × 325 = 1,300, May to August 4 × 380 × 4 = 6,080, September 2,310" (discovery exam, 28 December 2026): the program
    had taken a month too many, the list was right. Only a list whose every item has one plain amount is added up, right under the line that
    names the total or right above it, and nothing is said when an item is taken off, is part of another one, or is one choice of several."""
    lines = [line for line in re.sub(r"[*_`]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}", "", _FENCED.sub("", str(reply or ""))).split("\n") if line.strip()]
    for at, line in enumerate(lines):
        item = _ITEM.match(line)
        said = item["said"] if item else line
        if not _SAYS_TOTAL.search(said) or _NOT_ADDED.search(said) or re.search(r"(?i)\bsub\s?total\b", said):
            continue
        sentence = re.split(r"(?<=[.!?])\s+(?=\S)", said.strip())[-1] if not item and at + 1 < len(lines) and _ITEM.match(lines[at + 1]) else said
        if not _SAYS_TOTAL.search(sentence) or re.search(r"[=×*÷]|\d\s*[+x/]\s*\d", sentence):        # it shows its own working: judged by false_sums
            continue
        stated = _amount_of(sentence)
        if stated is None:
            continue
        under, above = [], []
        for one in lines[at + 1:]:
            if not (listed := _ITEM.match(one)):
                break
            under.append(listed["said"])
        for one in reversed(lines[:at]):
            if not (listed := _ITEM.match(one)):
                break
            above.insert(0, listed["said"])
        parts = above if item or not under else under
        if not 2 <= len(parts) <= 40 or any(_NOT_ADDED.search(part) or _SAYS_TOTAL.search(part) or _THINGS.match(part) for part in parts):
            continue
        amounts = [_amount_of(part) for part in parts]
        if any(amount is None for amount in amounts) or len({sign for sign, _value in amounts if sign} | {stated[0]} - {""}) > 1:
            continue
        added = sum((value for _sign, value in amounts), Fraction(0))
        slack = Fraction(len(parts), 2) if all(value.denominator == 1 for _sign, value in amounts) and stated[1].denominator != 1 else Fraction(len(parts), 200)
        if abs(added - stated[1]) <= slack or stated[1] in {value for _sign, value in amounts} or _close(added, stated[1], "", _written(stated[1])):
            continue
        return FalseSum("the sum of the parts listed (" + " + ".join(_written(value) for _sign, value in amounts) + ")", _written(stated[1]), _written(added))
    return None


_SAYS_SUBTOTAL = re.compile(r"(?i)\b(?:sub-?\s?total|sum\s+of\s+(?:the|all|these)\s+(?:\w+\s+)?(?:lines?|items?|positions?|amounts?)|net\s+(?:amount|total|sum))\b")
#: "8 x work light at 13.89 = 111.12", "3 × 50.83 = 152.49": a line of a bill.
_BILL_LINE = re.compile(r"(?i)\d\s*[×x*]\s*\D.{0,80}=\s*[$€£₹]?\s*\d|[×x*]\s*[$€£₹]?\d[\d.,]*\s*=\s*[$€£₹]?\s*\d")


def subtotal_off(reply: str) -> FalseSum | None:
    """A subtotal under the lines of a bill, when what the lines make stands nowhere in the reply.

    Five lines were shown with the right amounts, 111.12 to 529.02, and below them "the correct subtotal should be 177.53": the program had added up the unit prices (sealed exam, 29 December 2026). At least
    three lines, each with its own working. In 2,277 recorded replies it speaks up at that one and no other."""
    lines = [line for line in re.sub(r"[*_`]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}", "", _FENCED.sub("", str(reply or ""))).split("\n") if line.strip()]
    values = lambda text: [Fraction(found["number"].replace(",", "")) for found in _AMOUNT.finditer(text)]  # noqa: E731
    at = 0
    while at < len(lines):
        bill = []
        while at < len(lines) and (item := _ITEM.match(lines[at])) and _BILL_LINE.search(item["said"]) and not _NOT_ADDED.search(item["said"].split("=")[0]):
            bill.append(item["said"])
            at += 1
        if len(bill) < 3:
            at += not bill
            continue
        after = "\n".join(lines[at:at + 8])
        amounts = [values(line.split("=", 1)[1])[:1] for line in bill]
        named = _SAYS_SUBTOTAL.search(after)
        if not named or not all(amounts):
            continue
        added = sum((amount for amount, in amounts), Fraction(0))
        stated = values(after[named.end():])
        if stated and not any(abs(value - added) <= Fraction(3, 100) for value in values("\n".join(lines))):
            return FalseSum("the sum of the lines listed (" + " + ".join(_written(amount) for amount, in amounts) + ")", _written(stated[0]), _written(added))
    return None


_PLAIN_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
#: "5.50 paid hours × £24.60 (50% Sunday rate) = £90.20": so many of something at a price, with words between the figures.
_PRODUCT = re.compile(
    rf"(?<![\w.,])(?P<count>{_PLAIN_NUMBER})\s+(?P<thing>(?!(?:and|plus|minus|or|to|of|x|times|by)\b)[A-Za-z][A-Za-z '-]{{0,40}}?)\s*[×x*]\s*[$€£₹]?\s?(?P<price>{_PLAIN_NUMBER})(?![\d%])"
    rf"(?:\s*(?:/\s?|(?:per|an?|each)\b\s?)[A-Za-z]*)?\s*(?P<note>\([^()\n=]{{0,80}}\))?\s*=\s*[$€£₹]?\s?(?P<made>{_PLAIN_NUMBER})(?![\d%]|[.,]\d|\s*[×x*+/−–-]\s*[$€£₹]?\d)")


def product_off(reply: str) -> FalseSum | None:
    """So many of something at a price, when the amount beside it is another one.

    A program had not seen that the day was a Sunday, and the reply explained its 90.20 as "5.50 paid hours × £24.60 (50% Sunday rate)", which is 135.30 (29 December 2026). In 2,325 recorded replies, 37 with such a
    product, it speaks up at that one and no other."""
    text = re.sub(r"[*_`]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}(?!\s*\d)", "", _FENCED.sub("", str(reply or "")))
    if _OTHER_RULES.search(text):
        return None
    for line in text.split("\n"):
        if _SAID_TO_BE_WRONG.search(line) or _QUOTES.search(line):
            continue
        for found in _PRODUCT.finditer(line):
            if re.search(r"[-+×x*/÷−–(=]\s*[$€£₹]?\s*$", line[:found.start()]):
                continue
            count, price, made = (Fraction(found[name].replace(",", "")) for name in ("count", "price", "made"))
            if count * price and (made / (count * price)).denominator == 1 and 2 <= made / (count * price) <= 60:
                continue                                                             # "April to June: 5 visits × 315 each month = 4,725": a factor that stands elsewhere
            unsure = sum(other * Fraction(1, 2 * 10 ** len(found[name].partition(".")[2])) for name, other in (("count", price), ("price", count)) if "." in found[name])
            rates = [Fraction(rate) for rate in re.findall(r"(\d+(?:\.\d+)?)\s?%", found["note"] or "")]
            if any(abs(count * price * scale - made) <= unsure or _close(count * price * scale, made, "", found["made"]) for scale in (Fraction(1), *(1 + way * rate / 100 for rate in rates for way in (1, -1)))):
                continue
            return FalseSum(f"{found['count']} {found['thing']} × {found['price']}", _written(made), _written(count * price))
    return None


def not_holding(reply: str, question: str = "") -> list[FalseSum | SaidOfTwo]:
    """Everything in a reply that its own arithmetic does not bear out, and a difference it was asked for and leaves out."""
    contradiction, difference = disagrees_with_itself(reply), difference_left_out(reply, question)
    return [*false_sums(reply, question), *false_roundings(reply, question), *turned_round(reply),
            *(one for one in (contradiction or total_off(reply) or subtotal_off(reply) or product_off(reply), difference) if one)]
