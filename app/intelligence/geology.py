"""The rocks under a place, from Macrostrat's geologic map (2026-12-19, fifth gods-eye-view wave).

From the geology layer of github.com/bilawalsidhu/gods-eye-view (MIT), rewritten for HAYAT. Macrostrat
(macrostrat.org, University of Wisconsin–Madison) joins geologic maps from their publishers into one map at four
scales, from world maps to detailed local ones, and answers "what is mapped at this point" through a keyless API
(robots.txt closes only its location pages and /dev/) under CC BY 4.0, as each answer itself states. Every map unit
keeps the citation of the map it came from.

A geologic map shows the bedrock or surface deposits at the map's scale: a building site can differ (fill, soil,
faults too small to draw). Not a site survey.
"""
from __future__ import annotations

import math
from typing import Any

API = "https://macrostrat.org/api/v2/geologic_units/map?lat={lat:.5f}&lng={lon:.5f}&response=long"
#: A point's map units do not change; a day keeps repeat questions free.
TTL = 86400
#: Macrostrat's map scales, most detailed first.
SCALES = ("large", "medium", "small", "tiny")
CREDIT = "Macrostrat (macrostrat.org), CC BY 4.0; geologic maps from their original publishers"


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _text(value: Any, limit: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0] + "…"


def years(oldest: float | None, youngest: float | None) -> str:
    """An age range in plain words: millions of years for rock, thousands for young deposits."""
    if oldest is None:
        return ""
    def one(value: float) -> str:
        if value >= 1:
            return f"{value:,.0f}" if value >= 10 else f"{value:.1f}"
        thousands = value * 1000
        return f"{thousands:,.0f} thousand" if thousands >= 100 else f"{thousands:.1f}".rstrip("0").rstrip(".") + " thousand"
    if youngest is None or abs(oldest - youngest) < 1e-6:
        return f"about {one(oldest)} {'million ' if oldest >= 1 else ''}years old"
    if oldest >= 1 and youngest >= 1:
        return f"{one(oldest)} to {one(youngest)} million years old"
    if oldest < 1:
        return f"{one(oldest)} to {one(youngest)} years old" if youngest > 0 else f"younger than {one(oldest)} years"
    return f"{one(oldest)} million years old to " + (f"{one(youngest)} years old" if youngest > 0 else "the present")


def units(data: Any) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """The map units at the point, most detailed scale first, and the citations of their maps."""
    answer = data.get("success") if isinstance(data, dict) else None
    if not isinstance(answer, dict) or not isinstance(answer.get("data"), list):
        message = (data.get("error") or {}).get("message") if isinstance(data, dict) and isinstance(data.get("error"), dict) else None
        raise ValueError("Macrostrat did not answer" + (f": {str(message)[:160]}" if message else "."))
    refs = {str(key): _text(value, 240) for key, value in (answer.get("refs") or {}).items()}
    found = []
    for item in answer["data"]:
        if not isinstance(item, dict):
            continue
        oldest, youngest = _number(item.get("b_age")), _number(item.get("t_age"))
        top, bottom = str(item.get("t_int_name") or ""), str(item.get("b_int_name") or "")
        period = (str(item.get("best_int_name") or "") or (top or bottom if top == bottom or not (top and bottom)
                                                           else f"{bottom} to {top}"))
        found.append({"name": _text(item.get("name"), 120) or "Unnamed unit", "rock": _text(item.get("lith"), 160),
                      "period": period, "age": years(oldest, youngest), "oldest_ma": oldest, "youngest_ma": youngest,
                      "description": _text(item.get("descrip") or item.get("comments"), 300),
                      "scale": str(item.get("scale") or ""), "map": refs.get(str(item.get("source_id")), ""),
                      "colour": str(item.get("color") or "")})
    found.sort(key=lambda unit: SCALES.index(unit["scale"]) if unit["scale"] in SCALES else len(SCALES))
    return found, refs


class Geology:
    def __init__(self, explore: Any) -> None:
        self.explore = explore

    def at(self, place: str = "here") -> dict[str, Any]:
        where = self.explore._place(place or "here")
        lat, lon = where["latitude"], where["longitude"]
        data = self.explore._json(f"macrostrat-{lat:.4f},{lon:.4f}", API.format(lat=lat, lon=lon), TTL, 2 * 1024 * 1024)
        found, _refs = units(data)
        return {"intelligence": True, "explore": "geology", "place": where["name"], "latitude": lat, "longitude": lon,
                "units": found[:4], "source": CREDIT,
                "basis": "A geologic map shows the bedrock or surface deposits at the map's scale; a site can differ "
                         "(fill, soil, small faults). Not a site survey."}


GEOLOGY_TOOLS = ("geology_at",)


def register_geology_tools(registry: Any, geology: Geology) -> None:
    registry.register("geology_at", "The rocks mapped under a place (Macrostrat's geologic map, worldwide, detailed in "
                      "North America and some other regions): the unit's name, rock type, geological period and age, and "
                      "the map it comes from.",
                      {"type": "object", "properties": {"place": {"type": "string", "maxLength": 200}},
                       "required": [], "additionalProperties": False}, "low", "public_web_read", geology.at)


def report_lines(value: dict[str, Any]) -> list[str]:
    place, found = value["place"], value["units"]
    if not found:
        return [f"Macrostrat has no geologic map unit at {place}: open ocean, or not yet mapped there."]
    first = found[0]
    lines = [f"Under {place} (Macrostrat, {first['scale'] or 'unknown'}-scale map): {first['name']}"
             + (f" ({first['rock']})" if first["rock"] and first["rock"].lower() not in first["name"].lower() else "")
             + (f"; {first['period']}" if first["period"] else "") + (f", {first['age']}" if first["age"] else "") + "."]
    if first["description"]:
        lines.append(first["description"])
    broader = [unit for unit in found[1:] if unit["name"] != first["name"]]
    if broader:
        lines.append("On broader maps:")
        lines.extend(f"• {unit['name']}" + (f" ({unit['rock']})" if unit["rock"] and unit["rock"].lower() not in unit["name"].lower() else "")
                     + (f", {unit['period']}" if unit["period"] else "") + f" · {unit['scale']} scale" for unit in broader[:3])
    if first["map"]:
        lines.append(f"Map: {first['map']}")
    lines.append(value["basis"])
    lines.append(f"Source: {value['source']}.")
    return lines
