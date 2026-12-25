"""Ground height anywhere on Earth, and how much a trip between two places climbs.

Added 2026-11-08 from the terrain-heights proxy of github.com/bilawalsidhu/gods-eye-view (MIT).
Before this HAYAT knew heights only inside the United States (USGS EPQS, live.py).

| Feature | Source | Licence |
|---|---|---|
| Height above sea level | Re:Earth Terrain heights API (terrain.reearth.land/heights.json) | Mapterhorn DEM CC BY 4.0; EGM2008 geoid public domain (NGA) |
| A mountain's surveyed height | Wikidata P2044 | CC0 |

Re:Earth Terrain is keyless, needs no signup and asks only that one client does not dominate
its traffic ("we may add rate limits without notice"). HAYAT therefore asks once per question
with at most 64 points, and keeps every answer on disk for 30 days: terrain does not move. The
DEM is Mapterhorn's blend of Copernicus GLO-30, NASADEM and others (roughly 30 m cells), so a
summit reads lower than its surveyed height and there are no sea-floor depths. "How high is Mount
Rainier?" is therefore answered with the surveyed height, and the model's own reading beside it.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from typing import Any, Callable
from urllib.parse import urlencode

from app.intelligence.explore import distance_km
from app.logging import log_swallowed

_log = logging.getLogger(__name__)

HEIGHTS = "https://terrain.reearth.land/heights.json"
CREDIT = "Re:Earth Terrain · Mapterhorn (CC BY 4.0)"
MAX_POINTS = 64
#: Terrain does not move; one answer is kept a month.
TTL = 30 * 86400
#: Lowest and highest dry land on Earth with room for model noise; anything outside is not a height.
LOWEST, HIGHEST = -500.0, 9000.0


#: Names that say the place is a mountain.
_SUMMIT = re.compile(r"(?i)^\s*(?:the\s+)?(?:(?:summit|top|peak)\s+of\s+)?(?P<name>(?:mount|mt\.?|mont|monte|ben|pico|piz|cerro|volc[aá]n)\s+\S.*|.+\s(?:mountain|peak|volcano))\s*$"
                     r"|^\s*(?:the\s+)?(?:summit|top|peak)\s+of\s+(?P<other>\S.*)$")


def great_circle(lat1: float, lon1: float, lat2: float, lon2: float, count: int) -> list[tuple[float, float]]:
    """count evenly spaced points from the first place to the second, both ends included."""
    p1, l1, p2, l2 = map(math.radians, (lat1, lon1, lat2, lon2))
    a = (math.cos(p1) * math.cos(l1), math.cos(p1) * math.sin(l1), math.sin(p1))
    b = (math.cos(p2) * math.cos(l2), math.cos(p2) * math.sin(l2), math.sin(p2))
    omega = math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b)))))
    points = []
    for index in range(count):
        t = index / (count - 1)
        if omega < 1e-9:
            x, y, z = a
        else:
            s1, s2 = math.sin((1 - t) * omega) / math.sin(omega), math.sin(t * omega) / math.sin(omega)
            x, y, z = (s1 * a[i] + s2 * b[i] for i in range(3))
        points.append((math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))))
    return points


def climb(heights: list[float]) -> tuple[float, float]:
    """Total ascent and descent along sampled heights (metres)."""
    up = sum(max(0.0, b - a) for a, b in zip(heights, heights[1:]))
    down = sum(max(0.0, a - b) for a, b in zip(heights, heights[1:]))
    return up, down


def feet(metres: float) -> int:
    return round(metres / 0.3048)


class Terrain:
    def __init__(self, explore: Any) -> None:
        self.explore = explore
        #: (name, near) -> a mountain with its surveyed height (live.wikidata_summit); set by the runtime.
        self.summits: Callable[[str, tuple[float, float] | None], dict[str, Any] | None] | None = None

    def heights(self, points: list[tuple[float, float]]) -> list[dict[str, float]]:
        """Heights above mean sea level for (latitude, longitude) points, in one request."""
        if not points or len(points) > MAX_POINTS:
            raise ValueError(f"Ask for 1 to {MAX_POINTS} points at a time.")
        query = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in points)
        key = "terrain-" + hashlib.sha1(query.encode(), usedforsecurity=False).hexdigest()[:20]
        data = self.explore._json(key, HEIGHTS + "?" + urlencode({"points": query}), TTL, 1024 * 1024, disk=True)
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list) or len(results) != len(points):
            raise ValueError("Re:Earth Terrain answered without a height for every point.")
        found = []
        for row in results:
            elevation, geoid = (row or {}).get("elevation"), (row or {}).get("geoid")
            if not isinstance(elevation, (int, float)) or not math.isfinite(elevation) or not LOWEST <= elevation <= HIGHEST:
                raise ValueError("Re:Earth Terrain sent a height that is not a height on Earth.")
            found.append({"elevation_m": round(float(elevation), 1),
                          "geoid_m": round(float(geoid), 1) if isinstance(geoid, (int, float)) and math.isfinite(geoid) else None})
        return found

    def elevation(self, place: str = "here", to: str = "", samples: int = 32) -> dict[str, Any]:
        peak = None if (to or "").strip() else self._peak(place)
        start = peak or self.explore._place(place)
        base = {"intelligence": True, "source": f"{CREDIT}; EGM2008 geoid (NGA, public domain)",
                "basis": "Ground height above mean sea level from a global terrain model of roughly 30 m cells, at the "
                         "point the place name resolves to. Summits read lower than their surveyed height, buildings are "
                         "not included, and the sea reads 0 m (no sea-floor depths). Not for navigation or safety-critical use."}
        if not (to or "").strip():
            height = self.heights([(start["latitude"], start["longitude"])])[0]
            found = {**base, "explore": "elevation", "place": start["name"], "latitude": start["latitude"],
                     "longitude": start["longitude"], **height, "elevation_ft": feet(height["elevation_m"]),
                     "sea_or_sea_level": height["elevation_m"] == 0}
            if peak:
                found |= {"surveyed_m": peak["height_m"], "surveyed_ft": feet(peak["height_m"]), "about": peak.get("description") or "",
                          "source": f"{peak['source']}; {base['source']}"}
            return found
        end = self.explore._place(to)
        length = distance_km(start["latitude"], start["longitude"], end["latitude"], end["longitude"])
        if length > 2000:
            raise ValueError(f"{start['name']} to {end['name']} is {length:,.0f} km; a height profile is offered up to 2,000 km.")
        count = max(8, min(int(samples), MAX_POINTS)) if length >= .2 else 2
        path = great_circle(start["latitude"], start["longitude"], end["latitude"], end["longitude"], count)
        heights = [item["elevation_m"] for item in self.heights(path)]
        up, down = climb(heights)
        step = length / (count - 1)
        top, bottom = max(range(count), key=heights.__getitem__), min(range(count), key=heights.__getitem__)
        return {**base, "explore": "elevation_profile", "place": start["name"], "to": end["name"],
                "distance_km": round(length, 1), "step_km": round(step, 2),
                "start_m": heights[0], "end_m": heights[-1], "net_m": round(heights[-1] - heights[0], 1),
                "climb_m": round(up), "descent_m": round(down),
                "highest": {"elevation_m": heights[top], "at_km": round(top * step, 1)},
                "lowest": {"elevation_m": heights[bottom], "at_km": round(bottom * step, 1)},
                "profile": [{"at_km": round(index * step, 2), "elevation_m": value} for index, value in enumerate(heights)],
                "note": f"Sampled every {step:.2f} km in a straight line (not along roads); rises and dips between samples "
                        "are not counted."}


    def _peak(self, place: str) -> dict[str, Any] | None:
        """The mountain asked about with its measured height; None for any other place, or when none is recorded or can be asked."""
        text, _, where = (place or "").partition(",")
        named = _SUMMIT.match(text)
        if named is None or self.summits is None:
            return None
        name = re.sub(r"(?i)^mt\.?\s+", "Mount ", (named["name"] or named["other"]).strip())
        try:
            near = None
            if where.strip():                                             # "Mount Washington, Kentucky" says which one is meant
                spot = self.explore._place(place)
                near = (spot["latitude"], spot["longitude"])
            return self.summits(name, near) or (self.summits(bare, near) if (bare := re.sub(r"(?i)^mount\s+", "", name)) != name else None)
        except Exception:
            log_swallowed(_log, "reading a mountain's surveyed height")
            return None


TERRAIN_TOOLS = ("place_elevation",)


def register_terrain_tools(registry: Any, terrain: Terrain) -> None:
    registry.register("place_elevation", "Height above sea level of any place on Earth (Re:Earth Terrain / Mapterhorn), or, "
                      "with 'to', a straight-line height profile between two places: climb, descent, highest and lowest point.",
                      {"type": "object", "properties": {"place": {"type": "string", "maxLength": 200},
                                                        "to": {"type": "string", "maxLength": 200},
                                                        "samples": {"type": "integer", "minimum": 8, "maximum": MAX_POINTS}},
                       "required": [], "additionalProperties": False},
                      "low", "public_web_read", terrain.elevation)


def report_lines(value: dict[str, Any]) -> list[str]:
    if value["explore"] == "elevation":
        metres = value["elevation_m"]
        if value.get("surveyed_m"):
            about = f" ({value['about']})" if value.get("about") else ""
            return [f"{value['place']}{about} is {value['surveyed_m']:,.0f} m ({value['surveyed_ft']:,} ft) high.",
                    f"That is the surveyed height Wikidata records. The terrain model reads {metres:,.0f} m at its point on the map, "
                    f"{value['latitude']:.4f}, {value['longitude']:.4f}. {CREDIT}."]
        if value.get("sea_or_sea_level"):
            line = f"{value['place']} reads 0 m: at sea level or over water (this model has no sea-floor depths)."
        elif metres < 0:
            line = f"The ground at {value['place']} is {-metres:,.0f} m ({-value['elevation_ft']:,} ft) below sea level."
        else:
            line = f"The ground at {value['place']} is {metres:,.0f} m ({value['elevation_ft']:,} ft) above sea level."
        return [line, f"Point {value['latitude']:.4f}, {value['longitude']:.4f}. {CREDIT}."]
    if value["explore"] == "elevation_profile":
        return [f"{value['place']} ({value['start_m']:,.0f} m) to {value['to']} ({value['end_m']:,.0f} m), "
                f"{value['distance_km']:,} km in a straight line: climbs {value['climb_m']:,} m and descends {value['descent_m']:,} m "
                f"in total (net {value['net_m']:+,.0f} m).",
                f"Highest {value['highest']['elevation_m']:,.0f} m at {value['highest']['at_km']:g} km; lowest "
                f"{value['lowest']['elevation_m']:,.0f} m at {value['lowest']['at_km']:g} km.",
                value["note"] + f" {CREDIT}."]
    return []
