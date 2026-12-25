"""One figure of every country on a map: the picture in the chat and the colours of the 3D globe.

The figures are the World Bank's (app/country_figures.py), the outlines Natural Earth's (public domain, app/assets/earth/countries.json).
The world is drawn in the Equal Earth projection and a part of it in Lambert's equal-area projection, so a country never looks bigger than
it is. States too small for an outline (Singapore, Malta, Bahrain) get a dot at the place the time-zone list gives for them. The colours are one
hue in five steps with about the same number of countries in each; where some countries shrink and others grow, zero is a border and what lies
under it is red.
"""
from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from app.logging import log_swallowed

_log = logging.getLogger(__name__)
_OUTLINES = Path(__file__).parent / "assets" / "earth" / "countries.json"
#: Natural Earth's letters where the World Bank writes others.
_SAME = {"PSX": "PSE", "KOS": "XKX", "SDS": "SSD"}
#: From the smallest to the largest value: towards the light on a dark surface, towards the dark on a light one.
_ON_DARK, _ON_LIGHT = ("#0f4a96", "#1b64be", "#338ced", "#84b9f3", "#cce3fd"), ("#b6d5f8", "#6aabf1", "#257de0", "#1757ac", "#0e3d7e")
#: Far under zero, just under it, and three steps above.
_SPLIT_DARK, _SPLIT_LIGHT = ("#f1736b", "#9b3f3c", "#1b64be", "#338ced", "#9dc8f7"), ("#a82426", "#eeaaa4", "#9dc8f7", "#338ced", "#1757ac")
#: West, south, east and north of the parts of the world that get a map of their own.
_FRAMES = {"europe": (-11, 35, 42, 71), "eu": (-11, 34.5, 35, 70), "africa": (-19, -36, 52, 38), "asia": (28, -11, 146, 55), "north america": (-135, 7, -55, 71),
           "south america": (-82, -56, -34, 13), "oceania": (112, -48, 180, 1), "middle east": (24, 12, 64, 43), "gulf": (34, 12, 61, 33), "nordic": (-25, 54, 32, 72),
           "scandinavia": (4, 54, 32, 72), "baltic": (20, 53, 29, 60), "asean": (92, -11, 142, 29)}


#: The figures the 3D globe can be coloured by, as its menu shows them.
ON_THE_GLOBE = {
    "People": ("population", "population_growth", "density", "urban", "fertility", "under_15", "over_65", "immigrants"),
    "Economy": ("gdp", "gdp_person", "income", "gdp_growth", "inflation", "unemployment", "youth_unemployment", "poverty", "inequality", "exports", "remittances"),
    "Health": ("life_expectancy", "infant_mortality", "maternal_mortality", "doctors", "overweight", "smoking", "alcohol", "hiv", "water", "road_deaths"),
    "Energy and air": ("co2", "co2_person", "renewables", "nuclear", "electricity", "air", "forest"),
    "Society": ("literacy", "internet", "women_working", "women_in_parliament", "murders", "military", "military_share", "research", "education"),
}
GLOBE_LAYERS = tuple(f"figure:{key}" for keys in ON_THE_GLOBE.values() for key in keys)


def letters(code: str) -> str:
    """The World Bank's three letters for a country of the outlines."""
    return _SAME.get(code, code)


# ---------------------------------------------------------------------- groups of countries
@dataclass(frozen=True)
class Bands:
    edges: tuple[float, ...]                                             # between the groups, the lowest first
    split: bool = False                                                  # zero is one of them

    def of(self, value: float) -> int:
        return sum(value >= edge for edge in self.edges)

    def colours(self, light: bool = False) -> list[str]:
        if self.split:
            return list(_SPLIT_LIGHT if light else _SPLIT_DARK)
        ramp, steps = _ON_LIGHT if light else _ON_DARK, len(self.edges)
        return [ramp[round(step * 4 / steps)] if steps else ramp[2] for step in range(steps + 1)]


def _rounded(edges: Sequence[float]) -> tuple[float, ...]:
    """The borders as numbers one can read, as long as they stay apart."""
    for digits in (2, 3, 4):
        found = [float(f"{edge:.{digits}g}") for edge in edges]
        if len(set(found)) == len(set(edges)):
            break
    return tuple(sorted(set(found)))


def bands(values: Iterable[float]) -> Bands:
    found = sorted(values)
    if not found:
        return Bands(())
    under, over = [value for value in found if value < 0], [value for value in found if value >= 0]
    if len(under) >= 5 and len(over) >= 5:
        edges = [under[len(under) // 2], 0.0, over[len(over) // 3], over[2 * len(over) // 3]]
        if len(set(rounded := _rounded(edges))) == 4:
            return Bands(rounded, split=True)
    return Bands(tuple(edge for edge in _rounded([found[int(len(found) * share)] for share in (.2, .4, .6, .8)]) if edge > found[0]))


def _edge(form: str, value: float) -> str:
    from app.country_figures import _large

    number = _large(abs(value)) if abs(value) >= 1000 else f"{abs(value):g}"
    return ("−" if value < 0 else "") + ("$" if form == "usd" else "") + number + ("%" if form == "percent" else "")


def labels(form: str, found: Bands) -> list[str]:
    said = [_edge(form, 1e6 * edge if form == "megatonnes" else edge) for edge in found.edges]
    return [f"under {said[0]}", *(f"{low} to {high}" for low, high in zip(said, said[1:])), f"{said[-1]} and more"] if said else ["the same everywhere"]


# ---------------------------------------------------------------------- where the countries are
@lru_cache(maxsize=1)
def _outlines() -> list[tuple[str, list[np.ndarray], list[np.ndarray]]]:
    """(letters, outer rings, holes) of each country. Those with holes come first: another country may lie in one."""
    countries = json.loads(_OUTLINES.read_text(encoding="utf-8"))["countries"]
    found = [(letters(country["code"]), [np.array(ring, dtype=float) for ring in country["polygons"] if len(ring) >= 3],
              [np.array(hole, dtype=float) for holes in country.get("holes") or [] for hole in holes if len(hole) >= 3]) for country in countries]
    return sorted(found, key=lambda country: not country[2])


@lru_cache(maxsize=1)
def _places() -> dict[str, tuple[float, float]]:
    """Longitude and latitude of the states without an outline, from the list that comes with the time zones."""
    from importlib.resources import files

    from app.calendar_facts import _codes

    drawn, three = {code for code, _rings, _holes in _outlines()}, {two: code for code, two in _codes().items()}
    found: dict[str, tuple[float, float]] = {}
    try:
        lines = files("tzdata").joinpath("zoneinfo").joinpath("zone.tab").read_text(encoding="utf-8").splitlines()
    except (OSError, ModuleNotFoundError):
        log_swallowed(_log, "reading the time zones' places")
        return found
    for line in lines:
        two, _tab, rest = line.partition("\t")
        at = re.match(r"([+-])(\d\d)(\d\d)(?:\d\d)?([+-])(\d{3})(\d\d)(?:\d\d)?\t", rest)
        code = three.get(two)
        if at and code and code not in drawn:
            degrees = lambda sign, whole, minutes: (-1 if sign == "-" else 1) * (int(whole) + int(minutes) / 60)
            found.setdefault(code, (degrees(*at.group(4, 5, 6)), degrees(*at.group(1, 2, 3))))
    return found


def _equal_earth(lons: np.ndarray, lats: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Šavrič, Patterson and Jenny (2018)."""
    a1, a2, a3, a4 = 1.340264, -.081106, .000893, .003796
    angle = np.arcsin(math.sqrt(3) / 2 * np.sin(np.radians(lats)))
    x = 2 * math.sqrt(3) * np.radians(lons) * np.cos(angle) / (3 * (9 * a4 * angle ** 8 + 7 * a3 * angle ** 6 + 3 * a2 * angle ** 2 + a1))
    return x, a4 * angle ** 9 + a3 * angle ** 7 + a2 * angle ** 3 + a1 * angle


def _around(lon: float, lat: float) -> Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]:
    """Lambert's equal-area projection with this point in the middle. What lies far on the other side is only kept out of the way."""
    middle = math.radians(lat)

    def project(lons: np.ndarray, lats: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        turn, high = np.radians(lons - lon), np.radians(lats)
        near = math.sin(middle) * np.sin(high) + math.cos(middle) * np.cos(high) * np.cos(turn)
        scale = np.sqrt(2 / (1 + np.maximum(near, -.6)))
        return scale * np.cos(high) * np.sin(turn), scale * (math.cos(middle) * np.sin(high) - math.sin(middle) * np.cos(high) * np.cos(turn))

    return project


def _frame(among: str) -> tuple[Callable[..., tuple[np.ndarray, np.ndarray]], tuple[float, float, float, float]]:
    """The projection and the corners of the picture in its measure: left, bottom, right, top."""
    if among not in _FRAMES:
        _x, y = _equal_earth(np.zeros(2), np.array([-56.0, 83.7]))
        edge = float(_equal_earth(np.array([180.0]), np.zeros(1))[0][0])
        return _equal_earth, (-edge, float(y[0]), edge, float(y[1]))
    west, south, east, north = _FRAMES[among]
    project = _around((west + east) / 2, (south + north) / 2)
    along, up = np.linspace(west, east, 25), np.linspace(south, north, 25)
    x, y = project(np.concatenate([along, along, np.full(25, west), np.full(25, east)]), np.concatenate([np.full(25, south), np.full(25, north), up, up]))
    return project, (float(x.min()), float(y.min()), float(x.max()), float(y.max()))


# ---------------------------------------------------------------------- the picture
def picture(title: str, rows: Sequence[dict[str, Any]], form: str, *, among: str = "world", members: Iterable[str] = (), subtitle: str = "", source: str = "") -> Path:
    """``rows``: {"code", "value"} of each country with a figure. ``members``: the countries of ``among``; the others stay in the background."""
    from PIL import Image, ImageDraw

    from app import charts

    light = charts._colours() is charts._LIGHT
    ours = set(members)
    values = {row["code"]: float(row["value"]) for row in rows if not ours or row["code"] in ours}
    if not values:
        raise charts.NotDrawn("A map needs a figure for at least one country.")
    groups = bands(values.values())
    colours, names = groups.colours(light), labels(form, groups)
    surface = charts._look["surface"]
    no_figure, beyond, border = charts._mix(surface, charts._look["muted"], .32), charts._mix(surface, charts._look["muted"], .13), charts._rgb(surface)
    project, (left, bottom, right, top) = _frame(among)
    room = charts.WIDTH - 32
    scale = min(room / (right - left), 440 / (top - bottom))
    high, start = (top - bottom) * scale, (room - (right - left) * scale) / 2
    times = charts._TIMES
    land = Image.new("RGB", (round(room * times), round(high * times)), surface)
    draw = ImageDraw.Draw(land)

    def points(ring: np.ndarray) -> list[tuple[float, float]]:
        x, y = project(ring[:, 0], ring[:, 1])
        return list(zip(((x - left) * scale + start) * times, (top - y) * scale * times))

    def ink(code: str) -> Any:
        return colours[groups.of(values[code])] if code in values else no_figure if not ours or code in ours else beyond

    for code, rings, holes in _outlines():
        if code == "ATA":
            continue
        for ring in rings:
            shape = points(ring)
            draw.polygon(shape, fill=ink(code))
            draw.line([*shape, shape[0]], fill=border, width=round(.7 * times), joint="curve")
        for hole in holes:
            draw.polygon(points(hole), fill=border)
    radius = 2.4 if among not in _FRAMES else 4.2
    for code, (lon, lat) in _places().items():
        if code not in values:
            continue
        x, y = points(np.array([[lon, lat]]))[0]
        for size, colour in ((radius + 1, border), (radius, ink(code))):
            draw.ellipse([x - size * times, y - size * times, x + size * times, y + size * times], fill=colour)
    missing = any(code not in values and code != "ATA" and (not ours or code in ours) for code, _rings, _holes in _outlines())
    sheet = charts._Sheet(charts.WIDTH, 62 + high + 34 + (26 if source else 10))
    head = sheet.heading(title, subtitle)
    sheet.picture.paste(land, (16 * times, round(head * times)))
    x, y = 16.0, head + high + 20
    for name, colour in [*zip(names, colours), *([("no figure", no_figure)] if missing else [])]:
        sheet.draw.rounded_rectangle([x * times, (y - 6) * times, (x + 12) * times, (y + 6) * times], radius=3 * times, fill=colour)
        sheet.text(x + 17, y, name, 11.5, ink="text", anchor="lm")
        x += 17 + sheet.length(name, 11.5) + 16
    if source:
        sheet.text(16, sheet.height - 12, sheet.fitted(source, charts.WIDTH - 32, 10.5), 10.5)
    return sheet.save(title + (" map" if among == "world" else f" map {among}"))


# ---------------------------------------------------------------------- the globe
def globe_layer(figures: Any, layer: str) -> dict[str, Any]:
    """The colours of the 3D globe for one figure ("figure:life_expectancy"): a group for each country, its figure in words, and the legend."""
    from app.country_figures import _TERRITORIES, FIGURES, said_value, unit_words

    figure = FIGURES[layer.removeprefix("figure:")]
    rows = figures.newest(layer.removeprefix("figure:"))
    groups = bands(row["value"] for row in rows)
    years = sorted({row["year"] for row in rows})
    states = sorted((row for row in rows if row["code"] not in _TERRITORIES), key=lambda row: -row["value"])
    place = {row["code"]: number for number, row in enumerate(states, 1)}
    name = figure.name[0].upper() + figure.name[1:]
    return {"title": name, "unit": "" if figure.form in ("usd", "percent") else unit_words(figure.form), "labels": labels(figure.form, groups), "split": groups.split,
            "basis": f"World Bank, series {figure.code}: the newest figure of each country", "years": f"{years[0]}–{years[-1]}" if len(years) > 1 else str(years[0]) if years else "",
            "bands": {row["code"]: groups.of(row["value"]) for row in rows},
            "words": {row["code"]: f"{name}: {said_value(figure.form, row['value'])} ({row['year']})" + (f", number {place[row['code']]} of {len(states)}" if row["code"] in place else "") for row in rows}}
