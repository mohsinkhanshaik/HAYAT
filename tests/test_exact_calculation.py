"""The calculation tool (app/tools/arithmetic.py): exact figures, and what a program or a person would write."""
from __future__ import annotations

import pytest

from app.safety.permissions import PermissionManager
from app.tools.arithmetic import evaluate, register_arithmetic_tools
from app.tools.registry import ToolRegistry


@pytest.fixture
def run(tmp_path):
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    register_arithmetic_tools(registry)
    return registry.get("calculate").handler


@pytest.mark.parametrize("expression, text", [
    ("0.1 + 0.2", "0.3"), ("1.005 * 100", "100.5"), ("0.1 * 3", "0.3"), ("4.35 * 100", "435"), ("1 / 8", "0.125"), ("-0.05 - 0.01", "-0.06"),
    ("1 / 3", "0.3333333333333333"), ("2 / 3 * 3", "2"), ("sqrt(2.25)", "1.5"), ("sqrt(2) * sqrt(2)", "2.0000000000000004"),
    ("10 % 0.1", "0"), ("7 // 0.5", "14"), ("2 ** 100", "1267650600228229401496703205376"), ("2 ** -2", "0.25"),
])
def test_figures_are_exact(run, expression, text):
    assert run(expression)["text"] == text


def test_what_a_program_writes_is_taken_as_it_is(run):
    # The field exam's cart (2026-12-21): int() was refused, round() put in its place, and the total one cent off.
    subtotal = "(3*2359 + 2*808 + 3*452)"
    discount = f"int({subtotal} * 5 / 100 + 0.5)"
    assert run(discount)["text"] == "502"
    assert run(f"int(({subtotal} - {discount}) * (1 + 0.08) + 0.5)")["text"] == "10311"
    assert run("int(-2.7)")["text"] == "-2" and run("math.floor(-2.7)")["text"] == "-3" and run("math.sqrt(16)")["text"] == "4"
    assert run("sum([1, 2, 3]) / 3")["text"] == "2" and run("mean([81, 71, 61, 61, 57, 49])", 1)["text"] == "63.3"
    assert run("median(49, 57, 61, 61, 71, 81)")["text"] == "61" and run("comb(52, 5)")["text"] == "2598960"
    assert run("round(2.5)")["text"] == "2" and run("pow(2, 10)")["text"] == "1024" and run("log(8, 2)")["text"] == "3"


def test_what_a_person_writes_is_understood(run):
    assert run("15% of 240")["text"] == "36" and run("200 * 5%")["text"] == "10" and run("17 % 5")["text"] == "2"
    assert run("$1,234.50 × 3")["text"] == "3703.5" and run("1,000,000 / 4")["text"] == "250000" and run("6 ÷ 4")["text"] == "1.5"
    # Between two numbers the comma is no thousands mark: this was the largest of 88,920 and 75.
    assert run("max(88,920,75)")["text"] == "920" and run("(1,500 + 500) / 2")["text"] == "1000"


def test_money_is_rounded_the_way_money_is(run):
    assert run("2.675", 2)["text"] == "2.68" and run("0.125", 2)["text"] == "0.13" and run("-0.125", 2)["text"] == "-0.13"
    assert run("1.005", 2) == {"expression": "1.005", "value": 1.01, "text": "1.01", "message": "1.005 = 1.01"}
    assert run("10 / 4", 0)["text"] == "3" and run("12", 2)["text"] == "12.00"


@pytest.mark.parametrize("hostile", [
    "__import__('os')", "open('x')", "(1).__class__", "math.__dict__", "os.system(1)", "9**9**9", "factorial(3000)", "comb(5000, 2)",
    "[1, 2]", "lambda: 1", "x + 1", "1 if 1 else 2", "'a' * 3", "True + 1", "2 ** 0.5j", "", "5 +", "1; 2", "(-8) ** 0.5",
])
def test_nothing_else_is_worked_out(hostile):
    with pytest.raises(ValueError):
        evaluate(hostile)


def test_dividing_by_zero_and_giants_are_said_plainly():
    with pytest.raises(ValueError, match="divides by zero"):
        evaluate("5 / (2 - 2)")
    with pytest.raises(ValueError, match="too large|within 1e100"):
        evaluate("((9**1000)**50)**50")
    with pytest.raises(ValueError, match="within 1e100"):
        evaluate("10**101")
    assert evaluate("factorial(52) / factorial(50)") == 2652


@pytest.mark.parametrize("expression, value", [
    ("sum(range(5, 111, 5))", 1265), ("sum(n * n for n in range(1, 11))", 385), ("sum(n for n in range(1, 101) if n % 7 == 0)", 735), ("sum([1.1, 2.2])", 3.3),
    ("max(2 * n - 1 for n in [3, 9, 2])", 17), ("mean(range(1, 10))", 5)])
def test_a_row_of_numbers_may_be_given_as_a_range(expression, value):
    """"sum(range(5, 111, 5))" was refused, and the brain wrote the twenty-two numbers out by hand (sealed exam, 28 December 2026)."""
    assert evaluate(expression) == value


@pytest.mark.parametrize("expression", ["sum(range(10 ** 9))", "sum(x for x in y)", "range(3)", "sum(range(1, 5, 0))", "sum(range(0.5, 3))", "sum(n for n in range(3) if n)", "sum(open(n) for n in range(3))"])
def test_a_range_stays_arithmetic(expression):
    with pytest.raises(ValueError):
        evaluate(expression)
