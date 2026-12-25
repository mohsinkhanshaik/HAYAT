"""Everyday public facts on request: public holidays, air quality and chemical compounds (2026-12-20).

Three free public APIs that need no key:

* **Nager.Date** (date.nager.at) -- public holidays by country and year for about 200 countries (open source).
* **Open-Meteo Air Quality** (air-quality-api.open-meteo.com) -- CAMS forecasts of fine and coarse particles, ozone and
  nitrogen dioxide, with the US and European air quality indexes; free for non-commercial use, credited (CC BY 4.0).
* **PubChem** (pubchem.ncbi.nlm.nih.gov, NCBI) -- a compound's formula, molecular weight and names; NCBI asks callers to
  stay under five requests a second.

All three close their API paths to automated readers in robots.txt (``Disallow: /api/v``, ``Disallow: /`` and
``Disallow: /rest/pug/``). HAYAT therefore reads them only for what the owner asks, and only when Research access is
set to skip robots.txt for the owner's own requests -- as for Radio Browser, Adzuna and USAJOBS -- never in automatic
rounds. Each answer names its source and says what kind of figure it is.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any
from urllib.parse import quote, urlencode

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

HOLIDAYS = "https://date.nager.at/api/v3/PublicHolidays/{year}/{country}"
COUNTRIES = "https://date.nager.at/api/v3/AvailableCountries"
AIR = "https://air-quality-api.open-meteo.com/v1/air-quality"
COMPOUND = ("https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{name}/property/"
            "MolecularFormula,MolecularWeight,IUPACName,SMILES/JSON")
HOLIDAY_TTL, AIR_TTL, COMPOUND_TTL = 86400, 900, 7 * 86400

CREDITS = {"holidays": "Nager.Date (date.nager.at), open-source public holiday data",
           "air": "Open-Meteo Air Quality (CAMS forecasts), CC BY 4.0",
           "compound": "PubChem (U.S. National Library of Medicine), public domain"}
#: The robots.txt refusal, in the owner's words, per source.
CLOSED = ("{source}'s robots.txt closes its API to automated readers. HAYAT reads it only for what you ask, and only if "
          "you choose \"Skip robots.txt for my own requests\" in Research access.")
#: Common names Nager.Date's country list does not use.
COUNTRY_ALIASES = {"usa": "US", "us": "US", "america": "US", "united states of america": "US", "uk": "GB",
                   "britain": "GB", "great britain": "GB", "england": "GB", "scotland": "GB", "wales": "GB",
                   "holland": "NL", "south korea": "KR", "korea": "KR", "russia": "RU", "czechia": "CZ"}
#: US EPA AQI bands and the European AQI bands Open-Meteo reports, upper bound first-fit.
US_BANDS = ((50, "good"), (100, "moderate"), (150, "unhealthy for sensitive groups"), (200, "unhealthy"),
            (300, "very unhealthy"), (float("inf"), "hazardous"))
EU_BANDS = ((20, "good"), (40, "fair"), (60, "moderate"), (80, "poor"), (100, "very poor"),
            (float("inf"), "extremely poor"))


def band(value: Any, bands: tuple[tuple[float, str], ...]) -> str:
    """The category an index value falls in, or '' when there is no value."""
    if not isinstance(value, (int, float)):
        return ""
    return next(name for upper, name in bands if value <= upper)


class Everyday:
    def __init__(self, explore: Any, today: Any = None) -> None:
        self.explore = explore
        self.today = today or date.today

    def _read(self, key: str, url: str, ttl: float, source: str, max_bytes: int = 2 * 1024 * 1024) -> Any:
        try:
            return self.explore._json(key, url, ttl, max_bytes)
        except Exception as exc:
            if type(exc).__name__ == "RobotsDisallowed":
                raise ValueError(CLOSED.format(source=source)) from exc
            raise

    # ------------------------------------------------------------------ holidays
    def _country(self, country: str) -> tuple[str, str]:
        text = " ".join(str(country or "").split())
        if not text:
            raise ValueError("Name a country, or give its two-letter code (US, DE, GB).")
        alias = COUNTRY_ALIASES.get(text.casefold())
        listed = self._read("holiday-countries", COUNTRIES, HOLIDAY_TTL, "Nager.Date")
        names = {str(row.get("countryCode", "")).upper(): str(row.get("name", "")) for row in listed if isinstance(row, dict)}
        code = alias or (text.upper() if len(text) == 2 else
                         next((key for key, name in names.items() if name.casefold() == text.casefold()), ""))
        if code not in names:
            raise ValueError(f"Nager.Date has no public holiday list for {text}. It covers {len(names)} countries"
                             + (" (India is not one of them)." if text.casefold() in {"india", "in"} else "."))
        return code, names[code]

    def holidays(self, country: str, year: int = 0) -> dict[str, Any]:
        today = self.today()
        year = int(year or today.year)
        if not 1975 <= year <= 2075:
            raise ValueError("Choose a year from 1975 to 2075.")
        code, name = self._country(country)
        try:
            rows = self._read(f"holidays-{year}-{code}", HOLIDAYS.format(year=year, country=code), HOLIDAY_TTL, "Nager.Date")
        except ValueError:
            raise
        except Exception as exc:  # an empty answer (HTTP 204) is not JSON: no list for that year
            if type(exc).__name__ == "JSONDecodeError":
                raise ValueError(f"Nager.Date has no public holidays listed for {name} in {year}.") from exc
            raise
        holidays = [{"date": row["date"], "name": row.get("name") or row.get("localName"),
                     "local_name": row.get("localName"), "types": list(row.get("types") or []),
                     "nationwide": bool(row.get("global", True)), "regions": list(row.get("counties") or [])}
                    for row in rows if isinstance(row, dict) and row.get("date")]
        upcoming = next((row for row in holidays if row["date"] >= today.isoformat()), None)
        if upcoming is None and year == today.year:     # after this year's last one, the next is in next year's list
            try:
                following = self._read(f"holidays-{year + 1}-{code}", HOLIDAYS.format(year=year + 1, country=code),
                                       HOLIDAY_TTL, "Nager.Date")
                first = next((row for row in following if isinstance(row, dict) and row.get("date")), None)
                upcoming = first and {"date": first["date"], "name": first.get("name") or first.get("localName"),
                                      "local_name": first.get("localName"), "types": list(first.get("types") or []),
                                      "nationwide": bool(first.get("global", True)), "regions": list(first.get("counties") or [])}
            except Exception:                           # the list that was asked for is still right without it
                log_swallowed(_log, "reading next year's public holidays")
        return {"explore": "holidays", "today": today.isoformat(), "country": name, "country_code": code, "year": year, "holidays": holidays, "count": len(holidays),
                "next": upcoming, "source": CREDITS["holidays"],
                "basis": "Official public holidays as Nager.Date lists them; regional ones say where they apply. "
                         "Days off can still be moved by a government at short notice."}

    # ------------------------------------------------------------------ air
    def air(self, place: str) -> dict[str, Any]:
        if not str(place or "").strip():
            raise ValueError("Name a place for its air quality.")
        where = self.explore._place(place)
        lat, lon = float(where["latitude"]), float(where["longitude"])
        query = urlencode({"latitude": f"{lat:.3f}", "longitude": f"{lon:.3f}", "timezone": "auto", "forecast_days": 2,
                           "current": "us_aqi,european_aqi,pm2_5,pm10,ozone,nitrogen_dioxide", "hourly": "us_aqi"})
        data = self._read(f"air-{lat:.2f}-{lon:.2f}", f"{AIR}?{query}", AIR_TTL, "Open-Meteo Air Quality")
        now = data.get("current") or {}
        units = data.get("current_units") or {}
        if now.get("us_aqi") is None and now.get("pm2_5") is None:
            raise ValueError(f"Open-Meteo has no air quality figures for {where['name']} right now.")
        hours = data.get("hourly") or {}
        ahead = [(when, value) for when, value in zip(hours.get("time") or [], hours.get("us_aqi") or [])
                 if isinstance(value, (int, float)) and str(when) > str(now.get("time", ""))][:12]
        worst = max(ahead, key=lambda item: item[1]) if ahead else None
        best = min(ahead, key=lambda item: item[1]) if ahead else None
        pollutants = {key: {"value": now.get(key), "unit": units.get(key, "μg/m³")}
                      for key in ("pm2_5", "pm10", "ozone", "nitrogen_dioxide") if now.get(key) is not None}
        return {"explore": "air", "place": where["name"], "latitude": lat, "longitude": lon, "local_time": now.get("time"),
                "timezone": data.get("timezone"), "us_aqi": now.get("us_aqi"), "us_category": band(now.get("us_aqi"), US_BANDS),
                "european_aqi": now.get("european_aqi"), "european_category": band(now.get("european_aqi"), EU_BANDS),
                "pollutants": pollutants,
                "next_12_hours": ({"worst": {"time": worst[0], "us_aqi": worst[1], "category": band(worst[1], US_BANDS)},
                                   "best": {"time": best[0], "us_aqi": best[1], "category": band(best[1], US_BANDS)}}
                                  if worst else None),
                "source": CREDITS["air"],
                "basis": "A model forecast for the area (about 11 km across in Europe, 40 km elsewhere), not a reading "
                         "from a street sensor; local smoke or traffic can differ."}

    # ------------------------------------------------------------------ compounds
    def compound(self, name: str) -> dict[str, Any]:
        text = " ".join(str(name or "").split())
        if not text or len(text) > 120:
            raise ValueError("Name a chemical compound (up to 120 characters), for example caffeine or sodium chloride.")
        try:
            data = self._read(f"compound-{text.casefold()}", COMPOUND.format(name=quote(text, safe="")), COMPOUND_TTL,
                              "PubChem")
        except ValueError:
            raise
        except Exception as exc:
            if getattr(getattr(exc, "response", None), "status_code", None) == 404:
                raise ValueError(f"PubChem has no compound called {text!r}. Check the spelling or try another name.") from exc
            raise
        rows = ((data or {}).get("PropertyTable") or {}).get("Properties") or []
        if not rows:
            raise ValueError(f"PubChem has no compound called {text!r}.")
        row = rows[0]
        try:
            weight = float(row.get("MolecularWeight"))
        except (TypeError, ValueError):
            weight = None
        cid = row.get("CID")
        return {"explore": "compound", "name": text, "cid": cid, "formula": row.get("MolecularFormula"), "molecular_weight_g_per_mol": weight,
                "iupac_name": row.get("IUPACName"), "smiles": row.get("SMILES"),
                "other_matches": len(rows) - 1,
                "url": f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}" if cid else "",
                "source": CREDITS["compound"],
                "basis": "PubChem's computed properties for the best match of the name; a name can stand for more than "
                         "one compound, so check the formula and the PubChem page."}


#: What the US EPA advises at each level of its index (AirNow, "Air Quality Guide for Particle Pollution").
ADVICE = {"unhealthy for sensitive groups": "People with asthma, heart or lung disease, children and older people should "
                                            "cut back on long or heavy effort outdoors.",
          "unhealthy": "Everyone should cut back on long or heavy effort outdoors; people at higher risk should avoid it.",
          "very unhealthy": "Everyone should avoid long or heavy effort outdoors; people at higher risk should stay inside.",
          "hazardous": "Everyone should avoid all physical activity outdoors."}
_POLLUTANTS = {"pm2_5": "fine particles (PM2.5)", "pm10": "coarse particles (PM10)", "ozone": "ozone",
               "nitrogen_dioxide": "nitrogen dioxide"}


def _day(value: str) -> str:
    day = date.fromisoformat(str(value)[:10])
    return f"{day:%a} {day.day} {day:%b %Y}"


def _clock(value: Any) -> str:
    return str(value or "").replace("T", " ")[-5:]


def _the(country: str) -> str:
    """The country's name as a sentence says it: "in the United States"."""
    return f"the {country}" if country.startswith(("United ", "Netherlands", "Philippines", "Bahamas", "Gambia", "Dominican Rep",
                                                   "Central African", "Faroe", "Isle of")) else country


def _named(row: dict[str, Any]) -> str:
    local = row.get("local_name")
    where = "" if row.get("nationwide", True) else f" (only {', '.join(row.get('regions') or []) or 'some regions'})"
    return str(row.get("name")) + (f" ({local})" if local and local != row.get("name") else "") + where


def report_lines(value: dict[str, Any]) -> list[str]:
    """The reply for each kind, written from the figures alone."""
    kind = value["explore"]
    if kind == "holidays":
        today, upcoming = date.fromisoformat(value["today"]), value.get("next")
        lines = []
        if value["year"] == today.year:
            now = [row for row in value["holidays"] if row["date"] == value["today"]]
            lines.append(f"Today, {_day(value['today'])}, is " + (f"a public holiday in {_the(value['country'])}: {_named(now[0])}."
                                                                  if now else f"not a public holiday in {_the(value['country'])}."))
        if upcoming and upcoming["date"] > value["today"]:
            gap = (date.fromisoformat(upcoming["date"]) - today).days
            lines.append(f"Next: {_day(upcoming['date'])}, {_named(upcoming)}, in {gap} day{'s' if gap != 1 else ''}.")
        lines.append(f"Public holidays in {_the(value['country'])} in {value['year']} ({value['count']}):")
        lines += [f"• {_day(row['date'])}: {_named(row)}" for row in value["holidays"]]
    elif kind == "air":
        lines = [f"Air quality in {value['place']} at {_clock(value.get('local_time'))} there: "
                 + "; ".join(filter(None, (
                     f"US index {value['us_aqi']}, {value['us_category']}" if value.get("us_aqi") is not None else "",
                     f"European index {value['european_aqi']}, {value['european_category']}"
                     if value.get("european_aqi") is not None else ""))) + "."]
        if value.get("us_category") in ADVICE:
            lines.append(ADVICE[value["us_category"]] + " (US EPA advice for this level)")
        if value.get("pollutants"):
            lines.append("In the air: " + ", ".join(f"{_POLLUTANTS.get(key, key)} {row['value']:g} {row['unit']}"
                                                    for key, row in value["pollutants"].items()) + ".")
        ahead = value.get("next_12_hours")
        if ahead:
            worst, best = ahead["worst"], ahead["best"]
            lines.append(f"Next 12 hours: worst {worst['us_aqi']} ({worst['category']}) at {_clock(worst['time'])}, best "
                         f"{best['us_aqi']} ({best['category']}) at {_clock(best['time'])}, local time.")
    else:
        weight = value.get("molecular_weight_g_per_mol")
        lines = [f"{str(value['name'])[:1].upper()}{str(value['name'])[1:]}: formula {value['formula']}"
                 + (f", {weight:g} g/mol" if weight is not None else "") + "."]
        lines += [f"{label}: {value[key]}" for label, key in (("IUPAC name", "iupac_name"), ("SMILES", "smiles")) if value.get(key)]
        if value.get("url"):
            lines.append(f"PubChem CID {value['cid']}: {value['url']}")
    return lines                                        # explore_report adds the source and what kind of figure it is


def register_everyday_tools(registry: Any, everyday: Everyday) -> None:
    def obj(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
        return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}

    registry.register("public_holidays", "A country's public holidays for a year, with the next one to come and which "
                      "apply only to some regions (Nager.Date, about 200 countries; for your own requests).",
                      obj({"country": {"type": "string", "minLength": 2, "maxLength": 60},
                           "year": {"type": "integer", "minimum": 1975, "maximum": 2075}}, ("country",)),
                      "low", "public_api_get", everyday.holidays)
    registry.register("air_quality", "Air quality at a place now and over the next twelve hours: the US and European air "
                      "quality index in words, fine and coarse particles, ozone and nitrogen dioxide (Open-Meteo's CAMS "
                      "forecast, not a street sensor; for your own requests).",
                      obj({"place": {"type": "string", "minLength": 2, "maxLength": 200}}, ("place",)),
                      "low", "public_api_get", everyday.air)
    registry.register("chemical_compound", "A chemical compound by name: molecular formula, molecular weight, IUPAC name, "
                      "SMILES and its PubChem page (for your own requests).",
                      obj({"name": {"type": "string", "minLength": 2, "maxLength": 120}}, ("name",)),
                      "low", "public_api_get", everyday.compound)
