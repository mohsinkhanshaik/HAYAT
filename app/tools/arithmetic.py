"""Exact arithmetic for plans: totals, averages, conversions and percentages worked out, not guessed (2026-11-21).

The benchmark's first workflow asked for the total stock value of three rows (10 x 1.50 + 4 x 3.25 + 2 x 7.80 =
43.60); the plan wrote 46.90 into total.txt, worked out in the model's head. Plans now have a tool that evaluates an
arithmetic expression from its syntax tree: numbers, + - * / // % ** and a fixed set of named functions (max, min,
round, sum, abs, sqrt, ...). It is never Python's eval and never runs a program. The scores workflow needed max():
without it the plan improvised "(81 + 92) / 2 * (92 - 75) / (92 - 75)" for the highest score.
"""
from __future__ import annotations

import ast
import math
import re
from typing import Any

_FUNCTIONS: dict[str, Any] = {
    "sqrt": math.sqrt, "log": math.log, "log10": math.log10, "exp": math.exp, "sin": math.sin, "cos": math.cos,
    "tan": math.tan, "floor": math.floor, "ceil": math.ceil, "abs": abs, "round": round, "max": max, "min": min,
    "sum": lambda *values: sum(values),
}
_OPERATORS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)


def evaluate(expression: str) -> int | float:
    """The value of an arithmetic expression, or ValueError for anything that is not one."""
    if not isinstance(expression, str) or not 1 <= len(expression) <= 500:
        raise ValueError("Give an expression of 1 to 500 characters.")
    root = ast.parse(expression, mode="eval")
    if len(list(ast.walk(root))) > 300:
        raise ValueError("The expression is too long to work out.")

    def visit(node: ast.AST) -> int | float:
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.Name) and node.id in {"pi", "e"}:
            return getattr(math, node.id)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = visit(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp) and isinstance(node.op, _OPERATORS):
            a, b = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Pow) and (abs(b) > 1000 or (abs(a) > 1e6 and b > 50)):
                raise ValueError("That power is too large.")
            operations = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b,
                          ast.Div: lambda: a / b, ast.FloorDiv: lambda: a // b, ast.Mod: lambda: a % b,
                          ast.Pow: lambda: a ** b}
            return operations[type(node.op)]()
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS
                and not node.keywords and 1 <= len(node.args) <= 200):
            values = [visit(argument) for argument in node.args]
            if node.func.id == "round" and (len(values) > 2 or (len(values) == 2 and not float(values[1]).is_integer())):
                raise ValueError("round takes a number and a whole number of places.")
            if node.func.id == "round" and len(values) == 2:
                values[1] = int(values[1])
            if node.func.id not in {"max", "min", "sum", "round"} and len(values) != 1:
                raise ValueError(f"{node.func.id} takes one number.")
            return _FUNCTIONS[node.func.id](*values)
        raise ValueError("Only numbers, + - * / // % **, parentheses and " + ", ".join(sorted(_FUNCTIONS))
                         + " can be worked out.")

    result = visit(root.body)
    if isinstance(result, complex) or not math.isfinite(result) or abs(result) > 1e100:
        raise ValueError("The result must be a finite number within 1e100.")
    return result


def _one(expression: str, decimals: int | None) -> dict[str, Any]:
    # "1,234.50 * 3": thousands separators go; a comma between arguments stays.
    plain = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", expression)
    value = evaluate(plain.replace("×", "*").replace("÷", "/").replace("^", "**"))
    rounded = round(value, decimals) if decimals is not None else value
    text = (f"{rounded:.{decimals}f}" if decimals is not None else
            (str(int(rounded)) if float(rounded).is_integer() else repr(float(rounded))))
    return {"expression": expression, "value": rounded, "text": text}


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
        "Work out an arithmetic expression exactly: numbers, + - * / // % ** and parentheses, and max, min, sum, "
        "round, abs, sqrt, log, floor, ceil (e.g. max(88, 92, 75) or (88 + 92 + 75) / 3). Use it for any total, "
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
