"""Graphs of functions drawn to scale (app/function_plot.py)."""
from __future__ import annotations

import math
from pathlib import Path

import pytest

from app import charts
from app.function_plot import as_expression, figure, function_request, plot, readable, report_lines
from app.intent.router import IntentRouter
from app.session import SessionState
from app.tools.arithmetic import work_out


@pytest.fixture(autouse=True)
def _own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(charts, "ROOT", tmp_path / "charts")


@pytest.mark.parametrize(("text", "arguments"), [
    ("draw a graph of y = x^2", {"functions": ["x^2"]}),
    ("Plot y = x^2 - 3x from -2 to 5", {"functions": ["x^2 - 3x"], "start": -2.0, "end": 5.0}),
    ("plot sin(x) from 0 to 2pi", {"functions": ["sin(x)"], "start": 0.0, "end": 2 * math.pi}),
    ("plot sin x and cos x", {"functions": ["sin x", "cos x"]}),
    ("graph f(x) = 1/x", {"functions": ["1/x"]}),
    ("what does y = e^x look like?", {"functions": ["e^x"]}),
    ("draw the function 2x + 1 for -3 <= x <= 3", {"functions": ["2x + 1"], "start": -3.0, "end": 3.0}),
    ("Plot the parabola y = 2x² − 3", {"functions": ["2x² - 3"]}),
])
def test_what_is_asked(text, arguments):
    found = function_request(text)
    assert found and found["arguments"].keys() == arguments.keys() and found["arguments"]["functions"] == arguments["functions"]
    assert all(found["arguments"][end] == pytest.approx(arguments[end]) for end in ("start", "end") if end in arguments)


@pytest.mark.parametrize("text", ["plot 3, 5, 8, 13, 21", "draw a house", "draw x", "plot the gold price", "make a plot for my novel", "draw a chart of the population of Europe", "graph theory", "show me a picture of a cat", "what does a fox look like?"])
def test_other_requests_are_left_alone(text):
    assert function_request(text) is None


def test_what_is_missing_is_said():
    assert "solve the equation for y first" in function_request("plot x^2 + y^2 = 25")["say"] and "can draw that when a and b are numbers" in function_request("plot y = ax + b")["say"]


@pytest.mark.parametrize(("said", "expression", "read"), [
    ("2x² − 3 sin x", "2*x**2-3*sin(x)", "2x² − 3sin(x)"), ("√(x+1)", "sqrt(x+1)", "√(x + 1)"), ("|x|", "abs(x)", "|x|"), ("ln(x)", "log(x)", "ln(x)"), ("log(x)", "log10(x)", "log(x)"), ("(x+1)(x-1)", "(x+1)*(x-1)", "(x + 1)(x − 1)"),
])
def test_how_people_write_functions(said, expression, read):
    assert as_expression(said) == expression and readable(expression) == read


@pytest.mark.parametrize("said", ["__import__('os')", "x.__class__", "open(x)", "x if x else 1", "lambda x: x", "print(x)"])
def test_only_mathematics_is_worked_out(said):
    assert as_expression(said) is None
    with pytest.raises(ValueError):
        work_out(said, {"x": 1.0})


def test_zeros_and_turning_points():
    value = plot(["x^2 - 3x"], -2, 5)
    said = report_lines(value)
    assert "y = x² − 3x" in said and "0 and 3" in said and "1.5" in said and "−2.25" in said and Path(said.splitlines()[1]).is_file()
    waves = report_lines(plot(["sin(x)"], 0, 2 * math.pi))
    assert "0, π and 2π" in waves


def test_poles_are_no_zeros_and_no_peaks():
    said = report_lines(plot(["1/x"], -5, 5))
    assert "zero" not in said.casefold() or "never" in said.casefold() or "nowhere" in said.casefold(), said
    assert Path(plot(["tan(x)"], -4, 4)["picture"]).is_file()


def test_no_value_anywhere():
    with pytest.raises(ValueError):
        plot(["sqrt(x)"], -5, -1)
    with pytest.raises(ValueError):
        plot(["x"], 5, 5)


def test_figures():
    assert figure(math.pi, angle=True) == "π" and figure(3 * math.pi / 2, angle=True) == "3π/2" and figure(-2.25) == "−2.25" and figure(0.5) == "0.5"


def test_the_router():
    route = lambda text: IntentRouter(None).route(text, SessionState())
    assert route("draw a graph of y = x^2").entities["plain_steps"] == [("plot_function", {"functions": ["x^2"]})]
    assert "a and b are numbers" in route("plot y = ax + b").response


def test_in_the_chat():
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        said = runtime.assistant.handle("Plot y = x^2 - 3x from -2 to 5").response.display_text
        assert "y = x² − 3x" in said and Path(said.splitlines()[1]).is_file()
    finally:
        runtime.close()
