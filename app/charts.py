"""Charts drawn as pictures for the chat: a line over time, bars, parts of a whole.

"Show me the bitcoin chart" was answered with a sentence, and figures of the owner's own could not be drawn at all (2026-12-22). The chat
shows a picture whose path stands in a reply, so a chart is a PNG in data/artifacts/charts, drawn in the colours of the window's
appearance. The colours of several lines or parts and their order were checked for colour-blind readers on the surface of all eight
appearances (worst neighbours: difference 10 under deuteranopia, 21 for normal sight). Every line and part is named beside it, so colour
never stands alone; four of the eight colours are pale on white and need that.
"""
from __future__ import annotations

import csv
import math
import re
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from app.config import PROJECT_ROOT

TOOL_NAMES = ("draw_chart",)
ROOT = PROJECT_ROOT / "data" / "artifacts" / "charts"
KEEP = 80                                            # pictures kept in the folder, the newest
WIDTH, HEIGHT = 760, 380                             # in the chat's own measure; the picture has twice as many pixels
_TIMES = 4                                           # drawn this much larger, then made smaller: smooth edges
_SAVED = 2
MOST_LINES, MOST_PARTS, MOST_BARS = 4, 7, 16
_DARK = ("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263")
_LIGHT = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647")
_look = {"surface": "#1A221F", "text": "#F7F8F2", "muted": "#ADB6A5", "line": "#DDBB68"}


class NotDrawn(ValueError):
    """Why there is no chart, in a sentence for the owner."""

    for_owner = True


def use(palette: Any) -> None:
    """Take the surface, the inks and the main colour of the window's appearance."""
    for name, token in (("surface", "PANEL"), ("text", "WHITE"), ("muted", "MUTED"), ("line", "GOLD")):
        value = getattr(palette, token, None)
        if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            _look[name] = value


def _rgb(colour: str) -> tuple[int, int, int]:
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)


def _mix(one: str, other: str, share: float) -> tuple[int, int, int]:
    return tuple(round(a + (b - a) * share) for a, b in zip(_rgb(one), _rgb(other), strict=True))  # type: ignore[return-value]


def _colours() -> tuple[str, ...]:
    red, green, blue = _rgb(_look["surface"])
    return _LIGHT if .2126 * red + .7152 * green + .0722 * blue > 127 else _DARK


def _font(size: float, strong: bool = False) -> Any:
    from PIL import ImageFont

    for name in ("seguisb.ttf" if strong else "segoeui.ttf", "DejaVuSans-Bold.ttf" if strong else "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, round(size * _TIMES))
        except OSError:
            continue
    return ImageFont.load_default(round(size * _TIMES))


# ---------------------------------------------------------------------- numbers and times
def ticks(low: float, high: float, wanted: int = 4) -> list[float]:
    """Round numbers that cover ``low`` to ``high``: 0, 1,000, 2,000."""
    if not math.isfinite(low) or not math.isfinite(high):
        raise NotDrawn("A chart needs finite numbers.")
    span = (high - low) or abs(high) or 1.0
    step = 10 ** math.floor(math.log10(span / wanted))
    step = next(step * times for times in (1, 2, 2.5, 5, 10, 20) if span / (step * times) <= wanted + .5)
    first = math.floor(low / step + 1e-9)
    found = [round(first * step, 12)]
    while found[-1] < high - step * 1e-9:
        found.append(round((first + len(found)) * step, 12))
    return found


def _decimals(step: float) -> int:
    """How many decimals tell the steps of an axis apart: none for 5, one for 2.5, two for 0.25."""
    least = max(0, -math.floor(math.log10(step) + 1e-9))
    return min(8, next((digits for digits in (least, least + 1) if abs(round(step, digits) - step) <= 1e-9 * step), least + 1))


def short(value: float, step: float = 0.0) -> str:
    """1,284 / 12.9K / 4.2M; with a ``step``, as many decimals as the axis needs."""
    size = abs(value)
    for least, mark in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e4, "K")):
        if size >= least:
            unit = 1e3 if mark == "K" else least
            return f"{value / unit:,.{_decimals(step / unit) if step else 1}f}".removesuffix(".0") + mark
    if step:
        return f"{value:,.{_decimals(step)}f}"
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}" if size >= 1 else f"{value:.4g}"


_SIGN = {"$": "$", "usd": "$", "€": "€", "eur": "€", "£": "£", "gbp": "£", "₹": "₹", "inr": "₹", "¥": "¥", "jpy": "¥"}


def exact(value: float, unit: str = "") -> str:
    """The figure beside a bar or a part: "$45.50", "4.2%", "$2.13M"."""
    if abs(value) >= 1e6:
        mark = short(value)[-1]
        size = {"T": 1e12, "B": 1e9, "M": 1e6}[mark]
        return with_unit(f"{value / size:,.{2 if abs(value) < 10 * size else 1}f}".rstrip("0").rstrip(".") + mark, unit)
    if abs(value) >= 1e4 and unit.casefold() not in _SIGN:                # 839,847 t: a gram more or less can't be seen in a bar
        return with_unit(f"{value:,.0f}", unit)
    said = f"{value:,.2f}"
    return with_unit(said.removesuffix(".00") if unit.casefold() in _SIGN else said.rstrip("0").rstrip("."), unit)


def with_unit(text: str, unit: str) -> str:
    """"$12.9K", "12 %", "30 kg"."""
    if sign := _SIGN.get(unit.casefold()):
        return ("-" + sign + text[1:]) if text.startswith("-") else sign + text
    return f"{text}%" if unit == "%" else f"{text} {unit}".strip()


def _moment(when: Any) -> datetime | None:
    """The moment on this computer's clock; None for a plain label."""
    if isinstance(when, datetime):
        return _here(when)
    if isinstance(when, date):
        return _here(datetime(when.year, when.month, when.day))
    if isinstance(when, (int, float)) and not isinstance(when, bool) and when > 1e8:
        return datetime.fromtimestamp(when, UTC).astimezone()
    if isinstance(when, str) and re.match(r"\d{4}-\d\d-\d\d", when):
        try:
            found = datetime.fromisoformat(when.replace("Z", "+00:00"))
        except ValueError:
            return None
        return _here(found)
    return None


def _here(when: datetime) -> datetime:
    """In this computer's time zone. Windows can't work that out for days before 1970; there today's offset is near enough for a chart."""
    try:
        return when.astimezone()
    except OSError:
        zone = datetime.now().astimezone().tzinfo
        return when.astimezone(zone) if when.tzinfo else when.replace(tzinfo=zone)


def _since_1970(seconds: float) -> datetime:
    return _here(datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=seconds))


def time_ticks(first: datetime, last: datetime) -> list[tuple[datetime, str]]:
    """Four to seven moments worth naming between two others, each with its label."""
    days = (last - first).total_seconds() / 86400
    if days <= 2.2:
        hours = next(step for step in (1, 2, 3, 4, 6, 12) if days * 24 / step <= 7) if days * 24 > 2 else 1
        start = first.replace(minute=0, second=0, microsecond=0)
        start = start - timedelta(hours=start.hour % hours)
        found = [start + timedelta(hours=hours * index) for index in range(int(days * 24 / hours) + 3)]
        return [(moment, f"{moment:%H:%M}") for moment in found if first <= moment <= last]
    if days <= 100:
        step = next(size for size in (1, 2, 3, 7, 14, 21) if days / size <= 7)
        start = first.replace(hour=0, minute=0, second=0, microsecond=0)
        found = [start + timedelta(days=step * index) for index in range(int(days / step) + 3)]
        return [(moment, f"{moment.day} {moment:%b}") for moment in found if first <= moment <= last]
    months = next(size for size in (1, 2, 3, 6, 12, 24, 60, 120, 240) if days / 30.4 / size <= 7)
    year, month, found = first.year, first.month, []
    while (moment := _here(datetime(year, month, 1))) <= last:
        if moment >= first and (months < 12 or month == 1) and (month - 1) % min(months, 12) == 0 and (months < 12 or year % (months // 12) == 0):
            found.append((moment, f"{moment:%Y}" if months >= 12 or month == 1 else f"{moment:%b}"))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return found


# ---------------------------------------------------------------------- the picture
class _Sheet:
    """A drawing surface in the chat's measure; everything is drawn four times larger and made smaller at the end."""

    def __init__(self, width: float, height: float) -> None:
        from PIL import Image, ImageDraw

        self.width, self.height = width, height
        self.picture = Image.new("RGB", (round(width * _TIMES), round(height * _TIMES)), _look["surface"])
        self.draw = ImageDraw.Draw(self.picture)
        self.grid = _mix(_look["surface"], _look["muted"], .2)

    def text(self, x: float, y: float, words: str, size: float = 11.5, *, strong: bool = False, ink: str = "muted", anchor: str = "ls", clear: Any = None) -> None:
        """``clear``: the colour behind the words, laid around the letters where a grid line would run through them."""
        self.draw.text((x * _TIMES, y * _TIMES), words, font=_font(size, strong), fill=_look[ink], anchor=anchor, **({"stroke_width": 3 * _TIMES, "stroke_fill": clear} if clear else {}))

    def length(self, words: str, size: float = 11.5, strong: bool = False) -> float:
        return self.draw.textlength(words, font=_font(size, strong)) / _TIMES

    def fitted(self, words: str, room: float, size: float = 11.5, strong: bool = False) -> str:
        """The words, cut with … where they do not fit."""
        if self.length(words, size, strong) <= room:
            return words
        while words and self.length(words + "…", size, strong) > room:
            words = words[:-1]
        return words.rstrip() + "…"

    def line(self, points: Sequence[tuple[float, float]], colour: Any, width: float = 1.0) -> None:
        self.draw.line([(x * _TIMES, y * _TIMES) for x, y in points], fill=colour, width=max(1, round(width * _TIMES)), joint="curve")
        if width >= 2:                                                # round ends and joins
            radius = width / 2
            for x, y in (points[0], points[-1]):
                self.dot(x, y, radius, colour)

    def dot(self, x: float, y: float, radius: float, colour: Any) -> None:
        self.draw.ellipse([(x - radius) * _TIMES, (y - radius) * _TIMES, (x + radius) * _TIMES, (y + radius) * _TIMES], fill=colour)

    def wash(self, points: Sequence[tuple[float, float]], floor: float, colour: str, *, fades: bool = False) -> None:
        """The area under a line, a tenth of its colour. It fades out towards an axis that does not start at zero: the area is no amount there."""
        shape = [(round(x * _TIMES), round(y * _TIMES)) for x, y in [(points[0][0], floor), *points, (points[-1][0], floor)]]
        if not fades:
            self.draw.polygon(shape, fill=_mix(_look["surface"], colour, .1))
            return
        from PIL import Image, ImageChops, ImageDraw

        top, bottom = min(y for _x, y in shape), max(y for _x, y in shape)
        mask = Image.new("L", self.picture.size, 0)
        ImageDraw.Draw(mask).polygon(shape, fill=255)
        slope = Image.new("L", (1, max(1, bottom - top)))
        slope.putdata([round(255 * .13 * (1 - row / max(1, bottom - top))) for row in range(max(1, bottom - top))])
        strength = Image.new("L", self.picture.size, 0)
        strength.paste(slope.resize((self.picture.width, max(1, bottom - top))), (0, top))
        self.picture.paste(Image.new("RGB", self.picture.size, colour), (0, 0), ImageChops.multiply(mask, strength))

    def bar(self, left: float, top: float, right: float, bottom: float, colour: str, end: str) -> None:
        """A bar with a rounded end where the value is and a square one at the baseline."""
        corners = {"right": (False, True, True, False), "left": (True, False, False, True), "top": (True, True, False, False), "bottom": (False, False, True, True)}[end]
        box = [round(left * _TIMES), round(top * _TIMES), round(right * _TIMES) - 1, round(bottom * _TIMES) - 1]
        if box[2] < box[0] or box[3] < box[1]:
            return
        radius = min(4 * _TIMES, (box[2] - box[0]) // 2, (box[3] - box[1]) // 2)
        self.draw.rounded_rectangle(box, radius=max(0, radius), fill=colour, corners=corners)

    def heading(self, title: str, subtitle: str, figure: str = "", change: str = "") -> float:
        """Title and what is measured; the newest figure at the right. Gives the height used."""
        room = self.width - 32
        if figure:
            wide = self.length(figure, 19, True)
            self.text(self.width - 16, 33, figure, 19, strong=True, ink="text", anchor="rs")
            if change:
                self.text(self.width - 16, 51, change, 12, anchor="rs")
                wide = max(wide, self.length(change, 12))
            room -= wide + 16
        self.text(16, 30, self.fitted(title, room, 15.5, True), 15.5, strong=True, ink="text")
        if subtitle:
            self.text(16, 48, self.fitted(subtitle, room, 12), 12)
        return 62 if subtitle or change else 46

    def save(self, title: str) -> Path:
        from PIL import Image

        folder = Path(ROOT)
        folder.mkdir(parents=True, exist_ok=True)
        name = re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-")[:48] or "chart"
        path = folder / f"{name}-{datetime.now():%Y%m%d-%H%M%S-%f}.png"
        size = (round(self.width * _SAVED), round(self.height * _SAVED))
        self.picture.resize(size, Image.Resampling.LANCZOS).save(path, optimize=True)
        for old in sorted(folder.glob("*.png"), key=lambda one: one.stat().st_mtime, reverse=True)[KEEP:]:
            old.unlink(missing_ok=True)
        return path


def _apart(places: list[float], least: float) -> list[float]:
    """The same heights, moved as little as possible so that no two are closer than ``least``."""
    order, moved = sorted(range(len(places)), key=places.__getitem__), list(places)
    for _round in range(60):
        close = [(one, other) for one, other in zip(order, order[1:], strict=False) if moved[other] - moved[one] < least - .01]
        if not close:
            break
        for one, other in close:
            push = (least - moved[other] + moved[one]) / 2
            moved[one], moved[other] = moved[one] - push, moved[other] + push
    return moved


def moved(values: Sequence[float], unit: str = "") -> str:
    """How far the last figure is from the first: in per cent; in the unit itself for degrees, shares and figures below zero, where a per cent says nothing; as a multiple from tenfold on."""
    first, last = values[0], values[-1]
    mark = "▲" if last > first else "▼" if last < first else ""
    if unit == "%" or unit.startswith("°") or min(values) < 0 or not first:
        apart = f"{abs(last - first):,.2f}".rstrip("0").rstrip(".") if abs(last - first) < 1e4 else short(abs(last - first))
        return f"{mark} {f'{apart} points' if unit == '%' else with_unit(apart, unit)}".strip()
    if last / first >= 11:
        return f"{mark} {last / first:,.0f}-fold"
    return f"{mark} {abs(last - first) / first * 100:.1f}%".strip()


def line_chart(title: str, series: Sequence[tuple[str, Sequence[tuple[Any, float]]]], *, subtitle: str = "", unit: str = "", source: str = "", headline: bool | str = True) -> Path:
    """One to four lines over the same time or the same steps. ``series``: [(name, [(moment or label, value), …])].

    One line has its newest figure and its change at the top right; ``headline`` gives that figure in other words, or leaves both out.
    """
    lines = [(name, [(when, float(value)) for when, value in points if value is not None and math.isfinite(float(value))]) for name, points in series]
    lines = [(name, points) for name, points in lines if len(points) >= 2]
    if not lines:
        raise NotDrawn("A line needs at least two figures.")
    if len(lines) > MOST_LINES:
        raise NotDrawn(f"More than {MOST_LINES} lines in one chart cannot be told apart. Choose {MOST_LINES} of them.")
    timed = all(_moment(when) is not None for _name, points in lines for when, _value in points)
    if timed:
        placed = [[(_moment(when).timestamp(), value) for when, value in points] for _name, points in lines]  # type: ignore[union-attr]
        first, last = min(points[0][0] for points in placed), max(points[-1][0] for points in placed)
        marks = [(moment.timestamp(), words) for moment, words in time_ticks(_since_1970(first), _since_1970(last))]
    else:
        labels = list(dict.fromkeys(str(when) for _name, points in lines for when, _value in points))
        placed = [[(float(labels.index(str(when))), value) for when, value in points] for _name, points in lines]
        first, last = 0.0, float(len(labels) - 1)
        every = math.ceil(len(labels) / 8)
        marks = [(float(index), label) for index, label in enumerate(labels) if index % every == 0]
    sheet = _Sheet(WIDTH, HEIGHT)
    single = len(lines) == 1
    ends = [points[-1][1] for points in placed]
    change = moved([value for _x, value in placed[0]], unit) if single and headline else ""
    newest = short(ends[0]) if abs(ends[0]) >= 1e6 or abs(ends[0]) < 1 else f"{ends[0]:,.0f}" if float(ends[0]).is_integer() else f"{ends[0]:,.2f}"
    top = sheet.heading(title, subtitle, headline if isinstance(headline, str) else with_unit(newest, unit) if single and headline else "", change)
    everything = [value for points in placed for _x, value in points]
    low, high = min(everything), max(everything)
    if low > 0 and low < (high - low) * .6:                            # near enough to zero: show the whole height
        low = 0.0
    steps = ticks(low, high)
    step = steps[1] - steps[0] if len(steps) > 1 else 1.0
    # Room under the lowest point for its label, so the label does not cover it.
    if single and steps[0] != 0 and len(placed[0]) >= 5 and placed[0][0][1] != low != ends[0] and (low - steps[0]) / ((steps[-1] - steps[0]) or 1) * (HEIGHT - 44 - top) < 24:
        steps = [round(steps[0] - step, 12), *steps]
    names = [with_unit(short(value, step), unit) for value in steps]
    left = 16 + max(sheet.length(name) for name in names) + 8
    colours = [_look["line"]] if single else list(_colours()[:len(lines)])
    end_names = [] if single else [sheet.fitted(name, 130, 12) for name, _points in lines]
    right = WIDTH - 20 - (max(sheet.length(name, 12) for name in end_names) + 12 if end_names else 0)
    bottom = HEIGHT - (44 if source else 28)
    height = bottom - top - 6
    x_at = lambda x: left + (x - first) / ((last - first) or 1) * (right - left)
    y_at = lambda value: bottom - (value - steps[0]) / ((steps[-1] - steps[0]) or 1) * height
    for value, name in zip(steps, names, strict=True):
        sheet.line([(left, y_at(value)), (right, y_at(value))], sheet.grid, 1)
        sheet.text(left - 8, y_at(value), name, anchor="rm")
    free = -1e9
    for x, words in marks:
        wide = sheet.length(words)
        at = min(max(x_at(x), left + wide / 2), right - wide / 2 + 14)
        if at - wide / 2 >= free + 10:
            sheet.text(at, bottom + 16, words, anchor="ms")
            free = at + wide / 2
    shapes = [[(x_at(x), y_at(value)) for x, value in points] for points in placed]
    if single:
        sheet.wash(shapes[0], bottom, colours[0], fades=steps[0] != 0)
    for shape, colour in zip(shapes, colours, strict=True):
        sheet.line(shape, colour, 2)
    if single and len(placed[0]) >= 5:                                 # the highest and the lowest point, where they are not the ends
        for value, place, words in ((max(ends + [v for _x, v in placed[0]]), -9, "high"), (min(v for _x, v in placed[0]), 17, "low")):
            index = next(number for number, (_x, found) in enumerate(placed[0]) if found == value)
            x, y = shapes[0][index]
            said = f"{words} {with_unit(short(value, step / 10) if abs(value) < 1e4 or abs(value) >= 1e6 else f'{value:,.0f}', unit)}"
            half = sheet.length(said) / 2
            if index not in (0, len(placed[0]) - 1):
                sheet.dot(x, y, 4.5, _look["surface"])
                sheet.dot(x, y, 3, colours[0])
                sheet.text(min(max(x, left + half), right - half), min(max(y + place, top + 10), bottom - 5), said, anchor="ms", clear=_look["surface"] if words == "high" or steps[0] != 0 else _mix(_look["surface"], colours[0], .1))
    heights = _apart([shape[-1][1] for shape in shapes], 15)
    for shape, colour, name, y in zip(shapes, colours, end_names or [""], heights, strict=True):
        sheet.dot(*shape[-1], 6, _look["surface"])
        sheet.dot(*shape[-1], 4, colour)
        if name:
            if abs(y - shape[-1][1]) > 5:
                sheet.line([(shape[-1][0] + 6, shape[-1][1]), (right + 10, y)], sheet.grid, 1)
            sheet.text(right + 12, y, name, 12, ink="text", anchor="lm")
    if source:
        sheet.text(16, HEIGHT - 12, sheet.fitted(source, WIDTH - 32, 10.5), 10.5)
    return sheet.save(title)


def curve_chart(title: str, curves: Sequence[tuple[str, Sequence[tuple[float, float | None]]]], *, marks: Sequence[tuple[float, float]] = (), subtitle: str = "", angles: bool = False) -> Path:
    """Functions over a scale of numbers: grid and figures on both axes, the axes through zero stronger, gaps where there is no value.

    A curve that runs away (1/x, tan x) is cut at the height that shows the rest of it. ``angles``: the scale of x in parts of π.
    """
    from app.function_plot import figure
    known = [(x, y) for _name, points in curves for x, y in points if y is not None]
    if len(known) < 2:
        raise NotDrawn("A curve needs at least two places with a value.")
    first, last = min(points[0][0] for _name, points in curves), max(points[-1][0] for _name, points in curves)
    heights = sorted(y for _x, y in known)
    sizes = sorted(abs(y) for y in heights)
    low, high = heights[0], heights[-1]
    if sizes[-1] > 4 * sizes[int(.95 * (len(sizes) - 1))] > 0:
        limit = 1.6 * sizes[int(.9 * (len(sizes) - 1))]
        low, high = max(low, -limit), min(high, limit)
    if low == high:
        low, high = low - 1, high + 1
    across, up = [tick for tick in ticks(first, last, 7) if first <= tick <= last], ticks(low, high, 5)
    if angles and last - first >= math.pi / 2:
        step = next((math.pi * part for part in (.25, .5, 1, 2, 5, 10, 20, 50) if (last - first) / (math.pi * part) <= 9), 0.0)
        across = [step * number for number in range(math.ceil(first / step - 1e-9), math.floor(last / step + 1e-9) + 1)] if step else across
    low, high = min(low, up[0]), max(high, up[-1])
    sheet = _Sheet(WIDTH, HEIGHT)
    top = sheet.heading(title, subtitle)
    colours = [_look["line"]] if len(curves) == 1 else list(_colours()[:len(curves)])
    if len(curves) > 1:                                                # each curve named beside its colour
        at = 16.0
        for (name, _points), colour in zip(curves, colours, strict=True):
            sheet.line([(at, top + 2), (at + 16, top + 2)], colour, 3)
            words = sheet.fitted(name, WIDTH / len(curves) - 44, 12)
            sheet.text(at + 23, top + 2, words, 12, ink="text", anchor="lm")
            at += 23 + sheet.length(words, 12) + 22
        top += 18
    names = [short(value, up[1] - up[0]) for value in up]
    left, right, bottom = 16 + max(sheet.length(name) for name in names) + 8, WIDTH - 20, HEIGHT - 28
    x_at = lambda x: left + (x - first) / (last - first) * (right - left)
    y_at = lambda y: bottom - (y - low) / (high - low) * (bottom - top - 6)
    axis = _mix(_look["surface"], _look["muted"], .6)
    for value, name in zip(up, names, strict=True):
        sheet.line([(left, y_at(value)), (right, y_at(value))], axis if value == 0 else sheet.grid, 1)
        sheet.text(left - 8, y_at(value), name, anchor="rm")
    for value in across:
        sheet.line([(x_at(value), top + 6), (x_at(value), bottom)], axis if value == 0 else sheet.grid, 1)
        sheet.text(min(x_at(value), right - 4), bottom + 16, figure(value, True) if angles else short(value, across[1] - across[0] if len(across) > 1 else 0), anchor="ms")
    for (_name, points), colour in zip(curves, colours, strict=True):
        for piece in _pieces(points, low, high):
            sheet.line([(x_at(x), y_at(y)) for x, y in piece], colour, 2)
    for x, y in marks:
        if low <= y <= high:
            sheet.dot(x_at(x), y_at(y), 5, _look["surface"])
            sheet.dot(x_at(x), y_at(y), 3.5, colours[0])
    return sheet.save(title)


def _pieces(points: Sequence[tuple[float, float | None]], low: float, high: float) -> list[list[tuple[float, float]]]:
    """The parts of a curve between two heights, broken where it has no value and where it jumps from one side to the other."""
    found: list[list[tuple[float, float]]] = []
    now: list[tuple[float, float]] = []

    def cut(one: tuple[float, float], two: tuple[float, float]) -> tuple[float, float]:
        edge = high if max(one[1], two[1]) > high else low
        return one[0] + (two[0] - one[0]) * (edge - one[1]) / (two[1] - one[1]), edge

    before: tuple[float, float] | None = None
    for x, y in points:
        inside = y is not None and low <= y <= high
        here = (x, y) if y is not None else None
        if inside and here is not None:
            if before is not None and not low <= before[1] <= high:
                now = [cut(before, here)]                              # it comes back into the picture
            now.append(here)
        else:
            if now and here is not None:
                now.append(cut(now[-1], here))
            if len(now) > 1:
                found.append(now)
            now = []
        before = here
    return [*found, now] if len(now) > 1 else found


_TIME_LABEL = re.compile(r"(?i)^(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:\s*['’]?\d{2,4})?|(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?|(?:1[5-9]|20)\d\d(?:-\d\d(?:-\d\d)?|[/–]\d\d(?:\d\d)?|s)?|q[1-4](?:\s*\d{2,4})?|(?:week|day|month|year|w)\s*\d+|\d{1,2}(?::\d\d)?)$")


def in_time(labels: Iterable[str]) -> bool:
    """Whether the labels are steps in time (months, weekdays, years), which keep their order."""
    return all(_TIME_LABEL.match(str(label).strip()) for label in labels)


def bar_chart(title: str, rows: Sequence[tuple[str, float]], *, subtitle: str = "", unit: str = "", source: str = "", smallest_first: bool = False) -> Path:
    """Bars from one baseline: columns for steps in time, lying bars, the longest first, for everything else."""
    found = [(str(label), float(value)) for label, value in rows if math.isfinite(float(value))]
    if not found:
        raise NotDrawn("Bars need at least one figure.")
    if in_time(label for label, _value in found) and len(found) <= 31:
        return _columns(title, found, subtitle=subtitle, unit=unit, source=source)
    found.sort(key=lambda row: row[1] if smallest_first else -row[1])
    left_out = found[MOST_BARS:]
    if left_out:
        found = found[:MOST_BARS]
        subtitle = f"{subtitle + ' · ' if subtitle else ''}the {MOST_BARS} {'smallest' if smallest_first else 'largest'} of {MOST_BARS + len(left_out)}"
    step = 30.0
    head = 62 if subtitle else 46
    sheet = _Sheet(WIDTH, max(150.0, head + len(found) * step + (34 if source else 18)))
    top = sheet.heading(title, subtitle)
    texts = [exact(value, unit) for _label, value in found]
    names = [sheet.fitted(label, WIDTH * .36, 12.5) for label, _value in found]
    left = 16 + max(sheet.length(name, 12.5) for name in names) + 10
    wide = max(sheet.length(words, 12) for words in texts) + 8
    low, high = min(0.0, min(value for _label, value in found)), max(0.0, max(value for _label, value in found))
    start, stop = left + (wide if low < 0 else 0), WIDTH - 16 - (wide if high > 0 or low == high else 0)
    x_at = lambda value: start + (value - low) / ((high - low) or 1) * (stop - start)
    colour = _look["line"]
    for number, ((_label, value), name, words) in enumerate(zip(found, names, texts, strict=True)):
        middle = top + number * step + step / 2
        sheet.text(left - 10, middle, name, 12.5, ink="text", anchor="rm")
        if value >= 0:
            sheet.bar(x_at(0), middle - 9, max(x_at(value), x_at(0) + (1.5 if value else 0)), middle + 9, colour, "right")
        else:
            sheet.bar(min(x_at(value), x_at(0) - 1.5), middle - 9, x_at(0), middle + 9, colour, "left")
        sheet.text(x_at(value) + (7 if value >= 0 else -7), middle, words, 12, ink="text", anchor="lm" if value >= 0 else "rm")
    sheet.line([(x_at(0), top + 2), (x_at(0), top + len(found) * step - 2)], _mix(_look["surface"], _look["muted"], .5), 1)
    if source:
        sheet.text(16, sheet.height - 12, sheet.fitted(source, WIDTH - 32, 10.5), 10.5)
    return sheet.save(title)


def _columns(title: str, rows: list[tuple[str, float]], *, subtitle: str, unit: str, source: str) -> Path:
    sheet = _Sheet(WIDTH, HEIGHT)
    top = sheet.heading(title, subtitle)
    values = [value for _label, value in rows]
    steps = ticks(min(0.0, *values), max(0.0, *values) or 1.0)
    step = steps[1] - steps[0] if len(steps) > 1 else 1.0
    names = [with_unit(short(value, step), unit) for value in steps]
    left, right = 16 + max(sheet.length(name) for name in names) + 8, WIDTH - 16
    bottom = HEIGHT - (44 if source else 28)
    height = bottom - top - 18
    y_at = lambda value: bottom - (value - steps[0]) / ((steps[-1] - steps[0]) or 1) * height
    for value, name in zip(steps, names, strict=True):
        sheet.line([(left, y_at(value)), (right, y_at(value))], sheet.grid, 1)
        sheet.text(left - 8, y_at(value), name, anchor="rm")
    slot = (right - left) / len(rows)
    wide = min(24.0, slot - 2)
    texts = [with_unit(short(value), unit) if abs(value) >= 1e4 else exact(value, unit) for value in values]
    everyone = all(sheet.length(words, 11.5) <= slot - 4 for words in texts)
    marked = set(range(len(rows))) if everyone else {values.index(max(values)), len(rows) - 1}
    every = max(1, math.ceil(max(sheet.length(label) + 8 for label, _value in rows) / slot))
    for number, (label, value) in enumerate(rows):
        middle = left + slot * (number + .5)
        if value >= 0:
            sheet.bar(middle - wide / 2, min(y_at(value), y_at(0) - (1.5 if value else 0)), middle + wide / 2, y_at(0), _look["line"], "top")
        else:
            sheet.bar(middle - wide / 2, y_at(0), middle + wide / 2, y_at(value), _look["line"], "bottom")
        if number in marked:
            half = sheet.length(texts[number], 11.5) / 2
            sheet.text(min(max(middle, left + half), right - half), y_at(value) + (-6 if value >= 0 else 15), texts[number], ink="text", anchor="ms")
        if number % every == 0:
            sheet.text(middle, bottom + 16, label, anchor="ms")
    sheet.line([(left, y_at(0)), (right, y_at(0))], _mix(_look["surface"], _look["muted"], .5), 1)
    if source:
        sheet.text(16, HEIGHT - 12, sheet.fitted(source, WIDTH - 32, 10.5), 10.5)
    return sheet.save(title)


def share_chart(title: str, rows: Sequence[tuple[str, float]], *, subtitle: str = "", unit: str = "", source: str = "") -> Path:
    """Parts of a whole as a ring, the largest first, each named with its figure and its share."""
    found = [(str(label), float(value)) for label, value in rows]
    if any(value < 0 or not math.isfinite(value) for _label, value in found) or not sum(value for _label, value in found):
        raise NotDrawn("Parts of a whole need figures above zero. Ask for bars when some are negative.")
    found = sorted((row for row in found if row[1]), key=lambda row: -row[1])
    if len(found) > MOST_PARTS + 1:
        rest = found[MOST_PARTS:]
        found = [*found[:MOST_PARTS], (f"Other ({len(rest)})", sum(value for _label, value in rest))]
    whole = sum(value for _label, value in found)
    given = unit == "%" and 90 <= whole <= 110                            # the figures are shares already: said once, as the source has them
    sheet = _Sheet(WIDTH, HEIGHT - 40)
    top = sheet.heading(title, subtitle)
    foot = sheet.height - (30 if source else 16)
    radius = min(118.0, (foot - top) / 2)
    x, y = 24 + radius, (top + foot) / 2
    box = [(x - radius) * _TIMES, (y - radius) * _TIMES, (x + radius) * _TIMES, (y + radius) * _TIMES]
    colours, turned = _colours(), -90.0
    cuts = []
    for (_label, value), colour in zip(found, colours, strict=False):
        sheet.draw.pieslice(box, turned, turned + value / whole * 360, fill=colour)
        cuts.append(turned)
        turned += value / whole * 360
    if len(found) > 1:
        for angle in cuts:                                             # two pixels of the surface between neighbours
            sheet.line([(x, y), (x + (radius + 2) * math.cos(math.radians(angle)), y + (radius + 2) * math.sin(math.radians(angle)))], _look["surface"], 2)
    sheet.dot(x, y, radius * .58, _look["surface"])
    if not given:
        total = with_unit(short(whole), unit) if abs(whole) >= 1e5 else exact(whole, unit)
        sheet.text(x, y + 1, sheet.fitted(total, radius * 1.05, 19, True), 19, strong=True, ink="text", anchor="mm")
        sheet.text(x, y + 20, "in all", 11.5, anchor="mm")
    step = min(30.0, (foot - top) / len(found))
    start, names_at = y - step * len(found) / 2 + step / 2, x + radius + 44
    shares = [exact(value, unit) if given else f"{value / whole * 100:.1f}%".replace(".0%", "%") for _label, value in found]
    share_at = WIDTH - 24
    figure_at = share_at - max(sheet.length(share, 13, True) for share in shares) - 20
    figures = ["" if given else exact(value, unit) for _label, value in found]
    room = figure_at - max(sheet.length(figure, 12.5) for figure in figures) - names_at - 14
    for number, ((label, _value), colour, share, figure) in enumerate(zip(found, colours, shares, figures, strict=False)):
        middle = start + number * step
        sheet.draw.rounded_rectangle([(names_at - 20) * _TIMES, (middle - 5) * _TIMES, (names_at - 10) * _TIMES, (middle + 5) * _TIMES], radius=2 * _TIMES, fill=colour)
        sheet.text(names_at, middle, sheet.fitted(label, room, 13), 13, ink="text", anchor="lm")
        sheet.text(figure_at, middle, figure, 12.5, anchor="rm")
        sheet.text(share_at, middle, share, 13, strong=True, ink="text", anchor="rm")
    if source:
        sheet.text(16, sheet.height - 12, sheet.fitted(source, WIDTH - 32, 10.5), 10.5)
    return sheet.save(title)


# ---------------------------------------------------------------------- figures out of a sentence or a file
_LEAD = r"(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:please\s+)?(?:(?:can|could|would|will)\s+(?:you|u)\s+)?(?:please\s+)?"
_KINDS = {"bar": "bar", "column": "bar", "bars": "bar", "histogram": "bar", "pie": "pie", "donut": "pie", "doughnut": "pie", "ring": "pie", "line": "line", "trend": "line"}
_ASK = re.compile(_LEAD + r"(?:(?:draw|make|create|plot|show|give|build|generate|do)(?:\s+(?:me|us))?\s+|i(?:['’]d|\s+would)?\s+(?:want|need|like)\s+)?(?:an?\s+|the\s+)?(?:(?:nice|simple|quick|small|little)\s+)?"
                  r"(?:(?P<kind>bar|column|pie|donut|doughnut|ring|line|trend)?\s*[- ]?(?:chart|graph|plot|diagram)|histogram)\b\s*(?P<rest>.*)$", re.I | re.S)
_PLOT = re.compile(_LEAD + r"(?:plot|graph|chart|visuali[sz]e|draw)\s+(?!(?:an?|the|me)\b)(?P<rest>.*)$", re.I | re.S)
_FIGURE = r"(?P<sign>[$€£₹¥])?\s*(?P<value>-?\d[\d,]*(?:\.\d+)?)\s*(?P<scale>k|m|bn|tn|t|million|thousand|billion|trillion)?\b\s*(?P<unit>%|percent|usd|eur|gbp|inr|aed|dollars?|euros?|pounds?|rupees?|dirhams?|kg|km|hours?|hrs?|h|minutes?|days?|people|units?)?"
_LABEL_FIRST = re.compile(r"(?P<label>[^\W\d_][^,;:=\n]{0,48}?)\s*(?:[:=]|\bis\b|\bwas\b|\bat\b|\bhas\b|\bgot\b|\bwith\b|\s[-–—]\s)?\s*" + _FIGURE + r"\s*$", re.I)
_YEAR_FIRST = re.compile(r"(?P<label>(?:19|20)\d\d|q[1-4](?:\s+\d{4})?|(?:day|week|month|year)\s+\d+)\s*(?:[:=]|\bis\b|\bwas\b|\s[-–—]\s|\s)\s*" + _FIGURE + r"\s*$", re.I)
_VALUE_FIRST = re.compile(_FIGURE.replace(r"\s*(?P<unit>%|percent|usd|eur|gbp|inr|aed|dollars?|euros?|pounds?|rupees?|dirhams?|kg|km|hours?|hrs?|h|minutes?|days?|people|units?)?", r"\s*(?P<unit>%|percent|dollars?|euros?|pounds?|rupees?|dirhams?|kg|hours?)?")
                          + r"\s+(?:of\s+|for\s+|on\s+|in\s+)?(?P<label>[^\W\d_][^,;\n]{0,48})\s*$", re.I)
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9, "t": 1e12, "tn": 1e12, "trillion": 1e12}
_UNITS = {"percent": "%", "dollar": "$", "dollars": "$", "usd": "$", "euro": "€", "euros": "€", "eur": "€", "pound": "£", "pounds": "£", "gbp": "£", "rupee": "₹", "rupees": "₹", "inr": "₹", "dirham": "AED", "dirhams": "AED", "aed": "AED",
          "hour": "h", "hours": "h", "hr": "h", "hrs": "h"}
_FILE = re.compile(r"(?:\"(?P<quoted>[^\"]+\.(?:csv|tsv|xlsx))\"|(?P<plain>(?:[a-z]:[\\/]|[\w.-]+[\\/])?[^\s\"<>|*?]+\.(?:csv|tsv|xlsx)))", re.I)


def _measured(match: re.Match[str]) -> tuple[float, str]:
    """The figure with its "k" or "million" worked in, and its unit. "8,849 m" are metres and "20 t" tonnes; "$12m" and "12M" are millions."""
    sign, scale, unit = (match["sign"] or "").strip(), match["scale"] or "", (match["unit"] or "").casefold()
    amount = float(match["value"].replace(",", ""))
    if scale in ("m", "t") and not sign and match.start("scale") > match.end("value"):
        return amount, scale
    unit = sign.casefold() or unit
    return amount * _SCALE.get(scale.casefold(), 1), _UNITS.get(unit, sign or (unit if len(unit) <= 3 or "/" in unit else ""))


def _pairs(text: str) -> tuple[list[tuple[str, float]], str] | None:
    """"rent 800, food 300 and fun 150" → the pairs and their unit; None when a part has no figure."""
    parts = [part.strip(" .\t") for part in re.split(r"[;\n]+|,(?!\d{3}\b)\s*|\s+(?:and|&)\s+(?=[^,;\n]*\d)", text) if part.strip(" .\t")]
    parts = [re.sub(r"^(?:and|&)\s+", "", part) for part in parts]
    if len(parts) < 2:
        return None
    rows, units = [], []
    for part in parts:
        if not (match := _YEAR_FIRST.fullmatch(part) or _LABEL_FIRST.fullmatch(part) or _VALUE_FIRST.fullmatch(part)):
            return None
        label = " ".join(match["label"].split()).strip(" :=-–—")
        if not label or len(label.split()) > 7:
            return None
        amount, unit = _measured(match)
        rows.append((label[:1].upper() + label[1:], amount))
        units.append(unit)
    named = [unit for unit in units if unit]
    if len(set(named)) > 1:
        return None
    return rows, named[0] if named else ""


def chart_request(text: str) -> dict[str, Any] | None:
    """"Make a pie chart: rent 800, food 300, fun 150", "plot 3, 5, 8, 13", "chart sales.csv": the arguments for draw_chart, or None."""
    said = str(text or "").strip()
    if len(said) > 2000 or not (match := _ASK.fullmatch(said) or _PLOT.fullmatch(said)):
        return None
    kind = _KINDS.get((match.groupdict().get("kind") or "").casefold(), "")
    counted = bool(re.search(r"(?i)\bhistograms?\b", said[:match.start("rest")]))
    rest = re.sub(r"^\s*(?:(?:of|for|with|from|using|out\s+of|that\s+shows?|showing|about|comparing)\b|[:\-–—])\s*", "", match["rest"].strip(), flags=re.I)
    rest = re.sub(r"^(?:these|this|the\s+following|following)\s*(?:numbers|figures|values|data|results)?\s*[:\-–—]?\s*", "", rest, flags=re.I).rstrip(" ?!.")
    if not kind and (named := re.search(r"(?i)[,;]?\s+(?:as|in)\s+(?:an?\s+)?(bar|column|pie|donut|line)(?:\s+(?:chart|graph))?$", rest)):
        kind, rest = _KINDS[named[1].casefold()], rest[:named.start()]
    if file := _FILE.search(rest):
        path = file["quoted"] or file["plain"]
        about = re.search(r"(?i)\b(?:column\s+)?[\"“]?([\w][\w %€$£()./-]{0,40}?)[\"”]?\s+(?:by|per|over|against)\s+[\"“]?([\w][\w %()./-]{0,40}?)[\"”]?\s*(?:from|in|of)?\s*$", rest[:file.start()].strip())
        return {"path": path, **({"kind": kind} if kind else {}), **({"column": about[1], "by": about[2]} if about else {})}
    title = ""
    if (cut := re.match(r"(?P<title>[^:\n]{2,80}):\s*(?P<data>.+)$", rest, re.S)) and not re.search(r"\d", cut["title"]):
        title, rest = " ".join(cut["title"].split()), cut["data"]
    if found := _pairs(rest):
        rows, unit = found
        chosen = kind or ("line" if in_time(label for label, _value in rows) and len(rows) >= 5 else "bar")
        return {"kind": chosen, "labels": [label for label, _value in rows], "values": [value for _label, value in rows], **({"title": title[:1].upper() + title[1:]} if title else {}), **({"unit": unit} if unit else {})}
    if re.fullmatch(r"-?[\d.]+(?:\s*[,;\s]\s*-?[\d.]+){2,}", rest) and kind != "pie":
        values = [float(value) for value in re.split(r"[,;\s]+", rest) if re.fullmatch(r"-?\d+(?:\.\d+)?", value)]
        return {"kind": "histogram" if counted else kind or "line", "values": values, **({"title": title[:1].upper() + title[1:]} if title else {})} if len(values) >= 3 else None
    return None


# ---------------------------------------------------------------------- "chart that", "make it a pie chart"
_KIND_WORD = r"(?P<kind>bar|column|pie|donut|doughnut|ring|line|trend)"
_THAT = r"(?:(?:that|this|these|those|it|them|the)(?:\s+(?:figures|numbers|data|values|table|list|results?|above))?|(?:the\s+)?above(?:\s+(?:figures|numbers|data))?)"
_CHART_WORD = r"(?:chart|graph|plot|diagram)"
_CHARTS_THAT = tuple(re.compile(_LEAD + pattern + r"(?:\s+(?:instead|please|too|as\s+well|now))*\s*[?.!]*$", re.I) for pattern in (
    rf"(?:(?:draw|make|show|plot|put|turn|give|display|visuali[sz]e|convert)(?:\s+me)?\s+)?{_THAT}\s+(?:as|in|into|to|on)\s+(?:an?\s+)?(?:{_KIND_WORD}\s+)?{_CHART_WORD}",
    rf"(?:chart|plot|graph|visuali[sz]e)\s+{_THAT}(?:\s+(?:as|in)\s+(?:an?\s+)?{_KIND_WORD}s?(?:\s+{_CHART_WORD})?)?",
    rf"(?:draw|make|create|show|give)(?:\s+me)?\s+(?:an?\s+)?(?:{_KIND_WORD}\s+)?{_CHART_WORD}\s+(?:of|from|for|with|out\s+of)\s+{_THAT}",
    rf"(?:make|show|draw)\s+(?:it|that|this)\s+(?:as\s+)?(?:an?\s+)?{_KIND_WORD}(?:\s+{_CHART_WORD})?",
    rf"(?:(?:and|now|or|then)\s+)*(?:as\s+)?(?:an?\s+)?{_KIND_WORD}\s+{_CHART_WORD}(?:\s+(?:instead|please|now|then|of\s+(?:that|it|this)))+",
    rf"(?:(?:and|now|or|then)\s+)*as\s+(?:an?\s+)?(?:{_KIND_WORD}\s+)?{_CHART_WORD}",
))
COUNTED = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20}
#: "… of the ten tallest", "only the top 5", "just the last 10 years": fewer rows of the chart above.
_FEWER = re.compile(r"(?:^|[\s,]+)(?:(?:and|but|of|with|for|from|showing|show|draw|take|keep|use|give|me|it|now|please|limited\s+to)\s+)*(?:(?P<only>only|just)\s+)?(?:the\s+)?(?:(?P<first>top|first|last|bottom|best|worst|[a-z]{2,9}est)\s+)?"
                    r"(?P<count>\d{1,2}|" + "|".join(COUNTED) + r")\b(?:\s+(?P<end>best|worst|[a-z]{2,9}est|(?:most|least)\s+[a-z]+))?(?:\s+(?P<what>of\s+(?:them|these|those)|[a-z]+s))?(?:\s+only)?(?:\s+please)?\s*[?.!]*$", re.I)
_LOW = re.compile(r"(?i)^(?:bottom|worst|least|(?:small|low|short|few|near|clos|young|cheap|slow|light|poor|cold|shallow|narrow)est)")
_IN_LINE = re.compile(r"^\s*(?:[-*•+]|\d+[.)])?\s*(?P<label>[^:–—|]{1,60}?)\s*(?::|–|—|\s-\s)\s*(?P<sign>[$€£₹¥]|AED\s|USD\s|EUR\s|GBP\s|INR\s)?\s*(?P<value>-?\d[\d,]*(?:\.\d+)?)\s*(?P<scale>(?:thousand|million|billion|trillion|bn|tn|k|m|t)(?![^\W\d_]))?\s*(?P<unit>%|[^\W\d_]{1,12}(?:/[^\W\d_]{1,6})?)?(?![\d:])", re.I)
NO_FIGURES = "I find no figures in my last answer that I could draw. Write the names and the figures, for example “make a pie chart: rent 800, food 300, fun 150”, or name a CSV or Excel file."


def _plain(text: str) -> str:
    return re.sub(r"\*\*|__|`|\[([^\]]+)\]\([^)]*\)", lambda match: match[1] or "", text)


def figures_in(reply: str) -> dict[str, Any] | None:
    """The names and figures of a table or a list in a reply: {"labels", "values", "unit"}, or None when there are fewer than two."""
    lines = _plain(reply).splitlines()
    table = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines if line.strip().startswith("|")]
    rows, units = [], []
    if len(table) >= 3:
        body = [row for row in table[1:] if not all(re.fullmatch(r":?-{2,}:?|", cell) for cell in row)]
        numbers = [number for number in range(len(table[0])) if sum(_amount(row[number]) is not None for row in body if number < len(row)) >= .8 * len(body)]
        value_at = next((number for number in numbers if number and table[0][number].casefold() not in ("#", "nr", "no", "rank", "year")), numbers[-1] if numbers else -1)
        label_at = next((number for number in range(len(table[0])) if number != value_at and (number not in numbers or table[0][number].casefold() == "year")), -1)
        if value_at >= 0 and label_at >= 0:
            for row in body:
                if max(value_at, label_at) < len(row) and (amount := _amount(row[value_at])) is not None:
                    rows.append((row[label_at], amount))
                    sign = re.search(r"[$€£₹¥%]", row[value_at])
                    units.append(sign[0] if sign else "")
    if len(rows) < 2:
        rows, units = [], []
        for line in lines:
            if (match := _IN_LINE.match(line)) and re.search(r"[^\W\d_]", match["label"]) and not re.match(r"(?i)(?:source|total|sum|all together|in all|average)\b", match["label"].strip()):
                amount, unit = _measured(match)
                rows.append((match["label"].strip(), amount))
                units.append(unit)
    if len(rows) < 2 or len({unit for unit in units if unit}) > 1:       # kilometres beside kilograms are no chart
        return None
    unit = units[0] if len(set(units)) == 1 else ""
    return {"labels": [label[:80] for label, _value in rows], "values": [value for _label, value in rows], **({"unit": unit} if unit else {})}


def _fewer(found: dict[str, Any], wish: re.Match[str] | None) -> dict[str, Any]:
    """The rows that are still wanted: the ten largest, the last five years."""
    if wish is None:
        return found
    count = int(wish["count"]) if wish["count"].isdigit() else COUNTED[wish["count"].casefold()]
    rows, which = list(zip(found["labels"], found["values"], strict=True)), (wish["first"] or wish["end"] or "").casefold()
    if not 2 <= count < len(rows):
        return found
    if in_time(found["labels"]) and which in ("first", "last", "newest", "latest", "oldest", ""):
        rows = rows[:count] if which in ("first", "oldest") else rows[-count:]
    else:
        chosen = sorted(rows, key=lambda row: row[1] if _LOW.match(which) or which == "last" else -row[1])[:count]
        if in_time(found["labels"]):                                     # the five best years: in their order, and no line from one to the next
            found, chosen = {**found, "kind": "bar"}, [row for row in rows if row in chosen]
        rows = chosen
    return {**found, "labels": [label for label, _value in rows], "values": [value for _label, value in rows]}


def _from_headings(reply: str, asked: str) -> str:
    """"Total revenue by month, only for the North" from the headings of a table, when its question was a few words that say little alone."""
    if len(asked.split()) > 5 or not (head := re.search(r"^\|\s*([^|\n]+?)\s*\|\s*([^|\n]+?)\s*\|\s*\n\|\s*:?-+", reply, re.M)):
        return ""
    names, asked = [" ".join(part.split()) for part in head.groups()], asked.rstrip(" ?.!")
    condition = f", {asked[:1].lower() + asked[1:]}" if re.match(r"(?i)(?:only|for|in|without|excluding|except|from|since|until|before|after)\s", asked) else ""
    return f"{names[1]} by {names[0][:1].lower() + names[0][1:]}{condition}"


def chart_that(text: str, session: Any, messages: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """"Show that as a chart", "make it a line chart of the ten tallest", "only the top 5": {"arguments": …} for draw_chart from the last chart or the last answer, {"say": …} when it has no figures."""
    said = " ".join(str(text or "").split())
    if len(said) > 100:
        return None
    last = getattr(session, "last_chart", None) or {}
    fewer = wish if (wish := _FEWER.search(said)) and (wish["only"] or wish["first"] or wish["end"]) else None
    if fewer and fewer["what"] and not re.match(r"(?i)of\s|(?:ones|rows|bars|parts|lines|years|months|weeks|days)$", fewer["what"]) and fewer["what"][:5].casefold() not in str(last.get("title") or "").casefold():
        fewer = None                                                     # "the 10 newest emails" is about something else than the chart
    match = next((found for pattern in _CHARTS_THAT if (found := pattern.fullmatch(said))), None)
    if match is None and fewer:
        rest = said[:fewer.start()].strip(" ,")
        above = next((str(message.get("content") or "") for message in reversed(messages) if message.get("role") == "assistant"), "")
        bare = last and (fewer["only"] or re.search(r"[\\/]charts[\\/][\w-]+\.png", above))                       # "show me the top 5" right under a chart
        match = next((found for pattern in _CHARTS_THAT if (found := pattern.fullmatch(rest))), None) or (re.fullmatch(rf"(?i)(?:(?:please|now|and|ok(?:ay)?)\s*)*(?:(?:(?:draw|make|show|give)\s+(?:me\s+)?|as\s+)?(?:an?\s+)?(?:{_KIND_WORD}(?:\s+{_CHART_WORD})?|{_CHART_WORD}))?", rest) if bare else None)
    else:
        fewer = None
    if match is None:
        return None
    kind = _KINDS.get((match.groupdict().get("kind") or "").casefold(), "")
    if last:                                                           # the chart above in another form
        found = _fewer(last, fewer)
        return {"arguments": {**found, "kind": kind or found.get("kind", "")}}
    asked = ""
    pairs: list[tuple[str, str]] = []
    for message in messages:
        content = str(message.get("content") or "").strip()
        if message.get("role") == "user":
            asked = content
        elif message.get("role") == "assistant" and content:
            pairs.append((asked, content))
    if not pairs:
        return None
    for asked, reply in reversed(pairs[-2:]):
        if found := figures_in(reply):
            title = _from_headings(reply, asked) or re.sub(r"(?i)^(?:(?:hey\s+)?hayat[\s,]+)?(?:(?:please|can\s+you|could\s+you)\s+)*(?:(?:show|give|tell|list)\s+(?:me\s+)?)?", "", " ".join(asked.split())).rstrip(" ?.!")[:70].strip()
            found = _fewer(found, fewer)
            return {"arguments": {**found, "kind": kind or found.get("kind") or ("line" if in_time(found["labels"]) and len(found["labels"]) >= 5 else "bar"), **({"title": title[:1].upper() + title[1:]} if title else {})}}
    from app.table_questions import whole_of

    if whole := whole_of(kind, session):                               # "which of them sold least?" has one figure in its answer, its table has them all
        return {"table": whole}
    return {"say": NO_FIGURES}


def _amount(cell: Any) -> float | None:
    if isinstance(cell, bool) or cell is None:
        return None
    if isinstance(cell, (int, float)):
        return float(cell) if math.isfinite(float(cell)) else None
    said = re.sub(r"[\s$€£₹¥%]", "", str(cell))
    if re.fullmatch(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?", said):
        return float(said.replace(",", ""))
    return float(said.replace(".", "").replace(",", ".")) if re.fullmatch(r"-?\d{1,3}(?:\.\d{3})*,\d{1,2}", said) else None


def read_table(path: Path) -> tuple[list[str], list[list[Any]]]:
    """The heading and the rows of a CSV, TSV or Excel file (its first sheet)."""
    if path.suffix.casefold() == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(path, read_only=True, data_only=True)
        try:
            rows = [list(row) for _number, row in zip(range(20_000), book.worksheets[0].iter_rows(values_only=True), strict=False) if any(cell not in (None, "") for cell in row)]
        finally:
            book.close()
    else:
        text = path.read_text(encoding="utf-8-sig", errors="replace")[:5_000_000]
        try:
            dialect: Any = csv.Sniffer().sniff(text[:4000], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel_tab if path.suffix.casefold() == ".tsv" else csv.excel
        rows = [row for row in csv.reader(text.splitlines(), dialect) if any(cell.strip() for cell in row)][:20_000]
    if len(rows) < 2:
        raise NotDrawn("That file has no rows to draw.")
    named = not any(_amount(cell) is not None for cell in rows[0])
    heading = [str(cell or "").strip() or f"Column {number}" for number, cell in enumerate(rows[0], 1)] if named else [f"Column {number}" for number in range(1, len(rows[0]) + 1)]
    return heading, rows[1:] if named else rows


def _column(heading: list[str], wanted: str) -> int:
    low = [name.casefold() for name in heading]
    word = " ".join(wanted.casefold().split())
    for number, name in enumerate(low):
        if name == word:
            return number
    near = [number for number, name in enumerate(low) if word in name or name in word]
    if len(near) == 1:
        return near[0]
    raise NotDrawn(f"I find no single column “{wanted}” in that file. It has: {', '.join(heading[:12])}.")


class Charts:
    """The chart tool: figures given in the request, or two columns of a file."""

    def __init__(self, permissions: Any = None, find: Callable[..., dict[str, Any]] | None = None) -> None:
        self.permissions, self.find = permissions, find

    def draw(self, kind: str = "", title: str = "", labels: list[str] | None = None, values: list[float] | None = None, series: list[dict[str, Any]] | None = None, unit: str = "", path: str = "", column: str = "", by: str = "", source: str = "") -> dict[str, Any]:
        cited, source = "" if path else " ".join(source.split()), ""
        if path:
            labels, values, title, source = self._from_file(path, column, by, title)
        elif cited:
            source = f"Source: {_plain(cited)}"
        if series:
            lines = [(str(one.get("name") or f"Line {number}"), [float(value) for value in one.get("values") or []]) for number, one in enumerate(series, 1)]
            steps = [str(label) for label in labels or range(1, max(len(points) for _name, points in lines) + 1)]
            if any(len(points) > len(steps) for _name, points in lines):
                raise NotDrawn("Give as many labels as figures.")
            title = title or " and ".join(name for name, _points in lines)
            picture = line_chart(title, [(name, list(zip(steps, points, strict=False))) for name, points in lines], unit=unit, source=source)
            rows = [(name, points[-1]) for name, points in lines if points]
            return {"drawn_chart": True, "kind": "line", "title": title, "picture": str(picture), "rows": [{"label": name, "value": value} for name, value in rows], "lines": len(lines), "unit": unit, "cited": cited}
        figures = [float(value) for value in values or []]
        if not figures:
            raise NotDrawn("Give me the figures to draw, for example “rent 800, food 300, fun 150”, or a CSV or Excel file.")
        if kind == "histogram":                                         # how often each value, or each range of values, occurs
            labels, figures = counts(figures)
            picture = _columns(title or "How often each value occurs", list(zip(labels, figures, strict=True)), subtitle="", unit="", source=source)
            return {"drawn_chart": True, "kind": "histogram", "title": title or "How often each value occurs", "picture": str(picture), "rows": [{"label": label, "value": value} for label, value in zip(labels, figures, strict=True)], "unit": "", "in_time": False, "count": int(sum(figures))}
        names = [str(label) for label in labels or range(1, len(figures) + 1)]
        if len(names) != len(figures):
            raise NotDrawn(f"There are {len(names)} labels for {len(figures)} figures. Give one label for each figure.")
        kind = kind or ("line" if labels is None or in_time(names) and len(names) >= 5 else "bar")
        title = title or {"line": "Your figures over time" if in_time(names) and labels else "Your figures", "pie": "Your figures as shares", "bar": "Your figures"}[kind]
        rows = list(zip(names, figures, strict=True))
        picture = line_chart(title, [(title, rows)], unit=unit, source=source, headline=in_time(names) and bool(labels)) if kind == "line" else (share_chart if kind == "pie" else bar_chart)(title, rows, unit=unit, source=source)
        return {"drawn_chart": True, "kind": kind, "title": title, "picture": str(picture), "rows": [{"label": label, "value": value} for label, value in rows[:400]], "unit": unit, "in_time": in_time(names), "cited": cited, **({"file": path} if path else {})}

    def _file(self, path: str) -> Path:
        """The file itself, or the one file of that name in the owner's folders."""
        allowed = (lambda place: Path(self.permissions.validate_project_path(str(place), write=False))) if self.permissions is not None else Path
        file = allowed(Path(path).expanduser())
        if file.is_file():
            return file
        if self.find and not re.search(r"[\\/]", path):
            hits = [row["path"] for row in self.find(words=Path(path).stem, kind=Path(path).suffix).get("files", []) if row["name"].casefold() == path.casefold()]
            if len(hits) == 1:
                return allowed(Path(hits[0]))
            if hits:
                raise NotDrawn(f"{len(hits)} files are called {path}: {'; '.join(hits[:4])}. Say which one, with its folder.")
        raise FileNotFoundError(f"There is no file {path}.")

    def _from_file(self, path: str, column: str, by: str, title: str) -> tuple[list[str], list[float], str, str]:
        file = self._file(path)
        if file.suffix.casefold() not in (".csv", ".tsv", ".xlsx"):
            raise NotDrawn("I can draw from a CSV, TSV or Excel (.xlsx) file.")
        heading, rows = read_table(file)
        numbers = [number for number in range(len(heading)) if (filled := [row[number] for row in rows if number < len(row) and row[number] not in (None, "")]) and sum(_amount(cell) is not None for cell in filled) >= .8 * len(filled)]
        counting = [number for number in numbers if heading[number].casefold() in ("id", "nr", "no", "number", "#", "year", "month", "day", "index")]
        value_at = _column(heading, column) if column else next((number for number in numbers if number not in counting), numbers[0] if numbers else -1)
        if value_at < 0:
            raise NotDrawn(f"That file has no column of figures. It has: {', '.join(heading[:12])}.")
        label_at = _column(heading, by) if by else next((number for number in range(len(heading)) if number != value_at and (number not in numbers or number in counting)), -1)
        found: dict[str, float] = {}
        for number, row in enumerate(rows, 1):
            amount = _amount(row[value_at]) if value_at < len(row) else None
            if amount is None:
                continue
            cell = row[label_at] if 0 <= label_at < len(row) else number
            label = f"{cell:%Y-%m-%d}" if isinstance(cell, date) else str(cell if cell is not None else "").strip() or "(empty)"
            found[label] = found.get(label, 0.0) + amount                  # the same label twice: one bar with their sum
        if not found:
            raise NotDrawn(f"The column “{heading[value_at]}” has no figures.")
        return list(found), list(found.values()), title or heading[value_at] + (f" by {heading[label_at]}" if label_at >= 0 else ""), f"From {file.name}, {len(rows):,} rows"


def counts(values: Sequence[float]) -> tuple[list[str], list[float]]:
    """How often each value occurs, or, with more than twelve different ones, how many fall in each of up to twelve ranges."""
    different = sorted(set(values))
    if len(different) <= 12 and all(value.is_integer() for value in different) and different[-1] - different[0] <= 15:
        whole = range(int(different[0]), int(different[-1]) + 1)
        return [str(value) for value in whole], [float(sum(1 for one in values if one == value)) for value in whole]
    edges = ticks(different[0], different[-1], max(4, min(11, math.ceil(math.log2(len(values)) + 1))))
    if edges[-1] <= different[-1]:
        edges.append(edges[-1] + (edges[1] - edges[0]))
    step = edges[1] - edges[0]
    return [f"{short(low, step)}–{short(high, step)}" for low, high in zip(edges, edges[1:], strict=False)], [float(sum(1 for one in values if low <= one < high)) for low, high in zip(edges, edges[1:], strict=False)]


def report_lines(value: dict[str, Any]) -> str:
    """What the chart shows, in words, above the picture."""
    unit, rows = value.get("unit") or "", value["rows"]
    if value["kind"] == "histogram":
        most = max(rows, key=lambda row: row["value"])
        return f"Here is the histogram of your {value['count']} figures. Most of them, {most['value']:.0f}, are {'from ' + most['label'].replace('–', ' to ') if '–' in most['label'] else most['label']}.\n{value['picture']}"
    figure = lambda amount: exact(amount, unit)
    lines = [f"Here is the chart “{value['title']}”."]
    if value.get("lines"):
        lines.append("At the end: " + ", ".join(f"{row['label']} {figure(row['value'])}" for row in rows) + ".")
    elif len(rows) > 1:
        most, least = max(rows, key=lambda row: row["value"]), min(rows, key=lambda row: row["value"])
        total = sum(row["value"] for row in rows)
        if value["kind"] == "pie":
            lines.append(f"{most['label']} is the largest part: {figure(most['value'])}, {most['value'] / total * 100:.0f}% of {figure(total)}.")
        elif most["value"] == least["value"]:
            lines.append(f"All {len(rows)} are {figure(most['value'])}.")
        else:
            at = "at " if value.get("in_time") or value["kind"] == "line" else ""
            lines.append(f"The highest is {figure(most['value'])} ({at}{most['label']}), the lowest {figure(least['value'])} ({at}{least['label']})" + (f"; all together {figure(total)}." if value["kind"] == "bar" else "."))
    return "\n".join([*lines, value["picture"], *([f"The figures are from {value['cited'].rstrip('.')}."] if value.get("cited") else [])])


def register_chart_tools(registry: Any, permissions: Any = None, find: Callable[..., dict[str, Any]] | None = None) -> None:
    text, numbers = {"type": "string", "maxLength": 80}, {"type": "array", "items": {"type": "number"}, "maxItems": 400}
    registry.register("draw_chart", "Draw a chart as a picture in the chat: line (over time), bar, or pie (parts of a whole), from given labels and values, up to four series as lines, or two columns of a CSV or Excel file (path, column, by). "
                      "Use it only with real figures from the user or from a tool, never with invented ones.",
                      {"type": "object", "properties": {"kind": {"enum": ["", "line", "bar", "pie", "histogram"]}, "title": {"type": "string", "maxLength": 120}, "labels": {"type": "array", "items": {"type": "string", "maxLength": 80}, "maxItems": 400}, "values": numbers,
                                                        "series": {"type": "array", "maxItems": MOST_LINES, "items": {"type": "object", "properties": {"name": text, "values": numbers}, "required": ["name", "values"], "additionalProperties": False}},
                                                        "unit": {"type": "string", "maxLength": 12}, "path": {"type": "string", "maxLength": 400}, "column": text, "by": text, "source": {"type": "string", "maxLength": 400, "description": "Where the figures are from"}}, "additionalProperties": False},
                      "low", "filesystem_write_project", Charts(permissions, find).draw)
    from app.function_plot import register_function_plot_tools
    register_function_plot_tools(registry)
