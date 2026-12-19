"""Electricity and connectivity around a place: access to electricity, mapped Wi-Fi hotspots and telecom masts, power
and telecom lines, and undersea cables and pipelines (2026-12-19).

Sources:

- **Electricity access**: the World Bank's indicator "Access to electricity (% of population)" (EG.ELC.ACCS.ZS), as
  Our World in Data republishes it in one CSV (CC BY 4.0; its robots.txt allows reading). The World Bank's own API
  answered its robots.txt with server errors on 19 December, which HAYAT reads as closed.
- **Wi-Fi hotspots, telecom masts, power and telecom lines on land**: OpenStreetMap (ODbL), through public Overpass
  servers that do not forbid automated queries (overpass.kumi.systems, overpass.private.coffee). The main server's
  robots.txt closes /api/. These servers are run by volunteers: when none answers, the reply says so.
- **Undersea telecom and power cables and pipelines**: EMODnet Human Activities (CC BY 4.0), for European seas.

This is not a coverage map. Where a network can be received, how fast, and where nothing reaches is known to the
operators and regulators. The open maps of it need a key (OpenCelliD, the FCC broadband map) or allow only
non-commercial use (Ookla's open data). A place with no mapped mast is not a place without signal.
"""
from __future__ import annotations

import csv
import io
import math
from typing import Any
from urllib.parse import urlencode

from app.intelligence.explore import bearing_deg, bounds as map_bounds, compass, derived, distance_km

ACCESS = ("https://ourworldindata.org/grapher/share-of-the-population-with-access-to-electricity.csv"
          "?v=1&csvType=full&useColumnShortNames=true")
OVERPASS = ("https://overpass.kumi.systems/api/interpreter", "https://overpass.private.coffee/api/interpreter")
EMODNET = "https://ows.emodnet-humanactivities.eu/wfs"
#: EMODnet's line layers in European seas: undersea telecom cables (national layers), power cables and pipelines.
LINE_LAYERS = {"telecom": ("bshcontiscables", "cicacables", "shomcables", "sigcables", "maltacables", "ukfibrecables"),
               "power": ("pcablesbshcontis", "pcablesshom", "pcablesnve"), "pipeline": ("pipelines",)}
ACCESS_TTL, OSM_TTL, LINE_TTL = 30 * 86400, 3600, 7 * 86400
CREDIT_ACCESS = "World Bank, Access to electricity (EG.ELC.ACCS.ZS), via Our World in Data (CC BY 4.0)"
CREDIT_OSM = "© OpenStreetMap contributors (ODbL), through a public Overpass server"
CREDIT_LINES = "EMODnet Human Activities: undersea telecom and power cables, pipelines (CC BY 4.0)"
TEXT_TYPES = {"text/csv", "text/plain", "application/octet-stream"}
NOT_COVERAGE = ("Mapped infrastructure, not coverage: a place with no mapped mast or hotspot is not a place without "
                "signal, and OpenStreetMap is incomplete.")


def access_table(content: bytes) -> dict[str, dict[str, Any]]:
    """The latest year of electricity access for each country, by ISO 3 code: {"DEU": {"entity", "year", "percent"}}."""
    latest: dict[str, dict[str, Any]] = {}
    for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig", "replace"))):
        code = str(row.get("code") or "")
        try:
            year, value = int(row.get("year") or 0), float(row.get("eg_elc_accs_zs") or "nan")
        except ValueError:
            continue
        if len(code) != 3 or not code.isalpha() or not math.isfinite(value):
            continue
        if code not in latest or year > latest[code]["year"]:
            latest[code] = {"entity": str(row.get("entity") or code), "year": year, "percent": round(value, 1)}
    if len(latest) < 100:
        raise ValueError("The electricity access table did not load.")
    return latest


def iso3_candidates(code: str) -> list[str]:
    """The ISO 3166 three-letter codes CLDR (Babel) knows for a two-letter one, current and older ("CD" → COD, ZAR)."""
    from babel.core import get_global
    wanted = str(code or "").upper()
    return [alias for alias, replacement in get_global("territory_aliases").items()
            if len(alias) == 3 and alias.isalpha() and replacement == [wanted]]


def overpass(explore: Any, query: str, key: str) -> list[dict[str, Any]]:
    """Elements of an Overpass query from the first public server that answers with data."""
    failures = []
    for server in OVERPASS:
        url = server + "?" + urlencode({"data": query})
        try:
            data = explore._json(f"overpass-{key}", url, OSM_TTL, 8 * 1024 * 1024)
        except Exception as exc:
            failures.append(f"{server.split('/')[2]}: {type(exc).__name__}")
            continue
        if isinstance(data, dict) and isinstance(data.get("elements"), list):
            return [element for element in data["elements"] if isinstance(element, dict)]
        failures.append(f"{server.split('/')[2]}: no data")
    raise ValueError("No public OpenStreetMap query server answered (" + "; ".join(failures) + ").")


def _where(element: dict[str, Any]) -> tuple[float, float] | None:
    if isinstance(element.get("lat"), (int, float)) and isinstance(element.get("lon"), (int, float)):
        return float(element["lat"]), float(element["lon"])
    centre = element.get("center") or {}
    if isinstance(centre.get("lat"), (int, float)) and isinstance(centre.get("lon"), (int, float)):
        return float(centre["lat"]), float(centre["lon"])
    return None


def points(elements: list[dict[str, Any]], lat: float, lon: float) -> dict[str, list[dict[str, Any]]]:
    """Wi-Fi hotspots and telecom masts from OpenStreetMap elements, nearest first."""
    found: dict[str, list[dict[str, Any]]] = {"wifi": [], "masts": [], "substations": []}
    for element in elements:
        position = _where(element)
        tags = element.get("tags") or {}
        if position is None:
            continue
        if tags.get("internet_access") in ("wlan", "yes", "wifi", "public"):
            kind = "wifi"
        elif tags.get("power") == "substation":
            kind = "substations"
        elif tags.get("man_made") in ("mast", "tower") or tags.get("tower:type") == "communication":
            kind = "masts"
        else:
            continue
        away = distance_km(lat, lon, *position)
        found[kind].append({"name": str(tags.get("name") or tags.get("operator") or "")[:80],
                            "kind": tags.get("amenity") or tags.get("shop") or tags.get("tourism") or tags.get("man_made") or tags.get("power") or "",
                            "operator": str(tags.get("operator") or "")[:60],
                            "fee": tags.get("internet_access:fee") or tags.get("fee") or "",
                            "mobile": tags.get("communication:mobile_phone") or "",
                            "latitude": round(position[0], 6), "longitude": round(position[1], 6),
                            "distance_km": round(away, 2), "direction": compass(bearing_deg(lat, lon, *position))})
    for rows in found.values():
        rows.sort(key=lambda row: row["distance_km"])
    return found


def ways(elements: list[dict[str, Any]], limit_points: int = 400) -> list[dict[str, Any]]:
    """Power and telecom lines from OpenStreetMap ways with their geometry, thinned to at most limit_points each."""
    found = []
    for element in elements:
        geometry = element.get("geometry")
        tags = element.get("tags") or {}
        if element.get("type") != "way" or not isinstance(geometry, list) or len(geometry) < 2:
            continue
        kind = ("power" if tags.get("power") in ("line", "minor_line", "cable") else
                "telecom" if tags.get("telecom") == "line" or tags.get("communication") == "line" else "")
        if not kind:
            continue
        step = max(1, len(geometry) // limit_points)
        line = [[round(point["lon"], 5), round(point["lat"], 5)] for point in geometry[::step]
                if isinstance(point, dict) and isinstance(point.get("lat"), (int, float))]
        if geometry[-1] is not geometry[::step][-1] and isinstance(geometry[-1], dict):
            line.append([round(geometry[-1]["lon"], 5), round(geometry[-1]["lat"], 5)])
        found.append({"kind": kind, "voltage": str(tags.get("voltage") or "")[:30], "operator": str(tags.get("operator") or "")[:60],
                      "underground": tags.get("location") in ("underground", "underwater") or tags.get("power") == "cable",
                      "points": line})
    return found


def thin(coordinates: list, keep: int = 300) -> list[list[float]]:
    """A long line thinned to about `keep` points, ends kept."""
    if len(coordinates) <= keep:
        return [[round(x, 4), round(y, 4)] for x, y, *_rest in coordinates]
    step = len(coordinates) / keep
    picked = [coordinates[int(index * step)] for index in range(keep)] + [coordinates[-1]]
    return [[round(x, 4), round(y, 4)] for x, y, *_rest in picked]


class Utilities:
    def __init__(self, explore: Any) -> None:
        self.explore = explore

    def _access(self) -> dict[str, dict[str, Any]]:
        return derived(self.explore, "electricity-access", ACCESS, ACCESS_TTL, 2 * 1024 * 1024, TEXT_TYPES, access_table)

    def electricity(self, place: str = "here") -> dict[str, Any]:
        where = self.explore._place(place or "here")
        table = self._access()
        code = next((candidate for candidate in iso3_candidates(where.get("country_code", "")) if candidate in table), "")
        value: dict[str, Any] = {"intelligence": True, "explore": "electricity", "place": where["name"],
                                 "country": table[code] if code else None, "source": CREDIT_ACCESS,
                                 "basis": "The share of people with electricity at home, from household surveys and "
                                          "national records; it says nothing about outages or how reliable the supply is."}
        plants = getattr(self.explore, "power_plants", None)
        if plants is not None:
            try:
                near = plants.find(where["name"] if not place or place == "here" else place, radius_km=50, limit=3)
                value["plants"] = {"count": near["count"], "capacity_mw": near["capacity_mw"], "largest": near["plants"][:3]}
            except Exception as exc:
                value["plants_unavailable"] = type(exc).__name__
        return value

    def connectivity(self, place: str = "here", radius_km: float = 2.0) -> dict[str, Any]:
        where = self.explore._place(place or "here")
        return self.connectivity_at(where["latitude"], where["longitude"], radius_km, where["name"])

    def connectivity_at(self, lat: float, lon: float, radius_km: float = 2.0, name: str = "") -> dict[str, Any]:
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Give a point with a latitude and longitude.")
        where = {"name": name or f"{lat:.4f}, {lon:.4f}"}
        radius = max(0.2, min(10.0, float(radius_km or 2.0)))
        metres = int(radius * 1000)
        query = (f"[out:json][timeout:25];(nwr[\"internet_access\"~\"^(wlan|yes|wifi|public)$\"](around:{metres},{lat:.5f},{lon:.5f});"
                 f"nwr[\"man_made\"~\"^(mast|tower)$\"][\"tower:type\"=\"communication\"](around:{metres},{lat:.5f},{lon:.5f});"
                 f"nwr[\"communication:mobile_phone\"](around:{metres},{lat:.5f},{lon:.5f});"
                 f"nwr[\"power\"=\"substation\"](around:{metres},{lat:.5f},{lon:.5f}););out center tags 400;")
        value: dict[str, Any] = {"intelligence": True, "explore": "connectivity", "place": where["name"], "radius_km": radius,
                                 "source": CREDIT_OSM, "basis": NOT_COVERAGE}
        try:
            value.update(points(overpass(self.explore, query, f"points-{lat:.4f},{lon:.4f}-{metres}"), lat, lon))
        except ValueError as exc:
            value["unavailable"] = str(exc)
        return value

    def lines_around(self, lat: float, lon: float, radius_km: float = 3.0) -> dict[str, Any]:
        """Power and telecom lines on land around a point, for the atlas (OpenStreetMap)."""
        metres = int(max(0.5, min(8.0, float(radius_km))) * 1000)
        query = (f"[out:json][timeout:25];(way[\"power\"~\"^(line|minor_line|cable)$\"](around:{metres},{lat:.5f},{lon:.5f});"
                 f"way[\"telecom\"=\"line\"](around:{metres},{lat:.5f},{lon:.5f});"
                 f"way[\"communication\"=\"line\"](around:{metres},{lat:.5f},{lon:.5f}););out geom tags 300;")
        found = ways(overpass(self.explore, query, f"lines-{lat:.3f},{lon:.3f}-{metres}"))
        return {"lines": found, "count": len(found), "source": CREDIT_OSM}

    def sea_lines(self, south: float, west: float, north: float, east: float) -> dict[str, Any]:
        """Undersea telecom and power cables and pipelines inside the view (EMODnet, European seas)."""
        south, west, north, east = map_bounds(south, west, north, east)
        found, unavailable = [], []
        for kind, layers in LINE_LAYERS.items():
            for layer in layers:
                url = EMODNET + "?" + urlencode({"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature",
                                                 "TYPENAMES": f"emodnet:{layer}", "OUTPUTFORMAT": "application/json",
                                                 "SRSNAME": "EPSG:4326", "COUNT": 400,
                                                 "BBOX": f"{south:.3f},{west:.3f},{north:.3f},{east:.3f},urn:ogc:def:crs:EPSG::4326"})
                try:
                    data = self.explore._json(f"emodnet-lines-{layer}-{south:.1f},{west:.1f},{north:.1f},{east:.1f}", url, LINE_TTL,
                                              16 * 1024 * 1024)
                except Exception as exc:
                    unavailable.append(f"{layer} ({type(exc).__name__})")
                    continue
                for feature in (data.get("features") if isinstance(data, dict) else None) or []:
                    geometry = (feature or {}).get("geometry") or {}
                    props = (feature or {}).get("properties") or {}
                    parts = ([geometry.get("coordinates")] if geometry.get("type") == "LineString"
                             else geometry.get("coordinates") if geometry.get("type") == "MultiLineString" else [])
                    for part in parts or []:
                        if isinstance(part, list) and len(part) >= 2:
                            found.append({"kind": kind, "name": str(props.get("name") or props.get("cable_name") or "")[:80],
                                          "status": str(props.get("status") or "")[:40], "points": thin(part)})
        return {"lines": found[:1500], "count": len(found[:1500]), "unavailable": unavailable, "source": CREDIT_LINES}


UTILITY_TOOLS = ("electricity_access", "connectivity_near")


def register_utility_tools(registry: Any, utilities: Utilities) -> None:
    def obj(properties: dict[str, Any]) -> dict[str, Any]:
        return {"type": "object", "properties": properties, "required": [], "additionalProperties": False}

    registry.register("electricity_access", "Electricity at a place: the share of the country's people with electricity at "
                      "home (World Bank, latest year) and the largest power plants within 50 km (WRI).",
                      obj({"place": {"type": "string", "maxLength": 200}}), "low", "public_web_read", utilities.electricity)
    registry.register("connectivity_near", "Mapped Wi-Fi hotspots, telecom masts and power substations near a place "
                      "(OpenStreetMap): what is mapped, nearest first. Mapped infrastructure, not a coverage map.",
                      obj({"place": {"type": "string", "maxLength": 200},
                           "radius_km": {"type": "number", "minimum": 0.2, "maximum": 10}}),
                      "low", "public_web_read", utilities.connectivity)


def report_lines(value: dict[str, Any]) -> list[str]:
    if value["explore"] == "electricity":
        country = value.get("country")
        lines = [f"Electricity at {value['place']}: " + (f"{country['percent']:g} % of people in {country['entity']} had "
                                                          f"electricity at home in {country['year']}." if country
                                                          else "no national access figure is listed for this place.")]
        plants = value.get("plants")
        if plants and plants.get("count"):
            lines.append(f"Within 50 km: {plants['count']:,} power plants, {plants['capacity_mw']:,.0f} MW in all (WRI, 2021); largest: "
                         + "; ".join(f"{item['name']} ({item['capacity_mw']:,.0f} MW, {item['fuel'].lower()})" for item in plants["largest"]) + ".")
        lines.append(value["basis"] + " The atlas's Night lights layer shows where electric light is seen from space.")
        lines.append(f"Source: {value['source']}.")
        return lines
    lines = [f"Connectivity mapped within {value['radius_km']:g} km of {value['place']} (OpenStreetMap):"]
    if value.get("unavailable"):
        return lines + [value["unavailable"], value["basis"]]
    for key, title in (("wifi", "Wi-Fi hotspots"), ("masts", "Telecom masts"), ("substations", "Power substations")):
        rows = value.get(key) or []
        lines.append(f"{title}: {len(rows)}" + ("" if rows else " mapped."))
        for row in rows[:5]:
            lines.append(f"  • {row['name'] or row['kind'] or 'unnamed'}"
                         + (f" ({row['kind']})" if row['name'] and row['kind'] else "")
                         + (f", {row['operator']}" if row['operator'] and row['operator'] != row['name'] else "")
                         + (f", fee: {row['fee']}" if row['fee'] else "") + f" · {row['distance_km']:g} km {row['direction']}")
    lines.append(value["basis"])
    return lines
