"""Offshore sites in European seas: wind farms, oil and gas installations, historic shipwrecks and dumped munitions
(2026-12-19, fifth gods-eye-view wave).

From the EMODnet layers of github.com/bilawalsidhu/gods-eye-view (MIT), rewritten for HAYAT. The European Marine
Observation and Data Network's Human Activities portal publishes these layers through a keyless WFS
(ows.emodnet-humanactivities.eu; no robots.txt, and "Fees: NONE, AccessConstraints: NONE" in its capabilities) under
CC BY 4.0. Each layer is compiled about once a year from national sources; the compiler of each is credited.

Coverage is the European sea basins (the North-East Atlantic, the North, Baltic, Mediterranean and Black Seas), as
reported by the countries that send data. A site missing here may still exist.

Shipwreck records keep the vessel's name, type, year and depth only: their free-text accounts sometimes name people
(crew, finders), and HAYAT never identifies people.
"""
from __future__ import annotations

import math
from typing import Any
from urllib.parse import urlencode

from app.intelligence.explore import bearing_deg, bounds as map_bounds, compass, distance_km, inside

WFS = "https://ows.emodnet-humanactivities.eu/wfs"
#: kind → (WFS layer, fields kept, plain name, who compiled it for EMODnet)
LAYERS: dict[str, tuple[str, tuple[str, ...], str, str]] = {
    "wind_farms": ("emodnet:windfarms", ("name", "country", "n_turbines", "power_mw", "status", "year", "type_inst"),
                   "offshore wind farms", "compiled by CETMAR"),
    "platforms": ("emodnet:platforms", ("name", "country", "current_status", "category", "function", "operator",
                                        "primary_production", "water_depth"),
                  "oil and gas installations", "compiled by Cogea"),
    "wrecks": ("emodnet:heritageshipwrecks", ("name", "country", "sink_yr", "obj_type", "depth_info", "statutory",
                                              "source_inf"),
               "historic shipwrecks", "from SHOM, Ireland's National Monuments Service, Historic England and the Oxford "
                                      "Roman Economy Project"),
    "munitions": ("emodnet:munitions", ("munition_type", "description", "thedate"),
                  "dumped munitions sites", "compiled by CETMAR"),
}
KINDS = tuple(LAYERS)


def credit(kind: str) -> str:
    _layer, _fields, title, compiler = LAYERS[kind]
    return f"EMODnet Human Activities, {title} ({compiler}), CC BY 4.0"
#: The layers change about once a year; a week keeps the reads few.
TTL = 7 * 86400
#: The European sea basins EMODnet covers, roughly: a place outside this box is outside its coverage.
EUROPE = (25.0, -45.0, 82.0, 50.0)
#: Most points the atlas draws in one view (each kind gets its share, the nearest to the view's centre first).
LAYER_LIMIT = 4000


def layer_url(kind: str) -> str:
    layer, fields, _title, _compiler = LAYERS[kind]
    return WFS + "?" + urlencode({"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": layer,
                                  "OUTPUTFORMAT": "application/json", "SRSNAME": "EPSG:4326",
                                  "PROPERTYNAME": ",".join(fields + ("the_geom",))})


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _text(value: Any, limit: int = 160) -> str:
    text = " ".join(str(value or "").split())
    return "" if text.lower() in ("", "n/a", "none", "null", "unknown", "unknown description") else text[:limit]


def _name(value: Any, fallback: str) -> str:
    """A site's name, with names written all in capitals ("CRUDEN BAY TANKS") put in title case."""
    text = _text(value, 90)
    if not text:
        return fallback
    return text.title() if text.isupper() else text


def rows(kind: str, data: Any) -> list[dict[str, Any]]:
    """One layer's features as plain rows: kind, position and the kept fields, cleaned. Features without a point are
    skipped (every layer used here is points)."""
    features = data.get("features") if isinstance(data, dict) else None
    if not isinstance(features, list):
        raise ValueError(f"EMODnet's {LAYERS[kind][2]} layer did not load.")
    found = []
    for feature in features:
        geometry = (feature or {}).get("geometry") or {}
        coordinates = geometry.get("coordinates") if geometry.get("type") == "Point" else None
        if not isinstance(coordinates, list) or len(coordinates) < 2:
            continue
        longitude, latitude = _number(coordinates[0]), _number(coordinates[1])
        if longitude is None or latitude is None or not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue
        props = feature.get("properties") or {}
        row: dict[str, Any] = {"kind": kind, "latitude": round(latitude, 5), "longitude": round(longitude, 5)}
        if kind == "wind_farms":
            row.update(name=_name(props.get("name"), "Unnamed wind farm"), country=_text(props.get("country"), 40),
                       status=_text(props.get("status"), 30), power_mw=_number(props.get("power_mw")),
                       turbines=_number(props.get("n_turbines")), year=_text(props.get("year"), 8),
                       foundation=_text(props.get("type_inst"), 40))
        elif kind == "platforms":
            row.update(name=_name(props.get("name"), "Unnamed installation"), country=_text(props.get("country"), 40),
                       status=_text(props.get("current_status"), 30), category=_text(props.get("category"), 60),
                       function=_text(props.get("function"), 60), production=_text(props.get("primary_production"), 40),
                       operator=_text(props.get("operator"), 60), water_depth_m=_number(props.get("water_depth")))
        elif kind == "wrecks":
            row.update(name=_name(props.get("name"), "Unnamed wreck"), country=_text(props.get("country"), 40),
                       sunk=_text(props.get("sink_yr"), 12), vessel=_text(props.get("obj_type"), 90),
                       depth=_text(props.get("depth_info"), 30), protection=_text(props.get("statutory"), 60),
                       recorded_by=_text(props.get("source_inf"), 60))
        else:
            row.update(munition=_text(props.get("munition_type"), 40) or "Unknown",
                       description=_text(props.get("description"), 200), recorded=_text(props.get("thedate"), 12))
        found.append(row)
    return found


def label(row: dict[str, Any]) -> str:
    """A short plain line for one site, used in replies and on the atlas."""
    kind = row["kind"]
    if kind == "wind_farms":
        size = " · ".join(part for part in (f"{row['power_mw']:g} MW" if row.get("power_mw") else "",
                                            f"{row['turbines']:g} turbines" if row.get("turbines") else "") if part)
        return " · ".join(part for part in (row["name"], (row.get("status") or "status not given").lower(), size,
                                            f"since {row['year']}" if row.get("year") and row.get("status") == "Production"
                                            else f"year {row['year']}" if row.get("year") else "") if part)
    if kind == "platforms":
        what = next((value for value in (row.get("function"), row.get("category"))
                     if value and value.lower() != row["name"].lower()), "installation")
        return " · ".join(part for part in (row["name"], what.lower(), (row.get("status") or "").lower(),
                                            row.get("production") or "", f"operator {row['operator']}" if row.get("operator") else "",
                                            f"{row['water_depth_m']:g} m of water" if row.get("water_depth_m") else "") if part)
    if kind == "wrecks":
        return " · ".join(part for part in (row["name"], row.get("vessel") or "", f"sank {row['sunk']}" if row.get("sunk") else "",
                                            f"depth {row['depth']} m" if row.get("depth") else "",
                                            (row.get("protection") or "").lower()) if part)
    return " · ".join(part for part in (f"{row['munition']} munitions", row.get("description") or "",
                                        f"recorded {row['recorded']}" if row.get("recorded") else "") if part)


class EuropeanSeas:
    def __init__(self, explore: Any) -> None:
        self.explore = explore

    def _rows(self, kind: str) -> list[dict[str, Any]]:
        return rows(kind, self.explore._json(f"emodnet-{kind}", layer_url(kind), TTL, 12 * 1024 * 1024, disk=True))

    def around(self, place: str = "here", radius_km: float = 50, kind: str = "all", limit: int = 8) -> dict[str, Any]:
        where = self.explore._place(place or "here")
        lat, lon = where["latitude"], where["longitude"]
        radius = max(1.0, min(500.0, float(radius_km or 50)))
        limit = max(1, min(50, int(limit or 8)))
        kinds = KINDS if kind in (None, "", "all") else (kind,)
        if any(name not in LAYERS for name in kinds):
            raise ValueError("Ask for wind_farms, platforms, wrecks, munitions or all.")
        groups, unavailable = [], []
        for name in kinds:
            try:
                found = self._rows(name)
            except Exception as exc:
                unavailable.append(f"{LAYERS[name][2]} ({type(exc).__name__})")
                continue
            near = []
            for row in found:
                away = distance_km(lat, lon, row["latitude"], row["longitude"])
                if away <= radius:
                    near.append({**row, "distance_km": round(away, 1),
                                 "direction": compass(bearing_deg(lat, lon, row["latitude"], row["longitude"]))})
            near.sort(key=lambda row: row["distance_km"])
            groups.append({"kind": name, "title": LAYERS[name][2], "count": len(near), "items": near[:limit],
                           "credit": credit(name)})
        if not groups:
            raise ValueError("EMODnet did not answer for any layer: " + "; ".join(unavailable) + ".")
        south, west, north, east = EUROPE
        return {"intelligence": True, "explore": "offshore", "place": where["name"], "radius_km": radius,
                "groups": groups, "unavailable": unavailable,
                "covered": inside(lat, lon, south, west, north, east),
                "source": "EMODnet Human Activities (European Marine Observation and Data Network), CC BY 4.0",
                "basis": "Compiled yearly from what each country reports: a site missing here may still exist, and "
                         "positions of old wrecks and dumped munitions can be approximate. Not for navigation."}

    def layer(self, south: float, west: float, north: float, east: float, kinds: tuple[str, ...] = KINDS) -> dict[str, Any]:
        """The atlas's European seas layer: sites inside the map bounds, each kind its share of LAYER_LIMIT, nearest to
        the view's centre first."""
        south, west, north, east = map_bounds(south, west, north, east)
        centre_lat = (south + north) / 2
        centre_lon = (west + east) / 2 if west <= east else ((west + east + 360) / 2 + 180) % 360 - 180
        items, counts, unavailable = [], {}, []
        share = LAYER_LIMIT // max(1, len(kinds))
        for name in kinds:
            try:
                found = [row for row in self._rows(name) if inside(row["latitude"], row["longitude"], south, west, north, east)]
            except Exception as exc:
                unavailable.append(f"{LAYERS[name][2]} ({type(exc).__name__})")
                continue
            counts[name] = len(found)
            found.sort(key=lambda row: distance_km(centre_lat, centre_lon, row["latitude"], row["longitude"]))
            items.extend({"kind": name, "latitude": row["latitude"], "longitude": row["longitude"], "label": label(row)}
                         for row in found[:share])
        if not counts:
            raise ValueError("EMODnet did not answer for any layer: " + "; ".join(unavailable) + ".")
        return {"items": items, "count": len(items), "in_view": counts, "unavailable": unavailable,
                "source": "EMODnet Human Activities, CC BY 4.0: " + "; ".join(f"{LAYERS[name][2]} ({LAYERS[name][3]})"
                                                                             for name in counts)}


SEA_TOOLS = ("offshore_sites",)


def register_sea_tools(registry: Any, seas: EuropeanSeas) -> None:
    registry.register("offshore_sites", "Offshore wind farms, oil and gas installations, historic shipwrecks and dumped "
                      "munitions near a place in European seas (EMODnet Human Activities): name, status, size or type, "
                      "and distance.",
                      {"type": "object", "properties": {"place": {"type": "string", "maxLength": 200},
                                                        "kind": {"enum": ["all", *KINDS]},
                                                        "radius_km": {"type": "number", "minimum": 1, "maximum": 500},
                                                        "limit": {"type": "integer", "minimum": 1, "maximum": 50}},
                       "required": [], "additionalProperties": False}, "low", "public_web_read", seas.around)


def report_lines(value: dict[str, Any]) -> list[str]:
    radius, place = value["radius_km"], value["place"]
    total = sum(group["count"] for group in value["groups"])
    lines = [f"Offshore sites within {radius:g} km of {place} (EMODnet, European seas):"]
    if not total and not value.get("covered"):
        return [f"EMODnet covers European seas only, and lists no offshore site within {radius:g} km of {place}."]
    for group in value["groups"]:
        title = group["title"][0].upper() + group["title"][1:]
        if not group["count"]:
            lines.append(f"{title}: none within {radius:g} km.")
            continue
        lines.append(f"{title} ({group['count']:,}):")
        for row in group["items"]:
            lines.append(f"• {label(row)} · {row['distance_km']:g} km {row['direction']}"
                         + (f" · {row['country']}" if row.get("country") else ""))
        if group["count"] > len(group["items"]):
            lines.append(f"  … and {group['count'] - len(group['items']):,} more.")
    for name in value.get("unavailable") or []:
        lines.append(f"Not read now: {name}.")
    lines.append("Sources: " + "; ".join(group["credit"] for group in value["groups"]) + ".")
    lines.append(value["basis"])
    return lines
