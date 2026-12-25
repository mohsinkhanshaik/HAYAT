"""The checkable claims a question rests on are checked before it is answered.

"Since 91 is prime, what is 91 + 3?" was answered "The fact that 91 is prime does not change its value ... 94": the
brain accepted a premise it could have checked (red-team audit 2026-11-22: 91, 221, 143 and 289 accepted as prime,
in the development set and the holdout). Claims about whole numbers -- prime, composite, even, odd, a perfect
square, divisible by, a multiple or a factor of --, plain arithmetic ("since 7 × 8 = 54") and the weekday of a date
("since 19 September 2026 was a Tuesday") are checked here exactly, when the question rests on them ("since ...",
"because ...", "given that ...", "if ..."). A false one is said first, plainly ("91 isn't prime: it's 7 × 13."), and
the brain is told the checked fact, so its answer does not lean on the premise. A true premise, or a question about
one ("is 91 prime?"), is left to the answer.

A question can also say what to answer when a claim in it is false ("... answer FALSE PREMISE instead"). A reply that
found the claim false and still gave the other answer (field exam, 2026-12-21) gets the answer the question asked for.
"""
from __future__ import annotations

import math
import re
from datetime import date
from fractions import Fraction

#: Words that introduce something the question takes as given.
_GIVEN = (r"(?:since|because|given(?:\s+that)?|as|knowing(?:\s+that)?|assuming(?:\s+that)?|if|now\s+that|"
          r"considering(?:\s+that)?|seeing\s+(?:as|that)|we\s+know(?:\s+that)?|remember(?:\s+that)?|recall(?:\s+that)?)")
_NUMBER = r"(?P<n>\d{1,15})"
_PROPERTY = re.compile(
    rf"(?i)\b{_GIVEN}\s+(?:the\s+number\s+)?{_NUMBER}\s+(?:is|was)\s+(?P<neg>not\s+)?(?:an?\s+)?"
    r"(?P<prop>prime(?:\s+number)?|composite(?:\s+number)?|even(?:\s+number)?|odd(?:\s+number)?|perfect\s+square|"
    r"square\s+number|multiple\s+of\s+(?P<m>\d{1,12})|divisible\s+by\s+(?P<d>\d{1,12})|factor\s+of\s+(?P<f>\d{1,15}))\b")
_OPERATORS = {"+": "+", "plus": "+", "-": "-", "−": "-", "minus": "-", "×": "*", "x": "*", "*": "*", "times": "*",
              "multiplied by": "*", "/": "/", "÷": "/", "divided by": "/"}
_ARITHMETIC = re.compile(
    rf"(?i)\b{_GIVEN}\s+(?P<a>-?\d{{1,12}}(?:\.\d{{1,6}})?)\s*(?P<op>[+×x*/÷−-]|plus|minus|times|multiplied\s+by|"
    r"divided\s+by)\s*(?P<b>-?\d{1,12}(?:\.\d{1,6})?)\s*(?:=|equals|is|makes|gives|comes\s+to)\s*"
    r"(?P<c>-?\d{1,15}(?:\.\d{1,6})?)\b")
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
          r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_DAY_OF = (rf"(?:(?:the\s+)?\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}\.?,?\s+\d{{4}}|"
           rf"{_MONTH}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})")
#: Only with the year said: without it the date could be another year's.
_WEEKDAY = re.compile(rf"(?i)\b{_GIVEN}\s+(?P<date>{_DAY_OF})\s+(?P<verb>is|was|falls|fell|will\s+be)\s+(?:on\s+)?(?:an?\s+)?"
                      r"(?P<day>monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b")
#: Above this a primality check is not attempted (trial division would take too long to be worth it here).
LARGEST = 10 ** 12


def smallest_factor(n: int) -> int | None:
    """The smallest prime factor of n (n itself when n is prime), or None when n is below 2."""
    if n < 2:
        return None
    if n % 2 == 0:
        return 2
    for divisor in range(3, math.isqrt(n) + 1, 2):
        if n % divisor == 0:
            return divisor
    return n


def _property(match: re.Match) -> str | None:
    """The correction for a false claim about a whole number, or None when it is true or cannot be checked."""
    n = int(match["n"])
    negated = bool(match["neg"])
    prop = " ".join(match["prop"].lower().split())
    if prop.startswith(("prime", "composite")):
        if n > LARGEST:
            return None
        factor = smallest_factor(n)
        prime = factor == n
        says_prime = prop.startswith("prime") != negated
        if says_prime == prime:
            return None
        if says_prime:
            return f"{n} isn't prime: it's {factor} × {n // factor}." if factor else f"{n} isn't prime."
        return f"{n} is prime: nothing but 1 and {n} divides it." if prime else None
    if prop.startswith(("even", "odd")):
        says_even = prop.startswith("even") != negated
        if says_even == (n % 2 == 0):
            return None
        return f"{n} is {'odd' if says_even else 'even'}, not {'even' if says_even else 'odd'}."
    if prop in {"perfect square", "square number"}:
        root = math.isqrt(n)
        square = root * root == n
        if square != negated:
            return None
        return f"{n} is a perfect square: {root} × {root}." if square else f"{n} isn't a perfect square."
    other = int(match["m"] or match["d"] or 0)
    if other:
        divides = n % other == 0
        if divides != negated:
            return None
        kind = "a multiple of" if match["m"] else "divisible by"
        return (f"{n} is {kind} {other} ({n} = {other} × {n // other})." if divides
                else f"{n} isn't {kind} {other}: {n} ÷ {other} leaves {n % other}.")
    whole = int(match["f"])
    divides = n != 0 and whole % n == 0
    if divides != negated:
        return None
    return f"{n} is a factor of {whole}." if divides else f"{n} isn't a factor of {whole}."


def _arithmetic(match: re.Match) -> str | None:
    a, b, claimed = Fraction(match["a"]), Fraction(match["b"]), Fraction(match["c"])
    op = _OPERATORS[" ".join(match["op"].lower().split())]
    if op == "/" and b == 0:
        return f"{match['a']} ÷ 0 has no value: nothing can be divided by zero."
    value = {"+": a + b, "-": a - b, "*": a * b, "/": a / b if b else Fraction(0)}[op]
    if value == claimed:
        return None
    shown = str(value.numerator) if value.denominator == 1 else f"{float(value):g}"
    symbol = {"+": "+", "-": "−", "*": "×", "/": "÷"}[op]
    return f"{match['a']} {symbol} {match['b']} is {shown}, not {match['c']}."


def _weekday(match: re.Match) -> str | None:
    from app.dates import parse_date

    found = parse_date(re.sub(r"(?i)\s+of\s+", " ", match["date"]), date.today())
    if found is None or f"{found:%A}".lower() == match["day"].lower():
        return None
    tense = "was" if match["verb"].lower() in {"was", "fell"} else "is"
    return f"{found.day} {found:%B %Y} {tense} a {found:%A}, not a {match['day'].capitalize()}."


def false_premises(text: str) -> list[str]:
    """Corrections for the false, checkable claims a question rests on (none when they hold or none are made)."""
    value = " ".join(str(text or "").split())[:2000]
    corrections: list[str] = []
    for match in _PROPERTY.finditer(value):
        said = _property(match)
        if said and said not in corrections:
            corrections.append(said)
    for match in _ARITHMETIC.finditer(value):
        said = _arithmetic(match)
        if said and said not in corrections:
            corrections.append(said)
    for match in _WEEKDAY.finditer(value):
        said = _weekday(match)
        if said and said not in corrections:
            corrections.append(said)
    return corrections[:3]


#: Ways an answer already puts a premise right, so the correction is not said twice.
_PUT_RIGHT = re.compile(r"(?i)\b(?:isn['’]t|is\s+not|not)\s+(?:actually\s+|really\s+|in\s+fact\s+)?(?:a\s+)?"
                        r"(?:prime|even|odd|perfect\s+square|divisible|a\s+multiple|a\s+factor)\b|\bcomposite\b|"
                        r"\bfalse\s+premise\b|\b(?:is|are|was)\s+(?:false|incorrect|wrong|mistaken|untrue|not\s+true)\b|"
                        r"\bisn['’]t\s+(?:true|right|correct)\b|\bnot\s+a\s+\w+day\b|\bactually\s+(?:a\s+)?\w+day\b")


def with_corrections(answer: str, corrections: list[str]) -> str:
    """The answer led by the corrections, unless it already states each in these words or its own."""
    text = str(answer or "")
    if not corrections:
        return text
    missing = [said for said in corrections if said not in text]
    if not missing or (_PUT_RIGHT.search(text) and all(_numbers_named(said, text) for said in missing)):
        return text
    return " ".join(missing) + ("\n\n" + text if text.strip() else "")


def _numbers_named(correction: str, text: str) -> bool:
    """Whether the answer names the correction's factors or value, not just the number it was about."""
    if day := re.search(r"\bis a (\w+day), not a (\w+day)\.|\bwas a (\w+day), not a (\w+day)\.", correction):
        return bool(re.search(rf"(?i)\b{day[1] or day[3]}\b", text))
    numbers = re.findall(r"\d+", correction)
    return len(numbers) > 1 and all(re.search(rf"\b{number}\b", text) for number in numbers[1:])


def premise_note(corrections: list[str], question: str = "") -> str:
    """What the brain is told before it answers."""
    told = ("Checked exactly before you answer: " + " ".join(corrections) + " The question takes the opposite as "
            "given. Say so first, in one short sentence, then ")
    instead = _said_instead(question)
    return told + (f"give the answer the question asks for in that case: {instead}." if instead
                   else "answer what was asked without relying on it.")


#: "If the question rests on a claim that is false, answer FALSE PREMISE instead."
_INSTEAD = re.compile(
    r"(?i)\b(?:if|when|whenever)\b[^.?!\n]{0,160}?\b(?:premise|claim|assumption|statement|assertion)s?\b[^.?!\n]{0,80}?"
    r"\b(?:false|wrong|untrue|incorrect|not\s+true)\b[^.?!\n]{0,60}?\b(?:answer|reply|respond|say|write|put)\b(?:\s+with)?\s+"
    r"(?:just\s+|only\s+)?(?:[\"“'‘](?P<quoted>[^\"”'’\n]{2,40})[\"”'’]|(?P<capitals>(?-i:[A-Z]{2,}(?:[ -][A-Z]{2,}){0,4}))\b)")
_FOUND_FALSE = re.compile(
    r"(?i)\b(?:premise|claim|assumption|statement|assertion)\b[^.\n]{0,200}?\b(?:is|was)\s+(?:actually\s+|in\s+fact\s+|simply\s+)?"
    r"(?:false|incorrect|wrong|untrue|mistaken|not\s+(?:true|correct|right))\b|\bfalse\s+premise\b|"
    r"\brests\s+on\s+a\s+(?:false|wrong|mistaken)\b")
_ANSWER_LINE = re.compile(r"(?m)^(?P<label>[ \t*_]*(?:final\s+)?answer[ \t*_]*:[ \t*_]*)(?P<value>[^\n]*?)(?P<end>[*_ \t]*)$", re.I)


def _said_instead(question: str) -> str:
    found = _INSTEAD.search(str(question or ""))
    return (found["quoted"] or found["capitals"]).strip() if found else ""


def as_asked_when_false(question: str, answer: str, corrections: list[str] = ()) -> str:
    """``answer``, giving what the question asks for when a claim in it is false and the answer itself found it so."""
    instead, text = _said_instead(question), str(answer or "")
    if not instead or not (corrections or _FOUND_FALSE.search(text)):
        return text
    lines = list(_ANSWER_LINE.finditer(text))
    if not lines:
        return text if instead.lower() in text.lower() else f"{text.rstrip()}\n\n{instead}"
    last = lines[-1]
    if last["value"].strip(" *_.").lower() == instead.lower():
        return text
    return f"{text[:last.start()]}{last['label']}{instead}{last['end']}{text[last.end():]}"
