"""Radio: stations on the air near a place or by name, with frequency, call sign, broadcaster, coverage and local time,
and listening to them (2026-12-19).

Two sources:

- **Radio Browser** (radio-browser.info): a community directory of about 50,000 internet radio stations, with each
  station's name, stream address, homepage, country, state, language, tags, codec and bitrate, and often a position.
  Its documentation calls the API "completely free and open source". It asks for a speaking User-Agent and one
  `/json/url` call for each station a listener starts. Its API servers' robots.txt says `Disallow: /`. HAYAT honours
  robots.txt, so it reads Radio Browser only for what the owner asks, and only after the owner chose "skip robots.txt
  for my own requests" (Research access). With "obey", the answer says the directory is closed to it and why.
- **The FCC's Contours API** (geo.fcc.gov; U.S. public data; no robots.txt): for a U.S. call sign, the licensed
  channel and frequency, station class, licence status, transmitter position, power, and the area in which the
  station's signal is protected.

Outside the U.S., a station's frequency is read from its name or tags ("98.5 FM", "AM 1290") when it is given there,
and the answer says it was read that way.
"""
from __future__ import annotations

import math
import random
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

from app.intelligence.explore import bearing_deg, bounds as map_bounds, compass, distance_km, inside

#: Radio Browser's servers (its docs: take the list, randomise it, try the next one when a request fails).
SERVERS = ("de1", "de2", "fi1")
API = "https://{server}.api.radio-browser.info/json/"
FCC = "https://geo.fcc.gov/api/contours/entity.json"
#: Directory answers are kept ten minutes; a station's FCC record a day.
TTL, FCC_TTL = 600, 86400
CLOSED = ("Radio Browser's robots.txt closes its API to automated readers. HAYAT reads it only for what you ask, and "
          "only if you choose \"Skip robots.txt for my own requests\" in Research access.")
CREDIT = "Radio Browser (radio-browser.info), community directory"
FCC_CREDIT = "FCC Contours API (U.S. public data)"
#: FCC licence states in plain words.
FCC_STATUS = {"LIC": "licensed", "CP": "construction permit", "STA": "special temporary authority",
              "CP MOD": "construction permit (modified)"}
_FM = re.compile(r"(?<![\d.])(8[7-9]|9\d|10[0-8])[.,](\d)\d?\s*(?:fm|mhz)?\b|\b(?:fm)\s*(8[7-9]|9\d|10[0-8])[.,](\d)\b", re.I)
_AM = re.compile(r"\b(?:am\s*)?([5-9]\d0|1[0-6]\d0|17[0-1]0)\s*(?:am|khz)\b|\bam\s*([5-9]\d0|1[0-6]\d0|17[0-1]0)\b", re.I)
#: U.S. call signs: K or W and two or three letters, with an optional service suffix ("WAMU", "WTOP-FM", "KQED").
_CALL = re.compile(r"\b([KW][A-Z]{2,3})(?:-(FM|AM|TV|LP|DT|HD\d?))?\b")


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _text(value: Any, limit: int = 120) -> str:
    return " ".join(str(value or "").split())[:limit]


def frequency_in(*texts: str) -> dict[str, Any] | None:
    """A broadcast frequency written in a station's name or tags: FM in MHz (87.5-108) or AM in kHz (530-1710)."""
    for text in texts:
        found = _FM.search(text or "")
        if found:
            whole, tenth = (found[1], found[2]) if found[1] else (found[3], found[4])
            return {"band": "FM", "mhz": float(f"{whole}.{tenth}"), "from": "the station's name or tags"}
        found = _AM.search(text or "")
        if found:
            return {"band": "AM", "khz": int(found[1] or found[2]), "from": "the station's name or tags"}
    return None


def call_sign_in(name: str) -> str:
    """A U.S. call sign written in a station's name ("WAMU 88.5" → "WAMU"); '' when there is none."""
    for match in _CALL.finditer(name or ""):
        sign = match[1] + (f"-{match[2]}" if match[2] and match[2] in ("FM", "TV") else "")
        if sign not in ("WWW", "KHZ", "KISS"):
            return sign
    return ""


def fm_mhz(channel: Any) -> float | None:
    """The frequency of a U.S. FM channel: channel 201 is 88.1 MHz, each channel 0.2 MHz above the last."""
    number = _number(channel)
    return round(87.9 + 0.2 * (number - 200), 1) if number is not None and 200 <= number <= 300 else None


def tv_band(channel: Any) -> str:
    """A U.S. TV RF channel's 6 MHz slot ("RF channel 34, 590-596 MHz")."""
    number = _number(channel)
    if number is None:
        return ""
    number = int(number)
    low = (54 + 6 * (number - 2) if 2 <= number <= 4 else 76 + 6 * (number - 5) if 5 <= number <= 6
           else 174 + 6 * (number - 7) if 7 <= number <= 13 else 470 + 6 * (number - 14) if 14 <= number <= 51 else None)
    return f"RF channel {number}, {low}-{low + 6} MHz" if low is not None else f"RF channel {number}"


_ZONES: list[tuple[float, float, set[str], str]] | None = None


def zones() -> list[tuple[float, float, set[str], str]]:
    """The time zones of the IANA database with the position of each zone's main city (zone1970.tab, from tzdata)."""
    global _ZONES
    if _ZONES is None:
        found = []
        try:
            from importlib.resources import files
            text = files("tzdata").joinpath("zoneinfo").joinpath("zone1970.tab").read_text(encoding="utf-8")
        except Exception:
            text = ""
        for line in text.splitlines():
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            match = (re.fullmatch(r"([+-])(\d{2})(\d{2})(\d{2})?([+-])(\d{3})(\d{2})(\d{2})?", parts[1])
                     if len(parts) >= 3 else None)
            if not match:
                continue
            lat = (1 if match[1] == "+" else -1) * (int(match[2]) + int(match[3]) / 60 + int(match[4] or 0) / 3600)
            lon = (1 if match[5] == "+" else -1) * (int(match[6]) + int(match[7]) / 60 + int(match[8] or 0) / 3600)
            found.append((lat, lon, set(parts[0].split(",")), parts[2]))
        _ZONES = found
    return _ZONES


def local_time(lat: float, lon: float, country: str = "", now: datetime | None = None) -> dict[str, Any] | None:
    """The local time at a point: the zone of the nearest main city in the same country (zone1970.tab). Near a zone
    border this can be the neighbouring zone; the answer names the zone it used."""
    from zoneinfo import ZoneInfo
    candidates = [row for row in zones() if not country or country.upper() in row[2]] or zones()
    if not candidates:
        return None
    _lat, _lon, _codes, name = min(candidates, key=lambda row: distance_km(lat, lon, row[0], row[1]))
    moment = (now or datetime.now(UTC)).astimezone(ZoneInfo(name))
    offset = moment.strftime("%z")
    return {"zone": name, "time": moment.strftime("%H:%M"), "day": moment.strftime("%a %d %b"),
            "utc_offset": f"{offset[:3]}:{offset[3:]}"}


def station_row(item: dict[str, Any], lat: float | None = None, lon: float | None = None) -> dict[str, Any] | None:
    """One Radio Browser station in HAYAT's shape; None without a name or a stream."""
    name, stream = _text(item.get("name"), 120), str(item.get("url_resolved") or item.get("url") or "").strip()
    if not name or not stream.lower().startswith(("http://", "https://")):
        return None
    tags = _text(item.get("tags"), 200)
    row: dict[str, Any] = {"id": str(item.get("stationuuid") or ""), "name": name, "stream": stream[:500],
                           "homepage": str(item.get("homepage") or "")[:300], "country": _text(item.get("country"), 60),
                           "country_code": str(item.get("countrycode") or "").upper()[:2], "state": _text(item.get("state"), 60),
                           "language": _text(item.get("language"), 80), "tags": tags, "codec": _text(item.get("codec"), 20),
                           "bitrate": int(_number(item.get("bitrate")) or 0), "hls": bool(item.get("hls")),
                           "votes": int(_number(item.get("votes")) or 0), "working": item.get("lastcheckok") in (1, True, "1"),
                           "latitude": _number(item.get("geo_lat")), "longitude": _number(item.get("geo_long"))}
    if row["latitude"] is not None and row["longitude"] is not None and not (abs(row["latitude"]) < .01 and abs(row["longitude"]) < .01):
        if lat is not None and lon is not None:
            row["distance_km"] = round(distance_km(lat, lon, row["latitude"], row["longitude"]), 1)
            row["direction"] = compass(bearing_deg(lat, lon, row["latitude"], row["longitude"]))
    else:
        row["latitude"] = row["longitude"] = None
    row["frequency"] = frequency_in(name, tags)
    row["call_sign"] = call_sign_in(name) if row["country_code"] == "US" else ""
    return row


def fcc_record(data: Any, service: str) -> dict[str, Any] | None:
    """The FCC's record of one station: what was licensed, where the transmitter is, how strong, and its contour."""
    features = data.get("features") if isinstance(data, dict) else None
    feature = next((item for item in features or [] if isinstance(item, dict)
                    and (item.get("properties") or {}).get("callsign")), None)
    if feature is None:
        return None
    props = feature.get("properties") or {}
    channel = props.get("channel")
    record: dict[str, Any] = {"call_sign": str(props["callsign"]), "service": service, "facility_id": props.get("facility_id"),
                              "class": str(props.get("station_class") or ""),
                              "status": FCC_STATUS.get(str(props.get("dom_status") or ""), str(props.get("dom_status") or "")),
                              "latitude": _number(props.get("antenna_lat")), "longitude": _number(props.get("antenna_lon")),
                              "erp_kw": _number(props.get("erp")), "power_kw": _number(props.get("power")),
                              "channel": int(channel) if _number(channel) is not None else None}
    if service == "fm":
        record["mhz"] = fm_mhz(channel)
    elif service == "tv":
        record["band"] = tv_band(channel)
    points = [[round(float(point["x"]), 4), round(float(point["y"]), 4)] for point in props.get("contourData") or []
              if isinstance(point, dict) and _number(point.get("x")) is not None and _number(point.get("y")) is not None]
    distances = [_number(point.get("distance")) for point in props.get("contourData") or [] if isinstance(point, dict)]
    record["contour"] = points + points[:1] if len(points) >= 3 else None
    record["reach_km"] = round(max(value for value in distances if value is not None), 1) if any(value is not None for value in distances) else None
    return record


class Radio:
    def __init__(self, explore: Any, shuffle: Any = None) -> None:
        self.explore = explore
        self.shuffle = shuffle or random.shuffle

    # ---------------------------------------------------------------- Radio Browser
    def _directory(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        servers = list(SERVERS)
        self.shuffle(servers)
        failures = []
        query = urlencode({key: value for key, value in params.items() if value not in (None, "")})
        for server in servers:
            url = API.format(server=server) + path + ("?" + query if query else "")
            try:
                data = self.explore._json(f"radio-{path}-{query}", url, TTL, 4 * 1024 * 1024)
            except Exception as exc:
                if type(exc).__name__ == "RobotsDisallowed":
                    raise ValueError(CLOSED) from exc
                failures.append(f"{server}: {type(exc).__name__}")
                continue
            if isinstance(data, list):
                return [item for item in data if isinstance(item, dict)]
            failures.append(f"{server}: not a station list")
        raise ValueError("Radio Browser did not answer (" + "; ".join(failures) + ").")

    def click(self, station_id: str) -> None:
        """Tell Radio Browser a listener started this station, as its documentation asks: one request to one server
        (the answer is an object, not a station list); a failure is only logged."""
        if not re.fullmatch(r"[0-9a-f-]{36}", station_id or ""):
            return
        servers = list(SERVERS)
        self.shuffle(servers)
        try:
            self.explore._json(f"radio-click-{station_id}-{int(datetime.now(UTC).timestamp() // 60)}",
                               API.format(server=servers[0]) + f"url/{station_id}", 60, 64 * 1024)
        except Exception:
            import logging
            from app.logging import log_swallowed
            log_swallowed(logging.getLogger(__name__), "telling Radio Browser a station was started")

    def _fcc(self, call_sign: str, band: str = "") -> dict[str, Any] | None:
        """The FCC's record for a U.S. call sign, trying the call sign as given and with its service suffix."""
        sign = call_sign.upper().strip()
        if not re.fullmatch(r"[KW][A-Z]{2,3}(?:-(?:FM|TV|AM|LP|DT))?", sign):
            return None
        bands = [band] if band in ("fm", "am", "tv") else (["tv"] if sign.endswith("-TV") else ["fm", "am", "tv"])
        for service in bands:
            for variant in dict.fromkeys([sign, sign.split("-")[0], f"{sign.split('-')[0]}-{service.upper()}"]):
                url = FCC + "?" + urlencode({"callsign": variant, "serviceType": service, "unit": "km"})
                try:
                    record = fcc_record(self.explore._json(f"fcc-{variant}-{service}", url, FCC_TTL, 4 * 1024 * 1024), service)
                except Exception:
                    record = None
                if record:
                    return record
        return None

    def stations(self, place: str = "", query: str = "", country: str = "", radius_km: float = 60,
                 limit: int = 10) -> dict[str, Any]:
        limit = max(1, min(30, int(limit or 10)))
        value: dict[str, Any] = {"intelligence": True, "explore": "radio", "place": "", "query": query, "source": CREDIT,
                                 "basis": "Internet radio as listed by its community: a station may have moved, changed or "
                                          "stopped. Frequencies outside the U.S. come from the station's own name or tags."}
        lat = lon = None
        params: dict[str, Any] = {"hidebroken": "true", "order": "votes", "reverse": "true", "limit": 80}
        if place:
            where = self.explore._place(place)
            lat, lon = where["latitude"], where["longitude"]
            radius = max(5.0, min(500.0, float(radius_km or 60)))
            value.update(place=where["name"], radius_km=radius, local_time=local_time(lat, lon, where.get("country_code", "")))
            found = [row for item in self._directory("stations/search", {**params, "has_geo_info": "true", "geo_lat": f"{lat:.4f}",
                                                                          "geo_long": f"{lon:.4f}", "geo_distance": int(radius * 1000)})
                     if (row := station_row(item, lat, lon)) and row.get("distance_km") is not None and row["distance_km"] <= radius]
            found.sort(key=lambda row: (row["distance_km"], -row["votes"]))
            if not found and where.get("country_code"):
                value["without_positions"] = True
                found = [row for item in self._directory("stations/search", {**params, "countrycode": where["country_code"]})
                         if (row := station_row(item, lat, lon))]
        elif query or country:
            found = [row for item in self._directory("stations/search", {**params, "name": query,
                                                                          "countrycode": country.upper() if len(country) == 2 else "",
                                                                          "country": country if len(country) > 2 else ""})
                     if (row := station_row(item))]
        else:
            raise ValueError("Name a place, a station or a country.")
        value["stations"] = found[:limit]
        value["count"] = len(found)
        for row in value["stations"][:4]:
            if not row.get("call_sign"):
                continue
            heard = row.get("frequency") or {}
            record = self._fcc(row["call_sign"], "fm" if heard.get("band") == "FM" else "am" if heard.get("band") == "AM" else "")
            # A word that only looks like a call sign ("WAVE 104") must not borrow another station's licence: when the
            # name gives an FM frequency, the FCC record must agree with it.
            if record and heard.get("band") == "FM" and record.get("mhz") and abs(record["mhz"] - heard["mhz"]) > .15:
                record = None
            if record:
                row["fcc"] = record
            else:
                row["call_sign"] = ""
        return value

    def station(self, call_sign: str, band: str = "") -> dict[str, Any]:
        """A U.S. station's FCC record: frequency or channel, class, licence, transmitter, power and coverage."""
        record = self._fcc(call_sign, (band or "").lower())
        if record is None:
            raise ValueError(f"The FCC has no AM, FM or TV station with the call sign {call_sign.upper()} "
                             "(U.S. stations only; FM stations sharing a call with a TV station end in -FM).")
        if record.get("latitude") is not None:
            record["local_time"] = local_time(record["latitude"], record["longitude"], "US")
        return {"intelligence": True, "explore": "radio_station", **record, "source": FCC_CREDIT,
                "basis": "The FCC's licensing record: the protected service area is where the signal is meant to be "
                         "received well; it can be heard farther away, and terrain or buildings can block it nearer."}

    def find(self, name: str) -> dict[str, Any]:
        """The station to play for a name: the best-voted working stream whose name matches."""
        found = [row for item in self._directory("stations/search", {"name": name, "hidebroken": "true", "order": "votes",
                                                                      "reverse": "true", "limit": 20})
                 if (row := station_row(item))]
        wanted = name.lower().strip()
        found.sort(key=lambda row: (row["name"].lower() != wanted, not row["working"], -row["votes"]))
        if not found:
            raise ValueError(f"Radio Browser lists no station called {name}.")
        return found[0]

    def layer_rows(self, south: float, west: float, north: float, east: float) -> list[dict[str, Any]]:
        """Stations with a position inside the map bounds, the best-voted first (at most 500), with their streams."""
        south, west, north, east = map_bounds(south, west, north, east)
        lat = (south + north) / 2
        lon = (west + east) / 2 if west <= east else ((west + east + 360) / 2 + 180) % 360 - 180
        radius = min(1000.0, max(5.0, distance_km(lat, lon, north, east if west <= east else east + 360)))
        found = [row for item in self._directory("stations/search", {"hidebroken": "true", "order": "votes", "reverse": "true",
                                                                      "limit": 500, "has_geo_info": "true",
                                                                      "geo_lat": f"{lat:.4f}", "geo_long": f"{lon:.4f}",
                                                                      "geo_distance": int(radius * 1000)})
                 if (row := station_row(item)) and row["latitude"] is not None
                 and inside(row["latitude"], row["longitude"], south, west, north, east)]
        return found[:500]

    def layer(self, south: float, west: float, north: float, east: float) -> dict[str, Any]:
        """The atlas's radio layer: what the browser shows of each station (never its stream address)."""
        rows = self.layer_rows(south, west, north, east)
        return {"items": [{key: row[key] for key in ("id", "name", "latitude", "longitude", "country", "language", "tags",
                                                     "codec", "bitrate", "frequency", "call_sign", "working", "votes")}
                          for row in rows], "count": len(rows), "source": CREDIT}

RADIO_TOOLS = ("radio_stations", "radio_station", "radio_play", "radio_stop")


def register_radio_tools(registry: Any, radio: Radio, player: Any) -> None:
    def obj(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
        return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}

    registry.register("radio_stations", "Radio stations near a place, or by name or country (Radio Browser's directory of "
                      "internet radio): name, frequency where given, U.S. call sign with the FCC's channel, frequency and "
                      "licence, language, genre, stream quality, distance and the local time.",
                      obj({"place": {"type": "string", "maxLength": 200}, "query": {"type": "string", "maxLength": 100},
                           "country": {"type": "string", "maxLength": 60},
                           "radius_km": {"type": "number", "minimum": 5, "maximum": 500},
                           "limit": {"type": "integer", "minimum": 1, "maximum": 30}}),
                      "low", "public_web_read", radio.stations)
    registry.register("radio_station", "A U.S. radio or TV station's FCC record by call sign: frequency or channel, class, "
                      "licence status, transmitter position, power and the area its signal is protected in.",
                      obj({"call_sign": {"type": "string", "minLength": 3, "maxLength": 9},
                           "band": {"enum": ["", "fm", "am", "tv"]}}, ("call_sign",)),
                      "low", "public_web_read", radio.station)

    def play(station: str, volume: int = 70) -> dict[str, Any]:
        found = radio.find(station)
        status = player.play(found, volume)
        radio.click(found["id"])
        return {**status, "intelligence": True, "explore": "radio_play", "station": found, "source": CREDIT}

    def stop() -> dict[str, Any]:
        return {"intelligence": True, "explore": "radio_stop", **player.stop()}

    registry.register("radio_play", "Listen to a radio station by name (its stream from Radio Browser, played by HAYAT's "
                      "own audio player). One station at a time; radio_stop ends it.",
                      obj({"station": {"type": "string", "minLength": 2, "maxLength": 100},
                           "volume": {"type": "integer", "minimum": 0, "maximum": 100}}, ("station",)),
                      "low", "public_web_read", play)
    registry.register("radio_stop", "Stop the radio HAYAT is playing.", obj({}), "low", "public_web_read", stop)


def _frequency(row: dict[str, Any]) -> str:
    fcc = row.get("fcc") or {}
    if fcc.get("mhz"):
        return f"FM {fcc['mhz']:g} MHz (FCC channel {fcc['channel']})"
    if fcc.get("band"):
        return fcc["band"]
    found = row.get("frequency") or {}
    return (f"FM {found['mhz']:g} MHz" if found.get("band") == "FM" else
            f"AM {found['khz']} kHz" if found.get("band") == "AM" else "")


def station_line(row: dict[str, Any]) -> str:
    parts = [part for part in (_frequency(row), row.get("call_sign") or "", row.get("language") or "",
                               ", ".join(row["tags"].split(",")[:3]) if row.get("tags") else "",
                               f"{row['codec']} {row['bitrate']} kbit/s" if row.get("codec") and row.get("bitrate") else "") if part]
    where = (f"{row['distance_km']:g} km {row['direction']}" if row.get("distance_km") is not None
             else ", ".join(part for part in (row.get("state"), row.get("country")) if part))
    fcc = row.get("fcc") or {}
    if fcc:
        parts.append(f"FCC: {fcc.get('status') or 'record'}"
                     + (f", class {fcc['class']}" if fcc.get("class") else "")
                     + (f", {fcc['erp_kw']:g} kW" if fcc.get("erp_kw") else f", {fcc['power_kw']:g} kW" if fcc.get("power_kw") else ""))
    return f"• {row['name']}" + (f" · {' · '.join(parts)}" if parts else "") + (f" · {where}" if where else "") + ("" if row.get("working", True) else " · stream failed its last check")


def report_lines(value: dict[str, Any]) -> list[str]:
    kind = value["explore"]
    if kind == "radio_station":
        what = (f"FM {value['mhz']:g} MHz (channel {value['channel']})" if value.get("mhz") else value.get("band")
                or (f"AM, {value['power_kw']:g} kW" if value.get("service") == "am" and value.get("power_kw") else value["service"].upper()))
        lines = [f"{value['call_sign']}: {what}" + (f", class {value['class']}" if value.get("class") else "")
                 + (f", {value['status']}" if value.get("status") else "") + " (FCC)."]
        if value.get("latitude") is not None:
            lines.append(f"Transmitter at {value['latitude']:.4f}, {value['longitude']:.4f}"
                         + (f", {value['erp_kw']:g} kW effective radiated power" if value.get("erp_kw") else
                            f", {value['power_kw']:g} kW" if value.get("power_kw") else "")
                         + (f"; protected service area out to about {value['reach_km']:g} km." if value.get("reach_km") else "."))
        if value.get("local_time"):
            lines.append(f"Local time there: {value['local_time']['time']} ({value['local_time']['zone']}).")
        lines.append(value["basis"])
        return lines
    if kind == "radio_play":
        station = value["station"]
        return [f"Playing {station['name']}" + (f" ({_frequency(station)})" if _frequency(station) else "")
                + f" — {station['country'] or 'internet radio'}. Say \"stop the radio\" to end it.",
                f"Stream from {value['source']}; HAYAT's audio player is {value.get('state', 'opening')}."]
    if kind == "radio_stop":
        return [f"Stopped {value['stopped']}." if value.get("stopped") else "No radio was playing."]
    head = (f"Radio stations within {value['radius_km']:g} km of {value['place']}" if value.get("place") and not value.get("without_positions")
            else f"Radio stations in {value['place']}'s country (none listed with a position nearby)" if value.get("place")
            else f"Radio stations matching {value['query'] or 'your search'}")
    lines = [head + f" ({value['count']:,} found; Radio Browser):"]
    lines.extend(station_line(row) for row in value["stations"])
    if not value["stations"]:
        lines.append("None listed.")
    if value.get("local_time"):
        lines.append(f"Local time in {value['place']}: {value['local_time']['time']} ({value['local_time']['zone']}).")
    lines.append("Say \"play <station name>\" to listen. " + value["basis"])
    return lines
