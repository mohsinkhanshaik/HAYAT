"""The checkable claims a question rests on are checked before it is answered.

"Since 91 is prime, what is 91 + 3?" was answered "The fact that 91 is prime does not change its value ... 94": the
brain accepted a premise it could have checked (red-team audit 2026-11-22: 91, 221, 143 and 289 accepted as prime,
in the development set and the holdout). Claims about whole numbers -- prime, composite, even, odd, a perfect
square, divisible by, a multiple or a factor of -- and plain arithmetic ("since 7 × 8 = 54") are checked here
exactly, when the question rests on them ("since ...", "because ...", "given that ...", "if ..."). A false one is
said first, plainly ("91 isn't prime: it's 7 × 13."), and the brain is told the checked fact, so its answer does not
lean on the premise. A true premise, or a question about one ("is 91 prime?"), is left to the answer.
"""
from __future__ import annotations

import math
import re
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
    return corrections[:3]


#: Ways an answer already puts a premise right, so the correction is not said twice.
_PUT_RIGHT = re.compile(r"(?i)\b(?:isn['’]t|is\s+not|not)\s+(?:actually\s+|really\s+|in\s+fact\s+)?(?:a\s+)?"
                        r"(?:prime|even|odd|perfect\s+square|divisible|a\s+multiple|a\s+factor)\b|\bcomposite\b|"
                        r"\bfalse\s+premise\b|\b(?:is|are|was)\s+(?:false|incorrect|wrong|mistaken|untrue|not\s+true)\b|"
                        r"\bisn['’]t\s+(?:true|right|correct)\b")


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
    numbers = re.findall(r"\d+", correction)
    return len(numbers) > 1 and all(re.search(rf"\b{number}\b", text) for number in numbers[1:])


def premise_note(corrections: list[str]) -> str:
    """What the brain is told before it answers."""
    return ("Checked exactly before you answer: " + " ".join(corrections) + " The question takes the opposite as "
            "given. Say so first, in one short sentence, then answer what was asked without relying on it.")
