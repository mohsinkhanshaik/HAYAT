"""Aurora forecast: the chance of seeing the northern or southern lights from a place (2026-12-19).

From the Aurora layer of github.com/bilawalsidhu/gods-eye-view (MIT, commit 9b80995), rewritten for HAYAT. NOAA's
Space Weather Prediction Center runs the OVATION model: on a 1° grid, the probability (0-100 %) that an aurora is
visible overhead, about 30 to 90 minutes ahead. HAYAT adds:

* the probability low on the poleward horizon: an aurora high over a place up to about 800 km poleward can be seen
  low in that direction (HAYAT's approximation, not SWPC's view line);
* the 3-day Kp forecast, for "tonight" and "tomorrow", against a rule of thumb for this magnetic latitude;
* whether it is dark at the place, and when it gets dark.

Clouds are not known to this tool. All NOAA/SWPC data, U.S. public domain; no endorsement implied.
"""
from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

from app.intelligence.explore import distance_km, sun_elevation

OVATION = "https://services.swpc.noaa.gov/json/ovation_aurora_latest.json"
KP_FORECAST = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"
#: An aurora high over a place this far poleward can still be seen low on the horizon (about 100-300 km up).
HORIZON_KM = 800.0
#: The north geomagnetic (dipole) pole, IGRF-14 for 2025: used only for the magnetic latitude's rule of thumb.
POLE = (80.85, -72.76)
#: NOAA's geomagnetic storm scale.
G_SCALE = ((9, "G5 (extreme)"), (8, "G4 (severe)"), (7, "G3 (strong)"), (6, "G2 (moderate)"), (5, "G1 (minor)"))
DARK, TWILIGHT = -12.0, -6.0


def magnetic_latitude(latitude: float, longitude: float) -> float:
    """Dipole (geomagnetic) latitude in degrees."""
    plat, plon = map(math.radians, POLE)
    lat, lon = math.radians(latitude), math.radians(longitude)
    value = math.sin(lat) * math.sin(plat) + math.cos(lat) * math.cos(plat) * math.cos(lon - plon)
    return math.degrees(math.asin(max(-1.0, min(1.0, value))))


def kp_needed(magnetic: float) -> float:
    """Rule of thumb: the oval's edge reaches about 66.5° magnetic latitude at Kp 0 and moves about 2° towards the
    equator for each Kp step, so an aurora is overhead at this magnetic latitude from about this Kp."""
    return round(max(0.0, min(9.0, (66.5 - abs(magnetic)) / 2.05)), 1)


def g_scale(kp: float | None) -> str | None:
    if kp is None:
        return None
    return next((label for level, label in G_SCALE if kp >= level), None)


class Aurora:
    def __init__(self, explore: Any, clock: Any = None) -> None:
        self.explore = explore
        self.clock = clock or (lambda: datetime.now(UTC))

    def _grid(self) -> tuple[dict[tuple[int, int], float], dict[str, Any]]:
        data = self.explore._json("swpc-ovation", OVATION, 300, 4 * 1024 * 1024)
        rows = data.get("coordinates") if isinstance(data, dict) else None
        if not isinstance(rows, list) or len(rows) < 1000:
            raise ValueError("NOAA SWPC's aurora forecast (OVATION) did not load.")
        grid = {}
        for row in rows:
            if isinstance(row, list) and len(row) >= 3:
                try:
                    grid[(int(row[0]) % 360, int(row[1]))] = float(row[2])
                except (TypeError, ValueError):
                    continue
        return grid, data

    def cells(self, south: float, west: float, north: float, east: float, minimum: float = 3.0) -> dict[str, Any]:
        """The atlas layer: OVATION's 1° cells inside the map's bounds with at least `minimum` % chance overhead."""
        if not (-90 <= south <= north <= 90) or not all(-180 <= value <= 180 for value in (west, east)):
            raise ValueError("Give the map bounds s, w, n, e in degrees.")
        grid, data = self._grid()
        items = []
        for (longitude, latitude), percent in grid.items():
            if percent < minimum or not south - 1 <= latitude <= north + 1:
                continue
            signed = longitude - 360 if longitude > 180 else longitude
            inside = west - 1 <= signed <= east + 1 if west <= east else (signed >= west - 1 or signed <= east + 1)
            if inside:
                items.append({"latitude": latitude, "longitude": signed, "percent": round(percent)})
        items.sort(key=lambda row: -row["percent"])
        return {"cells": items[:5000], "count": len(items), "observed": data.get("Observation Time"),
                "forecast_for": data.get("Forecast Time"),
                "source": "NOAA SWPC OVATION aurora model (U.S. public data), about 30 to 90 minutes ahead",
                "basis": "The chance of aurora directly overhead in each 1° cell. It can be seen up to about 800 km "
                         "towards the equator from a bright oval, low on the horizon, if the sky is dark and clear."}

    def _kp(self, now: datetime) -> dict[str, Any]:
        rows = self.explore._json("swpc-kp-forecast", KP_FORECAST, 1800, 1024 * 1024)
        if not isinstance(rows, list):
            raise ValueError("NOAA SWPC's Kp forecast did not load.")
        readings = []
        for row in rows:
            if isinstance(row, dict):
                try:
                    readings.append((datetime.fromisoformat(str(row["time_tag"])).replace(tzinfo=UTC), float(row["kp"]),
                                     str(row.get("observed") or "")))
                except (KeyError, TypeError, ValueError):
                    continue
            elif isinstance(row, list) and len(row) >= 3 and row[0] != "time_tag":  # the older list-of-rows form
                try:
                    readings.append((datetime.fromisoformat(str(row[0]).replace(" ", "T")).replace(tzinfo=UTC), float(row[1]),
                                     str(row[2] or "")))
                except (TypeError, ValueError):
                    continue
        past = [item for item in readings if item[0] <= now and item[2] in ("observed", "estimated")]
        ahead = [item for item in readings if now - timedelta(hours=3) < item[0] <= now + timedelta(hours=24)]
        later = [item for item in readings if now < item[0] <= now + timedelta(hours=72)]
        latest = max(past, key=lambda item: item[0]) if past else None
        peak = max(ahead, key=lambda item: item[1]) if ahead else None
        peak3 = max(later, key=lambda item: item[1]) if later else None
        return {"kp_now": latest[1] if latest else None, "kp_now_kind": latest[2] if latest else None,
                "kp_now_at": latest[0].isoformat(timespec="minutes") if latest else None,
                "kp_24h_max": peak[1] if peak else None, "kp_24h_at": peak[0].isoformat(timespec="minutes") if peak else None,
                "kp_3day_max": peak3[1] if peak3 else None, "kp_3day_at": peak3[0].isoformat(timespec="minutes") if peak3 else None}

    @staticmethod
    def _darkness(latitude: float, longitude: float, now: datetime) -> dict[str, Any]:
        elevation = sun_elevation(latitude, longitude, now)
        state = "dark" if elevation < DARK else "twilight" if elevation < TWILIGHT else "daylight"
        dark_from = dark_until = None
        step = timedelta(minutes=10)
        if state != "dark":
            for index in range(1, 24 * 6 + 1):
                if sun_elevation(latitude, longitude, now + index * step) < DARK:
                    dark_from = (now + index * step).isoformat(timespec="minutes")
                    break
        else:
            for index in range(1, 24 * 6 + 1):
                if sun_elevation(latitude, longitude, now + index * step) >= DARK:
                    dark_until = (now + index * step).isoformat(timespec="minutes")
                    break
        return {"sun_elevation": round(elevation, 1), "sky": state, "dark_from": dark_from, "dark_until": dark_until,
                "polar_day_or_night": state != "dark" and dark_from is None or state == "dark" and dark_until is None}

    def forecast(self, place: str = "here") -> dict[str, Any]:
        where = self.explore._place(place or "here")
        now = self.clock()
        grid, data = self._grid()
        lat, lon = where["latitude"], where["longitude"]
        north = lat >= 0
        overhead = grid.get((round(lon) % 360, max(-90, min(90, round(lat)))), 0.0)
        best, best_km = overhead, 0.0
        reach = HORIZON_KM / 111.0
        span = min(180.0, HORIZON_KM / (111.0 * max(.05, math.cos(math.radians(lat)))))
        for step_lat in range(0, int(math.ceil(reach)) + 1):
            cell_lat = round(lat) + (step_lat if north else -step_lat)
            if not -90 <= cell_lat <= 90:
                continue
            for step_lon in range(-int(math.ceil(span)), int(math.ceil(span)) + 1):
                cell_lon = (round(lon) + step_lon) % 360
                value = grid.get((cell_lon, cell_lat))
                if value is None or value < best or value <= 0:
                    continue
                km = distance_km(lat, lon, cell_lat, cell_lon if cell_lon <= 180 else cell_lon - 360)
                if km <= HORIZON_KM and (value > best or km < best_km):  # the nearest cell with the highest chance
                    best, best_km = value, km
        try:
            kp = self._kp(now)
            kp_error = None
        except Exception as exc:  # the Kp outlook is context: the OVATION answer stands without it
            kp, kp_error = {}, str(exc)[:160] or type(exc).__name__
        magnetic = magnetic_latitude(lat, lon)
        needed = kp_needed(magnetic)
        sky = self._darkness(lat, lon, now)
        if overhead >= 50:
            chance = "good: likely overhead"
        elif overhead >= 10:
            chance = "possible overhead"
        elif best >= 30:
            chance = f"possible low on the {'northern' if north else 'southern'} horizon"
        elif best >= 10:
            chance = f"slight, low on the {'northern' if north else 'southern'} horizon"
        else:
            chance = "very unlikely in the next hour"
        return {"intelligence": True, "explore": "aurora", "place": where["name"], "latitude": lat, "longitude": lon,
                "lights": "northern lights (aurora borealis)" if north else "southern lights (aurora australis)",
                "look": "north" if north else "south", "overhead_pct": round(overhead), "horizon_pct": round(best),
                "horizon_km": round(best_km) if best > overhead else None, "chance": chance,
                "observed_at": data.get("Observation Time"), "forecast_for": data.get("Forecast Time"),
                "magnetic_latitude": round(magnetic, 1), "kp_needed": needed, **kp,
                "kp_24h_scale": g_scale(kp.get("kp_24h_max")), "kp_error": kp_error, **sky,
                "source": "NOAA Space Weather Prediction Center: OVATION aurora forecast and Kp forecast (U.S. public data)",
                "basis": "OVATION gives the chance of an aurora overhead for the next hour or so. The horizon figure is "
                         f"the highest chance within {HORIZON_KM:.0f} km poleward (HAYAT's approximation). The Kp figure is a "
                         "rule of thumb, not a forecast for this place. Clouds, moonlight and city lights are not counted."}


AURORA_TOOLS = ("aurora_forecast",)


def register_aurora_tools(registry: Any, aurora: Aurora) -> None:
    registry.register("aurora_forecast", "The chance of seeing the aurora (northern or southern lights) from a place: NOAA "
                      "SWPC's OVATION forecast for the next hour, overhead and low on the horizon; the Kp forecast for the "
                      "next 3 days against what this magnetic latitude needs; and whether it is dark there and when it gets dark.",
                      {"type": "object", "properties": {"place": {"type": "string", "maxLength": 200}}, "required": [],
                       "additionalProperties": False}, "low", "public_web_read", aurora.forecast)


def _clock(text: str | None, now: datetime | None = None) -> str:
    if not text:
        return "?"
    moment = datetime.fromisoformat(text)
    hours = (moment - (now or datetime.now(UTC))).total_seconds() / 3600
    return f"{moment:%H:%M} UTC" + (f" (in about {hours:.0f} h)" if hours >= 1.5 else "")


def report_lines(value: dict[str, Any]) -> list[str]:
    place = value["place"]
    lines = [f"Aurora at {place} ({value['lights']}): {value['chance']}.",
             f"OVATION (for {value.get('forecast_for') or 'the next hour'}): {value['overhead_pct']}% chance overhead"
             + (f"; up to {value['horizon_pct']}% about {value['horizon_km']:,} km {value['look']}, which can show low on the "
                f"{value['look']}ern horizon" if value.get("horizon_km") else "") + "."]
    if value["sky"] == "dark":
        lines.append(f"Sky: dark now (Sun {value['sun_elevation']}°)" + (f", until {_clock(value['dark_until'])}"
                                                                          if value.get("dark_until") else "") + ".")
    else:
        lines.append(f"Sky: {value['sky']} now (Sun {value['sun_elevation']}°): the aurora cannot be seen until it is dark"
                     + (f", from about {_clock(value['dark_from'])}" if value.get("dark_from") else
                        ", and it does not get fully dark there in the next 24 hours") + ".")
    if value.get("kp_now") is not None:
        lines.append(f"Kp now {value['kp_now']:.1f} ({value.get('kp_now_kind') or 'observed'}); "
                     + (f"next 24 h peaks at {value['kp_24h_max']:.1f}" + (f" ({value['kp_24h_scale']} geomagnetic storm)"
                                                                           if value.get("kp_24h_scale") else "")
                        + f" around {_clock(value['kp_24h_at'])}" if value.get("kp_24h_max") is not None else "no forecast")
                     + (f"; 3-day peak {value['kp_3day_max']:.1f}" if value.get("kp_3day_max") is not None else "") + ".")
    lines.append(f"{place} is at {value['magnetic_latitude']}° magnetic latitude: as a rule of thumb an aurora is overhead "
                 f"there from about Kp {value['kp_needed']:g}" + (f" ({'reached' if (value.get('kp_24h_max') or 0) >= value['kp_needed'] else 'not reached'} by "
                                                                  "the next 24 hours' forecast)" if value.get("kp_24h_max") is not None else "") + ".")
    if value.get("kp_error"):
        lines.append(f"Kp forecast not loaded: {value['kp_error']}.")
    lines.append("Clouds, moonlight and city lights are not counted: check the cloud forecast too.")
    return lines
