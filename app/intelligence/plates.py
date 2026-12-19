"""Tectonic plates: which plate a place is on, and the nearest plate boundary with its kind and speed (2026-12-19,
fifth gods-eye-view wave).

From the plate-boundary layer of github.com/bilawalsidhu/gods-eye-view (MIT), rewritten for HAYAT. The model is Peter
Bird's PB2002 ("An updated digital model of plate boundaries", Geochemistry Geophysics Geosystems 4(3), 1027, 2003,
doi:10.1029/2001GC000252): 52 plates, 13 deforming zones ("orogens"), and 5,824 boundary steps, each with its kind
and the relative motion of the plates on its two sides. HAYAT reads the GeoJSON conversion by Hugo Ahlenius (Nordpil)
and csterling at github.com/fraxen/tectonicplates, pinned to one commit, under the Open Data Commons Attribution
License 1.0 (ODC-By): "Peter Bird (2003), PB2002; GeoJSON by Hugo Ahlenius, Nordpil".

The steps file is 10 MB; HAYAT keeps only the fields it reads (a few hundred kB) and never stores the original.
Velocities are the model's long-term averages in millimetres a year. How far a place is from a boundary says nothing
about when an earthquake will happen there.
"""
from __future__ import annotations

import json
import math
from typing import Any

from app.intelligence.explore import bearing_deg, compass, derived, distance_km

COMMIT = "339b0c56563c118307b1f4542703047f5f698fae"
BASE = f"https://raw.githubusercontent.com/fraxen/tectonicplates/{COMMIT}/GeoJSON/"
PLATES, STEPS, OROGENS = BASE + "PB2002_plates.json", BASE + "PB2002_steps.json", BASE + "PB2002_orogens.json"
#: The model does not change; a month between reads is plenty.
TTL = 30 * 86400
#: PB2002's seven kinds of boundary step.
CLASSES = {"SUB": "subduction zone", "OCB": "oceanic convergent boundary", "CCB": "continental collision zone",
           "OSR": "oceanic spreading ridge", "CRB": "continental rift", "OTF": "oceanic transform fault",
           "CTF": "continental transform fault"}
CONVERGENT, DIVERGENT, TRANSFORM = {"SUB", "OCB", "CCB"}, {"OSR", "CRB"}, {"OTF", "CTF"}
CREDIT = "Peter Bird (2003), PB2002; GeoJSON by Hugo Ahlenius, Nordpil (ODC-By 1.0)"
TEXT_TYPES = {"application/json", "text/plain", "application/octet-stream"}


def condense_steps(content: bytes) -> list[list[Any]]:
    """Each boundary step as [start lon, start lat, end lon, end lat, kind, plates, speed, opening, sideways]: speed is the
    relative motion in mm/year, opening its part across the boundary (negative: closing), sideways its part along it
    (positive: right-lateral)."""
    data = json.loads(content)
    features = data.get("features") if isinstance(data, dict) else None
    if not isinstance(features, list) or not features:
        raise ValueError("The PB2002 boundary steps did not load.")
    found = []
    for feature in features:
        props = (feature or {}).get("properties") or {}
        try:
            row = [round(float(props["STARTLONG"]), 3), round(float(props["STARTLAT"]), 3), round(float(props["FINALLONG"]), 3),
                   round(float(props["FINALLAT"]), 3), str(props["STEPCLASS"]), str(props["PLATEBOUND"]),
                   round(float(props.get("VELOCITYLE") or 0), 1), round(float(props.get("VELOCITYDI") or 0), 1),
                   round(float(props.get("VELOCITYRI") or 0), 1)]
        except (KeyError, TypeError, ValueError):
            continue
        if row[4] in CLASSES and all(math.isfinite(value) for value in row[:4]):
            found.append(row)
    if not found:
        raise ValueError("The PB2002 boundary steps had no usable step.")
    return found


def _rings(geometry: dict[str, Any]) -> list[list[list[list[float]]]]:
    kind, coordinates = geometry.get("type"), geometry.get("coordinates") or []
    return [coordinates] if kind == "Polygon" else list(coordinates) if kind == "MultiPolygon" else []


def contains(geometry: dict[str, Any], lat: float, lon: float) -> bool:
    """Even-odd ray casting over each polygon (holes included), in longitude and latitude."""
    for polygon in _rings(geometry):
        inside = False
        for ring in polygon:
            for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
                if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / ((y2 - y1) or 1e-12) + x1:
                    inside = not inside
        if inside:
            return True
    return False


def to_segment_km(lat: float, lon: float, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance from a point to the arc between two points (cross-track where it falls on the arc)."""
    radius = 6371.0088
    d13 = distance_km(lat1, lon1, lat, lon) / radius
    d12 = distance_km(lat1, lon1, lat2, lon2) / radius
    if d12 < 1e-9:
        return d13 * radius
    angle = math.radians(bearing_deg(lat1, lon1, lat, lon) - bearing_deg(lat1, lon1, lat2, lon2))
    cross = math.asin(max(-1.0, min(1.0, math.sin(d13) * math.sin(angle))))
    if math.cos(angle) < 0:
        return d13 * radius
    along = math.acos(max(-1.0, min(1.0, math.cos(d13) / max(1e-12, math.cos(cross)))))
    if along > d12:
        return distance_km(lat2, lon2, lat, lon)
    return abs(cross) * radius


def motion(step: list[Any]) -> str:
    """The plates' relative motion in words, the part that defines the boundary's kind first."""
    speed, opening, sideways = step[6], step[7], step[8]
    if speed < .05:
        return "no measurable relative motion in the model"
    across = f"{abs(opening):g} mm a year {'apart' if opening > 0 else 'together'}" if abs(opening) >= .5 else ""
    along = f"{abs(sideways):g} mm a year sideways ({'right' if sideways > 0 else 'left'}-lateral)" if abs(sideways) >= .5 else ""
    parts = [along, across] if step[4] in TRANSFORM else [across, along]
    return f"moving {speed:g} mm a year relative to each other: " + ", ".join(part for part in parts if part)


def article(word: str) -> str:
    return "an" if word[:1].lower() in "aeiou" else "a"


def polylines(steps: list[list[Any]]) -> list[dict[str, Any]]:
    """Consecutive steps of the same kind and boundary joined into lines for the atlas; a step across the date line
    starts a new line (it would otherwise be drawn across the whole map)."""
    lines: list[dict[str, Any]] = []
    for step in steps:
        start, end = [step[0], step[1]], [step[2], step[3]]
        if abs(end[0] - start[0]) > 180:
            end = [end[0] - 360 if end[0] > start[0] else end[0] + 360, end[1]]
        last = lines[-1] if lines else None
        if (last and last["kind"] == step[4] and last["plates"] == step[5]
                and abs(last["points"][-1][0] - start[0]) < 1e-6 and abs(last["points"][-1][1] - start[1]) < 1e-6):
            last["points"].append(end)
        else:
            lines.append({"kind": step[4], "plates": step[5], "points": [start, end]})
    return lines


class TectonicPlates:
    def __init__(self, explore: Any) -> None:
        self.explore = explore

    def _steps(self) -> list[list[Any]]:
        return derived(self.explore, "pb2002-steps", STEPS, TTL, 16 * 1024 * 1024, TEXT_TYPES, condense_steps)

    def _features(self, key: str, url: str) -> list[dict[str, Any]]:
        data = self.explore._json(key, url, TTL, 2 * 1024 * 1024, disk=True)
        features = data.get("features") if isinstance(data, dict) else None
        if not isinstance(features, list) or not features:
            raise ValueError("The PB2002 plate model did not load.")
        return features

    def at(self, place: str = "here") -> dict[str, Any]:
        where = self.explore._place(place or "here")
        lat, lon = where["latitude"], where["longitude"]
        plates = self._features("pb2002-plates", PLATES)
        names = {str((feature.get("properties") or {}).get("Code")): str((feature.get("properties") or {}).get("PlateName"))
                 for feature in plates}
        plate = next(({"code": str(feature["properties"].get("Code")), "name": str(feature["properties"].get("PlateName"))}
                      for feature in plates if contains(feature.get("geometry") or {}, lat, lon)), None)
        try:
            orogen = next((str(feature["properties"].get("Name")) for feature in self._features("pb2002-orogens", OROGENS)
                           if contains(feature.get("geometry") or {}, lat, lon)), None)
        except ValueError:
            orogen = None
        ranked = sorted(((to_segment_km(lat, lon, step[1], step[0], step[3], step[2]), step) for step in self._steps()),
                        key=lambda pair: pair[0])
        boundaries, seen = [], set()
        for away, step in ranked:
            pair = frozenset(step[5].replace("\\", "-").replace("/", "-").split("-"))
            if pair in seen:
                continue
            seen.add(pair)
            mid_lat, mid_lon = (step[1] + step[3]) / 2, (step[0] + step[2]) / 2 if abs(step[0] - step[2]) < 180 else step[0]
            codes = [code for code in step[5].replace("\\", "-").replace("/", "-").split("-") if code]
            boundaries.append({"distance_km": round(away), "direction": compass(bearing_deg(lat, lon, mid_lat, mid_lon)),
                               "class": step[4], "kind": CLASSES[step[4]],
                               "plates": [names.get(code, code) for code in codes], "speed_mm_yr": step[6],
                               "motion": motion(step),
                               "type": "convergent" if step[4] in CONVERGENT else "divergent" if step[4] in DIVERGENT else "transform"})
            if len(boundaries) == 3:
                break
        return {"intelligence": True, "explore": "plates", "place": where["name"], "plate": plate, "orogen": orogen,
                "boundaries": boundaries, "source": CREDIT,
                "basis": "Long-term model velocities from PB2002 (2003). The model has plate boundaries only: smaller "
                         "faults inside the plates are not in it, and distance to a boundary says nothing about when an "
                         "earthquake will happen."}

    def layer(self) -> dict[str, Any]:
        """The atlas's plate-boundary layer: the boundaries as lines, each with its kind."""
        lines = polylines(self._steps())
        try:
            names = {str((feature.get("properties") or {}).get("Code")): str((feature.get("properties") or {}).get("PlateName"))
                     for feature in self._features("pb2002-plates", PLATES)}
        except ValueError:
            names = {}
        return {"lines": lines, "count": len(lines), "kinds": CLASSES, "names": names, "source": CREDIT}


PLATE_TOOLS = ("tectonic_plates",)


def register_plate_tools(registry: Any, plates: TectonicPlates) -> None:
    registry.register("tectonic_plates", "Which tectonic plate a place is on, whether it lies in a deforming zone, and the "
                      "nearest plate boundaries with their kind (subduction, ridge, rift, transform, collision), the plates "
                      "on each side and how fast they move (PB2002 model).",
                      {"type": "object", "properties": {"place": {"type": "string", "maxLength": 200}},
                       "required": [], "additionalProperties": False}, "low", "public_web_read", plates.at)


def report_lines(value: dict[str, Any]) -> list[str]:
    place, plate = value["place"], value.get("plate")
    lines = [f"{place} is on the {plate['name']} plate" if plate else f"{place} is not inside any PB2002 plate outline"]
    if value.get("orogen"):
        lines[0] += f", inside the {value['orogen']} deforming zone (where the plates' edges are smeared over a wide area)"
    lines[0] += " (PB2002 model):"
    for item in value["boundaries"]:
        lines.append(f"• {item['distance_km']:,} km {item['direction']}: {article(item['kind'])} {item['kind']} between "
                     f"{' and '.join(item['plates'])}, {item['motion']}.")
    lines.append(value["basis"])
    lines.append(f"Source: {value['source']}.")
    return lines
