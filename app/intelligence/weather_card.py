"""The forecast as a picture in the chat: a column for each day or each few hours, with its sky, warmest and coldest hour and rain.

"What's the weather this week in Leeds?" was seven lines of text, and which day is the dry one had to be read out of all seven
(2026-12-23). Everything drawn is a figure of the same forecast: the sign of the sky comes from its cloud cover, rain, snow and thunder.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app import charts

HEIGHT = 292
_SKY, _TOP, _FLOOR, _RAIN, _SOURCE = 104, 146, 226, 262, 282          # the rows of the picture, from the top


def _fahrenheit(celsius: float) -> float:
    return celsius * 9 / 5 + 32


def _degrees(celsius: float, fahrenheit: bool) -> str:
    return f"{_fahrenheit(celsius) if fahrenheit else celsius:.0f}°".replace("-0°", "0°").replace("-", "−")


def _cloud(sheet: Any, x: float, y: float, size: float, colour: Any) -> None:
    for dx, dy, radius in ((-7, 1, 5), (0, -3, 7), (7, 1, 5.4)):
        sheet.dot(x + dx * size, y + dy * size, radius * size, colour)
    sheet.bar(x - 11 * size, y, x + 12 * size, y + 6.4 * size, colour, "bottom")


def _sun(sheet: Any, x: float, y: float, size: float, colour: Any) -> None:
    sheet.dot(x, y, 6 * size, colour)
    for ray in range(8):
        angle = ray * math.pi / 4
        sheet.line([(x + math.cos(angle) * 8.6 * size, y + math.sin(angle) * 8.6 * size), (x + math.cos(angle) * 11.6 * size, y + math.sin(angle) * 11.6 * size)], colour, 1.6 * size)


def _moon(sheet: Any, x: float, y: float, size: float, colour: Any) -> None:
    sheet.dot(x, y, 7.5 * size, colour)
    sheet.dot(x + 4.2 * size, y - 2.6 * size, 6.6 * size, charts._look["surface"])


def sky_of(column: dict[str, Any]) -> str:
    """The sign for a stretch of forecast: thunder, snow, rain, drizzle, cloudy, partly cloudy or clear. The limits are those of the sentences."""
    rain, cloud = column.get("rain_mm") or 0.0, column.get("cloud_pct")
    if column.get("thunder"):
        return "thunder"
    if rain >= .2:
        return "snow" if column.get("snow") else "rain" if rain >= 1 else "drizzle"
    return "" if cloud is None else "clear" if cloud < 20 else "partly cloudy" if cloud < 70 else "cloudy"


def _sign(sheet: Any, x: float, y: float, column: dict[str, Any]) -> None:
    sky, colours = sky_of(column), charts._colours()
    light, grey, wet = _moon if column.get("night") else _sun, charts._mix(charts._look["surface"], charts._look["muted"], .8), colours[0]
    if sky == "clear":
        light(sheet, x, y, 1.0, colours[3])
    elif sky == "partly cloudy":
        light(sheet, x + 6, y - 5, .8, colours[3])
        _cloud(sheet, x - 3, y + 3, .8, grey)
    elif sky:
        _cloud(sheet, x, y - (0 if sky == "cloudy" else 4), 1.0, grey)
    if sky in ("rain", "drizzle"):
        for dx in (0,) if sky == "drizzle" else (-6, 0, 6):
            sheet.line([(x + dx + 1.5, y + 6), (x + dx - 1.5, y + 13)], wet, 1.8)
    elif sky == "snow":
        for dx, dy in ((-6, 7), (0, 11), (6, 7)):
            sheet.dot(x + dx, y + dy, 1.7, charts._look["text"])
    elif sky == "thunder":
        sheet.line([(x + 3, y + 4), (x - 3, y + 10), (x + 2, y + 10), (x - 3, y + 17)], colours[3], 1.8)


def draw(title: str, columns: Sequence[dict[str, Any]], *, fahrenheit: bool = False, source: str = "") -> Path:
    """The picture. A column: ``label``, ``under`` (a second, smaller line), ``low_c`` and ``high_c`` (or one ``at_c``), ``rain_mm``, ``cloud_pct``, ``snow``, ``thunder``, ``night``."""
    if len(columns) < 2:
        raise charts.NotDrawn("A forecast picture needs two moments at least.")
    sheet = charts._Sheet(charts.WIDTH, HEIGHT)
    hours = "at_c" in columns[0]
    sheet.heading(title, f"{'Temperature' if hours else 'Warmest and coldest hour'} in °{'F' if fahrenheit else 'C'}, and rain in mm")
    lows, highs = [one.get("at_c", one.get("low_c")) for one in columns], [one.get("at_c", one.get("high_c")) for one in columns]
    least, span = min(lows), max(max(highs) - min(lows), 4.0)
    height = lambda celsius: _FLOOR - (celsius - least) / span * (_FLOOR - _TOP)
    room, warm = (sheet.width - 32) / len(columns), charts._colours()[1]
    middle = [16 + room * (place + .5) for place in range(len(columns))]
    if hours:
        sheet.line([(x, height(low)) for x, low in zip(middle, lows, strict=True)], warm, 2.2)
    for x, column, low, high in zip(middle, columns, lows, highs, strict=True):
        sheet.text(x, 72, sheet.fitted(str(column["label"]), room - 6, 12.5, True), 12.5, strong=True, ink="text", anchor="ms")
        if column.get("under"):
            sheet.text(x, 86, sheet.fitted(str(column["under"]), room - 6, 11), 11, anchor="ms")
        _sign(sheet, x, _SKY, column)
        if hours:
            sheet.dot(x, height(low), 3.4, warm)
        else:
            sheet.line([(x, height(high)), (x, max(height(low), height(high) + .1))], warm, 7)
            sheet.text(x, height(low) + 18, _degrees(low, fahrenheit), 12, anchor="ms")
        sheet.text(x, height(high) - 9, _degrees(high, fahrenheit), 13.5, strong=True, ink="text", anchor="ms", clear=charts._rgb(charts._look["surface"]) if hours else None)
        rain = column.get("rain_mm") or 0.0
        sheet.text(x, _RAIN, f"{rain:.0f} mm" if rain >= 10 else f"{rain:.1f} mm" if rain >= .2 else "dry", 12, ink="text" if rain >= .2 else "muted", anchor="ms")
    if source:
        sheet.text(16, _SOURCE, sheet.fitted(source, sheet.width - 32, 11), 11)
    return sheet.save(title)


# ---------------------------------------------------------------------- which columns
def of_days(days: Sequence[dict[str, Any]], wanted: Sequence[str] = ()) -> list[dict[str, Any]]:
    """A column for each day of `WeatherAnswers.forecast`: the wanted dates, or all it has."""
    columns = []
    for day in days:
        if wanted and day["date"] not in wanted:
            continue
        when = datetime.fromisoformat(day["date"])
        label = {"today": "Today", "tomorrow": "Tomorrow"}.get(day["day"], f"{when:%A}")
        columns.append({**day, "label": label, "under": f"{when.day} {when:%b}"})
    return columns


def of_hours(rows: Sequence[dict[str, Any]], start: datetime, end: datetime, most: int = 8) -> list[dict[str, Any]]:
    """A column every three hours of a stretch, or as far apart as the forecast's own steps are; the rain is that until the next one."""
    from app.intelligence.weather_answer import between

    inside = [row for row in rows if start <= row["at"] < end and isinstance(row["temperature_c"], (int, float))]
    apart = max(3.0, (end - start).total_seconds() / 3600 / most)
    chosen: list[dict[str, Any]] = []
    for row in inside:
        if not chosen or (row["at"] - chosen[-1]["at"]).total_seconds() / 3600 >= apart:
            chosen.append(row)
    columns: list[dict[str, Any]] = []
    for row, after in zip(chosen, [*(row["at"] for row in chosen[1:]), end], strict=False):
        stretch = between(list(inside), row["at"], max(after, row["at"] + timedelta(minutes=1)))
        if stretch is not None:
            dark = str(row.get("symbol") or "").rpartition("_")[2]
            columns.append({**stretch, "label": f"{row['at']:%H:%M}", "at_c": row["temperature_c"], "under": f"{row['at']:%a}" if end - start > timedelta(hours=26) else "",
                            "night": dark == "night" if dark in ("day", "night") else not 7 <= row["at"].hour < 19})
    return columns
