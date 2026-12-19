"""Power plants worldwide, from the World Resources Institute's Global Power Plant Database (2026-12-19, fifth
gods-eye-view wave).

From the power-plant layer of github.com/bilawalsidhu/gods-eye-view (MIT), rewritten for HAYAT. WRI's database
(version 1.3.0) lists 34,936 plants in 167 countries: name, nameplate capacity, main and other fuels, the year it
started, owner, and reported or estimated generation. It is published under CC BY 4.0 ("World Resources Institute,
Global Power Plant Database (2021)"); HAYAT reads the CSV from WRI's repository, pinned to one commit.

WRI stopped updating the database in early 2022, and its README says so: plants built or closed since then are missing
or still listed. Every answer says this.
"""
from __future__ import annotations

import csv
import io
import math
from typing import Any

from app.intelligence.explore import bearing_deg, bounds as map_bounds, compass, derived, distance_km, inside

COMMIT = "7a91cfbb2a4e272597acbc00506d61fc1ec73b3d"
CSV_URL = (f"https://raw.githubusercontent.com/wri/global-power-plant-database/{COMMIT}/output_database/"
           "global_power_plant_database.csv")
#: The database is final (version 1.3.0); a quarter between reads is plenty.
TTL = 90 * 86400
TEXT_TYPES = {"text/plain", "text/csv", "application/octet-stream"}
FUELS = ("Coal", "Gas", "Oil", "Nuclear", "Hydro", "Wind", "Solar", "Biomass", "Waste", "Geothermal", "Storage",
         "Cogeneration", "Petcoke", "Wave and Tidal", "Other")
FUEL_WORDS = {"natural gas": "Gas", "lng": "Gas", "gas-fired": "Gas", "coal-fired": "Coal", "lignite": "Coal",
              "hydroelectric": "Hydro", "hydropower": "Hydro", "dam": "Hydro", "dams": "Hydro", "photovoltaic": "Solar",
              "pv": "Solar", "solar farm": "Solar", "wind farm": "Wind", "tidal": "Wave and Tidal", "wave": "Wave and Tidal",
              "battery": "Storage", "batteries": "Storage", "pumped storage": "Storage", "diesel": "Oil",
              "atomic": "Nuclear", "geothermal": "Geothermal", "biomass": "Biomass", "waste": "Waste"}
#: Common names for the countries whose WRI name differs.
COUNTRY_WORDS = {"usa": "United States of America", "us": "United States of America", "u.s.": "United States of America",
                 "united states": "United States of America", "america": "United States of America",
                 "uk": "United Kingdom", "britain": "United Kingdom", "great britain": "United Kingdom",
                 "england": "United Kingdom", "scotland": "United Kingdom", "wales": "United Kingdom",
                 "republic of korea": "South Korea", "czechia": "Czech Republic", "ivory coast": "Cote DIvoire",
                 "côte d'ivoire": "Cote DIvoire", "cote d'ivoire": "Cote DIvoire", "drc": "Democratic Republic of the Congo",
                 "dr congo": "Democratic Republic of the Congo", "syria": "Syrian Arab Republic",
                 "north macedonia": "Macedonia", "uae": "United Arab Emirates", "holland": "Netherlands"}
CREDIT = "World Resources Institute, Global Power Plant Database v1.3.0 (2021), CC BY 4.0"


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def fuel_name(value: str) -> str:
    """The database's fuel name for a word ("natural gas" → Gas, "nuclear" → Nuclear); '' when it is none."""
    word = " ".join(str(value or "").lower().replace("power", " ").replace("plants", " ").replace("plant", " ")
                    .replace("stations", " ").replace("station", " ").split())
    if not word:
        return ""
    return FUEL_WORDS.get(word) or next((fuel for fuel in FUELS if fuel.lower() == word), "")


def condense(content: bytes) -> list[list[Any]]:
    """Each plant as [name, country, ISO code, MW, lat, lon, fuel, other fuels, year started, owner, GWh, GWh year,
    whether the GWh is WRI's estimate]."""
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig", "replace")))
    found = []
    for row in reader:
        lat, lon, megawatts = _number(row.get("latitude")), _number(row.get("longitude")), _number(row.get("capacity_mw"))
        if lat is None or lon is None or megawatts is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        generation, year, estimated = None, None, False
        for candidate in range(2019, 2012, -1):
            if (reported := _number(row.get(f"generation_gwh_{candidate}"))) is not None:
                generation, year = reported, candidate
                break
        if generation is None:
            for candidate in range(2017, 2012, -1):
                if (guess := _number(row.get(f"estimated_generation_gwh_{candidate}"))) is not None:
                    generation, year, estimated = guess, candidate, True
                    break
        started = _number(row.get("commissioning_year"))
        found.append([" ".join(str(row.get("name") or "?").split())[:100], str(row.get("country_long") or "")[:60],
                      str(row.get("country") or "")[:3], round(megawatts, 1), round(lat, 4), round(lon, 4),
                      str(row.get("primary_fuel") or "Other"),
                      "/".join(value for key in ("other_fuel1", "other_fuel2", "other_fuel3") if (value := str(row.get(key) or "")))[:60],
                      int(started) if started else None, " ".join(str(row.get("owner") or "").split())[:80],
                      round(generation, 1) if generation is not None else None, year, estimated])
    if len(found) < 1000:
        raise ValueError("WRI's power plant table did not load.")
    return found


def plant(row: list[Any]) -> dict[str, Any]:
    return {"name": row[0], "country": row[1], "country_code": row[2], "capacity_mw": row[3], "latitude": row[4],
            "longitude": row[5], "fuel": row[6], "other_fuels": row[7], "started": row[8], "owner": row[9],
            "generation_gwh": row[10], "generation_year": row[11], "generation_estimated": row[12]}


def mix(rows: list[list[Any]]) -> list[dict[str, Any]]:
    """Capacity by main fuel, largest first."""
    totals: dict[str, list[float]] = {}
    for row in rows:
        entry = totals.setdefault(row[6], [0.0, 0])
        entry[0] += row[3]
        entry[1] += 1
    return [{"fuel": fuel, "capacity_mw": round(total, 1), "plants": int(count)}
            for fuel, (total, count) in sorted(totals.items(), key=lambda item: -item[1][0])]


class PowerPlants:
    def __init__(self, explore: Any) -> None:
        self.explore = explore

    def _rows(self) -> list[list[Any]]:
        return derived(self.explore, "wri-power-plants", CSV_URL, TTL, 24 * 1024 * 1024, TEXT_TYPES, condense)

    def country_of(self, rows: list[list[Any]], name: str) -> str:
        value = " ".join(str(name or "").lower().replace("the ", " ").split())
        wanted = COUNTRY_WORDS.get(value, value)
        names = {row[1] for row in rows}
        exact = next((country for country in names if country.lower() == wanted.lower()), "")
        if exact:
            return exact
        code = next((row[1] for row in rows if row[2].lower() == value), "")
        if code:
            return code
        partial = sorted(country for country in names if wanted and wanted.lower() in country.lower())
        if len(partial) == 1:
            return partial[0]
        raise ValueError(f"WRI's database has no country called {name}." if not partial else
                         f"{name} could be {', '.join(partial[:5])}: name one.")

    def exact_country(self, rows: list[list[Any]], name: str) -> str:
        """The WRI country a place name is exactly (a whole country is searched, not 100 km around its centre); ''."""
        value = " ".join(str(name or "").lower().replace("the ", " ").split())
        wanted = COUNTRY_WORDS.get(value, value)
        return next((row[1] for row in rows if row[1].lower() == wanted.lower()), "")

    def find(self, place: str = "", country: str = "", fuel: str = "", radius_km: float = 100,
             limit: int = 10) -> dict[str, Any]:
        limit = max(1, min(40, int(limit or 10)))
        wanted = fuel_name(fuel) if fuel else ""
        # What was asked is checked before the 12 MB table is read: a request that cannot be answered downloads nothing.
        if fuel and not wanted:
            raise ValueError(f"{fuel} is not one of the database's fuels: {', '.join(FUELS)}.")
        if not place and not country:
            raise ValueError("Name a place or a country.")
        rows = self._rows()
        if place and not country and (whole := self.exact_country(rows, place)):
            place, country = "", whole
        value: dict[str, Any] = {"intelligence": True, "explore": "power_plants", "fuel": wanted, "source": CREDIT,
                                 "basis": "WRI stopped updating this database in early 2022 (version 1.3.0): plants "
                                          "built or closed since are missing or still listed. Capacity is nameplate; "
                                          "generation is the latest year reported, or WRI's own estimate where marked."}
        if place:
            where = self.explore._place(place)
            lat, lon = where["latitude"], where["longitude"]
            radius = max(1.0, min(1000.0, float(radius_km or 100)))
            chosen = []
            for row in rows:
                if wanted and row[6] != wanted:
                    continue
                away = distance_km(lat, lon, row[4], row[5])
                if away <= radius:
                    chosen.append((row, away))
            value.update(place=where["name"], radius_km=radius, country="")
            area = [row for row, _away in chosen]
            chosen.sort(key=lambda pair: -pair[0][3])
            value["plants"] = [{**plant(row), "distance_km": round(away, 1),
                                "direction": compass(bearing_deg(lat, lon, row[4], row[5]))} for row, away in chosen[:limit]]
        elif country:
            name = self.country_of(rows, country)
            area = [row for row in rows if row[1] == name and (not wanted or row[6] == wanted)]
            value.update(place="", country=name)
            value["plants"] = [plant(row) for row in sorted(area, key=lambda row: -row[3])[:limit]]
        else:
            raise ValueError("Name a place or a country.")
        value.update(count=len(area), capacity_mw=round(sum(row[3] for row in area), 1), mix=mix(area)[:8])
        return value

    def layer(self, south: float, west: float, north: float, east: float, fuel: str = "", limit: int = 2500) -> dict[str, Any]:
        """The atlas's power-plant layer: plants inside the map bounds, largest first."""
        south, west, north, east = map_bounds(south, west, north, east)
        wanted = fuel_name(fuel) if fuel else ""
        found = [row for row in self._rows() if (not wanted or row[6] == wanted) and inside(row[4], row[5], south, west, north, east)]
        found.sort(key=lambda row: -row[3])
        return {"items": [{"name": row[0], "latitude": row[4], "longitude": row[5], "capacity_mw": row[3], "fuel": row[6],
                           "country": row[1], "started": row[8]} for row in found[:max(1, min(5000, int(limit)))]],
                "count": min(len(found), limit), "in_view": len(found), "source": CREDIT}


POWER_TOOLS = ("power_plants",)


def register_power_tools(registry: Any, plants: PowerPlants) -> None:
    registry.register("power_plants", "Power plants near a place or in a country, largest first, with capacity, fuel, "
                      "start year, owner and generation, and the area's capacity by fuel (WRI Global Power Plant "
                      "Database, 2021; no longer updated). Filter by fuel: coal, gas, oil, nuclear, hydro, wind, solar, ...",
                      {"type": "object", "properties": {"place": {"type": "string", "maxLength": 200},
                                                        "country": {"type": "string", "maxLength": 80},
                                                        "fuel": {"type": "string", "maxLength": 40},
                                                        "radius_km": {"type": "number", "minimum": 1, "maximum": 1000},
                                                        "limit": {"type": "integer", "minimum": 1, "maximum": 40}},
                       "required": [], "additionalProperties": False}, "low", "public_web_read", plants.find)


def _megawatts(value: float) -> str:
    return f"{value / 1000:,.1f} GW" if value >= 1000 else f"{value:,.0f} MW"


def report_lines(value: dict[str, Any]) -> list[str]:
    fuel = f"{value['fuel'].lower()} " if value.get("fuel") else ""
    where = (f"within {value['radius_km']:g} km of {value['place']}" if value.get("place") else f"in {value['country']}")
    if not value["count"]:
        return [f"WRI's database lists no {fuel}power plant {where}.", value["basis"]]
    lines = [f"{value['count']:,} {fuel}power plants {where}, {_megawatts(value['capacity_mw'])} in all (WRI, 2021):"]
    if not value.get("fuel") and value["mix"]:
        lines.append("By fuel: " + ", ".join(f"{item['fuel'].lower()} {_megawatts(item['capacity_mw'])}" for item in value["mix"]) + ".")
    for item in value["plants"]:
        parts = [_megawatts(item["capacity_mw"]), item["fuel"].lower() + (f" (also {item['other_fuels'].lower()})" if item.get("other_fuels") else "")]
        if item.get("started"):
            parts.append(f"since {item['started']}")
        if item.get("owner"):
            parts.append(item["owner"])
        if item.get("generation_gwh") is not None:
            parts.append(f"{'about ' if item['generation_estimated'] else ''}{item['generation_gwh']:,.0f} GWh in {item['generation_year']}"
                         + (" (WRI estimate)" if item["generation_estimated"] else ""))
        if item.get("distance_km") is not None:
            parts.append(f"{item['distance_km']:g} km {item['direction']}")
        elif item.get("country") and not value.get("country"):
            parts.append(item["country"])
        lines.append(f"• {item['name']} · " + " · ".join(parts))
    lines.append(value["basis"])
    lines.append(f"Source: {value['source']}.")
    return lines
