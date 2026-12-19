"""Airport weather: the latest METAR and TAF of an airport, decoded into plain words (2026-12-19).

From the aviation weather layers of github.com/bilawalsidhu/gods-eye-view (MIT, commit 9b80995), rewritten for HAYAT.
NOAA's Aviation Weather Center (aviationweather.gov) serves METAR reports and TAF forecasts for airports worldwide as
JSON, keyless. Airports are found by ICAO code, IATA code, name or city in HAYAT's OurAirports table (airports.py).

Flight categories follow the US definitions (ceiling and visibility):
LIFR below 500 ft or 1 mile, IFR below 1,000 ft or 3 miles, MVFR up to 3,000 ft or 5 miles, VFR above.
U.S. public data (NOAA/NWS); no endorsement implied. Not an official weather briefing.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

from app.intelligence.explore import compass

METAR = "https://aviationweather.gov/api/data/metar"
TAF = "https://aviationweather.gov/api/data/taf"
COVER = {"SKC": "clear sky", "CLR": "clear below 12,000 ft", "NSC": "no significant cloud", "NCD": "no cloud detected",
         "CAVOK": "ceiling and visibility OK", "FEW": "few clouds", "SCT": "scattered clouds", "BKN": "broken clouds",
         "OVC": "overcast", "VV": "sky obscured (vertical visibility)", "OVX": "sky obscured"}
CHANGES = {"FM": "from", "TEMPO": "temporarily", "BECMG": "becoming", "PROB": "chance of"}
WEATHER = {"RA": "rain", "DZ": "drizzle", "SN": "snow", "SG": "snow grains", "PL": "ice pellets", "GR": "hail", "GS": "small hail",
           "UP": "unknown precipitation", "BR": "mist", "FG": "fog", "HZ": "haze", "FU": "smoke", "DU": "dust", "SA": "sand",
           "VA": "volcanic ash", "SQ": "squalls", "FC": "funnel cloud", "SS": "sandstorm", "DS": "duststorm", "PO": "dust whirls",
           "TS": "thunderstorm", "SH": "showers", "FZ": "freezing", "BL": "blowing", "DR": "drifting", "MI": "shallow",
           "BC": "patches of", "PR": "partial", "VC": "nearby"}


def _visibility(value: Any) -> float | None:
    """Statute miles; '10+' and '6+' count as their number."""
    text = str(value if value is not None else "").strip().rstrip("+")
    try:
        if " " in text and "/" in text:
            whole, fraction = text.split(" ", 1)
            top, bottom = fraction.split("/")
            return float(whole) + float(top) / float(bottom)
        if "/" in text:
            top, bottom = text.split("/")
            return float(top) / float(bottom)
        return float(text)
    except (ValueError, ZeroDivisionError):
        return None


def ceiling(clouds: Any, vertical: Any = None) -> int | None:
    """The lowest broken, overcast or obscured layer, in feet."""
    bases = [int(layer["base"]) for layer in clouds or [] if isinstance(layer, dict) and layer.get("cover") in ("BKN", "OVC", "VV", "OVX")
             and isinstance(layer.get("base"), (int, float))]
    if isinstance(vertical, (int, float)):
        bases.append(int(vertical))
    return min(bases) if bases else None


def category(ceiling_ft: int | None, visibility_sm: float | None) -> str | None:
    if ceiling_ft is None and visibility_sm is None:
        return None
    ceiling_ft = 99999 if ceiling_ft is None else ceiling_ft
    visibility_sm = 99.0 if visibility_sm is None else visibility_sm
    if ceiling_ft < 500 or visibility_sm < 1:
        return "LIFR"
    if ceiling_ft < 1000 or visibility_sm < 3:
        return "IFR"
    if ceiling_ft <= 3000 or visibility_sm <= 5:
        return "MVFR"
    return "VFR"


def weather_words(text: Any) -> str:
    """'-RA BR' → 'light rain, mist'."""
    words = []
    for token in str(text or "").split():
        intensity = "light " if token.startswith("-") else "heavy " if token.startswith("+") else ""
        code = token.lstrip("+-")
        parts = [WEATHER.get(code[index:index + 2], code[index:index + 2]) for index in range(0, len(code), 2)]
        words.append(intensity + " ".join(parts))
    return ", ".join(words)


def _wind(direction: Any, speed: Any, gust: Any) -> str:
    if speed in (None, "") or (isinstance(speed, (int, float)) and speed == 0):
        return "calm" if speed == 0 else "wind not given"
    where = "variable" if str(direction).upper() == "VRB" else (
        f"{int(direction):03d}° ({compass(float(direction))})" if isinstance(direction, (int, float)) else "?")
    return f"{where} at {int(speed)} kt" + (f", gusts {int(gust)} kt" if isinstance(gust, (int, float)) and gust else "")


def _clouds(layers: Any) -> str:
    if not layers:
        return "no cloud reported"
    parts = []
    for layer in layers:
        if not isinstance(layer, dict):
            continue
        cover = str(layer.get("cover") or "")
        base = layer.get("base")
        parts.append(COVER.get(cover, cover) + (f" at {int(base):,} ft" if isinstance(base, (int, float)) else ""))
    return ", ".join(parts) or "no cloud reported"


class AviationWeather:
    def __init__(self, explore: Any, folder: Any = None, clock: Any = None) -> None:
        self.explore = explore
        self.folder = folder
        self.clock = clock or (lambda: datetime.now(UTC))

    def _airport(self, query: str) -> dict[str, Any]:
        from app.intelligence import airports

        text = " ".join(str(query or "").split()).strip()
        text = re.sub(r"\s+(?:international\s+)?airport$", "", text, flags=re.IGNORECASE).strip() or text
        if not text:
            raise ValueError("Name an airport: its ICAO code (4 letters, e.g. KJFK), IATA code (3 letters, e.g. JFK) or name.")
        found = None
        if self.folder is not None:
            found = airports.find(self.folder, text)
            if found is None and not airports.table(self.folder):
                airports.ensure(self.explore.fetcher, self.folder)  # downloaded once, as for the airport map layer
                found = airports.find(self.folder, text)
        if found and found.get("icao"):
            return {"icao": str(found["icao"]).upper(), "iata": found.get("iata") or "", "name": found.get("name") or "",
                    "city": found.get("city") or "", "country": found.get("country") or ""}
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9]{3}", text):
            return {"icao": text.upper(), "iata": "", "name": "", "city": "", "country": ""}
        raise ValueError(f"No airport called {text!r} in HAYAT's airport list (large and medium airports). Give its ICAO code "
                         "(4 letters, e.g. KJFK) or IATA code (3 letters, e.g. JFK).")

    def report(self, airport: str, forecast: bool = True) -> dict[str, Any]:
        where = self._airport(airport)
        icao = where["icao"]
        rows = self.explore._json(f"awc-metar-{icao}", f"{METAR}?{urlencode({'ids': icao, 'format': 'json'})}", 300, 512 * 1024)
        metar = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None
        now = self.clock()
        value: dict[str, Any] = {"intelligence": True, "explore": "airport_weather", "airport": where, "metar": None, "taf": None,
                                 "source": "NOAA Aviation Weather Center (aviationweather.gov; U.S. public data)",
                                 "basis": "The airport's latest observation (METAR) and forecast (TAF) as published. Not an "
                                          "official weather briefing: use your own flight-planning sources before flying."}
        if metar:
            observed = datetime.fromtimestamp(int(metar["obsTime"]), UTC) if isinstance(metar.get("obsTime"), (int, float)) else None
            visibility = _visibility(metar.get("visib"))
            ceiling_ft = ceiling(metar.get("clouds"), metar.get("vertVis"))
            altimeter = metar.get("altim") if isinstance(metar.get("altim"), (int, float)) else None
            value["metar"] = {
                "raw": metar.get("rawOb"), "observed": observed.isoformat(timespec="minutes") if observed else None,
                "age_minutes": round((now - observed).total_seconds() / 60) if observed else None,
                "station_name": metar.get("name"), "wind": _wind(metar.get("wdir"), metar.get("wspd"), metar.get("wgst")),
                "visibility_sm": visibility, "visibility_text": str(metar.get("visib") if metar.get("visib") is not None else "?"),
                "clouds": _clouds(metar.get("clouds")), "ceiling_ft": ceiling_ft, "weather": weather_words(metar.get("wxString")),
                "temperature_c": metar.get("temp"), "dewpoint_c": metar.get("dewp"),
                "altimeter_hpa": altimeter, "altimeter_inhg": round(altimeter * 0.0295300, 2) if altimeter else None,
                "category": metar.get("fltCat") or category(ceiling_ft, visibility)}
        if forecast:
            rows = self.explore._json(f"awc-taf-{icao}", f"{TAF}?{urlencode({'ids': icao, 'format': 'json'})}", 900, 512 * 1024)
            taf = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None
            if taf:
                periods = []
                for period in taf.get("fcsts") or []:
                    if not isinstance(period, dict):
                        continue
                    start = datetime.fromtimestamp(int(period["timeFrom"]), UTC) if isinstance(period.get("timeFrom"), (int, float)) else None
                    end = datetime.fromtimestamp(int(period["timeTo"]), UTC) if isinstance(period.get("timeTo"), (int, float)) else None
                    if end is not None and end <= now:
                        continue
                    visibility = _visibility(period.get("visib"))
                    ceiling_ft = ceiling(period.get("clouds"), period.get("vertVis"))
                    change = str(period.get("fcstChange") or "")
                    periods.append({"from": start.isoformat(timespec="minutes") if start else None,
                                    "to": end.isoformat(timespec="minutes") if end else None,
                                    "change": (CHANGES.get(change, change.lower()) + (f" {period['probability']}%" if period.get("probability") else ""))
                                              if change else "",
                                    "wind": _wind(period.get("wdir"), period.get("wspd"), period.get("wgst")),
                                    "visibility_text": str(period.get("visib") if period.get("visib") is not None else "?"),
                                    "clouds": _clouds(period.get("clouds")), "weather": weather_words(period.get("wxString")),
                                    "category": category(ceiling_ft, visibility)})
                order = ["VFR", "MVFR", "IFR", "LIFR"]
                worst = max((period["category"] for period in periods if period["category"]), key=order.index, default=None)
                value["taf"] = {"raw": taf.get("rawTAF"), "issued": taf.get("issueTime"), "periods": periods, "worst": worst}
        if not value["metar"] and not value["taf"]:
            raise ValueError(f"No current METAR or TAF for {icao}: the station may not report, or not recently.")
        return value


AVIATION_TOOLS = ("airport_weather",)


def register_aviation_weather_tools(registry: Any, weather: AviationWeather) -> None:
    registry.register("airport_weather", "An airport's latest weather report (METAR) and forecast (TAF) from NOAA's Aviation "
                      "Weather Center, decoded into plain words: wind, visibility, clouds and ceiling, temperature, pressure and "
                      "the flight category (VFR, MVFR, IFR, LIFR). Airports worldwide, by ICAO or IATA code or name.",
                      {"type": "object", "properties": {"airport": {"type": "string", "minLength": 2, "maxLength": 120},
                                                        "forecast": {"type": "boolean"}},
                       "required": ["airport"], "additionalProperties": False}, "low", "public_web_read", weather.report)


def _when(text: str | None) -> str:
    return f"{datetime.fromisoformat(text):%d %H:%MZ}" if text else "?"


def report_lines(value: dict[str, Any]) -> list[str]:
    where = value["airport"]
    label = where["icao"] + (f"/{where['iata']}" if where.get("iata") else "") + (f" ({where['name']})" if where.get("name") else "")
    lines = []
    metar = value.get("metar")
    if metar:
        age = f", {metar['age_minutes']} min ago" if metar.get("age_minutes") is not None else ""
        lines.append(f"Weather at {label}, observed {_when(metar.get('observed'))}{age}: "
                     + (f"{metar['category']}. " if metar.get("category") else ""))
        parts = [f"wind {metar['wind']}", f"visibility {metar['visibility_text']} statute miles", metar["clouds"]]
        if metar.get("weather"):
            parts.append(metar["weather"])
        if metar.get("temperature_c") is not None:
            parts.append(f"temperature {metar['temperature_c']:g} °C" + (f", dew point {metar['dewpoint_c']:g} °C"
                                                                          if metar.get("dewpoint_c") is not None else ""))
        if metar.get("altimeter_hpa"):
            parts.append(f"pressure {metar['altimeter_hpa']:.0f} hPa ({metar['altimeter_inhg']:.2f} inHg)")
        lines.append("  " + "; ".join(parts) + ".")
        if metar.get("raw"):
            lines.append(f"  METAR: {metar['raw']}")
    else:
        lines.append(f"No current METAR for {label}.")
    taf = value.get("taf")
    if taf:
        lines.append("Forecast (TAF" + (f", worst ahead: {taf['worst']}" if taf.get("worst") else "") + "):")
        for period in taf["periods"][:6]:
            lines.append(f"  • {period['change'] + ' ' if period['change'] else ''}{_when(period['from'])}–{_when(period['to'])}: "
                         f"{period['category'] or '?'}, wind {period['wind']}, visibility {period['visibility_text']} miles, "
                         f"{period['clouds']}" + (f", {period['weather']}" if period["weather"] else "") + ".")
        if taf.get("raw"):
            lines.append(f"  TAF: {taf['raw']}")
    lines.append("Not an official weather briefing.")
    return lines
