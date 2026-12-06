"""Reading programs and inducing hidden rules: outputs come from running the program or the rule itself, and every
induction puzzle is checked against all rules up to the same depth so that exactly one prediction fits."""
from __future__ import annotations

import contextlib
import io
import itertools

from app.evaluation.championship.core import family

# ------------------------------------------------------------------------------------------------ program tracing

WORDS = ("lantern", "meadow", "quarrel", "orbital", "saffron", "timber", "voyager", "umbrella", "harvest", "pinnacle",
         "glacier", "monsoon", "eclipse", "fjord", "zephyr", "obsidian", "labyrinth", "cascade")


def _program(rng) -> str:
    kind = rng.randrange(6)
    if kind == 0:
        a, d = rng.randint(3, 7), rng.randint(2, 5)
        b, c, e, s, n = rng.randrange(a), rng.randint(2, 5), rng.randint(3, 20), rng.randint(0, 9), rng.randint(14, 30)
        return (f"def f(n):\n    total = {s}\n    for i in range(1, n + 1):\n        if i % {a} == {b}:\n"
                f"            total += i * {c}\n        elif i % {d} == 0:\n            total -= {e}\n        else:\n"
                f"            total ^= i\n    return total\n\nprint(f({n}))\n")
    if kind == 1:
        xs = [rng.randint(1, 30) for _ in range(rng.randint(7, 10))]
        return (f"xs = {xs}\nout = []\nfor i, x in enumerate(xs):\n    if x % 2 == 0:\n        out.insert(0, x // 2)\n"
                "    elif i % 3 == 0:\n        out.append(x * 3 - i)\n    else:\n        out = out[1:] + [x]\n"
                "print(sum(out) * len(out) + out[0])\n")
    if kind == 2:
        n, k, cap = rng.randint(7, 60), rng.choice([3, 5]), rng.randint(12, 25)
        return (f"n, steps, peak = {n}, 0, 0\nwhile n != 1 and steps < {cap}:\n    n = n // 2 if n % 2 == 0 else {k} * n + 1\n"
                "    steps += 1\n    peak = max(peak, n)\nprint(steps, peak)\n")
    if kind == 3:
        word, k = rng.choice(WORDS), rng.randint(2, 4)
        return (f"s = \"{word}\"\nr = \"\"\nfor i, ch in enumerate(s):\n    if ch in \"aeiou\":\n        r = ch.upper() + r\n"
                f"    elif i % {k} == 0:\n        r += ch * 2\n    else:\n        r = r[:len(r) // 2] + ch + r[len(r) // 2:]\n"
                "print(r)\n")
    if kind == 4:
        p, q, r, a, b = rng.choice([3, 4, 5]), rng.choice([1, 2]), rng.randint(1, 4), rng.randint(4, 7), rng.randint(4, 7)
        return (f"def g(n, m):\n    if n <= 0 or m <= 0:\n        return n + m + 1\n    if (n + m) % {p} == 0:\n"
                f"        return g(n - 1, m) + g(n, m - 2)\n    return g(n - {q}, m - 1) + {r}\n\nprint(g({a}, {b}))\n")
    text = " ".join(rng.sample(WORDS, rng.randint(6, 9)))
    k = rng.randint(5, 7)
    return (f"words = \"{text}\".split()\ncounts = {{}}\nfor w in words:\n    key = w[0] if len(w) > {k} else w[-1]\n"
            "    counts[key] = counts.get(key, 0) + len(w)\nbest = max(sorted(counts), key=lambda c: counts[c])\n"
            "print(best, counts[best])\n")


def run_own_program(source: str) -> str:
    """Run one of the generator's own programs (never a model's) and return what it prints."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        exec(compile(source, "<trace>", "exec"), {"__builtins__": {"range": range, "print": print, "enumerate": enumerate,  # noqa: S102
                                                                   "sum": sum, "len": len, "max": max, "sorted": sorted}})
    return out.getvalue().strip()


@family("tracing", "executing code mentally")
def tracing(rng, language="en"):
    while True:
        source = _program(rng)
        try:
            output = run_own_program(source)
        except RecursionError:
            continue
        if not output or len(output) > 40:
            continue
        prompt = f"What exactly does this Python program print?\n\n```python\n{source}```"
        return {"prompt": prompt, "kind": "exact", "answer": output, "accept": (output.replace(" ", ", "),),
                "meta": {"program": source.count("\n")}}


# ------------------------------------------------------------------------------------------------ rule induction

def _ops() -> dict:
    ops = {
        "reverse": lambda xs: xs[::-1],
        "sort ascending": lambda xs: sorted(xs),
        "sort descending": lambda xs: sorted(xs, reverse=True),
        "rotate left 1": lambda xs: xs[1:] + xs[:1],
        "rotate left 2": lambda xs: xs[2:] + xs[:2],
        "rotate right 1": lambda xs: xs[-1:] + xs[:-1],
        "swap neighbours": lambda xs: [x for i in range(0, len(xs) - 1, 2) for x in (xs[i + 1], xs[i])] +
                                     (xs[-1:] if len(xs) % 2 else []),
        "running sum mod 10": lambda xs: [sum(xs[: i + 1]) % 10 for i in range(len(xs))],
        "running max": lambda xs: [max(xs[: i + 1]) for i in range(len(xs))],
        "drop duplicates": lambda xs: [x for i, x in enumerate(xs) if x not in xs[:i]],
        "drop first": lambda xs: xs[1:],
        "drop last": lambda xs: xs[:-1],
        "evens first": lambda xs: [x for x in xs if x % 2 == 0] + [x for x in xs if x % 2],
        "count of each": lambda xs: [xs.count(x) for x in xs],
        "neighbour differences": lambda xs: [abs(xs[i + 1] - xs[i]) for i in range(len(xs) - 1)],
        "interleave halves": lambda xs: [x for pair in itertools.zip_longest(xs[: (len(xs) + 1) // 2],
                                                                             xs[(len(xs) + 1) // 2:])
                                         for x in pair if x is not None],
    }
    for k in range(1, 10):
        ops[f"add {k} mod 10"] = lambda xs, k=k: [(x + k) % 10 for x in xs]
    for k in (3, 7, 9):
        ops[f"times {k} mod 10"] = lambda xs, k=k: [(x * k) % 10 for x in xs]
    return ops


OPS = _ops()


def _apply_rule(rule: tuple, xs: list) -> list | None:
    for name in rule:
        if not xs:
            return None
        xs = OPS[name](xs)
    return xs


def _all_rules(depth: int):
    names = sorted(OPS)
    for d in range(1, depth + 1):
        yield from itertools.product(names, repeat=d)


@family("induction", "inducing a hidden rule from examples")
def induction(rng, language="en"):
    names = sorted(OPS)
    while True:
        depth = rng.choice([2, 2, 3])
        rule = tuple(rng.choice(names) for _ in range(depth))
        inputs = [[rng.randrange(10) for _ in range(rng.randint(5, 8))] for _ in range(5)]
        outputs = [_apply_rule(rule, xs) for xs in inputs]
        if any(not o for o in outputs) or sum(o == xs for o, xs in zip(outputs, inputs)) > 0:
            continue
        shown, query = list(zip(inputs[:4], outputs[:4])), inputs[4]
        answer = outputs[4]
        predictions = set()
        for other in _all_rules(depth):
            if all(_apply_rule(other, xs) == out for xs, out in shown):
                predictions.add(tuple(_apply_rule(other, query) or ()))
                if len(predictions) > 1:
                    break
        if predictions != {tuple(answer)}:
            continue
        lines = "\n".join(f"{xs} -> {out}" for xs, out in shown)
        prompt = ("Each input list below is turned into its output list by the same hidden rule. The rule is a short "
                  "sequence of simple list operations (such as reordering, dropping, counting or digit arithmetic that "
                  f"wraps around modulo 10). Output lists can be shorter or longer than their inputs.\n\n{lines}\n\n"
                  f"What is the output for {query}? Give the whole output list in square brackets, like [4, 0, 7].")
        return {"prompt": prompt, "kind": "list", "answer": answer, "meta": {"depth": depth, "rule": list(rule)}}
