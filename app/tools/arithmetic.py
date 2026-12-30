"""Exact arithmetic for plans: totals, averages, conversions and percentages worked out, not guessed (2026-11-21).

The benchmark's first workflow asked for the total stock value of three rows (10 x 1.50 + 4 x 3.25 + 2 x 7.80 =
43.60); the plan wrote 46.90 into total.txt, worked out in the model's head. Plans now have a tool that evaluates an
arithmetic expression from its syntax tree: numbers, + - * / // % ** and a fixed set of named functions (max, min,
round, sum, abs, sqrt, ...). It is never Python's eval and never runs a program. The scores workflow needed max():
without it the plan improvised "(81 + 92) / 2 * (92 - 75) / (92 - 75)" for the highest score.

The figures are kept as exact fractions (2026-12-21): 0.1 + 0.2 is 0.3 and 1.005 * 100 is 100.5, where binary fractions
gave 0.30000000000000004 and 100.49999999999999. int() is taken too: a plan that read "int(value + 0.5)" in a program
and wrote exactly that was refused, put round(value + 0.5) in its place and was one cent off (field exam).
"""
from __future__ import annotations

import ast
import math
import re
from collections.abc import Callable
from fractions import Fraction
from typing import Any

Number = int | float | Fraction


def _root(value: Number) -> Number:
    """The square root, exact where there is one (sqrt(2.25) is 1.5)."""
    if value >= 0 and not isinstance(value, float):
        whole = Fraction(value)
        top, bottom = math.isqrt(whole.numerator), math.isqrt(whole.denominator)
        if top * top == whole.numerator and bottom * bottom == whole.denominator:
            return Fraction(top, bottom)
    return math.sqrt(value)


def _rounded(value: Number, places: Number = 0) -> Number:
    if not float(places).is_integer():
        raise ValueError("round takes a number and a whole number of places.")
    return round(value, int(places)) if places else round(value)


def _middle(*values: Number) -> Number:
    ordered = sorted(values)
    half = len(ordered) // 2
    return ordered[half] if len(ordered) % 2 else (ordered[half - 1] + ordered[half]) / Fraction(2)


def _counted(count: Callable[..., int]) -> Callable[..., int]:
    def run(*values: Number) -> int:
        if any(value != int(value) or not 0 <= value <= 2000 for value in values):
            raise ValueError("Counting takes whole numbers from 0 to 2000.")
        return count(*(int(value) for value in values))
    return run


#: Each function with how many numbers it takes (None: any number of them).
_FUNCTIONS: dict[str, tuple[Callable[..., Number], tuple[int, ...] | None]] = {
    "sqrt": (_root, (1,)), "log": (lambda value, base=math.e: math.log(value, base), (1, 2)), "log10": (math.log10, (1,)),
    "log2": (math.log2, (1,)), "exp": (math.exp, (1,)), "sin": (math.sin, (1,)), "cos": (math.cos, (1,)), "tan": (math.tan, (1,)),
    "floor": (math.floor, (1,)), "ceil": (math.ceil, (1,)), "int": (math.trunc, (1,)), "trunc": (math.trunc, (1,)),
    "float": (lambda value: value, (1,)), "abs": (abs, (1,)), "round": (_rounded, (1, 2)), "max": (max, None), "min": (min, None),
    "sum": (lambda *values: sum(values), None), "mean": (lambda *values: sum(values) / Fraction(len(values)), None),
    "median": (_middle, None), "pow": (lambda a, b: _power(a, b), (2,)), "factorial": (_counted(math.factorial), (1,)),
    "comb": (_counted(math.comb), (2,)), "perm": (_counted(math.perm), (1, 2)),
}
_CONSTANTS = {"pi": math.pi, "e": math.e, "tau": math.tau}
#: Nothing larger is of use on the way to a result that has to stay within 1e100.
_BITS = 200_000


#: How many numbers a range may give.
_ITEMS = 100_000
_COMPARED = {ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b, ast.Lt: lambda a, b: a < b, ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b}


def _several(node: ast.AST, visit: Callable[..., Number], names: dict[str, float]) -> list[Number] | None:
    """The numbers of a list, of range(5, 111, 5), or of "n * n for n in range(1, 11) if n % 2 == 0"; None for a single value.

    "sum(range(5, 111, 5))", the plain way to say it, was refused, and the brain wrote the twenty-two numbers out by hand (sealed exam, 28 December 2026)."""
    if isinstance(node, (ast.List, ast.Tuple)):
        return [visit(item, names) for item in node.elts]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "range" and not node.keywords and 1 <= len(node.args) <= 3:
        ends = [visit(item, names) for item in node.args]
        if any(end != int(end) for end in ends) or len(ends) == 3 and not ends[2]:
            raise ValueError("range takes whole numbers, and a step other than 0.")
        numbers = range(*map(int, ends))
        if len(numbers) > _ITEMS:
            raise ValueError(f"That range has more than {_ITEMS:,} numbers.")
        return list(numbers)
    if isinstance(node, (ast.GeneratorExp, ast.ListComp)) and len(node.generators) == 1 and isinstance(node.generators[0].target, ast.Name):
        part = node.generators[0]
        items = _several(part.iter, visit, names)
        if items is None:
            return None

        def holds(test: ast.AST, inside: dict[str, float]) -> bool:
            if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and type(test.ops[0]) in _COMPARED):
                raise ValueError("Only one comparison can stand after if, for example n % 2 == 0.")
            return _COMPARED[type(test.ops[0])](visit(test.left, inside), visit(test.comparators[0], inside))

        found = []
        for item in items:
            inside = {**names, part.target.id: item}
            if all(holds(test, inside) for test in part.ifs):
                found.append(visit(node.elt, inside))
        return found
    return None


def _power(a: Number, b: Number) -> Number:
    if abs(b) > 1000 or (abs(a) > 1e6 and b > 50):
        raise ValueError("That power is too large.")
    return a ** b


_OPERATIONS: dict[type[ast.operator], Callable[[Number, Number], Number]] = {
    ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / (Fraction(b) if isinstance(b, int) else b), ast.FloorDiv: lambda a, b: a // b,
    ast.Mod: lambda a, b: a % b, ast.Pow: _power,
}


def work_out(expression: str, names: dict[str, float] | None = None) -> Number:
    """The value of an arithmetic expression. ``names``: letters with a value, the x of a function (app/function_plot.py)."""
    if not isinstance(expression, str) or not 1 <= len(expression) <= 500:
        raise ValueError("Give an expression of 1 to 500 characters.")
    try:
        root = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"{expression.strip()[:80]!r} is not an arithmetic expression.") from exc
    if len(list(ast.walk(root))) > 300:
        raise ValueError("The expression is too long to work out.")

    def visit(node: ast.AST, names: dict[str, float] | None = names) -> Number:
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return node.value
        if isinstance(node, ast.Constant) and type(node.value) is float and math.isfinite(node.value):
            return Fraction(repr(node.value))              # as it is written: 0.1 is a tenth
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "math":
            node = ast.Name(node.attr)                     # math.pi
        if isinstance(node, ast.Name) and names and node.id in names:
            return names[node.id]
        if isinstance(node, ast.Name) and node.id in _CONSTANTS:
            return _CONSTANTS[node.id]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = visit(node.operand, names)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPERATIONS:
            value = _OPERATIONS[type(node.op)](visit(node.left, names), visit(node.right, names))
            if isinstance(value, complex):
                raise ValueError("The result must be a real number.")
            if not isinstance(value, float) and Fraction(value).numerator.bit_length() > _BITS:
                raise ValueError("That number is too large.")
            return value
        if isinstance(node, ast.Call) and not node.keywords and 1 <= len(node.args) <= 200:
            named = node.func
            if isinstance(named, ast.Attribute) and isinstance(named.value, ast.Name) and named.value.id in {"math", "statistics"}:
                named = ast.Name(named.attr)               # math.sqrt(2), as a program writes it
            if isinstance(named, ast.Name) and named.id in _FUNCTIONS:
                run, takes = _FUNCTIONS[named.id]
                values = _several(node.args[0], visit, dict(names or {})) if len(node.args) == 1 else None
                if values is None:
                    values = [visit(argument, names) for argument in node.args]
                if not values or takes is not None and len(values) not in takes:
                    raise ValueError(f"{named.id} takes {' or '.join(map(str, takes or ('at least one',)))} number"
                                     f"{'s' if takes and max(takes) > 1 else ''}.")
                return run(*values)
        raise ValueError("Only numbers, + - * / // % **, parentheses, range(...) inside a function and " + ", ".join(sorted(_FUNCTIONS))
                         + " can be worked out.")

    try:
        result = visit(root.body)
    except ZeroDivisionError as exc:
        raise ValueError("That divides by zero.") from exc
    if isinstance(result, complex) or abs(result) > 1e100 or not math.isfinite(result):
        raise ValueError("The result must be a finite number within 1e100.")
    return result


def _plain(value: Number) -> int | float:
    return int(value) if value == int(value) else float(value)


def evaluate(expression: str) -> int | float:
    """The value of an arithmetic expression, or ValueError for anything that is not one."""
    return _plain(work_out(expression))


def _as_text(value: Number) -> str:
    """The value in full where its decimals end, and to the last sure digit where they do not."""
    if value == int(value):
        return str(int(value))
    if isinstance(value, Fraction):
        rest, places = value.denominator, 0
        while rest % 10 == 0 or rest % 5 == 0 or rest % 2 == 0:
            rest = rest // 10 if rest % 10 == 0 else rest // 5 if rest % 5 == 0 else rest // 2
            places += 1
        if rest == 1 and places <= 20:
            digits = f"{abs(value.numerator) * 10 ** places // value.denominator:0{places + 1}d}"
            return ("-" if value < 0 else "") + f"{digits[:-places]}.{digits[-places:]}".rstrip("0")
    return repr(float(value))


def _to_places(value: Number, places: int) -> Fraction:
    """Rounded the way money is: a half goes up (away from nought)."""
    scaled = abs(Fraction(value)) * 10 ** places
    whole = math.floor(scaled + Fraction(1, 2))
    return Fraction(-whole if value < 0 else whole, 10 ** places)


def _readable(expression: str) -> str:
    """The expression as a program would write it: "1,234.50 × 3", "15% of 240", "20 ^ 2"."""
    text = str(expression or "").replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**")
    text = re.sub(r"(?i)(\d+(?:\.\d+)?)\s*%\s*of\b", r"(\1/100)*", text)
    text = re.sub(r"(\d+(?:\.\d+)?)\s*%(?=\s*(?:$|[)*,/]))", r"(\1/100)", text)
    text = re.sub(r"[$€£₹](?=\s*\d)", "", text)
    kept, inside = [], []                                  # in max(88,920) the comma is between two numbers, not in one
    for index, char in enumerate(text):
        if char in "([":
            inside.append(char == "[" or bool(re.search(r"[A-Za-z0-9_]\s*$", text[:index])))
        elif char in ")]" and inside:
            inside.pop()
        if char == "," and not any(inside) and re.match(r"\d{3}(?!\d)", text[index + 1:]) and index and text[index - 1].isdigit():
            continue
        kept.append(char)
    return "".join(kept)


def _one(expression: str, decimals: int | None) -> dict[str, Any]:
    value = work_out(_readable(expression))
    if decimals is not None:
        value = _to_places(value, decimals)
        sign, whole = ("-" if value < 0 else ""), abs(value.numerator) * 10 ** decimals // value.denominator
        digits = f"{whole:0{decimals + 1}d}"
        text = sign + (f"{digits[:-decimals]}.{digits[-decimals:]}" if decimals else digits)
    else:
        text = _as_text(value)
    return {"expression": expression, "value": _plain(value), "text": text}


def register_arithmetic_tools(registry: Any) -> None:
    def calculate(expression: str = "", decimals: int | None = None, expressions: list[str] | None = None) -> dict[str, Any]:
        # A list in one step: converting three temperatures took three planning rounds, and the plan ran out of
        # them before it wrote the file (benchmark, 2026-11-21).
        if expressions:
            results = [_one(item, decimals) for item in expressions[:50]]
            return {"results": results, "message": "\n".join(f"{row['expression']} = {row['text']}" for row in results)}
        if not expression:
            raise ValueError("Give an expression, or a list of them in expressions.")
        result = _one(expression, decimals)
        return {**result, "message": f"{expression} = {result['text']}"}

    registry.register(
        "calculate",
        "Work out an arithmetic expression exactly: numbers, + - * / // % ** and parentheses, and max, min, sum, mean, "
        "median, round, int, abs, sqrt, log, floor, ceil, factorial, comb (e.g. max(88, 92, 75), (88 + 92 + 75) / 3 or sum(range(5, 111, 5))). Use it for any total, "
        "average, highest, lowest, conversion or percentage instead of working it out yourself. Several at once: pass "
        "them as a list in expressions (e.g. one per row of a table). Optional decimals rounds every result, e.g. 2 "
        "for money. Runs no code.",
        {"type": "object", "properties": {"expression": {"type": "string", "maxLength": 500},
                                          "expressions": {"type": "array", "items": {"type": "string", "maxLength": 500},
                                                          "minItems": 1, "maxItems": 50},
                                          "decimals": {"type": "integer", "minimum": 0, "maximum": 12}},
         "required": [], "additionalProperties": False},
        "low", "system_read", calculate,
    )
