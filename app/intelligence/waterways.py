"""Water levels on Germany's federal waterways, from PEGELONLINE (2026-12-19, fifth gods-eye-view wave).

From the PEGELONLINE layer of github.com/bilawalsidhu/gods-eye-view (MIT), rewritten for HAYAT. The Federal
Waterways and Shipping Administration (Wasserstraßen- und Schifffahrtsverwaltung des Bundes, WSV) publishes about 790
gauges on rivers, canals and coasts through a keyless REST API (www.pegelonline.wsv.de; no robots.txt), under the
Datenlizenz Deutschland – Zero – Version 2.0 (dl-de/zero-2-0): no conditions, credited anyway.

Readings are raw ("Rohdaten"): sent every 15 minutes and not yet checked. A level is in centimetres above the gauge's
own zero (Pegelnull), whose height above sea level the gauge publishes. Rivers run by the federal states (the Isar,
the Wupper and many others) are not federal waterways and are not here.
"""
from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Any

from app.intelligence.explore import bearing_deg, compass, distance_km

API = "https://www.pegelonline.wsv.de/webservices/rest-api/v2"
STATIONS = f"{API}/stations.json?includeTimeseries=true&includeCurrentMeasurement=true"
#: The last few hours of one gauge's water level, for whether it is rising or falling.
MEASUREMENTS = API + "/stations/{uuid}/W/measurements.json?start=PT3H"
#: Readings arrive every 15 minutes; ten minutes keeps a question's answer close to the latest.
TTL = 600
#: English names (and common spellings) of the federal waterways → the name PEGELONLINE gives the water.
RIVERS = {"rhine": "RHEIN", "rhein": "RHEIN", "danube": "DONAU", "donau": "DONAU", "elbe": "ELBE", "moselle": "MOSEL",
          "mosel": "MOSEL", "main": "MAIN", "weser": "WESER", "oder": "ODER", "odra": "ODER", "neckar": "NECKAR",
          "ems": "EMS", "saar": "SAAR", "havel": "HAVEL", "spree": "SPREE-ODER-WASSERSTRASSE", "saale": "SAALE", "lahn": "LAHN",
          "fulda": "FULDA", "werra": "WERRA", "aller": "ALLER", "leine": "LEINE", "ruhr": "RUHR", "lippe": "LIPPE",
          "peene": "PEENE", "trave": "TRAVE", "kiel canal": "NORD-OSTSEE-KANAL", "nord-ostsee-kanal": "NORD-OSTSEE-KANAL",
          "mittelland canal": "MITTELLANDKANAL", "mittellandkanal": "MITTELLANDKANAL", "baltic": "OSTSEE",
          "baltic sea": "OSTSEE", "north sea": "NORDSEE", "lake constance": "BODENSEE", "bodensee": "BODENSEE",
          "jade": "JADE", "eider": "EIDER", "ilmenau": "ILMENAU", "hunte": "HUNTE", "dahme": "DAHME",
          "elde": "MÜRITZ-ELDE-WASSERSTRASSE"}
#: Units PEGELONLINE gives a gauge zero in that are heights above sea level (Germany's NHN and NN, Austria's Adriatic
#: datum, Switzerland's "über Meer"): they differ by decimetres at most.
SEA_LEVEL_DATUMS = {"m. ü. NHN", "m. ü. NN", "m ü. A.", "mü.M."}
#: PEGELONLINE's comparison of a level with the gauge's mean low and mean high water (MNW, MHW).
MEAN_STATE = {"low": "below mean low water", "normal": "between mean low and mean high water",
              "high": "above mean high water", "commented": "the gauge's agency added a comment",
              "out-dated": "the last reading is out of date"}
#: And with the lowest and highest levels at which ships may sail (NSW, HSW).
NAVIGATION_STATE = {"low": "below the lowest navigable level (NSW)",
                    "high": "above the highest navigable level (HSW): shipping is restricted"}
#: Germany, roughly: places outside it are outside the network.
GERMANY = (47.2, 5.8, 55.1, 15.1)


def river_key(name: str) -> str:
    """The water PEGELONLINE names for an English or German river name; '' when it is none of the federal ones."""
    value = " ".join(str(name or "").lower().replace("the ", " ").replace(" river", " ").replace("river ", " ").split())
    return RIVERS.get(value, value.upper() if value.upper() in RIVERS.values() else "")


def on_water(station: dict[str, Any], key: str) -> bool:
    """A station on this water: "HAVEL" matches "UNTERE HAVEL-WASSERSTRASSE" and "POTSDAMER HAVEL", but not the canals
    named after two waters ("ELBE-HAVEL-KANAL", "HAVEL-ODER-WASSERSTRASSE")."""
    water = str(((station.get("water") or {}).get("longname")) or "").upper()
    return bool(key) and re.fullmatch(rf"(?:[A-ZÄÖÜ]+ )?{re.escape(key)}(?:-WASSERSTRASSE)?", water) is not None


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _title(value: Any) -> str:
    """ "DUISBURG-MEIDERICH SCHLEUSE OW" → "Duisburg-Meiderich Schleuse OW" (two-letter codes stay as they are)."""
    def word(part: str) -> str:
        return "-".join(piece if len(piece) <= 2 or not piece.isupper() else piece.capitalize() for piece in part.split("-"))
    return " ".join(word(part) for part in str(value or "?").split())


def gauge(station: dict[str, Any]) -> dict[str, Any] | None:
    """One gauge with its current water level and whatever else it measures now; None without a position or level."""
    lat, lon = _number(station.get("latitude")), _number(station.get("longitude"))
    if lat is None or lon is None:
        return None
    series = {item.get("shortname"): item for item in station.get("timeseries") or [] if isinstance(item, dict)}
    level = series.get("W") or {}
    current = level.get("currentMeasurement") or {}
    value = _number(current.get("value"))
    if value is None:
        return None
    unit = str(level.get("unit") or "cm")
    zero_info = level.get("gaugeZero") or {}
    zero = _number(zero_info.get("value")) if zero_info.get("unit") in SEA_LEVEL_DATUMS else None
    # Most gauges give centimetres above their own zero; some locks give metres above sea level (m+NN) or metres
    # above the gauge zero (m+PNP).
    level_cm = value if unit == "cm" else value * 100 if unit == "m+PNP" else None
    above_sea = (round(zero + level_cm / 100, 2) if zero is not None and level_cm is not None
                 else round(value, 2) if unit == "m+NN" else None)
    found = {"id": str(station.get("uuid") or ""), "number": str(station.get("number") or ""),
             "name": _title(station.get("longname") or station.get("shortname")),
             "water": _title(((station.get("water") or {}).get("longname"))), "km": _number(station.get("km")),
             "agency": _title(station.get("agency")), "latitude": lat, "longitude": lon,
             "level_cm": level_cm, "observed_at": current.get("timestamp"),
             "state": MEAN_STATE.get(str(current.get("stateMnwMhw") or "")),
             "navigation": NAVIGATION_STATE.get(str(current.get("stateNswHsw") or "")),
             "above_sea_m": above_sea}
    for key, name in (("Q", "discharge_m3s"), ("WT", "water_temperature_c"), ("DFH", "clearance_cm")):
        reading = _number(((series.get(key) or {}).get("currentMeasurement") or {}).get("value"))
        if reading is not None:
            found[name] = reading
    return found


def gauges(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, list) or not data:
        raise ValueError("PEGELONLINE's list of gauges did not load.")
    return [found for station in data if isinstance(station, dict) and (found := gauge(station))]


def near(data: Any, lat: float, lon: float, radius_km: float, river: str = "", limit: int = 6) -> list[dict[str, Any]]:
    """The gauges within radius_km of a point, nearest first (on one water when river is given)."""
    key = river_key(river) if river else ""
    found = []
    for station in data if isinstance(data, list) else []:
        if not isinstance(station, dict) or (key and not on_water(station, key)):
            continue
        item = gauge(station)
        if item is None:
            continue
        away = distance_km(lat, lon, item["latitude"], item["longitude"])
        if away <= radius_km:
            found.append({**item, "distance_km": round(away, 1),
                          "direction": compass(bearing_deg(lat, lon, item["latitude"], item["longitude"]))})
    return sorted(found, key=lambda item: item["distance_km"])[:limit]


def trend(points: Any) -> dict[str, Any] | None:
    """Rising, falling or steady over the readings given (oldest first): the change in cm and over how many hours."""
    rows = [(row.get("timestamp"), _number(row.get("value"))) for row in points if isinstance(row, dict)] if isinstance(points, list) else []
    rows = [(stamp, value) for stamp, value in rows if stamp and value is not None]
    if len(rows) < 2:
        return None
    try:
        hours = (datetime.fromisoformat(rows[-1][0]) - datetime.fromisoformat(rows[0][0])).total_seconds() / 3600
    except ValueError:
        return None
    change = rows[-1][1] - rows[0][1]
    return {"change_cm": round(change, 1), "hours": round(hours, 1),
            "direction": "steady" if abs(change) < 2 else "rising" if change > 0 else "falling"}


class Waterways:
    def __init__(self, explore: Any) -> None:
        self.explore = explore

    def _stations(self) -> list[dict[str, Any]]:
        data = self.explore._json("pegelonline-stations", STATIONS, TTL, 6 * 1024 * 1024)
        if not isinstance(data, list) or not data:
            raise ValueError("PEGELONLINE's list of gauges did not load.")
        return data

    def _trend(self, item: dict[str, Any]) -> dict[str, Any] | None:
        if not re.fullmatch(r"[0-9a-f-]{36}", item.get("id") or ""):
            return None
        try:
            return trend(self.explore._json(f"pegelonline-{item['id']}-w", MEASUREMENTS.format(uuid=item["id"]), TTL, 256 * 1024))
        except Exception as exc:
            return {"unavailable": type(exc).__name__}

    def levels(self, place: str = "", river: str = "", radius_km: float = 40, limit: int = 6) -> dict[str, Any]:
        limit = max(1, min(20, int(limit or 6)))
        key = river_key(river) if river else ""
        # What was asked is checked before the gauge list is read: a request that cannot be answered downloads nothing.
        if river and not key:
            raise ValueError(f"{river} is not one of Germany's federal waterways in PEGELONLINE (the Rhine, Danube, Elbe, "
                             "Weser, Main, Moselle, Neckar, Oder, the canals and the coasts are).")
        if not place and not key:
            raise ValueError("Name a place or one of the federal waterways (the Rhine, Danube, Elbe, ...).")
        stations = self._stations()
        value: dict[str, Any] = {"intelligence": True, "explore": "water_levels", "river": _title(key) if key else "",
                                 "source": "PEGELONLINE, Federal Waterways and Shipping Administration (WSV), dl-de/zero-2-0",
                                 "basis": "Raw readings, sent every 15 minutes and not yet checked. Levels are in cm above "
                                          "each gauge's own zero, not water depth. Federal waterways only; rivers run by "
                                          "the states are not included."}
        if place:
            where = self.explore._place(place)
            lat, lon = where["latitude"], where["longitude"]
            radius = max(1.0, min(300.0, float(radius_km or 40)))
            found = near(stations, lat, lon, radius if not key else max(radius, 150.0), river, limit)
            value.update(place=where["name"], radius_km=radius if not key else max(radius, 150.0), gauges=found)
            south, west, north, east = GERMANY
            value["covered"] = south <= lat <= north and west <= lon <= east
            if not found:
                every = gauges(stations)
                if every:
                    nearest = min(every, key=lambda item: distance_km(lat, lon, item["latitude"], item["longitude"]))
                    value["nearest"] = {**nearest, "distance_km": round(distance_km(lat, lon, nearest["latitude"], nearest["longitude"]), 1)}
                # In the United States, the USGS river gauges HAYAT already reads answer instead (live.gauges; the
                # runtime hands Explore its LiveData).
                live = getattr(self.explore, "live", None)
                if live is not None and str(where.get("country_code") or "").upper() == "US":
                    try:
                        value["usgs"] = live.gauges(lat, lon, min(radius, 40))
                    except Exception as exc:
                        value["usgs_unavailable"] = type(exc).__name__
        else:
            every = sorted((item for station in stations if isinstance(station, dict) and on_water(station, key)
                            if (item := gauge(station))), key=lambda item: item["km"] if item["km"] is not None else 1e9)
            step = max(1, len(every) // limit)
            value.update(place="", gauges=every[::step][:limit], total=len(every), covered=True)
        for item in value["gauges"][:3]:
            item["trend"] = self._trend(item)
        return value


WATER_TOOLS = ("water_levels",)


def register_water_tools(registry: Any, waterways: Waterways) -> None:
    registry.register("water_levels", "Current water levels at gauges on Germany's federal waterways (PEGELONLINE): near a "
                      "place or along a river (Rhine, Danube, Elbe, Weser, Main, Moselle, ...), with the state against "
                      "mean low and high water, whether it is rising or falling, discharge and water temperature.",
                      {"type": "object", "properties": {"place": {"type": "string", "maxLength": 200},
                                                        "river": {"type": "string", "maxLength": 60},
                                                        "radius_km": {"type": "number", "minimum": 1, "maximum": 300},
                                                        "limit": {"type": "integer", "minimum": 1, "maximum": 20}},
                       "required": [], "additionalProperties": False}, "low", "public_web_read", waterways.levels)


def gauge_line(item: dict[str, Any]) -> str:
    where = f"{item['name']}, {item['water']}" + (f" km {item['km']:g}" if item.get("km") is not None else "")
    when = f" ({item['observed_at'][11:16]})" if item.get("observed_at") else ""
    parts = [f"{item['level_cm']:g} cm{when}" if item.get("level_cm") is not None
             else f"surface {item['above_sea_m']:g} m above sea level{when}" if item.get("above_sea_m") is not None else f"level{when}"]
    if item.get("state"):
        parts.append(item["state"])
    if item.get("navigation"):
        parts.append(item["navigation"])
    change = item.get("trend") or {}
    if change.get("direction"):
        parts.append(change["direction"] + (f" {abs(change['change_cm']):g} cm in {change['hours']:g} h" if change["direction"] != "steady"
                                            else f" over {change['hours']:g} h"))
    if item.get("discharge_m3s") is not None:
        parts.append(f"flow {item['discharge_m3s']:g} m³/s")
    if item.get("water_temperature_c") is not None:
        parts.append(f"water {item['water_temperature_c']:g} °C")
    if item.get("above_sea_m") is not None and item.get("level_cm") is not None:
        parts.append(f"surface {item['above_sea_m']:g} m above sea level")
    if item.get("distance_km") is not None:
        parts.append(f"{item['distance_km']:g} km {item['direction']}")
    return f"• {where} · " + " · ".join(parts)


def report_lines(value: dict[str, Any]) -> list[str]:
    river, place = value.get("river"), value.get("place")
    if place and not value["gauges"]:
        if value.get("usgs"):
            lines = [f"USGS river gauges near {place} (PEGELONLINE covers Germany only):"]
            for site in value["usgs"]:
                readings = [f"{site['gauge_height_ft']:g} ft" if site.get("gauge_height_ft") is not None else "",
                            f"flow {site['discharge_cfs']:,.0f} cfs" if site.get("discharge_cfs") is not None else "",
                            f"at {str(site['observed_at'])[11:16]}" if site.get("observed_at") else ""]
                lines.append(f"• {site['site']} · " + " · ".join(part for part in readings + [f"{site['distance_km']:g} km away"] if part))
            lines.append("USGS Water Services readings, provisional: gauge height is above each gauge's own datum, not depth.")
            return lines
        nearest = value.get("nearest")
        lines = [f"No federal waterway gauge within {value['radius_km']:g} km of {place}"
                 + (f" on the {river}" if river else "") + "."]
        if nearest:
            lines.append(f"The nearest is {nearest['name']} on the {nearest['water']}, {nearest['distance_km']:,.0f} km away.")
        if not value.get("covered"):
            lines.append("PEGELONLINE covers Germany's federal waterways only"
                         + (" (USGS gauges did not answer)" if value.get("usgs_unavailable") else "")
                         + ". For a river elsewhere, ask me to search for that country's own gauges.")
        return lines
    if not place and not value["gauges"]:
        return [f"PEGELONLINE has no gauge on the {river} now: it covers Germany's federal waterways, and rivers run by "
                "the states are not in it."]
    head = (f"Water levels near {place}" + (f" on the {river}" if river else "") if place
            else f"Water levels along the {river} ({len(value['gauges'])} of its {value.get('total', 0)} gauges, upstream to downstream)")
    lines = [head + " (PEGELONLINE, German federal waterways):"]
    lines.extend(gauge_line(item) for item in value["gauges"])
    lines.append(value["basis"])
    return lines
