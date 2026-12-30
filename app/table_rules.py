"""The exact rule behind a table of readings, prices or outcomes: found by trying, and checked against every row.

"Nobody knows how the machine works out a reading; find the rule": HAYAT's brain wrote six regressions one after another, each a little
different, and after 115 seconds told a rule that failed the second row (discovery exam, 28 December 2026). People who are good at this do
something else: they try many simple rules, throw away each that one row contradicts, and ask which reading would tell apart the ones that are
left. A computer does that faster than any brain can write.

``find_rule`` takes the rows and the column to explain. For figures it tries sums of a few ordinary terms (the columns, their products,
squares, larger, smaller, difference, remainders), alone, with one condition ("when dial is even", "from 11 pieces on", "when left is more than
right"), per group, or in steps along one column. For words and yes/no it tries conditions and pairs of them. What comes back fits every row or
is said not to; the simplest is given first, the others that fit as well are named, with a setting where they would differ.

A large table is searched through a sample: a rule found there is tried on every row, and the rows it gets wrong join the sample until one rule is
right for all of them or none is left.

Nothing here knows any answer, and no model is asked: plain arithmetic over the rows given.
"""
from __future__ import annotations

import itertools
import math
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from fractions import Fraction
from typing import Any

import numpy as np

#: Rows the search looks at (every rule found is checked on all of them), columns it uses, and groups it tells apart.
SEARCHED, INPUTS, GROUPS = 120, 7, 8
#: Rounds of trying a rule on all rows and searching again with the rows it got wrong, and how many of those are taken each time.
ROUNDS, WRONG_ONES = 8, 24
#: A column with more different values than this gets its limits from ``_steps``, which finds them by halving instead of trying each.
FEW = 24
#: Different words of one column that are each tried as a condition.
WORDS = 40
#: Rules named beside the simplest one.
OTHERS = 3
_DENOMINATORS = (1, 2, 4, 5, 10, 3, 6, 8, 20, 50, 100, 1000)


class NoRule(ValueError):
    """The rows cannot be searched, said in words the owner can act on."""


# ------------------------------------------------------------------------------------------------ what a rule is made of

def _figure(value: float) -> str:
    whole = round(value)
    if abs(value - whole) < 1e-9 * max(1.0, abs(value)):
        return f"{whole}"
    part = Fraction(value).limit_denominator(1000)
    said = f"{value:.6f}".rstrip("0").rstrip(".")
    return said if len(said) <= 6 or abs(float(part) - value) > 1e-9 else f"{part.numerator}/{part.denominator}"


@dataclass(frozen=True)
class Term:
    says: str
    cost: int
    of: Callable[[Mapping[str, Any]], Any]


@dataclass(frozen=True)
class Condition:
    says: str
    cost: int
    holds: Callable[[Mapping[str, Any]], Any]
    #: The column and value of a limit read from the rows: the table does not say where between the values on either side it really lies.
    limit: tuple[str, float] | None = None
    #: Numbers taken from the rows to state it.
    free: int = 0
    #: The column and the two values between which the limit was put where the two sides meet: an assumption, said as one.
    meets: tuple[str, float, float] | None = None
    #: Conditions of one family contain each other ("7 or more" holds wherever "9 or more" does): the closest one is enough.
    family: str = ""


@dataclass(frozen=True)
class Sum:
    """A constant and up to three terms, each with a number in front."""
    terms: tuple[Term, ...]
    numbers: tuple[float, ...]
    constant: float
    #: It is the other side's sum with one number changed: easier to say, and only that number was chosen to fit.
    changed: bool = False

    @property
    def cost(self) -> int:
        if self.changed:
            return 2
        return sum(term.cost + _oddness(number) for term, number in zip(self.terms, self.numbers, strict=True)) + (1 + _oddness(self.constant) if self.constant else 0)

    @property
    def free(self) -> int:
        return 1 if self.changed else len(self.terms) + 1

    def of(self, row: Mapping[str, Any]) -> Any:
        return sum((number * term.of(row) for term, number in zip(self.terms, self.numbers, strict=True)), self.constant)

    def says(self) -> str:
        parts = []
        for term, number in zip(self.terms, self.numbers, strict=True):
            size, sign = abs(number), "−" if number < 0 else "+"
            parts.append((sign, term.says if abs(size - 1) < 1e-12 else f"{_figure(size)} × {term.says}"))
        parts.sort(key=lambda part: part[0] != "+")
        if self.constant or not parts:
            parts.append(("−" if self.constant < 0 else "+", _figure(abs(self.constant))))
        first = ("−" if parts[0][0] == "−" else "") + parts[0][1]
        return first + "".join(f" {sign} {said}" for sign, said in parts[1:])


def _oddness(number: float) -> int:
    """How far a number is from one a person would choose: 1, then whole numbers, then short decimals."""
    size = abs(number)
    if size == 1:
        return 0
    if abs(size - round(size)) < 1e-9:
        return 1 if size <= 100 else 2
    return 2 if abs(size * 100 - round(size * 100)) < 1e-7 else 4


@dataclass(frozen=True)
class Rule:
    """One or more parts, each with the rows it holds for."""
    target: str
    parts: tuple[tuple[Condition | None, Any], ...]

    @property
    def cost(self) -> int:
        return sum((condition.cost if condition else 0) + (part.cost if isinstance(part, Sum) else 1) for condition, part in self.parts)

    @property
    def free(self) -> int:
        return sum((condition.free if condition else 0) + (part.free if isinstance(part, Sum) else 1) for condition, part in self.parts)

    def value(self, row: Mapping[str, Any]) -> Any:
        for condition, part in self.parts:
            if condition is None or bool(condition.holds(row)):
                return part.of(row) if isinstance(part, Sum) else part
        return None

    def says(self) -> str:
        told = [(part.says() if isinstance(part, Sum) else str(part), condition.says if condition else "") for condition, part in self.parts]
        if len(told) == 1:
            return f"{self.target} = {told[0][0]}"
        return f"{self.target} = " + "; ".join(f"{said} {f'when {when}' if when else 'otherwise'}" for said, when in told)

    def over(self, columns: Mapping[str, np.ndarray], count: int) -> np.ndarray:
        """What it says for every row at once."""
        said = np.empty(count, dtype=float if all(isinstance(part, Sum) for _condition, part in self.parts) else object)
        left = np.ones(count, dtype=bool)
        with np.errstate(all="ignore"):
            for condition, part in self.parts:
                here = left if condition is None else left & np.asarray(condition.holds(columns), dtype=bool)
                said[here] = np.broadcast_to(np.asarray(part.of(columns), dtype=float), (count,))[here] if isinstance(part, Sum) else part
                left = left & ~here
        return said

    def unsure(self, row: Mapping[str, Any], columns: Mapping[str, np.ndarray]) -> str:
        """Why this row's answer is not settled by the table: it lies where a limit could be on either side."""
        for condition, _part in self.parts:
            if condition is not None and condition.meets is not None:
                column, low, high = condition.meets
                if low < float(row[column]) < high:
                    return f"the table has no {column} between {_figure(low)} and {_figure(high)}; this takes the step to be where the two sides meet"
            if condition is None or condition.limit is None:
                continue
            column, limit = condition.limit
            values, at = columns[column], float(row[column])
            under, over = values[values < limit], values[values >= limit]
            if len(under) and len(over) and under.max() < at < over.min():
                return f"the table has no {column} between {_figure(under.max())} and {_figure(over.min())}, so it does not say on which side of the step this falls"
        return ""


# ------------------------------------------------------------------------------------------------ what is tried

def _terms(numeric: Sequence[str], columns: Mapping[str, np.ndarray]) -> list[Term]:
    made = [Term(name, 1, lambda row, name=name: row[name]) for name in numeric]
    for name in numeric:
        made.append(Term(f"{name}²", 2, lambda row, name=name: row[name] ** 2))
        if len(numeric) <= 4 and np.all(columns[name] == np.round(columns[name])):
            for step in (2, 3, 4, 5, 10):
                made.append(Term(f"(the remainder of {name} ÷ {step})", 5, lambda row, name=name, step=step: row[name] % step))
                made.append(Term(f"(how many whole times {step} goes into {name})", 5, lambda row, name=name, step=step: row[name] // step))
        if np.all(columns[name] != 0):
            made.append(Term(f"(1 ÷ {name})", 3, lambda row, name=name: 1 / row[name]))
    for one, other in itertools.combinations(numeric, 2):
        made += [Term(f"{one} × {other}", 2, lambda row, one=one, other=other: row[one] * row[other]),
                 Term(f"the larger of {one} and {other}", 2, lambda row, one=one, other=other: np.maximum(row[one], row[other])),
                 Term(f"the smaller of {one} and {other}", 2, lambda row, one=one, other=other: np.minimum(row[one], row[other])),
                 Term(f"the difference between {one} and {other}", 2, lambda row, one=one, other=other: np.abs(row[one] - row[other]))]
        for top, under in ((one, other), (other, one)):
            if np.all(columns[under] != 0):
                made.append(Term(f"({top} ÷ {under})", 3, lambda row, top=top, under=under: row[top] / row[under]))
    return made


def _conditions(numeric: Sequence[str], words: Sequence[str], columns: Mapping[str, np.ndarray]) -> list[Condition]:
    made: list[Condition] = []
    for name in words:
        for value, _count in Counter(columns[name].tolist()).most_common(WORDS):
            made.append(Condition(f"{name} is {value}", 2, lambda row, name=name, value=value: row[name] == value, free=1))
    for one, other in itertools.combinations(numeric, 2):
        made += [Condition(f"{one} is more than {other}", 2, lambda row, one=one, other=other: row[one] > row[other]),
                 Condition(f"{one} is at least {other}", 2, lambda row, one=one, other=other: row[one] >= row[other]),
                 Condition(f"{one} equals {other}", 2, lambda row, one=one, other=other: row[one] == row[other])]
    for name in numeric:
        values = np.unique(columns[name])
        if np.all(values == np.round(values)):
            made.append(Condition(f"{name} is even", 2, lambda row, name=name: row[name] % 2 == 0, free=1))
            made += [Condition(f"{name} is a multiple of {step}", 3, lambda row, name=name, step=step: row[name] % step == 0, free=1) for step in (3, 4, 5, 10)]
        for limit in values.tolist()[1:]:
            made.append(Condition(f"{name} is {_figure(limit)} or more", 2, lambda row, name=name, limit=limit: row[name] >= limit, (name, limit), 1, family=f"{name} from"))
        if len(values) <= GROUPS:
            made += [Condition(f"{name} is {_figure(value)}", 3, lambda row, name=name, value=value: row[name] == value, free=1) for value in values.tolist()]
    return made


# ------------------------------------------------------------------------------------------------ figures

class _Sums:
    """All sums of up to three terms at once: the squares method for each set of terms, in one go."""

    def __init__(self, terms: Sequence[Term], rows: Mapping[str, np.ndarray], wanted: np.ndarray, tolerance: float) -> None:
        with np.errstate(all="ignore"):
            table = np.array([np.broadcast_to(np.asarray(term.of(rows), dtype=float), wanted.shape) for term in terms]).T.reshape(len(wanted), len(terms))
        usable = [i for i in range(len(terms)) if np.all(np.isfinite(table[:, i]))]
        self.terms, self.table, self.wanted, self.tolerance = [terms[i] for i in usable], table[:, usable], wanted, tolerance
        self.sets = {size: list(itertools.combinations(range(len(self.terms)), size)) for size in (1, 2)}
        plain = sorted(range(len(self.terms)), key=lambda i: self.terms[i].cost)[:22]
        self.sets[3] = [tuple(sorted(chosen)) for chosen in itertools.combinations(plain, 3)]
        self.costs = {size: np.array([sum(self.terms[i].cost for i in chosen) for chosen in sets]) for size, sets in self.sets.items()}

    def fits(self, rows: np.ndarray, longest: int = 3, most: int = 4, spare: int = 2) -> list[Sum]:
        """The sums that give every one of these rows, the simplest first; ``spare``: how many rows more than numbers to choose it takes."""
        wanted, count = self.wanted[rows], len(rows)
        if not count:
            return []
        first = float(wanted[0])
        if np.all(np.abs(wanted - first) <= self.tolerance):
            return [Sum((), (), _plain(first, self.tolerance))]
        table = self.table[rows]
        low, spread = table.mean(axis=0), table.std(axis=0)
        live = spread > 1e-12
        scaled = np.where(live, (table - low) / np.where(live, spread, 1.0), 0.0)
        middle = wanted.mean()
        aim = wanted - middle
        gram, onto, size_of_all = scaled.T @ scaled, scaled.T @ aim, float(aim @ aim)
        good = count * self.tolerance ** 2 + 1e-9 * size_of_all
        for size in range(1, longest + 1):
            if count < size + 1 + spare or not self.sets[size]:
                break
            sets = np.array(self.sets[size])
            left = gram[sets[:, :, None], sets[:, None, :]] + 1e-9 * count * np.eye(size)
            right = onto[sets]
            try:
                numbers = np.linalg.solve(left, right[..., None])[..., 0]
            except np.linalg.LinAlgError:
                continue
            missed = size_of_all - np.einsum("ij,ij->i", numbers, right)
            near = np.flatnonzero((missed <= good + 1e-6 * size_of_all) & live[sets].all(axis=1))
            found: list[Sum] = []
            for at in near[np.argsort(self.costs[size][near], kind="stable")][:60]:
                chosen = self.sets[size][at]
                made = self._exact(chosen, table[:, chosen], wanted)
                if made is not None:
                    found.append(made)
            if found:
                return sorted(found, key=lambda one: one.cost)[:most]
        return []

    def changed(self, base: Sum, rows: np.ndarray) -> list[Sum]:
        """The same sum with one number changed, where that gives all of these rows: "5 × dial + weight" on one side, "5 × dial − weight" on the other."""
        if len(rows) < 2 or not base.terms:
            return []
        wanted = self.wanted[rows]
        at = {id(term): i for i, term in enumerate(self.terms)}
        values = [self.table[rows, at[id(term)]] for term in base.terms if id(term) in at]
        if len(values) != len(base.terms):
            return []
        values.append(np.ones(len(rows)))
        numbers, found = [*base.numbers, base.constant], []
        for i, column in enumerate(values):
            left = wanted - sum((number * other for j, (number, other) in enumerate(zip(numbers, values, strict=True)) if j != i), np.zeros(len(rows)))
            if np.any(column == 0):
                continue
            number = _plain(float(np.median(left / column)), self.tolerance / float(np.max(np.abs(column))))
            if number != numbers[i] and np.max(np.abs(left - number * column)) <= self.tolerance:
                new = [*numbers[:i], number, *numbers[i + 1:]]
                kept = [(term, value) for term, value in zip(base.terms, new[:-1], strict=True) if value]
                found.append(Sum(tuple(term for term, _value in kept), tuple(value for _term, value in kept), new[-1], changed=True))
        return found

    def _exact(self, chosen: tuple[int, ...], table: np.ndarray, wanted: np.ndarray) -> Sum | None:
        design = np.column_stack([table, np.ones(len(wanted))])
        numbers, *_rest = np.linalg.lstsq(design, wanted, rcond=None)
        if np.max(np.abs(design @ numbers - wanted)) > self.tolerance * 1.5 + 1e-6 * max(1.0, float(np.max(np.abs(wanted)))):
            return None
        for part in _DENOMINATORS:
            plain = np.round(numbers * part) / part
            if np.max(np.abs(design @ plain - wanted)) <= self.tolerance:
                if np.any(plain[:-1] == 0):
                    return None                                                      # one of its terms does nothing: a shorter sum says the same
                return Sum(tuple(self.terms[i] for i in chosen), tuple(float(n) for n in plain[:-1]), float(plain[-1]))
        return None


def _plain(value: float, tolerance: float) -> float:
    for part in _DENOMINATORS:
        if abs(round(value * part) / part - value) <= tolerance:
            return round(value * part) / part
    return value


def _tolerance(wanted: np.ndarray) -> tuple[float, str]:
    """How far a rule may be from a reading: nothing, or half of the last decimal for readings that were plainly rounded."""
    exact = 1e-7 * max(1.0, float(np.max(np.abs(wanted))))
    if np.all(wanted == np.round(wanted)):
        return exact, ""
    for decimals in range(1, 5):
        if np.all(np.abs(wanted - np.round(wanted, decimals)) < 1e-9 * np.maximum(1.0, np.abs(wanted))):
            return max(exact, 0.5 * 10 ** -decimals + 1e-9), f"readings rounded to {decimals} decimal{'s' if decimals > 1 else ''}"
    return exact, ""


def _numeric_rules(target: str, numeric: list[str], words: list[str], columns: Mapping[str, np.ndarray], wanted: np.ndarray, tolerance: float) -> list[Rule]:
    count = len(wanted)
    sums = _Sums(_terms(numeric, columns), columns, wanted, tolerance)
    found = [Rule(target, ((None, one),)) for one in [*sums.fits(np.arange(count)), *_powers(numeric, columns, wanted, tolerance)]]
    if found and min(rule.cost for rule in found) <= 8:
        return found
    many = {name for name in numeric if len(np.unique(columns[name])) > FEW}
    conditions = [condition for condition in _conditions(numeric, words, columns) if condition.limit is None or condition.limit[0] not in many]
    seen: dict[bytes, list[tuple[Sum, Sum]]] = {}
    longest = 3 if len(numeric) <= 3 else 2
    for condition in conditions:
        holds = np.asarray(condition.holds(columns), dtype=bool)
        if holds.sum() < 2 or (~holds).sum() < 2:
            continue
        key = holds.tobytes()
        if key not in seen:
            here, there = np.flatnonzero(holds), np.flatnonzero(~holds)
            yes = sums.fits(here, longest, 2, spare=1)
            no = sums.fits(there, longest, 2, spare=1) if yes or len(here) <= len(there) else []
            seen[key] = [*itertools.product(yes, no), *((one, other) for one in yes for other in sums.changed(one, there)), *((one, other) for other in no for one in sums.changed(other, here))]
        for one, other in seen[key]:
            if count - one.free - other.free >= 4:                                    # one spare row on either side is enough when the two together have more
                found.append(Rule(target, ((_joined(condition, one, other, columns), one), (None, other))))
    for name in [*words, *[n for n in numeric if len(np.unique(columns[n])) <= GROUPS]]:                              # its own rule for each group
        values = Counter(columns[name].tolist())
        if not 3 <= len(values) <= GROUPS or min(values.values()) < 3:
            continue
        groups = {value: sums.fits(np.flatnonzero(columns[name] == value), 2, 1) for value in values}
        if all(groups.values()):
            found.append(Rule(target, tuple((Condition(f"{name} is {value if isinstance(value, str) else _figure(value)}", 1,
                                                       lambda row, name=name, value=value: row[name] == value, free=1), fits[0]) for value, fits in groups.items())))
    for name in numeric:
        found += _steps(target, name, columns, sums)
    return found


def _powers(numeric: Sequence[str], columns: Mapping[str, np.ndarray], wanted: np.ndarray, tolerance: float) -> list[Sum]:
    """Laws of the form number × this² × that ÷ the other: a straight line between the logarithms."""
    if np.any(wanted <= 0) or len(wanted) < 6:
        return []
    usable = [name for name in numeric if np.all(columns[name] > 0)]
    found = []
    for size in (1, 2, 3):
        for chosen in itertools.combinations(usable, size):
            logs = np.column_stack([np.log(columns[name]) for name in chosen] + [np.ones(len(wanted))])
            powers = np.linalg.lstsq(logs, np.log(wanted), rcond=None)[0][:-1]
            powers = np.round(powers * 2) / 2
            if np.any(powers == 0) or np.any(np.abs(powers) > 4) or (size == 1 and powers[0] == 1):
                continue
            product = np.prod([columns[name] ** power for name, power in zip(chosen, powers, strict=True)], axis=0)
            number = float(product @ wanted / (product @ product))
            for part in _DENOMINATORS:
                plain = round(number * part) / part
                if plain and np.max(np.abs(plain * product - wanted)) <= tolerance:
                    ways = tuple((name, float(power)) for name, power in zip(chosen, powers, strict=True))
                    law = Term(_law(ways), 1 + sum(1 if power == 1 else 2 for _name, power in ways),
                               lambda row, ways=ways: math.prod(row[name] ** power for name, power in ways) if not any(np.ndim(row[name]) for name, _power in ways)
                               else np.prod([row[name] ** power for name, power in ways], axis=0))
                    found.append(Sum((law,), (plain,), 0.0))
                    break
        if found:
            break
    return found


def _law(ways: Sequence[tuple[str, float]]) -> str:
    def raised(name: str, power: float) -> str:
        return {1.0: name, 2.0: f"{name}²", 3.0: f"{name}³", 0.5: f"√{name}"}.get(power, f"{name}^{power:g}")
    over = " × ".join(raised(name, power) for name, power in ways if power > 0)
    under = " × ".join(raised(name, -power) for name, power in ways if power < 0)
    return (over or "1") + (f" ÷ {under if ' × ' not in under else f'({under})'}" if under else "")


def _joined(condition: Condition, one: Sum, other: Sum, columns: Mapping[str, np.ndarray]) -> Condition:
    """A limit in a gap of the table lies where the two sides meet, when they meet inside the gap: prices in steps seldom jump."""
    if condition.limit is None:
        return condition
    name, limit = condition.limit
    values = columns[name]
    low, high = float(values[values < limit].max()), float(values[values >= limit].min())
    try:
        before, after = float(one.of({name: low})) - float(other.of({name: low})), float(one.of({name: high})) - float(other.of({name: high}))
    except KeyError:                                                                  # another column has a say: they meet nowhere in particular
        return condition
    if before == after or before * after > 0:
        return condition
    at = round(low + (high - low) * before / (before - after), 6)
    if abs(float(one.of({name: at})) - float(other.of({name: at}))) > 1e-6 * max(1.0, abs(float(one.of({name: at})))):
        return condition                                                              # not straight in between
    if " or more" in condition.says:
        return Condition(f"{name} is {_figure(at)} or more", condition.cost, lambda row: row[name] >= at, None, condition.free, (name, low, high))
    return Condition(f"{name} is under {_figure(at)}", condition.cost, lambda row: row[name] < at, None, condition.free, (name, low, high))


def _steps(target: str, name: str, columns: Mapping[str, np.ndarray], sums: _Sums) -> list[Rule]:
    """A rule in two to five steps along one column: the first rows as far as one simple sum goes, then the next ones.

    What fits rows 1 to 40 fits rows 1 to 30 too, so where a sum stops fitting is found by halving."""
    order = np.argsort(columns[name], kind="stable")
    values = columns[name][order]
    edges = [0, *(np.flatnonzero(np.diff(values)) + 1).tolist(), len(values)]
    parts: list[tuple[Condition | None, Sum]] = []
    start, last = 0, len(edges) - 1
    while start < last:
        if len(parts) == 5:
            return []
        enough = next((stop for stop in range(start + 1, last + 1) if edges[stop] - edges[start] >= 4), last)

        def fit(stop: int, start: int = start) -> Sum | None:
            fits = sums.fits(order[edges[start]:edges[stop]], 2, 1, spare=1)
            return fits[0] if fits else None

        best, end, beyond = fit(enough), enough, last + 1
        if best is None:
            return []
        if (whole := fit(last)) is not None:
            best, end = whole, last
        while beyond - end > 1 and end != last:
            middle = (end + beyond) // 2
            if middle > last or (further := fit(middle)) is None:
                beyond = middle
            else:
                best, end = further, middle
        if end == last:
            parts.append((None, best))
        else:
            high = float(values[edges[end]])
            parts.append((Condition(f"{name} is under {_figure(high)}", 2, lambda row, name=name, high=high: row[name] < high, (name, high), 1), best))
        start = end
    if len(parts) < 2 or len(values) - sum(part.free for _condition, part in parts) < 4:
        return []
    joined = [(_joined(condition, part, parts[i + 1][1], columns) if condition is not None else None, part) for i, (condition, part) in enumerate(parts)]
    return [Rule(target, tuple(joined))]


# ------------------------------------------------------------------------------------------------ words and yes/no

def _named_rules(target: str, numeric: list[str], words: list[str], columns: Mapping[str, np.ndarray], wanted: np.ndarray) -> tuple[list[Rule], str]:
    """Conditions, alone or two together, that tell one outcome from the rest; and the nearest one when none is exact."""
    counted = Counter(wanted.tolist())
    if len(counted) > GROUPS:
        raise NoRule(f"{target} has {len(counted)} different values; a rule needs few of them, or figures.")
    conditions = _conditions(numeric, words, columns)
    held = np.array([np.asarray(condition.holds(columns), dtype=bool) for condition in conditions]).reshape(len(conditions), len(wanted))
    keep = [i for i in range(len(conditions)) if 0 < held[i].sum() < len(wanted)]
    conditions, held = [conditions[i] for i in keep], held[keep]
    found: list[Rule] = []
    nearest = (len(wanted) + 1, "")
    rarest = [value for value, _count in sorted(counted.items(), key=lambda pair: (pair[1], str(pair[0])))]
    rest_of = {value: (next(v for v in counted if v != value) if len(counted) == 2 else f"not {value}") for value in counted}
    for value in rarest[: 1 if len(counted) == 2 else 3]:
        aim = wanted == value
        for flip in (False, True):
            here = held ^ flip
            wrong = (here != aim).sum(axis=1)
            for at in np.flatnonzero(wrong == 0):
                found.append(Rule(target, ((_not(conditions[at]) if flip else conditions[at], value), (None, rest_of[value]))))
            if len(wrong) and wrong.min() < nearest[0]:
                at = int(np.argmin(wrong))
                said = (_not(conditions[at]) if flip else conditions[at]).says
                nearest = (int(wrong[at]), f"{target} is {value} when {said}")
        if any(rule.parts[0][1] == value for rule in found):
            continue
        both = np.concatenate([held, ~held])
        names = [*conditions, *[_not(condition) for condition in conditions]]
        covers = np.flatnonzero((both | ~aim).all(axis=1))                           # true for every row of this outcome: two of them, both needed
        inside = np.flatnonzero((~both | aim).all(axis=1) & both.any(axis=1))        # never true for another outcome: two of them, either is enough
        for rows, join, way in ((covers, "and", np.logical_and), (inside, "or", np.logical_or)):
            closest: dict[str, int] = {}                                             # of "7 or more", "8 or more", "9 or more" the one that comes closest
            for i in sorted(rows.tolist(), key=lambda i: (int((both[i] != aim).sum()), names[i].cost)):
                closest.setdefault(names[i].family or f"{i}", i)
            chosen = sorted(closest.values(), key=lambda i: (int((both[i] != aim).sum()), names[i].cost))[:120]
            for one, other in itertools.combinations(chosen, 2):
                if np.array_equal(way(both[one], both[other]), aim):
                    found.append(Rule(target, ((_two(names[one], names[other], join), value), (None, rest_of[value]))))
                    if len(found) > 40:
                        break
            if not found and join == "and" and len(chosen) <= 45:                    # three things together, when no two of them do it
                for three in itertools.combinations(chosen, 3):
                    if np.array_equal(both[list(three)].all(axis=0), aim):
                        found.append(Rule(target, ((_two(_two(names[three[0]], names[three[1]], join), names[three[2]], join), value), (None, rest_of[value]))))
                        if len(found) > 40:
                            break
    always = len(wanted) - max(counted.values())                                      # wrong when always the commonest is said
    return found, (f"{nearest[1]}: right for {len(wanted) - nearest[0]} of {len(wanted)} rows" if nearest[1] and nearest[0] * 2 <= always else "")


def _not(condition: Condition) -> Condition:
    said = condition.says
    for plain, turned in ((" is even", " is odd"), (" or more", ""), (" is more than ", " is at most "), (" is at least ", " is less than "), (" equals ", " is not equal to "), (" is ", " is not ")):
        if plain in said:
            said = f"{said.replace(' is ', ' is under ', 1).removesuffix(' or more')}" if plain == " or more" else said.replace(plain, turned, 1)
            break
    return Condition(said, condition.cost + (1 if said != condition.says and " is not " in said else 0), lambda row: ~np.asarray(condition.holds(row), dtype=bool) if np.ndim(condition.holds(row)) else not condition.holds(row), condition.limit, condition.free,
                     family=f"{condition.family} not" if condition.family else "")


def _two(one: Condition, other: Condition, join: str) -> Condition:
    way = np.logical_and if join == "and" else np.logical_or
    return Condition(f"{one.says} {join} {other.says}", one.cost + other.cost + 1, lambda row: way(one.holds(row), other.holds(row)), one.limit or other.limit, one.free + other.free)


# ------------------------------------------------------------------------------------------------ the search

def _columns(rows: Sequence[Mapping[str, Any]], target: str) -> tuple[list[str], list[str], dict[str, np.ndarray]]:
    numeric, words, columns = [], [], {}
    for name in rows[0]:
        if name == target:
            continue
        values = [row.get(name) for row in rows]
        if any(value is None or value == "" for value in values):
            continue                                                                  # an empty cell says nothing about the rule
        if all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in values):
            columns[name] = np.array(values, dtype=float)
            numeric.append(name)
        else:
            columns[name] = np.array([str(value) for value in values], dtype=object)
            words.append(name)
    numeric = [name for name in numeric if len(np.unique(columns[name])) > 1]
    words = [name for name in words if 1 < len(set(columns[name].tolist())) <= max(GROUPS, len(rows) // 3)]
    return numeric, words, columns


_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10]) if isinstance(value, str) and len(value) >= 10 else None
    except ValueError:
        return None


def _with_dates(rows: list[dict[str, Any]], ask: list[dict[str, Any]], target: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """A column of dates as what a rule can use: the days since the first one, the weekday and the month."""
    for name in list(rows[0]):
        days = [_day(row.get(name)) for row in rows]
        if name == target or any(day is None for day in days):
            continue
        first = min(days)

        def told(day: date, name: str = name, first: date = first) -> dict[str, Any]:
            return {f"days since {first} in {name}": float((day - first).days), f"weekday of {name}": _WEEKDAYS[day.weekday()], f"month of {name}": f"{day:%B}"}

        rows = [{**{key: value for key, value in row.items() if key != name}, **told(day)} for row, day in zip(rows, days, strict=True)]
        ask = [{**one, **(told(day) if (day := _day(next((value for key, value in one.items() if str(key).casefold() == name.casefold()), None))) else {})} for one in ask]
    return rows, ask


def search(rows: Sequence[Mapping[str, Any]], target: str, ask: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """The simplest rules that give ``target`` for every row, and what they say for the settings in ``ask``."""
    rows = [dict(row) for row in rows if row.get(target) not in (None, "")]
    if len(rows) < 5:
        raise NoRule(f"{len(rows)} rows with a {target} are too few to find a rule from; at least five are needed.")
    rows, ask = _with_dates(rows, [dict(one) for one in ask], target)
    numeric, words, columns = _columns(rows, target)
    if not numeric and not words:
        raise NoRule(f"No other column says anything about {target}: they are empty, all the same, or different in every row.")
    figures = all(isinstance(row[target], (int, float)) and not isinstance(row[target], bool) for row in rows)
    wanted = np.array([row[target] for row in rows], dtype=float) if figures else np.array([str(row[target]) for row in rows], dtype=object)
    nearest = ""
    if figures and len(numeric) > INPUTS:                                             # the columns that go with it most closely
        near = {name: abs(float(np.corrcoef(columns[name], wanted)[0, 1])) if np.std(wanted) else 0.0 for name in numeric}
        numeric = sorted(numeric, key=lambda name: -near[name])[:INPUTS]
    tolerance, note = _tolerance(wanted) if figures else (0.0, "")
    named = np.array([_figure(v) for v in wanted], dtype=object) if figures and len(set(wanted.tolist())) <= GROUPS else None if figures else wanted

    def wrong(rule: Rule) -> np.ndarray:
        said = rule.over(columns, len(rows))
        if said.dtype != object:
            return np.flatnonzero(~(np.abs(said - wanted) <= tolerance))
        return np.array([i for i, (one, true) in enumerate(zip(said, named, strict=True)) if not (one == true or str(one).startswith("not ") and one[4:] != true)], dtype=int)

    some = np.arange(len(rows)) if len(rows) <= SEARCHED else np.unique(np.linspace(0, len(rows) - 1, SEARCHED).astype(int))
    checked: list[Rule] = []
    for _round in range(ROUNDS):
        part = {name: column[some] for name, column in columns.items()}
        found = _numeric_rules(target, numeric, words, part, wanted[some], tolerance) if figures else []
        if not found and named is not None:
            found, nearest = _named_rules(target, numeric, words, part, named[some])
        missed, said = None, set()
        for rule in sorted(found, key=lambda one: (one.cost, one.says())):
            if rule.says() in said:
                continue
            said.add(rule.says())
            off = wrong(rule)
            if not len(off):
                checked.append(rule)
            elif missed is None:
                missed = off
            if len(checked) > 12 or len(said) > 60:
                break
        if checked or missed is None or len(some) == len(rows):
            break
        some = np.union1d(some, missed if len(missed) <= WRONG_ONES else missed[np.linspace(0, len(missed) - 1, WRONG_ONES).astype(int)])
    tried = {"columns": [*numeric, *words], "rows": len(rows)}
    if not checked:
        return {"found": False, "rows": len(rows), "used": tried["columns"], "nearest": nearest, "asked": [],
                "text": f"No simple rule gives {target} for all {len(rows)} rows. " + (f"The nearest: {nearest}. " if nearest else "")
                        + "The rule may need something the table does not hold, be longer than two conditions or three terms, or the readings may have noise in them (then model_discover measures how well it can be predicted)."}
    best, others = checked[0], _different(checked, columns, len(rows))
    asked = [_asked(best, others, dict(setting), numeric, words, columns) for setting in ask]
    apart = _apart(best, others, numeric, words, columns) if others else ""
    spare = len(rows) - best.free
    by_words = all(not isinstance(part, Sum) for _condition, part in best.parts)
    sure = f"It gives every one of the {len(rows)} rows" + (f" ({note})" if note else "") + ("" if by_words else f", with {best.free} number{'s' if best.free != 1 else ''} chosen to fit")
    if spare < 3:
        sure += "; that is few rows more than numbers, so treat it as a guess that needs more readings"
    text = f"{best.says()}. {sure}."
    if others:
        text += " Just as right for every row, but longer: " + "; or ".join(rule.says() for rule in others) + "."
        text += f" A reading for {apart} would tell them apart." if apart else ""
    for one in asked:
        text += f" For {one['setting']}: {one['value']}" + (f" ({one['note']})" if one["note"] else "") + "."
    return {"found": True, "rule": best.says(), "rows": len(rows), "fits": len(rows), "used": tried["columns"], "others": [rule.says() for rule in others], "tells_them_apart": apart, "asked": asked, "text": text}


def _different(rules: Sequence[Rule], columns: Mapping[str, np.ndarray], rows: int) -> list[Rule]:
    """Rules that fit too, are not much longer than the simplest, and say something else for some setting between the ones seen."""
    best = rules[0]
    grid = _grid(columns)
    own = [_says(best, setting) for setting in grid]
    kept, seen = [], {tuple(own)}
    for rule in rules[1:]:
        if rule.cost > best.cost + 3 or len(kept) == OTHERS:
            break
        says = tuple(_says(rule, setting) for setting in grid)
        if says not in seen:
            seen.add(says)
            kept.append(rule)
    return kept


def _grid(columns: Mapping[str, np.ndarray], most: int = 1500) -> list[dict[str, Any]]:
    """Settings made of the values seen, and whole numbers between them."""
    choices = {}
    for name, column in columns.items():
        values = sorted(set(column.tolist()), key=str if column.dtype == object else None)
        if column.dtype != object and all(v == round(v) for v in values) and values[-1] - values[0] <= 60:
            values = [float(v) for v in range(int(values[0]), int(values[-1]) + 1)]
        choices[name] = values if len(values) <= 40 else [values[i] for i in np.linspace(0, len(values) - 1, 40).astype(int)]
    size = math.prod(len(v) for v in choices.values())
    if size <= most:
        return [dict(zip(choices, chosen, strict=True)) for chosen in itertools.product(*choices.values())]
    draw = np.random.default_rng(0)
    return [{name: values[int(draw.integers(len(values)))] for name, values in choices.items()} for _ in range(most)]


def _apart(best: Rule, others: Sequence[Rule], numeric: Sequence[str], words: Sequence[str], columns: Mapping[str, np.ndarray]) -> str:
    used = [name for name in (*numeric, *words)]
    for setting in _grid(columns):
        if len({_says(rule, setting) for rule in (best, *others)}) == 1 + len(others):
            return ", ".join(f"{name} {_shown(setting[name])}" for name in used)
    for setting in _grid(columns):
        if any(_says(rule, setting) != _says(best, setting) for rule in others):
            return ", ".join(f"{name} {_shown(setting[name])}" for name in used)
    return ""


def _shown(value: Any) -> str:
    return _figure(float(value)) if isinstance(value, (int, float, np.floating, np.integer)) and not isinstance(value, bool) else str(value)


def _says(rule: Rule, setting: Mapping[str, Any]) -> str:
    """What a rule gives for a setting; "undefined" where it divides by zero or takes the root of a negative number."""
    try:
        value = rule.value(setting)
        return _shown(value) if not isinstance(value, complex) and (isinstance(value, str) or math.isfinite(value)) else "undefined"
    except (ArithmeticError, ValueError, TypeError):
        return "undefined"


def _asked(best: Rule, others: Sequence[Rule], setting: dict[str, Any], numeric: Sequence[str], words: Sequence[str], columns: Mapping[str, np.ndarray]) -> dict[str, Any]:
    named = {str(name).casefold(): value for name, value in setting.items()}
    row, missing = {}, []
    for name in (*numeric, *words):
        value = named.get(name.casefold())
        if value is None:
            missing.append(name)
            continue
        try:
            row[name] = float(value) if name in numeric else str(value)
        except (TypeError, ValueError):
            missing.append(name)
    says = ", ".join(f"{name} {_shown(value)}" for name, value in row.items())
    try:
        value = _says(best, row)
    except KeyError as exc:
        return {"setting": says or "that", "value": "not known", "note": f"the rule needs {exc.args[0]}"}
    differ = []
    for rule in others:
        try:
            other = _says(rule, row)
        except KeyError:
            continue
        if other != value and other not in differ:
            differ.append(other)
    note = best.unsure(row, columns) or (f"another rule that fits every row gives {' or '.join(differ)}" if differ else "")
    return {"setting": says, "value": value, "note": note}
