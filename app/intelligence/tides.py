"""Tide times: the next high and low tides near a place, from NOAA's tide predictions (2026-12-19).

From the Tides layer of github.com/bilawalsidhu/gods-eye-view (MIT, commit 9b80995), rewritten for HAYAT. NOAA's
Center for Operational Oceanographic Products and Services (CO-OPS) publishes predictions for about 3,500 stations on
the coasts of the United States and its territories (and a few beyond). Reference stations are predicted from their
own harmonic constants; subordinate stations from a reference station with time and height offsets.

Predictions are astronomical: wind, air pressure and river flow change the real water level, sometimes a lot.
U.S. public data (NOAA); no endorsement implied. Not for navigation.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from app.intelligence.explore import bearing_deg, compass, distance_km

STATIONS = "https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json?type=tidepredictions"
DATAGETTER = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
#: A station farther than this from the place does not describe its tides.
NEAR_KM = 100.0
#: CO-OPS asks every client to name itself in the request.
APPLICATION = "HAYAT"
FEET = 3.28084


def align(universal: list[dict[str, Any]], local: list[dict[str, Any]]) -> int | None:
    """Where the UTC tides start inside the (wider) local list: the first place where every tide matches by type and
    height. None when they never do."""
    if not universal:
        return None
    for start in range(len(local) - len(universal) + 1):
        if all(local[start + index].get("type") == row.get("type") and local[start + index].get("v") == row.get("v")
               for index, row in enumerate(universal)):
            return start
    return None


class Tides:
    def __init__(self, explore: Any, clock: Any = None) -> None:
        self.explore = explore
        self.clock = clock or (lambda: datetime.now(UTC))

    def _stations(self) -> list[dict[str, Any]]:
        data = self.explore._json("coops-tide-stations", STATIONS, 7 * 86400, 4 * 1024 * 1024, disk=True)
        rows = data.get("stations") if isinstance(data, dict) else None
        if not isinstance(rows, list) or not rows:
            raise ValueError("NOAA's list of tide stations did not load.")
        return [row for row in rows if isinstance(row, dict) and isinstance(row.get("lat"), (int, float))
                and isinstance(row.get("lng"), (int, float))]

    def _predictions(self, station: str, begin: datetime, hours: int, zone: str) -> list[dict[str, Any]]:
        query = urlencode({"product": "predictions", "station": station, "begin_date": begin.strftime("%Y%m%d %H:%M"),
                           "range": str(hours), "datum": "MLLW", "time_zone": zone, "interval": "hilo", "units": "metric",
                           "format": "json", "application": APPLICATION})
        data = self.explore._json(f"coops-{station}-{zone}-{begin:%Y%m%d%H}-{hours}", f"{DATAGETTER}?{query}", 1800, 512 * 1024)
        if isinstance(data, dict) and isinstance(data.get("error"), dict):
            raise ValueError(f"NOAA has no tide predictions for station {station}: {str(data['error'].get('message'))[:160]}")
        rows = data.get("predictions") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ValueError(f"NOAA's tide predictions for station {station} did not load.")
        return [row for row in rows if isinstance(row, dict) and row.get("t") and row.get("type") in ("H", "L")]

    def times(self, place: str = "here", days: int = 2) -> dict[str, Any]:
        where = self.explore._place(place or "here")
        days = max(1, min(3, int(days or 2)))
        lat, lon = where["latitude"], where["longitude"]
        stations = self._stations()
        nearest = min(stations, key=lambda row: distance_km(lat, lon, float(row["lat"]), float(row["lng"])))
        away = distance_km(lat, lon, float(nearest["lat"]), float(nearest["lng"]))
        station = {"id": str(nearest.get("id")), "name": str(nearest.get("name") or "?"), "state": nearest.get("state") or "",
                   "latitude": float(nearest["lat"]), "longitude": float(nearest["lng"]), "distance_km": round(away, 1),
                   "direction": compass(bearing_deg(lat, lon, float(nearest["lat"]), float(nearest["lng"]))),
                   "kind": "reference" if nearest.get("type") == "R" else "subordinate"}
        value: dict[str, Any] = {"intelligence": True, "explore": "tides", "place": where["name"], "station": station,
                                 "covered": away <= NEAR_KM, "events": [], "datum": "MLLW (mean lower low water)",
                                 "source": "NOAA CO-OPS tide predictions (U.S. public data)",
                                 "basis": "Astronomical predictions, not measured water levels: wind, air pressure and river "
                                          "flow change the real tide. Not for navigation."}
        if not value["covered"]:
            return value
        now = self.clock()
        begin = (now - timedelta(hours=14)).replace(minute=0, second=0, microsecond=0)
        hours = 14 + 24 * days
        universal = self._predictions(station["id"], begin, hours, "gmt")
        # The local list's start is read in the station's own time, so it is asked a day wider on each side and lined
        # up with the UTC list by its tides (the same type and height, one after another). No match: UTC only.
        local = self._predictions(station["id"], begin - timedelta(days=1), hours + 48, "lst_ldt")
        offset = align(universal, local)
        local = local[offset:offset + len(universal)] if offset is not None else []
        events = []
        for index, row in enumerate(universal):
            moment = datetime.strptime(row["t"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
            try:
                height = float(row.get("v"))
            except (TypeError, ValueError):
                height = None
            events.append({"type": "high" if row["type"] == "H" else "low", "utc": moment.isoformat(timespec="minutes"),
                           "local": local[index]["t"] if local else None,
                           "in_hours": round((moment - now).total_seconds() / 3600, 1),
                           "height_m": round(height, 2) if height is not None else None,
                           "height_ft": round(height * FEET, 1) if height is not None else None})
        past = [event for event in events if event["in_hours"] < 0]
        value["last"] = past[-1] if past else None
        value["events"] = [event for event in events if event["in_hours"] >= 0][:4 * days]
        if value["last"]:
            value["now"] = "rising" if value["last"]["type"] == "low" else "falling"
        return value


TIDE_TOOLS = ("tide_times",)


def register_tide_tools(registry: Any, tides: Tides) -> None:
    registry.register("tide_times", "The next high and low tides near a place, with heights, from NOAA's tide predictions "
                      "(coasts of the United States and its territories): the nearest station, whether the tide is rising "
                      "or falling now, and the times in the station's local time and UTC.",
                      {"type": "object", "properties": {"place": {"type": "string", "maxLength": 200},
                                                        "days": {"type": "integer", "minimum": 1, "maximum": 3}},
                       "required": [], "additionalProperties": False}, "low", "public_web_read", tides.times)


def report_lines(value: dict[str, Any]) -> list[str]:
    station, place = value["station"], value["place"]
    where = f"{station['name']}{', ' + station['state'] if station['state'] else ''}"
    if not value["covered"]:
        return [f"No NOAA tide station within {NEAR_KM:.0f} km of {place}: the nearest is {where}, "
                f"{station['distance_km']:,.0f} km away. NOAA's tide predictions cover the coasts of the United States "
                "and its territories, so tides elsewhere need that country's own service."]
    lines = [f"Tides at {where} (NOAA station {station['id']}, {station['distance_km']:g} km {station['direction']} of {place}"
             + (", predicted from a nearby reference station" if station["kind"] == "subordinate" else "") + "):"]
    if value.get("now"):
        last = value["last"]
        lines.append(f"The tide is {value['now']} now (last {last['type']} {abs(last['in_hours']):.1f} h ago).")
    for event in value["events"]:
        when = f"{event['local'][11:]} local ({event['local'][:10]})" if event.get("local") else f"{event['utc'][11:16]} UTC"
        height = f"{event['height_m']:.2f} m ({event['height_ft']:.1f} ft)" if event.get("height_m") is not None else "height not given"
        lines.append(f"• {event['type'].title()} tide {when}, in {event['in_hours']:.1f} h: {height}")
    if not value["events"]:
        lines.append("NOAA returned no tides for the coming days.")
    lines.append(f"Heights above {value['datum']}. Predictions, not measurements: wind and pressure change the real tide. "
                 "Not for navigation.")
    return lines
