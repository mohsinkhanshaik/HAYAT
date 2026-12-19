"""Gamma dose rates from Germany's radiation monitoring network (BfS ODL) (2026-12-19, fifth gods-eye-view wave).

From the BfS gamma dose layer of github.com/bilawalsidhu/gods-eye-view (MIT), rewritten for HAYAT. The Federal Office
for Radiation Protection (Bundesamt für Strahlenschutz, BfS) runs about 1,700 probes that measure the ambient gamma
dose rate ("Ortsdosisleistung", ODL) every hour, and publishes them through a keyless WFS (www.imis.bfs.de/ogc/opendata;
its robots.txt answers 403, which RFC 9309 reads as no rules) under the Datenlizenz Deutschland – Namensnennung –
Version 2.0: "© Bundesamt für Strahlenschutz (BfS), dl-de/by-2-0".

What the numbers mean: the natural background, from the ground and from space (BfS gives both parts). It differs from
place to place with the rock below and the height above sea. Rain or snow can raise a reading for a few hours, when
natural radon decay products are washed out of the air. A reading far above a station's own recent range is what
would deserve attention, and BfS itself reviews and explains such rises.
"""
from __future__ import annotations

import math
import statistics
from typing import Any
from urllib.parse import urlencode

from app.intelligence.explore import bearing_deg, compass, distance_km

WFS = "https://www.imis.bfs.de/ogc/opendata/ows"
LATEST = WFS + "?" + urlencode({"service": "WFS", "version": "1.1.0", "request": "GetFeature",
                                "typeName": "opendata:odlinfo_odl_1h_latest", "outputFormat": "application/json"})
#: One station's hourly readings over the past week (the layer's own span), chosen by its station code ("kenn").
HISTORY = WFS + "?service=WFS&version=1.1.0&request=GetFeature&typeName=opendata:odlinfo_timeseries_odl_1h" \
                "&outputFormat=application/json&viewparams=kenn:{kenn}&sortBy=end_measure"
#: Hourly values: a quarter of an hour keeps answers close to the latest without asking often.
TTL = 900
#: Germany, roughly: places outside it are outside the network.
GERMANY = (47.2, 5.8, 55.1, 15.1)
HOURS_PER_YEAR = 8766
CREDIT = "© Bundesamt für Strahlenschutz (BfS), dl-de/by-2-0"


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def stations(data: Any) -> list[dict[str, Any]]:
    """Every probe with its latest hourly reading; probes without a position or a value are skipped."""
    features = data.get("features") if isinstance(data, dict) else None
    if not isinstance(features, list) or not features:
        raise ValueError("BfS's gamma dose readings did not load.")
    found = []
    for feature in features:
        coordinates = ((feature or {}).get("geometry") or {}).get("coordinates")
        props = (feature or {}).get("properties") or {}
        value = _number(props.get("value"))
        if not isinstance(coordinates, list) or len(coordinates) < 2 or value is None:
            continue
        lon, lat = _number(coordinates[0]), _number(coordinates[1])
        if lat is None or lon is None:
            continue
        found.append({"id": str(props.get("id") or ""), "code": str(props.get("kenn") or ""),
                      "name": str(props.get("name") or "?"), "latitude": lat, "longitude": lon,
                      "height_m": _number(props.get("height_above_sea")), "usv_h": value,
                      "cosmic_usv_h": _number(props.get("value_cosmic")),
                      "terrestrial_usv_h": _number(props.get("value_terrestrial")),
                      "hour_end": props.get("end_measure"), "validated": props.get("validated") == 1,
                      "operating": props.get("site_status") == 1, "status": str(props.get("site_status_text") or "")})
    return found


def national(found: list[dict[str, Any]]) -> dict[str, Any]:
    """Germany-wide now, from the probes in operation: how many, the median and the range."""
    values = sorted(item["usv_h"] for item in found if item["operating"])
    if not values:
        return {"stations": 0}
    return {"stations": len(values), "median_usv_h": round(statistics.median(values), 3),
            "low_usv_h": values[0], "high_usv_h": values[-1]}


def percentile(found: list[dict[str, Any]], value: float) -> int | None:
    """Where a reading sits among the operating probes now: the share of them reading less, in percent."""
    values = [item["usv_h"] for item in found if item["operating"]]
    return round(100 * sum(1 for other in values if other < value) / len(values)) if values else None


def week(data: Any) -> dict[str, Any] | None:
    """One probe's past week: how many hours, its median, lowest and highest hourly readings."""
    features = data.get("features") if isinstance(data, dict) else None
    values = [value for feature in features or [] if (value := _number(((feature or {}).get("properties") or {}).get("value"))) is not None]
    if len(values) < 6:
        return None
    return {"hours": len(values), "median_usv_h": round(statistics.median(values), 3), "low_usv_h": min(values),
            "high_usv_h": max(values)}


class Radiation:
    def __init__(self, explore: Any) -> None:
        self.explore = explore

    def _stations(self) -> list[dict[str, Any]]:
        return stations(self.explore._json("bfs-odl-latest", LATEST, TTL, 6 * 1024 * 1024))

    def near(self, lat: float, lon: float, radius_km: float = 50, limit: int = 6) -> list[dict[str, Any]]:
        found = []
        for item in self._stations():
            away = distance_km(lat, lon, item["latitude"], item["longitude"])
            if away <= radius_km:
                found.append({**item, "distance_km": round(away, 1),
                              "direction": compass(bearing_deg(lat, lon, item["latitude"], item["longitude"]))})
        return sorted(found, key=lambda item: (not item["operating"], item["distance_km"]))[:limit]

    def dose_rate(self, place: str = "here", radius_km: float = 50, limit: int = 5) -> dict[str, Any]:
        where = self.explore._place(place or "here")
        lat, lon = where["latitude"], where["longitude"]
        radius = max(1.0, min(300.0, float(radius_km or 50)))
        every = self._stations()
        near = []
        for item in every:
            away = distance_km(lat, lon, item["latitude"], item["longitude"])
            if away <= radius:
                near.append({**item, "distance_km": round(away, 1),
                             "direction": compass(bearing_deg(lat, lon, item["latitude"], item["longitude"])),
                             "percentile": percentile(every, item["usv_h"]) if item["operating"] else None})
        near.sort(key=lambda item: (not item["operating"], item["distance_km"]))
        near = near[:max(1, min(20, int(limit or 5)))]
        south, west, north, east = GERMANY
        value: dict[str, Any] = {"intelligence": True, "explore": "radiation", "place": where["name"], "radius_km": radius,
                                 "stations": near, "germany": national(every),
                                 "covered": south <= lat <= north and west <= lon <= east,
                                 "source": f"BfS ODL network, hourly gamma dose rate ({CREDIT})",
                                 "basis": "Natural background from the ground and from space; it differs with the rock "
                                          "below and the height. Rain or snow can raise a reading for a few hours "
                                          "(natural radon decay products washed out of the air)."}
        first = next((item for item in near if item["operating"] and item["code"]), None)
        if first:
            try:
                first["week"] = week(self.explore._json(f"bfs-odl-{first['code']}", HISTORY.format(kenn=first["code"]),
                                                        TTL, 2 * 1024 * 1024))
            except Exception as exc:
                first["week"] = {"unavailable": type(exc).__name__}
            first["mSv_per_year"] = round(first["usv_h"] * HOURS_PER_YEAR / 1000, 2)
        if not near:
            operating = [item for item in every if item["operating"]]
            if operating:
                nearest = min(operating, key=lambda item: distance_km(lat, lon, item["latitude"], item["longitude"]))
                value["nearest"] = {**nearest, "distance_km": round(distance_km(lat, lon, nearest["latitude"], nearest["longitude"]), 1)}
        return value


RADIATION_TOOLS = ("radiation_levels",)


def register_radiation_tools(registry: Any, radiation: Radiation) -> None:
    registry.register("radiation_levels", "The ambient gamma dose rate near a place in Germany from BfS's ~1,700 hourly "
                      "probes (µSv/h, with the ground and cosmic parts), the nearest probe's past week, and where it sits "
                      "among all of Germany's probes now.",
                      {"type": "object", "properties": {"place": {"type": "string", "maxLength": 200},
                                                        "radius_km": {"type": "number", "minimum": 1, "maximum": 300},
                                                        "limit": {"type": "integer", "minimum": 1, "maximum": 20}},
                       "required": [], "additionalProperties": False}, "low", "public_web_read", radiation.dose_rate)


def report_lines(value: dict[str, Any]) -> list[str]:
    place, germany = value["place"], value["germany"]
    if not value["stations"]:
        lines = [f"No BfS gamma probe within {value['radius_km']:g} km of {place}."]
        nearest = value.get("nearest")
        if nearest:
            lines.append(f"The nearest in operation is {nearest['name']}, {nearest['distance_km']:,.0f} km away: "
                         f"{nearest['usv_h']:.3f} µSv/h.")
        if not value.get("covered"):
            lines.append("The BfS network measures in Germany only. For readings elsewhere, ask me to search for that "
                         "country's own monitoring network (EURDEP gathers Europe's).")
        return lines
    lines = [f"Gamma dose rate near {place} (BfS, hourly):"]
    for item in value["stations"]:
        parts = [f"{item['usv_h']:.3f} µSv/h"]
        if item.get("terrestrial_usv_h") is not None and item.get("cosmic_usv_h") is not None:
            parts.append(f"ground {item['terrestrial_usv_h']:.3f} + cosmic {item['cosmic_usv_h']:.3f}")
        if item.get("hour_end"):
            parts.append(f"hour to {str(item['hour_end'])[11:16]} UTC")
        if not item["operating"]:
            parts.append(f"probe {item['status'] or 'not in operation'}")
        elif not item["validated"]:
            parts.append("not yet checked")
        parts.append(f"{item['distance_km']:g} km {item['direction']}")
        lines.append(f"• {item['name']}" + (f" ({item['height_m']:g} m)" if item.get("height_m") else "") + " · " + " · ".join(parts))
    first = next((item for item in value["stations"] if item.get("mSv_per_year") is not None), None)
    if first:
        past = first.get("week") or {}
        if past.get("hours"):
            lines.append(f"{first['name']} over the past week ({past['hours']} hours): {past['low_usv_h']:.3f} to "
                         f"{past['high_usv_h']:.3f} µSv/h, median {past['median_usv_h']:.3f}.")
        lines.append(f"At {first['usv_h']:.3f} µSv/h for a whole year, someone outdoors all the time would receive about "
                     f"{first['mSv_per_year']:g} mSv from it (external gamma radiation only).")
        if first.get("percentile") is not None and germany.get("stations"):
            lines.append(f"Across Germany now: {germany['stations']:,} probes, median {germany['median_usv_h']:.3f} µSv/h "
                         f"(from {germany['low_usv_h']:.3f} to {germany['high_usv_h']:.3f}); {first['name']} reads more "
                         f"than {first['percentile']} % of them.")
    lines.append(value["basis"] + f" {CREDIT}.")
    return lines
