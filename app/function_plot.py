"""Graphs of functions: "plot y = x^2 - 3x from -2 to 5", "draw the graph of sin x and cos x".

"Draw a graph of y = x^2" went to the image generator, which paints a curve of its own (2026-12-22). Here the function is worked out
at some 480 places with the calculator of app/tools/arithmetic.py (a fixed set of functions, never Python's eval) and drawn to scale.
The reply names where one curve crosses zero and where it turns.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence
from typing import Any

from app.charts import NotDrawn
from app.tools.arithmetic import work_out

TOOL_NAMES = ("plot_function",)
_PLACES = 480
_MOST = 4
_NAMES = "sqrt|sin|cos|tan|exp|ln|log10|log2|log|abs"
_POWERS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_NUMBER = r"[-−+]?\s*(?:\d+(?:\.\d+)?\s*\*?\s*(?:pi|π)|(?:pi|π)|\d+(?:\.\d+)?)(?:\s*/\s*\d+)?"
_RANGE = re.compile(rf"\s*,?\s*(?:(?:for|where|with|when)\s+)?(?:x\s+)?(?:(?:goes|is|runs|going|running|ranging|ranges)\s+)?(?:(?:from|between|over|on|in|for)\s+)?(?:x\s*(?:=|in|∈)\s*)?(?:from\s+|between\s+|[\[(]\s*)?(?P<start>{_NUMBER})\s*(?:to|and|until|\.\.+|–|,|<=?\s*x\s*<=?|≤\s*x\s*≤)\s*(?P<end>{_NUMBER})\s*[\])]?\s*$", re.I)
_BOUNDS = re.compile(rf"\s*,?\s*(?:(?:for|where|with|when)\s+)?(?P<start>{_NUMBER})\s*(?:<=?|≤)\s*x\s*(?:<=?|≤)\s*(?P<end>{_NUMBER})\s*$", re.I)
_RANGE_WORD = re.compile(r"(?i)\b(?:from|between|for|where|with|when|over|in|on)\b|[\[≤<]")
_LEAD = r"(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:(?:please|and|now|so)\s+)*(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?(?:i(?:['’]d\s+like|\s+want)\s+(?:you\s+)?to\s+(?:see\s+)?)?"
_THING = r"(?:(?:function|equation|curve|graph|plot|chart|line|parabola|hyperbola|formula)s?\s*(?:(?:of|for|with)\s+)?(?:(?:the|a)\s+)?(?:(?:function|equation|curve|line|parabola|formula)s?\s*(?:with\s+)?)?(?:the\s+equation\s+)?:?\s*)"
_ASKS = tuple(re.compile("^" + _LEAD + pattern + r"(?:\s*,?\s*please)?\s*[?.!]*$", re.I | re.S) for pattern in (
    rf"(?:plot|graph|sketch|draw|chart|show|visuali[sz]e|make|create|give)(?:\s+me)?(?:\s+(?:the|a|an))?\s+{_THING}?(?P<rest>.+?)",
    rf"what\s+does\s+(?:the\s+)?{_THING}?(?P<rest>.+?)\s+look\s+like",
    r"(?:the\s+)?(?:graph|plot|curve)\s+of\s+(?:the\s+)?(?:function\s+)?(?P<rest>.+?)",
))


def as_expression(said: str) -> str | None:
    """ "2x² − 3 sin x" -> "2*x**2-3*sin(x)": what the calculator can work out for a value of x; None when it is no function of x."""
    text = said.strip().strip("“”\"'`").replace("−", "-").replace("–", "-").replace("×", "*").replace("·", "*").replace("÷", "/").replace("π", " pi ")
    text = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda match: "^" + match[0].translate(_POWERS), text)
    text = re.sub(r"(?i)\bx\s+squared\b", "x^2", re.sub(r"(?i)\bx\s+cubed\b", "x^3", text))
    text = re.sub(r"√\s*\(", "sqrt(", text)
    text = re.sub(r"√\s*([\d.]*\s*x|\d+(?:\.\d+)?)", r"sqrt(\1)", text)
    text = re.sub(r"\|([^|]+)\|", r"abs(\1)", text).casefold()
    text = re.sub(rf"(?<![a-z])({_NAMES})\s*\^\s*(\d)\s*(\([^()]*\)|[\d.]*\s*x)", lambda match: f"({match[1]}({match[3].strip('()')}))^{match[2]}", text)   # sin^2 x
    text = re.sub(rf"(?<![a-z])({_NAMES})\s+(-?\s*[\d.]*\s*\*?\s*(?:pi\s*\*?\s*)?x(?:\s*\^\s*\d+)?|-?[\d.]+)", r"\1(\2)", text)                              # sin 2x
    if re.sub(rf"(?<![a-z])(?:{_NAMES}|pi|e|x)(?![a-z])|x(?={_NAMES})|(?<=\d)(?:pi|e|x)(?![a-z])", "", text).strip("0123456789+-*/^(). \t") or len(text) > 200:
        return None
    text = re.sub(r"(?<![a-z])log(?=\()", "log10", text)
    text = re.sub(r"(?<![a-z])ln(?=\()", "log", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(rf"(?<=[\d)])\s*(?=(?:{_NAMES}|pi|e|x)\b|\()", "*", text)                       # 2x, 3(x+1), (x+1)(x-1)
    text = re.sub(rf"(?<![a-z])(x|pi|e)\s*(?=\(|\d|(?:{_NAMES})\()", r"\1*", text)                # x(x-1), x sin(x)
    text = re.sub(r"(?<![a-z])(pi|e|x)\s+(?=(?:pi|e|x)\b)", r"\1*", text)
    text = re.sub(r"\b(log10|log2)\*", r"\1", text).replace("^", "**").replace(" ", "")
    if not re.search(r"(?<![a-z])x(?![a-z])", text) and not re.fullmatch(r"[-+*/().\d]+|.*(?:pi|e).*", text):
        return None
    return text or None


def readable(expression: str) -> str:
    """ "2*x**2-3*sin(x)" -> "2x² − 3sin(x)"."""
    text = re.sub(r"\blog\(", "ln(", expression)
    text = re.sub(r"\blog10\(", "log(", text)
    text = re.sub(r"\*\*(\d+)(?![\d.])", lambda match: "".join("⁰¹²³⁴⁵⁶⁷⁸⁹"[int(digit)] for digit in match[1]), text).replace("**", "^")
    text = re.sub(r"(?<=x)\*(?=[a-z])", " ", re.sub(r"(?<=[\d)])\*(?=[a-z(])|(?<=[x⁰¹²³⁴⁵⁶⁷⁸⁹])\*(?=\()", "", text)).replace("*", "·")
    text = re.sub(r"\babs\(([^()]+)\)", r"|\1|", text)
    text = re.sub(r"sqrt\(([\d.]*x?)\)", r"√\1", text).replace("sqrt(", "√(").replace("pi", "π")
    return re.sub(r"(?<=[^(·/^|\s-])\s*([-+])\s*", lambda match: f" {'−' if match[1] == '-' else '+'} ", text).replace("-", "−")


def _number(words: str) -> float:
    return float(work_out(re.sub(r"(?i)(?<=\d)\s*(?=pi)", "*", words.replace("−", "-").replace("π", "pi").replace(" ", "")).lstrip("+").casefold()))


def function_request(text: str) -> dict[str, Any] | None:
    """{"arguments": …} for plot_function, {"say": …} when a number is missing, or None when the sentence is about something else."""
    said = " ".join(str(text or "").split())
    if not 5 <= len(said) <= 300:
        return None
    for pattern in _ASKS:
        if not (match := pattern.match(said)):
            continue
        rest, limits = match["rest"].strip(), {}
        if bounds := next((found for index in range(1, len(rest)) if (found := _BOUNDS.match(rest[index:])) and rest[index - 1] in " ,;"), None):
            rest, limits = rest[:len(rest) - len(bounds[0])].rstrip(" ,;"), {"start": _number(bounds["start"]), "end": _number(bounds["end"])}
        for cut in _RANGE_WORD.finditer(rest):                         # "x^2 from -5 to 5": the shortest function that leaves a whole range
            if not limits and (found := _RANGE.match(rest[cut.start():])) and cut.start():
                try:
                    start, end = _number(found["start"]), _number(found["end"])
                except ValueError:
                    continue
                if start < end:
                    rest, limits = rest[:cut.start()].rstrip(" ,"), {"start": start, "end": end}
                    break
        parts = [re.sub(r"(?i)^(?:(?:the\s+)?(?:function|equation|curve|line)\s+)?(?:y\d?|[fgh]\s*\(\s*x\s*\))\s*=\s*", "", part.strip()) for part in re.split(r"(?i)\s*(?:,|;|\band\b|\bvs\.?|\bversus\b|&)\s*", rest) if part.strip()]
        named = bool(re.search(r"(?i)(?:^|\s)(?:y\d?|[fgh]\s*\(\s*x\s*\))\s*=", rest))
        expressions = [as_expression(part) for part in parts]
        if expressions and all(expressions) and len(expressions) <= _MOST:
            if not named and not all(re.search(r"x", str(item)) and str(item) != "x" for item in expressions):
                continue                                               # "plot 3, 5, 8" is a chart of figures, "draw x" is no function
            return {"arguments": {"functions": list(dict.fromkeys(part.replace("−", "-") for part in parts)), **limits}}
        if re.fullmatch(r"(?i)[\sxy\d+\-−*/^().²³]+=[\sxy\d+\-−*/^().²³]+", rest) and re.search(r"(?i)x", rest) and re.search(r"(?i)y", rest):
            return {"say": "I draw y as a function of x, so please solve the equation for y first. A circle is two halves, for example “plot sqrt(25 - x^2) and -sqrt(25 - x^2)”."}
        if named and len(parts) == 1 and re.fullmatch(r"(?i)[\sa-z\d+\-−*/^().²³]+", parts[0]) and re.search(r"(?i)x", parts[0]) and (unknown := sorted({letter for letter in re.sub(rf"(?i){_NAMES}|pi", "", parts[0]).casefold() if letter.isalpha() and letter not in "xe"})) and len(unknown) <= 4 and not re.search(r"(?i)[a-z]{4,}", re.sub(rf"(?i){_NAMES}", "", parts[0])):
            return {"say": f"I can draw that when {' and '.join(unknown)} {'are numbers' if len(unknown) > 1 else 'is a number'}. For example: “plot y = 2x + 1”."}
    return None


# ---------------------------------------------------------------------- working it out
def _value(expression: str, x: float) -> float | None:
    try:
        found = float(work_out(expression, {"x": x}))
    except (ValueError, OverflowError):
        return None                                                    # 1/0, the root of a negative number
    return found if math.isfinite(found) else None


def _zeros(points: Sequence[tuple[float, float | None]], at: Callable[[float], float | None], size: float) -> list[float]:
    """Where the curve is zero: a change of sign that is no jump, or a turning point that touches the axis."""
    found: list[float] = []
    for (left, one), (right, two) in zip(points, points[1:], strict=False):
        if one == 0:
            found.append(left)
        elif one is not None and two is not None and one * two < 0:
            low, high = left, right
            for _step in range(70):
                middle = (low + high) / 2
                value = at(middle)
                if value is None:
                    break
                if value == 0 or (value < 0) == (one < 0):
                    low = middle
                else:
                    high = middle
            if (value := at((low + high) / 2)) is not None and abs(value) <= max(1e-7 * size, 1e-9 * max(abs(one), abs(two))):
                found.append((low + high) / 2)
    found += [x for x, y in (points[0], points[-1]) if y is not None and abs(y) <= 1e-9 * size]      # sin(2π) comes out as −2·10^-16
    return _apart(found, points)


def _turns(points: Sequence[tuple[float, float | None]], at: Callable[[float], float | None]) -> list[tuple[str, float, float]]:
    """("lowest" | "highest", x, y) of each turning point inside the range."""
    found = []
    for (left, one), (_middle, two), (right, three) in zip(points, points[1:], points[2:], strict=False):
        if one is None or two is None or three is None or not ((two < one and two <= three) or (two > one and two >= three)):
            continue
        sign = 1 if two < one else -1
        low, high = left, right
        for _step in range(90):
            a, b = low + (high - low) / 3, high - (high - low) / 3
            first, second = at(a), at(b)
            if first is None or second is None:
                break
            low, high = (low, b) if sign * first < sign * second else (a, high)
        x = (low + high) / 2
        y = at(x)
        if y is not None and abs(y - two) <= 4 * max(abs(one - two), abs(three - two), 1e-12):      # not the edge of a jump
            found.append(("lowest" if sign > 0 else "highest", x, y))
    return found


def _apart(places: list[float], points: Sequence[tuple[float, float | None]]) -> list[float]:
    least = (points[-1][0] - points[0][0]) / 1e4 if points else 0
    kept: list[float] = []
    for place in sorted(places):
        if not kept or place - kept[-1] > least:
            kept.append(place)
    return kept


def _tidy(value: float) -> float:
    """1.9999999996 is 2: the last digits come from the search."""
    near = round(value, 6)
    return near if abs(value - near) < 2e-6 else value


def figure(value: float, angle: bool = False) -> str:
    """1.5 or −2.25; an angle that is a simple part of half a turn as "π/2" or "−3π/4"."""
    near = _tidy(value)
    if angle and abs(near) > 1e-6:
        for part in (1, 2, 3, 4, 6):
            if abs(times := near / math.pi * part) < 100 and abs(times - round(times)) < 1e-5 and round(times):
                return ("−" if times < 0 else "") + ("" if abs(round(times)) == 1 else str(abs(round(times)))) + "π" + ("" if part == 1 else f"/{part}")
    text = f"{near:,.4f}".rstrip("0").rstrip(".") if abs(near) < 1e4 and (abs(near) >= 1e-3 or near == 0) else f"{near:,.4g}"
    return ("0" if text in ("-0", "") else text).replace("-", "−")


def plot(functions: list[str], start: float | None = None, end: float | None = None) -> dict[str, Any]:
    """Draws one to four functions of x and says where a single one crosses zero and turns."""
    from app import charts

    expressions = [expression for said in functions or [] if (expression := as_expression(str(said)))]
    if len(expressions) != len(functions or []) or not expressions:
        raise NotDrawn("Give functions of x, for example x^2 - 3x or sin(x).")
    if len(expressions) > _MOST:
        raise NotDrawn(f"More than {_MOST} curves in one graph cannot be told apart.")
    chosen = start is not None and end is not None
    trig = any(re.search(r"sin|cos|tan", expression) for expression in expressions)
    low, high = (float(start), float(end)) if start is not None and end is not None else (-2 * math.pi, 2 * math.pi) if trig else (-10.0, 10.0)
    if not low < high or high - low > 1e9:
        raise NotDrawn("The range has to go from a smaller to a larger number.")
    curves = _curves(expressions, low, high)
    known = [x for points in curves for x, y in points if y is not None]
    if not known:
        raise NotDrawn(f"{readable(expressions[0])} has no value for x from {figure(low)} to {figure(high)}.")
    if not chosen and max(known) - min(known) < .75 * (high - low):    # a root or a logarithm: only where it is defined
        low, high = math.floor(min(known)), math.ceil(max(known))
        curves = _curves(expressions, low, high)
    names = [f"y = {readable(expression)}" for expression in expressions]
    value: dict[str, Any] = {"plotted": True, "functions": names, "start": low, "end": high, "radians": trig}
    marks: list[tuple[float, float]] = []
    if len(expressions) == 1:
        at = lambda x: _value(expressions[0], x)
        sizes = sorted(abs(y) for _x, y in curves[0] if y is not None)
        zeros = _zeros(curves[0], at, sizes[len(sizes) // 2] or 1.0)
        turns = _turns(curves[0], at)
        zeros = _apart([*zeros, *(x for _kind, x, y in turns if abs(y) <= 1e-9 * max(1.0, sizes[-1]))], curves[0])
        value.update({"zeros": [_tidy(x) for x in zeros[:12]], "zero_count": len(zeros), "turns": [{"kind": kind, "x": _tidy(x), "y": _tidy(y)} for kind, x, y in turns[:12]], "at_zero": at(0.0) if low <= 0 <= high else None})
        marks = [(x, 0.0) for x in zeros[:8]] + [(x, y) for _kind, x, y in turns[:8]]
    value["picture"] = str(charts.curve_chart(names[0] if len(names) == 1 else " and ".join(names) if len(names) == 2 else "Graphs of " + str(len(names)) + " functions", list(zip(names, curves, strict=True)), marks=marks, subtitle="x in radians" if trig else "", angles=trig))
    return value


def _curves(expressions: list[str], low: float, high: float) -> list[list[tuple[float, float | None]]]:
    places = [low + (high - low) * number / _PLACES for number in range(_PLACES + 1)]
    found = [[(x, _value(expression, x)) for x in places] for expression in expressions]
    for points in found:                                               # tan(π/2) comes out as 10^16: a pole, not a value
        for number in range(1, len(points) - 1):
            around, y = [abs(value) for value in (points[number - 1][1], points[number + 1][1]) if value is not None], points[number][1]
            if y is not None and around and abs(y) > 1e6 and abs(y) > 1e3 * max(around):
                points[number] = (points[number][0], None)
    return found


def report_lines(value: dict[str, Any]) -> str:
    if value.get("plotted") is not True:
        return ""
    names, angle = value["functions"], bool(value.get("radians"))
    lines = [f"{names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' and ' + names[-1]}, for x from {figure(value['start'], angle)} to {figure(value['end'], angle)}.", value["picture"]]
    if len(names) == 1:
        zeros, turns = value.get("zeros") or [], value.get("turns") or []
        several = lambda items, more: ", ".join(items) + f" and {more} more" if more > 0 else items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]
        lines.append(f"It is zero at x = {several([figure(x, angle) for x in zeros[:6]], value['zero_count'] - 6)}." if zeros else "It never reaches zero here.")
        for kind, word in (("highest", "High"), ("lowest", "Low")):
            if places := [f"({figure(turn['x'], angle)}, {figure(turn['y'])})" for turn in turns if turn["kind"] == kind]:
                lines.append(f"{word} point{'s' if len(places) > 1 else ''}: {several(places[:4], len(places) - 4)}.")
        if value.get("at_zero") is not None and not any(abs(x) < 1e-9 for x in zeros) and not any(abs(turn["x"]) < 1e-9 for turn in turns):
            lines.append(f"At x = 0 it is {figure(value['at_zero'])}.")
    if value.get("radians"):
        lines.append("x is an angle in radians: π (3.1416) is half a turn.")
    if any("log(" in name for name in names):
        lines.append("log is to base 10; write ln for the natural logarithm.")
    return "\n".join(lines)


def register_function_plot_tools(registry: Any) -> None:
    registry.register("plot_function", "Draw the graph of one to four functions of x to scale, for example [\"x^2 - 3x\"] or [\"sin(x)\", \"cos(x)\"], from start to end. Gives the picture, where a single function is zero, and its turning points. "
                      "Known: + - * / ^, sqrt, sin, cos, tan, exp, ln, log (base 10), abs, pi, e.",
                      {"type": "object", "properties": {"functions": {"type": "array", "items": {"type": "string", "maxLength": 200}, "minItems": 1, "maxItems": _MOST}, "start": {"type": "number"}, "end": {"type": "number"}}, "required": ["functions"], "additionalProperties": False},
                      "low", "filesystem_write_project", plot)
