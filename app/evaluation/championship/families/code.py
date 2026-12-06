"""Programming: new functions specified with random parameters and checked by hidden tests, and bug fixes in small
modules where the bug is a random mutation (one operator or constant) that the hidden tests are known to catch."""
from __future__ import annotations

import ast
import json
import random

from app.evaluation.championship.core import family


class _TooLong(Exception):
    pass


def _run_reference(source: str, calls: list[tuple[str, list]], limit: int = 400_000) -> list:
    """Run the generator's own reference code or a mutant of it (never a model's) on each call; exceptions become
    their type name. A step limit stops a mutant that loops forever."""
    import sys

    steps = 0

    def tracer(frame, event, arg):
        nonlocal steps
        if event == "line":
            steps += 1
            if steps > limit:
                raise _TooLong
        return tracer

    space: dict = {}
    exec(compile(source, "<reference>", "exec"), space)  # noqa: S102
    out = []
    previous = sys.gettrace()
    sys.settrace(tracer)
    try:
        for name, args in calls:
            try:
                value = space[name](*json.loads(json.dumps(args)))
                out.append(json.loads(json.dumps(value)))      # tuples -> lists, like the sandbox compares
            except _TooLong:
                raise
            except Exception as exc:  # noqa: BLE001 - the exception type is the expected behaviour
                out.append({"raises": type(exc).__name__})
    finally:
        sys.settrace(previous)
    return out


def _tests(source: str, name: str, inputs: list[list]) -> list[dict]:
    results = _run_reference(source, [(name, args) for args in inputs])
    return [{"fn": name, "args": args, "expected": res} for args, res in zip(inputs, results)]


def _custom_base(rng):
    b = rng.choice([3, 5, 6, 7, 9, 11, 12, 13])
    alphabet = "".join(rng.sample("qwertyuiopasdfghjklzxcvbnm", b))
    src = (f"def encode(n):\n    digits = {alphabet!r}\n    if n == 0:\n        return digits[0]\n    out = []\n"
           f"    while n:\n        n, r = divmod(n, {b})\n        out.append(digits[r])\n    return ''.join(reversed(out))\n")
    spec = (f"Write a function `encode(n: int) -> str` that writes the non-negative integer n in base {b}, using the "
            f"characters of {alphabet!r} as the digits 0 to {b - 1} in that order (so 0 is written as "
            f"{alphabet[0]!r}). There are no leading zero digits except for n = 0 itself.")
    inputs = [[0], [1], [b - 1], [b], [b * b - 1], [b * b]] + [[rng.randint(0, 10**6)] for _ in range(24)]
    return spec, "encode", src, inputs


def _windows(rng):
    k, m, t = rng.randint(2, 5), rng.randint(3, 9), rng.randint(5, 25)
    src = (f"def count_windows(xs):\n    k, m, t = {k}, {m}, {t}\n    return sum(1 for i in range(len(xs) - k + 1)\n"
           f"               if sum(xs[i:i + k]) % m == 0 and max(xs[i:i + k]) >= t)\n")
    spec = (f"Write `count_windows(xs: list[int]) -> int` returning how many windows of exactly {k} consecutive "
            f"elements have a sum divisible by {m} and a largest element of at least {t}. A list shorter than {k} has "
            "no windows. Elements may be negative.")
    inputs = [[[]], [[t] * k]] + [[[rng.randint(-20, 40) for _ in range(rng.randint(0, 30))]] for _ in range(28)]
    return spec, "count_windows", src, inputs


def _merge_close(rng):
    g = rng.randint(0, 4)
    src = (f"def merge_close(intervals):\n    out = []\n    for a, b in sorted(intervals):\n"
           f"        if out and a - out[-1][1] - 1 <= {g}:\n            out[-1][1] = max(out[-1][1], b)\n"
           "        else:\n            out.append([a, b])\n    return out\n")
    spec = (f"Write `merge_close(intervals: list[list[int]]) -> list[list[int]]`. Each interval [a, b] has a <= b and "
            f"covers the integers a to b. Merge intervals that overlap, touch, or leave a gap of at most {g} uncovered "
            f"integers between them (so [1, 3] and [{4 + g}, 9] merge, but [1, 3] and [{5 + g}, 9] do not). Return the "
            "merged intervals sorted by start. The input may be unsorted, may contain nested intervals, and may be empty.")
    def iv():
        a = rng.randint(-30, 60)
        return [a, a + rng.randint(0, 12)]
    inputs = [[[]], [[[1, 3], [4 + g, 9]]], [[[1, 3], [5 + g, 9]]]] + \
             [[[iv() for _ in range(rng.randint(1, 12))]] for _ in range(27)]
    return spec, "merge_close", src, inputs


def _transform(rng):
    p, r = rng.randint(2, 4), rng.randint(2, 5)
    src = (f"def transform(s):\n    if not s:\n        return ''\n    out = []\n    for i, w in enumerate(s.split(' ')):\n"
           f"        if i % {p} == 0:\n            out.append(w[::-1])\n        else:\n            k = len(w) % {r}\n"
           "            out.append(w[k:] + w[:k])\n    return '-'.join(out)\n")
    spec = (f"Write `transform(s: str) -> str`. The string s contains only lowercase letters and single spaces, with no "
            f"leading or trailing space; it may be empty (return '' then). For the word at position i (counting from "
            f"0): if i is divisible by {p}, reverse the word; otherwise rotate it left by (its length modulo {r}) "
            "positions (rotating 'abcde' left by 2 gives 'cdeab'). Join the transformed words with '-'.")
    letters = "abcdefghijklmnopqrstuvwxyz"
    def sentence():
        return " ".join("".join(rng.choice(letters) for _ in range(rng.randint(1, 9)))
                        for _ in range(rng.randint(1, 8)))
    inputs = [[""], ["a"]] + [[sentence()] for _ in range(28)]
    return spec, "transform", src, inputs


def _walk(rng):
    w, h, k = rng.randint(3, 9), rng.randint(3, 9), rng.randint(2, 4)
    src = (f"def walk(commands):\n    x = y = 0\n    dx, dy = 0, 1\n    for c in commands:\n        if c == 'F':\n"
           f"            x, y = (x + dx) % {w}, (y + dy) % {h}\n        elif c == 'B':\n"
           f"            x, y = (x - {k} * dx) % {w}, (y - {k} * dy) % {h}\n        elif c == 'L':\n"
           "            dx, dy = -dy, dx\n        elif c == 'R':\n            dx, dy = dy, -dx\n    return (x, y)\n")
    spec = (f"Write `walk(commands: str) -> tuple[int, int]`. A robot starts at (0, 0) facing north on a {w} x {h} grid "
            f"whose edges wrap around (x runs from 0 to {w - 1}, y from 0 to {h - 1}; north is +y and east is +x). 'F' "
            "moves one cell forward, 'L' and 'R' turn 90 degrees left or right on the spot, and 'B' moves "
            f"{k} cells backward (opposite to the way it faces) without turning. Any other character is ignored. "
            "Return the final (x, y).")
    inputs = [[""], ["F" * h], ["R" + "F" * (w + 1)]] + \
             [["".join(rng.choice("FFFBLRLRx") for _ in range(rng.randint(1, 40)))] for _ in range(27)]
    return spec, "walk", src, inputs


def _chain(rng):
    c = rng.randint(1, 9)
    src = (f"def chain_length(n):\n    seen = set()\n    while n not in seen:\n        seen.add(n)\n"
           f"        n = sum(int(d) ** 2 for d in str(n)) + {c}\n    return len(seen)\n")
    spec = (f"Write `chain_length(n: int) -> int` for n >= 0. Start from n and repeatedly replace the current number by "
            f"the sum of the squares of its decimal digits plus {c}. Stop as soon as a number comes up that was already "
            "seen. Return how many distinct numbers were seen, including n itself.")
    inputs = [[0], [1], [c]] + [[rng.randint(0, 10**7)] for _ in range(27)]
    return spec, "chain_length", src, inputs


def _groups(rng):
    diag, least = rng.random() < 0.5, rng.randint(1, 3)
    steps = "[(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]" if diag else \
        "[(-1, 0), (1, 0), (0, -1), (0, 1)]"
    src = (f"def count_groups(grid):\n    seen = set()\n    groups = 0\n    for r in range(len(grid)):\n"
           "        for c in range(len(grid[r])):\n            if grid[r][c] != '#' or (r, c) in seen:\n"
           "                continue\n            stack, size = [(r, c)], 0\n            seen.add((r, c))\n"
           "            while stack:\n                y, x = stack.pop()\n                size += 1\n"
           f"                for dy, dx in {steps}:\n                    ny, nx = y + dy, x + dx\n"
           "                    if 0 <= ny < len(grid) and 0 <= nx < len(grid[ny]) and grid[ny][nx] == '#' and (ny, nx) not in seen:\n"
           "                        seen.add((ny, nx))\n                        stack.append((ny, nx))\n"
           f"            if size >= {least}:\n                groups += 1\n    return groups\n")
    touch = "horizontally, vertically or diagonally" if diag else "horizontally or vertically (not diagonally)"
    spec = (f"Write `count_groups(grid: list[str]) -> int`. The grid is a list of equal-length strings of '#' and '.'. "
            f"Two '#' cells are in the same group if they touch {touch}, directly or through other '#' cells. Return the "
            f"number of groups that contain at least {least} cells. The grid may be empty.")
    def grid():
        rows, cols = rng.randint(1, 8), rng.randint(1, 9)
        fill = rng.uniform(0.2, 0.6)
        return ["".join("#" if rng.random() < fill else "." for _ in range(cols)) for _ in range(rows)]
    inputs = [[[]], [["#"]]] + [[grid()] for _ in range(28)]
    return spec, "count_groups", src, inputs


def _ranks(rng):
    dense, desc = rng.random() < 0.5, rng.random() < 0.5
    order = "reverse=True" if desc else "reverse=False"
    if dense:
        src = (f"def ranks(scores):\n    distinct = sorted(set(scores), {order})\n"
               "    place = {s: i + 1 for i, s in enumerate(distinct)}\n    return [place[s] for s in scores]\n")
    else:
        src = (f"def ranks(scores):\n    ordered = sorted(scores, {order})\n    place = {{}}\n"
               "    for i, s in enumerate(ordered):\n        place.setdefault(s, i + 1)\n    return [place[s] for s in scores]\n")
    example = [100, 90, 90, 80] if desc else [80, 90, 90, 100]
    shown = _run_reference(src, [("ranks", [example])])[0]
    rule = ("tied scores share a rank and the next distinct score takes the very next rank (dense ranking)" if dense else
            "tied scores share a rank and the next distinct score skips the ranks the tie used (competition ranking)")
    spec = (f"Write `ranks(scores: list[int]) -> list[int]` returning the rank of each score, in the original order. "
            f"{'Higher' if desc else 'Lower'} scores rank first, ranks start at 1, and {rule}. Example: {example} -> "
            f"{shown}.")
    inputs = [[[]], [[5]]] + [[[rng.randint(0, 12) for _ in range(rng.randint(1, 15))]] for _ in range(28)]
    return spec, "ranks", src, inputs


MAKERS = (_custom_base, _windows, _merge_close, _transform, _walk, _chain, _groups, _ranks)


@family("coding", "writing new code to a precise specification")
def coding(rng, language="en"):
    spec, name, src, inputs = rng.choice(MAKERS)(rng)
    tests = _tests(src, name, inputs)
    shown = tests[3:5]
    examples = "\n".join(f"    {name}({', '.join(repr(a) for a in t['args'])}) == {t['expected']!r}" for t in shown)
    prompt = f"{spec}\n\nTwo examples (the hidden tests check many more cases, including edge cases):\n{examples}"
    return {"prompt": prompt, "kind": "code", "answer": None, "meta": {"tests": tests, "entry": name,
                                                                       "reference": src}}


# ------------------------------------------------------------------------------------------------ bug fixing

MODULES = {
    "inventory.py": (
        "def add_item(stock, name, qty):\n"
        "    \"\"\"A new stock dict with qty more units of name.\"\"\"\n"
        "    new = dict(stock)\n    new[name] = new.get(name, 0) + qty\n    return new\n\n\n"
        "def remove_item(stock, name, qty):\n"
        "    \"\"\"A new stock dict with qty fewer units of name; ValueError if there are not enough. An item that\n"
        "    reaches zero units is removed.\"\"\"\n"
        "    have = stock.get(name, 0)\n    if qty > have:\n        raise ValueError('not enough ' + name)\n"
        "    new = dict(stock)\n    if have == qty:\n        del new[name]\n    else:\n        new[name] = have - qty\n"
        "    return new\n\n\n"
        "def total_units(stock):\n    return sum(stock.values())\n\n\n"
        "def low_stock(stock, threshold):\n    \"\"\"Names with fewer than threshold units, alphabetically.\"\"\"\n"
        "    return sorted(name for name, qty in stock.items() if qty < threshold)\n\n\n"
        "def restock_plan(stock, target):\n    \"\"\"For each item below target, the units that bring it up to target.\"\"\"\n"
        "    return {name: target - qty for name, qty in stock.items() if qty < target}\n"),
    "calendar_math.py": (
        "def is_leap(year):\n    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)\n\n\n"
        "def days_in_month(year, month):\n    if month == 2:\n        return 29 if is_leap(year) else 28\n"
        "    return 30 if month in (4, 6, 9, 11) else 31\n\n\n"
        "def day_of_year(year, month, day):\n    return sum(days_in_month(year, m) for m in range(1, month)) + day\n\n\n"
        "def add_days(year, month, day, n):\n    \"\"\"The date n >= 0 days later, as (year, month, day).\"\"\"\n"
        "    while n > 0:\n        left = days_in_month(year, month) - day\n        if n <= left:\n"
        "            return (year, month, day + n)\n        n -= left + 1\n        day = 1\n        month += 1\n"
        "        if month > 12:\n            month, year = 1, year + 1\n    return (year, month, day)\n"),
    "text_stats.py": (
        "def words(text):\n    return [w.strip('.,;:!?').lower() for w in text.split() if w.strip('.,;:!?')]\n\n\n"
        "def longest_word(text):\n    \"\"\"The first of the longest words.\"\"\"\n    best = ''\n    for w in words(text):\n"
        "        if len(w) > len(best):\n            best = w\n    return best\n\n\n"
        "def frequencies(text):\n    \"\"\"(word, count) pairs, most frequent first, ties alphabetical.\"\"\"\n    counts = {}\n"
        "    for w in words(text):\n        counts[w] = counts.get(w, 0) + 1\n"
        "    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))\n\n\n"
        "def sentence_count(text):\n    count = 0\n    for i, ch in enumerate(text):\n"
        "        if ch in '.!?' and (i + 1 == len(text) or text[i + 1] == ' '):\n            count += 1\n    return count\n\n\n"
        "def title_case(text):\n    \"\"\"Capitalise every word except short joining words that are not first.\"\"\"\n"
        "    small = {'a', 'an', 'the', 'of', 'and', 'in', 'on'}\n    out = []\n    for i, w in enumerate(text.split()):\n"
        "        out.append(w if (i and w.lower() in small) else w[:1].upper() + w[1:])\n    return ' '.join(out)\n"),
    "matrix.py": (
        "def transpose(m):\n    return [list(row) for row in zip(*m)]\n\n\n"
        "def matmul(a, b):\n    return [[sum(a[i][k] * b[k][j] for k in range(len(b))) for j in range(len(b[0]))]\n"
        "            for i in range(len(a))]\n\n\n"
        "def identity(n):\n    return [[1 if i == j else 0 for j in range(n)] for i in range(n)]\n\n\n"
        "def trace(m):\n    return sum(m[i][i] for i in range(len(m)))\n\n\n"
        "def rotate_clockwise(m):\n    return [list(row) for row in zip(*m[::-1])]\n"),
}

_SWAP_CMP = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq}
_SWAP_BIN = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.FloorDiv, ast.Mod: ast.FloorDiv}


def _module_inputs(name: str, rng: random.Random) -> list[tuple[str, list]]:
    calls: list[tuple[str, list]] = []
    if name == "inventory.py":
        items = ["bolts", "nuts", "gears", "springs", "valves"]
        for _ in range(14):
            stock = {i: rng.randint(0, 12) for i in rng.sample(items, rng.randint(1, 5))}
            item = rng.choice(items)
            qty = rng.randint(1, 13)
            calls += [("add_item", [stock, item, qty]), ("remove_item", [stock, item, stock.get(item, qty)]),
                      ("remove_item", [stock, item, qty]), ("total_units", [stock]),
                      ("low_stock", [stock, rng.randint(1, 12)]), ("restock_plan", [stock, rng.randint(1, 12)])]
    elif name == "calendar_math.py":
        for year in (1900, 2000, 2023, 2024, 2100, rng.randint(1601, 2400), rng.randint(1601, 2400)):
            calls.append(("is_leap", [year]))
            for month in rng.sample(range(1, 13), 4) + [2]:
                calls.append(("days_in_month", [year, month]))
                calls.append(("day_of_year", [year, month, rng.randint(1, 28)]))
                calls.append(("add_days", [year, month, rng.randint(1, 28), rng.randint(0, 400)]))
    elif name == "text_stats.py":
        vocab = ["the", "river", "of", "time", "and", "an", "old", "lighthouse", "in", "storms", "a", "keeper",
                 "on", "quiet", "nights", "waits"]
        for _ in range(12):
            text = " ".join(rng.choice(vocab) for _ in range(rng.randint(1, 14)))
            text = text.replace(" ", rng.choice([". ", " ", " ", "! ", ", "]), rng.randint(0, 3))
            text = text + rng.choice(["", ".", "?", "!"])
            for fn in ("words", "longest_word", "frequencies", "sentence_count", "title_case"):
                calls.append((fn, [text]))
    else:
        for _ in range(10):
            n, k, p = rng.randint(1, 4), rng.randint(1, 4), rng.randint(1, 4)
            a = [[rng.randint(-5, 9) for _ in range(k)] for _ in range(n)]
            b = [[rng.randint(-5, 9) for _ in range(p)] for _ in range(k)]
            sq = [[rng.randint(-5, 9) for _ in range(n)] for _ in range(n)]
            calls += [("transpose", [a]), ("matmul", [a, b]), ("identity", [n]), ("trace", [sq]),
                      ("rotate_clockwise", [a])]
    return calls


def _mutants(source: str, rng: random.Random):
    tree = ast.parse(source)
    spots = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and type(node.ops[0]) in _SWAP_CMP:
            spots.append(("cmp", node))
        elif isinstance(node, ast.BinOp) and type(node.op) in _SWAP_BIN:
            spots.append(("bin", node))
        elif isinstance(node, ast.Constant) and type(node.value) is int:
            spots.append(("int", node))
        elif isinstance(node, ast.BoolOp):
            spots.append(("bool", node))
    rng.shuffle(spots)
    for kind, node in spots:
        original = None
        if kind == "cmp":
            original = node.ops[0]
            node.ops[0] = _SWAP_CMP[type(original)]()
        elif kind == "bin":
            original = node.op
            node.op = _SWAP_BIN[type(original)]()
        elif kind == "int":
            original = node.value
            node.value = original + rng.choice([-1, 1])
        else:
            original = node.op
            node.op = ast.Or() if isinstance(original, ast.And) else ast.And()
        yield ast.unparse(tree) + "\n", node.lineno
        if kind == "cmp":
            node.ops[0] = original
        elif kind == "bin":
            node.op = original
        elif kind == "int":
            node.value = original
        else:
            node.op = original


@family("bugfix", "finding and fixing a bug in an existing module")
def bugfix(rng, language="en"):
    while True:
        filename = rng.choice(sorted(MODULES))
        correct = ast.unparse(ast.parse(MODULES[filename])) + "\n"
        calls = _module_inputs(filename, rng)
        expected = _run_reference(correct, calls)
        for mutant, line in _mutants(correct, rng):
            try:
                got = _run_reference(mutant, calls)
            except Exception:  # noqa: BLE001,S112 - a mutant that does not even load is too easy; try another
                continue
            failing = [i for i, (e, g) in enumerate(zip(expected, got)) if e != g]
            if not failing or len(failing) > len(calls) * 0.6:
                continue
            i = rng.choice(failing)
            fn, args = calls[i]
            call = f"{fn}({', '.join(repr(a) for a in args)})"
            tests = [{"fn": f, "args": a, "expected": e} for (f, a), e in zip(calls, expected)]
            prompt = (f"A test fails in this module, `{filename}`:\n\n```python\n{mutant}```\n\nFailing test:\n"
                      f"    {call}\n    expected: {expected[i]!r}\n    got:      {got[i]!r}\n\nFind the bug and return the "
                      f"complete corrected `{filename}`. Hidden tests check every function in the module, so do not "
                      "change behaviour that is already right.")
            return {"prompt": prompt, "kind": "code", "answer": None,
                    "meta": {"tests": tests, "entry": None, "module": filename, "bug_line": line,
                             "failing": len(failing)}}
