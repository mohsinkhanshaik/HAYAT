"""How far you can get from a place in a given time: walking, cycling or driving areas from Valhalla (2026-12-19,
fifth gods-eye-view wave).

From the Valhalla routing of github.com/bilawalsidhu/gods-eye-view (MIT), rewritten for HAYAT. Valhalla is an
open-source routing engine; FOSSGIS e.V. runs a public instance for the OpenStreetMap community
(valhalla1.openstreetmap.de; no robots.txt). Its policy (routing.openstreetmap.de/about.html) asks for a valid User-Agent,
at most one request a second, no scraping or heavy use, and the attribution with a link to fix the map. HAYAT asks only
when the owner asks, keeps each answer ten minutes, and spaces requests to that host by a second (access_routes).
Routes come from OpenStreetMap data (ODbL).

The area is a typical-conditions estimate from the road and path network: no live traffic, no waiting at crossings.
"""
from __future__ import annotations

import json
import math
from typing import Any
from urllib.parse import quote

from app.intelligence.explore import bearing_deg, compass, distance_km

ISOCHRONE = "https://valhalla1.openstreetmap.de/isochrone?json="
#: HAYAT's words → Valhalla's costing models.
MODES = {"walk": "pedestrian", "bike": "bicycle", "car": "auto"}
MODE_WORDS = {"walk": "walk", "walking": "walk", "foot": "walk", "on foot": "walk", "pedestrian": "walk",
              "bike": "bike", "cycle": "bike", "cycling": "bike", "bicycle": "bike", "by bike": "bike",
              "car": "car", "drive": "car", "driving": "car", "auto": "car", "by car": "car"}
#: Each answer is kept ten minutes, as the policy asks for no repeated requests.
TTL = 600
MAX_MINUTES = 60
CREDIT = "Routing: Valhalla on the FOSSGIS server (routing.openstreetmap.de) · © OpenStreetMap contributors (ODbL)"
FIX_THE_MAP = "https://www.openstreetmap.org/fixthemap"


def mode_name(value: str) -> str:
    return MODE_WORDS.get(" ".join(str(value or "walk").lower().split()), "")


def request_url(lat: float, lon: float, mode: str, minutes: int) -> str:
    body = {"locations": [{"lat": round(lat, 5), "lon": round(lon, 5)}], "costing": MODES[mode],
            "contours": [{"time": minutes}], "polygons": True, "denoise": 0.5,
            "generalize": 20 if mode == "walk" else 50 if mode == "bike" else 150}
    return ISOCHRONE + quote(json.dumps(body, separators=(",", ":")))


def outer_rings(data: Any) -> list[list[list[float]]]:
    """The outer ring of every polygon in Valhalla's answer (holes are left out of the reach, kept out of the area)."""
    features = data.get("features") if isinstance(data, dict) else None
    if not isinstance(features, list):
        message = data.get("error") if isinstance(data, dict) else None
        raise ValueError("Valhalla did not return an area" + (f": {str(message)[:160]}" if message else "."))
    rings = []
    for feature in features:
        geometry = (feature or {}).get("geometry") or {}
        polygons = ([geometry.get("coordinates")] if geometry.get("type") == "Polygon"
                    else geometry.get("coordinates") if geometry.get("type") == "MultiPolygon" else [])
        for polygon in polygons or []:
            if polygon and len(polygon[0]) >= 4:
                rings.append([[float(x), float(y)] for x, y, *_rest in polygon[0]])
    if not rings:
        raise ValueError("Valhalla returned no area: the place may be off the road and path network.")
    return rings


def area_km2(ring: list[list[float]]) -> float:
    """Area of a ring by the shoelace formula on a local equal-area projection (good to about 1 % at these sizes)."""
    lat0 = math.radians(sum(point[1] for point in ring) / len(ring))
    radius = 6371.0088
    points = [(math.radians(lon) * radius * math.cos(lat0), math.radians(lat) * radius) for lon, lat in ring]
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]))) / 2


class Reach:
    def __init__(self, explore: Any) -> None:
        self.explore = explore

    def area(self, place: str = "here", minutes: int = 15, mode: str = "walk") -> dict[str, Any]:
        where = self.explore._place(place or "here")
        return self.around(where["latitude"], where["longitude"], minutes, mode, where["name"])

    def around(self, lat: float, lon: float, minutes: int = 15, mode: str = "walk", name: str = "") -> dict[str, Any]:
        travel = mode_name(mode)
        if not travel:
            raise ValueError("Travel on foot, by bike or by car.")
        minutes = int(minutes or 15)
        if not 1 <= minutes <= MAX_MINUTES:
            raise ValueError(f"Ask for 1 to {MAX_MINUTES} minutes.")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Give a point with a latitude and longitude.")
        url = request_url(lat, lon, travel, minutes)
        rings = outer_rings(self.explore._json(f"valhalla-{travel}-{minutes}-{lat:.4f},{lon:.4f}", url, TTL, 4 * 1024 * 1024))
        sectors: dict[str, float] = {}
        farthest = (0.0, "N")
        for ring in rings:
            for x, y in ring:
                away = distance_km(lat, lon, y, x)
                heading = compass(bearing_deg(lat, lon, y, x))
                sectors[heading] = max(sectors.get(heading, 0.0), away)
                if away > farthest[0]:
                    farthest = (away, heading)
        total = sum(area_km2(ring) for ring in rings)
        return {"intelligence": True, "explore": "reach", "place": name or f"{lat:.4f}, {lon:.4f}", "latitude": lat,
                "longitude": lon, "mode": travel, "minutes": minutes, "area_km2": round(total, 2),
                "farthest_km": round(farthest[0], 2), "farthest_direction": farthest[1],
                "by_direction": {heading: round(sectors[heading], 2) for heading in ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
                                 if heading in sectors},
                "polygons": [ring[:2000] for ring in rings[:20]], "source": CREDIT, "fix_the_map": FIX_THE_MAP,
                "basis": "Typical conditions over the road and path network: no live traffic, no waiting at crossings "
                         "or junctions."}


REACH_TOOLS = ("travel_reach",)


def register_reach_tools(registry: Any, reach: Reach) -> None:
    registry.register("travel_reach", "The area reachable from a place within a number of minutes on foot, by bike or by "
                      "car (Valhalla on OpenStreetMap): its size, the farthest point and how far it reaches in each "
                      "direction.",
                      {"type": "object", "properties": {"place": {"type": "string", "maxLength": 200},
                                                        "minutes": {"type": "integer", "minimum": 1, "maximum": MAX_MINUTES},
                                                        "mode": {"enum": ["walk", "bike", "car"]}},
                       "required": [], "additionalProperties": False}, "low", "public_web_read", reach.area)


def report_lines(value: dict[str, Any]) -> list[str]:
    way = {"walk": "walk", "bike": "cycle", "car": "drive"}[value["mode"]]
    lines = [f"In {value['minutes']} minutes you can {way} about {value['farthest_km']:g} km from {value['place']} at most "
             f"(farthest to the {value['farthest_direction']}); the area you can reach covers {value['area_km2']:g} km²."]
    if value["by_direction"]:
        lines.append("Reach by direction: " + ", ".join(f"{heading} {km:g} km" for heading, km in value["by_direction"].items()) + ".")
    lines.append(value["basis"])
    lines.append(f"{value['source']}. A road or path missing? Fix the map: {value['fix_the_map']}")
    return lines
