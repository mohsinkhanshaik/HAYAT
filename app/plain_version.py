"""A function written twice: once as the answer, once the plainest way there is, and both tried on many inputs.

Two examples let a wrong function through. "Count the windows of 3 numbers whose sum can be divided by 5 and whose largest is at least 20" was answered with a
running total and a running maximum that never went down again; both examples came out right, and the reply said so (practice, 28 December 2026). A second
version that builds every window anew has no such trick to get wrong. HAYAT makes up inputs like those in the examples, runs both versions on them in the
calculation sandbox, and shows the brain the first ones where they differ. It works those out by hand and corrects its answer, or stands by it.

What the inputs look like is taken from the examples: the same kinds of value, no letters that do not occur in them, nothing below zero where nothing was.
"""
from __future__ import annotations

import ast
import random
import re
import textwrap
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.code_examples import _CHECKS, Example, _without_main

WRITE = ("Your code is checked against a second version of the same function. Write that one now, the plainest way there is: follow the description sentence by sentence, build every list, "
         "window or pair it speaks of anew, and use sum(), max(), sorted() or a simple loop on it. No running totals, no formula of your own, no shortcut; speed does not matter. The same name "
         "and arguments. One ```python block and nothing else.")
MINE = "MINE IS RIGHT"
DECIDE = ("A second, plain version of your function gives something else for some inputs, although both come out right on the examples:\n{shown}\nTake the first of these inputs and work it out by "
          "hand from the description, step by step, to see which version is right. If yours is wrong, write the whole reply once more, in the same form, with the corrected code; do not mention "
          "this check. If the plain version is wrong, or the description does not allow such an input, write only: " + MINE)
COUNT = 200


@dataclass
class Compared:
    """How two versions came out on the made-up inputs."""

    tried: int = 0
    different: int = 0
    shown: str = ""
    #: They could not be compared here, so nothing is known.
    unknown: str = ""


def _numbers(values: list[Any], kind: type) -> list[Any]:
    return [value for value in values if type(value) is kind]


def _like(dice: random.Random, values: list[Any], depth: int = 0) -> Any:
    """A value of the kind these ones are."""
    model = dice.choice(values)
    if isinstance(model, bool) or model is None:
        return dice.choice(values)
    if isinstance(model, int):
        seen = _numbers(values, int)
        low, high = min(seen), max(seen)
        low = low - 2 if low < 0 else max(0, low - 2)
        return dice.choice([dice.randint(low, high + 2), dice.randint(low, high + 2), model, min(max(low, 1), high + 2), low])
    if isinstance(model, float):
        seen = [float(value) for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]
        return round(dice.uniform(min(seen), max(seen) + 1), 2)
    if isinstance(model, str):
        texts = _numbers(values, str)
        letters = sorted({letter for text in texts for letter in text})
        return model if not letters or dice.random() < .1 else "".join(dice.choice(letters) for _ in range(dice.randint(0, max(map(len, texts)) + 2)))
    if isinstance(model, (list, tuple)) and depth < 4:
        alike = [value for value in values if type(value) is type(model)]
        inside, sizes = [item for value in alike for item in value], {len(value) for value in alike}
        if not inside:
            return model
        if isinstance(model, tuple) and len(sizes) == 1:                                      # (name, amount): each place has its own kind
            return tuple(_like(dice, [value[place] for value in alike], depth + 1) for place in range(len(model)))
        return type(model)(_like(dice, inside, depth + 1) for _ in range(dice.randint(0, max(sizes) + 2)))
    if isinstance(model, dict) and model and depth < 4:
        keys = [key for key in model if dice.random() < .8] or list(model)[:1]
        return {key: _like(dice, [value[key] for value in values if isinstance(value, dict) and key in value], depth + 1) for key in keys}
    return model


def calls_like(examples: list[Example], count: int = COUNT, seed: int = 7) -> tuple[str, list[str]]:
    """The function's name and the arguments of made-up calls, as source; ("", []) when the examples do not say what a call looks like."""
    dice, by_form = random.Random(seed), {}  # noqa: S311 -- test inputs, the same each time
    for example in examples:
        if example.raises:
            continue
        try:
            call = ast.parse(example.call, mode="eval").body
            given = [ast.literal_eval(value) for value in call.args], {word.arg: ast.literal_eval(word.value) for word in call.keywords}
        except (SyntaxError, ValueError, AttributeError, TypeError):
            continue
        if isinstance(call.func, ast.Name) and None not in given[1]:
            by_form.setdefault((call.func.id, len(given[0]), tuple(given[1])), []).append(given)
    if not by_form:
        return "", []
    (name, places, words), found = max(by_form.items(), key=lambda item: len(item[1]))
    if not places and not words:
        return "", []
    made: list[str] = []
    for _ in range(count * 3):
        values = [repr(_like(dice, [given[0][place] for given in found])) for place in range(places)]
        values += [f"{word}={_like(dice, [given[1][word] for given in found])!r}" for word in words]
        source = ", ".join(values)
        if source not in made and len(source) <= 400:
            made.append(source)
        if len(made) == count:
            break
    return name, made


_COMPARE = '''

{same}

def hayat_plain():
{plain}
    return {name}

hayat_other, hayat_different = hayat_plain(), []
for hayat_text, hayat_call in [
{calls}
]:
    hayat_both = []
    for hayat_function in ({name}, hayat_other):
        try:
            hayat_both.append(("gives", hayat_call(hayat_function)))
        except Exception as hayat_error:
            hayat_both.append(("raises", type(hayat_error).__name__))
    hayat_one, hayat_two = hayat_both
    if hayat_one[0] == hayat_two[0] and (hayat_one[0] == "raises" or hayat_same(hayat_one[1], hayat_two[1])):
        continue
    hayat_different.append((hayat_text, hayat_one, hayat_two))
hayat_different.sort(key=lambda hayat_item: len(hayat_item[0]))
print("HAYAT-DIFFERENT", len(hayat_different))
for hayat_text, hayat_one, hayat_two in hayat_different[:3]:
    print("HAYAT-AT", "{name}(" + hayat_text + ")", hayat_one[0], repr(hayat_one[1])[:120] + ", the plain version", hayat_two[0], repr(hayat_two[1])[:120])
'''


def compare(code: str, plain: str, examples: list[Example], runner: Callable[..., str] | None = None) -> Compared:
    """Run both versions on made-up inputs. The shortest inputs that tell them apart are shown."""
    if runner is None:
        from app.compute_sandbox import run_snippet as runner
    name, calls = calls_like(examples)
    if not calls:
        return Compared(unknown="the examples do not say what other inputs look like")
    try:
        ours, other = _without_main(code), _without_main(plain)
    except (SyntaxError, ValueError, RecursionError):
        return Compared(unknown="one of them does not parse")
    if any(re.search(r"(?m)^from __future__", source) for source in (ours, other)):
        return Compared(unknown="a __future__ import stands at the beginning only")
    same = _CHECKS.split("for hayat_number", 1)[0].strip()
    printed = runner(ours + _COMPARE.format(same=same, plain=textwrap.indent(other, "    "), name=name, calls=",\n".join(f"    ({text!r}, lambda hayat_f: hayat_f({text}))" for text in calls)), timeout=12.0)
    found = re.search(r"(?m)^HAYAT-DIFFERENT (\d+)$", printed)
    if found is None:
        return Compared(unknown=(printed.strip().splitlines() or ["nothing was printed"])[-1][:200])
    return Compared(len(calls), int(found[1]), "\n".join(f"- {line}" for line in re.findall(r"(?m)^HAYAT-AT (.*)$", printed)))


def worth_it(code: str) -> bool:
    """Whether there is something in a function to get wrong: a loop, a condition, an own way of adding up."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return False
    return sum(isinstance(node, (ast.For, ast.While, ast.If, ast.AugAssign, ast.comprehension, ast.IfExp)) for node in ast.walk(tree)) >= 2
