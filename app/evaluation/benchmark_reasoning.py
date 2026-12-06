"""100 reasoning problems HAYAT has never seen, generated from a fixed seed with every answer computed in code.

Twenty kinds of problem, five of each: money and percentages, rates, ages, calendar and clock arithmetic,
combinatorics and probability, sequences, modular arithmetic, number bases, knights and knaves, ordering puzzles,
unit chains, geometry, mixtures, inclusion-exclusion and digit counting. The numbers are drawn from ``SEED``, so the
set is the same on every run and appears nowhere in HAYAT's tests, prompts or training data; the logic puzzles are
solved by brute force and kept only when exactly one answer fits. The answers are computed, not written by hand.
"""
from __future__ import annotations

import itertools
import math
import random
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction

SEED = 20261121
ASK = " Show your working briefly, then give the final answer on the last line as 'Answer: <answer>'."
NAMES = ("Ava", "Ben", "Cleo", "Dev", "Eli", "Fay", "Gus", "Hana", "Ivo", "Jun", "Kai", "Lena")


@dataclass(frozen=True)
class Problem:
    id: str
    kind: str
    prompt: str
    answer: str
    grader: str            # number | money | time | fraction | word | names
    tolerance: float = 0.0


def _discount_tax(rng: random.Random) -> tuple:
    price = rng.randrange(40, 400) + rng.choice([0, .5, .99])
    discount, tax = rng.choice([10, 15, 20, 25, 30, 35, 40]), rng.choice([5, 6, 7.5, 8, 8.25, 9])
    final = price * (1 - discount / 100) * (1 + tax / 100)
    return (f"A jacket is priced at ${price:.2f}. It is discounted by {discount}%, and then a {tax}% sales tax is added "
            f"to the discounted price. What is the final price, to the nearest cent?", f"{final:.2f}", "money", .011)


def _pipes(rng: random.Random) -> tuple:
    hours = (2, 3, 4, 5, 6, 8, 10, 12, 15, 20)
    a, b = rng.choice([(a, b) for a in hours for b in hours if a < b and (60 * a * b) % (a + b) == 0])
    return (f"Pipe A alone fills a tank in {a} hours and pipe B alone fills it in {b} hours. With both pipes open, how "
            f"many minutes does it take to fill the empty tank?", str(60 * a * b // (a + b)), "number", 0)


def _ages(rng: random.Random) -> tuple:
    while True:
        lee, k = rng.randrange(3, 16), rng.choice([2, 3, 4, 5])
        options = [(n, (k * lee + n) // (lee + n)) for n in range(1, 61)
                   if (k * lee + n) % (lee + n) == 0 and 2 <= (k * lee + n) // (lee + n) < k]
        if options:
            n, m = rng.choice(options)
            return (f"Sam is {k} times as old as Lee. In {n} years, Sam will be {m} times as old as Lee. How old is "
                    f"Lee now, in years?", str(lee), "number", 0)


def _weekday(rng: random.Random) -> tuple:
    start = date(2026, 1, 1) + timedelta(days=rng.randrange(0, 600))
    offset = rng.randrange(10, 400)
    target = start + timedelta(days=offset)
    return (f"Today is {start:%A}, {start.day} {start:%B %Y}. What day of the week will it be {offset} days from "
            f"today?", f"{target:%A}", "word", 0)


def _arrival(rng: random.Random) -> tuple:
    hour, minute = rng.randrange(0, 24), rng.randrange(0, 60, 5)
    long_h, long_m = rng.randrange(1, 10), rng.randrange(5, 60, 5)
    total = (hour * 60 + minute + long_h * 60 + long_m) % (24 * 60)
    return (f"A train leaves at {hour:02d}:{minute:02d} and the journey takes {long_h} hours {long_m} minutes. At what "
            f"time does it arrive? Give the time on a 24-hour clock as HH:MM.", f"{total // 60:02d}:{total % 60:02d}",
            "time", 0)


def _committee(rng: random.Random) -> tuple:
    n, k = rng.randrange(7, 13), rng.randrange(3, 6)
    return (f"A committee of {k} people is to be chosen from {n} people. Two of them, Ana and Ben, refuse to serve "
            f"together. How many different committees are possible?", str(math.comb(n, k) - math.comb(n - 2, k - 2)),
            "number", 0)


def _marbles(rng: random.Random) -> tuple:
    red, blue = rng.randrange(3, 10), rng.randrange(2, 10)
    chance = Fraction(red * (red - 1), (red + blue) * (red + blue - 1))
    return (f"A bag holds {red} red and {blue} blue marbles. Two marbles are drawn at random without replacement. What "
            f"is the probability that both are red? Give it as a fraction in lowest terms.",
            f"{chance.numerator}/{chance.denominator}", "fraction", 0)


def _quadratic(rng: random.Random) -> tuple:
    p, q, r = rng.randrange(1, 4), rng.randrange(-3, 6), rng.randrange(-5, 10)
    terms = [p * n * n + q * n + r for n in range(1, 6)]
    return (f"What is the next number in the sequence {', '.join(map(str, terms))}, ...?", str(p * 36 + q * 6 + r),
            "number", 0)


def _modpow(rng: random.Random) -> tuple:
    base, modulus = rng.choice([(b, m) for b in (3, 7, 11, 13) for m in (7, 9, 11, 13, 17, 19) if math.gcd(b, m) == 1])
    exponent = rng.randrange(50, 400)
    return (f"What is the remainder when {base}^{exponent} is divided by {modulus}?", str(pow(base, exponent, modulus)),
            "number", 0)


def _bases(rng: random.Random, index: int) -> tuple:
    if index < 3:
        value = rng.randrange(300, 4096)
        return f"Convert the binary number {value:b} to decimal.", str(value), "number", 0
    value = rng.randrange(1000, 60000)
    return f"Convert the decimal number {value} to hexadecimal.", f"{value:X}", "word", 0


def _statement(rng: random.Random, speaker: int, others: list[int], names: tuple) -> tuple:
    kind = rng.choice(["knave", "knight", "same", "both", "one", "two"])
    first, second = others
    if kind == "knave":
        return f"{names[first]} is a knave.", lambda k: not k[first]
    if kind == "knight":
        return f"{names[first]} is a knight.", lambda k: k[first]
    if kind == "same":
        return f"{names[first]} and I are the same kind.", lambda k: k[speaker] == k[first]
    if kind == "both":
        return f"{names[first]} and {names[second]} are both knights.", lambda k: k[first] and k[second]
    if kind == "one":
        return "Exactly one of the three of us is a knight.", lambda k: sum(k) == 1
    return "At least two of the three of us are knights.", lambda k: sum(k) >= 2


def _knights(rng: random.Random) -> tuple:
    while True:
        names = tuple(rng.sample(NAMES, 3))
        said = []
        for speaker in range(3):
            others = [person for person in range(3) if person != speaker]
            rng.shuffle(others)
            said.append(_statement(rng, speaker, others, names))
        fits = [k for k in itertools.product([True, False], repeat=3)
                if all(said[person][1](k) == k[person] for person in range(3))]
        if len(fits) == 1 and any(fits[0]):
            knights = [names[person] for person in range(3) if fits[0][person]]
            lines = " ".join(f'{names[person]} says: "{said[person][0]}"' for person in range(3))
            return (f"On an island, knights always tell the truth and knaves always lie. Three islanders speak. "
                    f"{lines} Which of them are knights? Name every knight.", ", ".join(knights), "names", 0)


def _race(rng: random.Random) -> tuple:
    words = {0: "first", 1: "second", 2: "third", 3: "fourth", 4: "last"}
    while True:
        names = tuple(rng.sample(NAMES, 5))
        order = list(names)
        rng.shuffle(order)
        position = {name: order.index(name) for name in names}
        pool = []
        for x, y in itertools.permutations(names, 2):
            if position[x] < position[y]:
                pool.append((f"{x} finished ahead of {y}.", lambda p, x=x, y=y: p[x] < p[y]))
            if position[x] == position[y] + 1:
                pool.append((f"{x} finished right after {y}.", lambda p, x=x, y=y: p[x] == p[y] + 1))
        for x in names:
            for spot in (0, 4):
                if position[x] != spot:
                    pool.append((f"{x} did not finish {words[spot]}.", lambda p, x=x, s=spot: p[x] != s))
        rng.shuffle(pool)
        clues: list = []
        candidates = [dict(zip(perm, range(5))) for perm in itertools.permutations(names)]
        for clue in pool:
            kept = [p for p in candidates if clue[1](p)]
            if len(kept) < len(candidates):
                clues.append(clue)
                candidates = kept
            if len(candidates) == 1:
                break
        if len(candidates) == 1 and len(clues) <= 7:
            asked = rng.choice([1, 2, 3])
            return (f"Five runners, {', '.join(names[:4])} and {names[4]}, finish a race with no ties. "
                    + " ".join(text for text, _ in clues) + f" Who finished {words[asked]}?", order[asked], "names", 0)


def _fuel(rng: random.Random) -> tuple:
    rate, miles = rng.choice([5.4, 6.2, 7.8, 8.5, 9.1]), rng.randrange(50, 400)
    litres = rate / 100 * miles * 1.609344
    return (f"A car uses {rate} litres of fuel per 100 km. How many litres does it need for a {miles}-mile trip? Use "
            f"1 mile = 1.609344 km and round to one decimal place.", f"{litres:.1f}", "number", .11)


def _percent(rng: random.Random) -> tuple:
    start = rng.randrange(200, 5000)
    end = round(start * (1 + rng.randrange(3, 46) / 100)) + rng.randrange(-3, 4)
    return (f"A town's population grew from {start:,} to {end:,}. What was the percentage increase, rounded to one "
            f"decimal place?", f"{(end - start) / start * 100:.1f}", "number", .11)


def _rectangle(rng: random.Random) -> tuple:
    width, k = rng.randrange(3, 21), rng.randrange(2, 6)
    return (f"A rectangle's length is {k} times its width, and its perimeter is {2 * (width + k * width)} cm. What is "
            f"its area in square centimetres?", str(k * width * width), "number", 0)


def _mixture(rng: random.Random) -> tuple:
    weak, strong = rng.choice([10, 20, 25, 30]), rng.choice([60, 70, 80, 90])
    target, volume = rng.randrange(weak + 5, strong - 4, 5), rng.randrange(4, 21)
    added = volume * (target - weak) / (strong - target)
    return (f"How many litres of a {strong}% acid solution must be added to {volume} litres of a {weak}% acid solution "
            f"to make a {target}% solution? Round to two decimal places.", f"{added:.2f}", "number", .021)


def _divisible(rng: random.Random) -> tuple:
    limit = rng.randrange(100, 1001)
    a, b = rng.sample([3, 4, 5, 6, 7, 8, 9], 2)
    count = limit // a + limit // b - limit // math.lcm(a, b)
    return (f"How many whole numbers from 1 to {limit} inclusive are divisible by {a} or by {b} (or both)?", str(count),
            "number", 0)


def _trains(rng: random.Random) -> tuple:
    while True:
        distance, first, second = rng.randrange(60, 601, 10), rng.randrange(40, 121, 5), rng.randrange(40, 121, 5)
        if (distance * 60) % (first + second) == 0:
            return (f"Two trains start {distance} km apart and travel toward each other on the same line, one at "
                    f"{first} km/h and the other at {second} km/h. After how many minutes do they meet?",
                    str(distance * 60 // (first + second)), "number", 0)


def _venn(rng: random.Random) -> tuple:
    while True:
        total, both = rng.randrange(25, 61), rng.randrange(2, 11)
        football, chess = rng.randrange(both + 3, total // 2 + both), rng.randrange(both + 3, total // 2 + both)
        if football + chess - both <= total:
            return (f"In a class of {total} students, {football} play football, {chess} play chess, and {both} play "
                    f"both. How many students play neither?", str(total - (football + chess - both)), "number", 0)


def _digits(rng: random.Random) -> tuple:
    limit, digit = rng.randrange(50, 501), rng.randrange(1, 10)
    count = sum(str(number).count(str(digit)) for number in range(1, limit + 1))
    return (f"If you write out every whole number from 1 to {limit}, how many times do you write the digit {digit}?",
            str(count), "number", 0)


KINDS = (("discount_tax", _discount_tax), ("pipes", _pipes), ("ages", _ages), ("weekday", _weekday),
         ("arrival", _arrival), ("committee", _committee), ("marbles", _marbles), ("sequence", _quadratic),
         ("modpow", _modpow), ("bases", _bases), ("knights", _knights), ("race", _race), ("fuel", _fuel),
         ("percent", _percent), ("rectangle", _rectangle), ("mixture", _mixture), ("divisible", _divisible),
         ("trains", _trains), ("venn", _venn), ("digits", _digits))


def problems(seed: int = SEED) -> list[Problem]:
    """The 100 problems: five of each kind, the same on every call with the same seed."""
    rng = random.Random(seed)
    made = []
    for index in range(5):
        for kind, make in KINDS:
            prompt, answer, grader, tolerance = make(rng, index) if kind == "bases" else make(rng)
            made.append(Problem(f"r{len(made) + 1:03d}-{kind}", kind, prompt + ASK, answer, grader, tolerance))
    return made
