"""Joint Typhoon Warning Center (JTWC) warnings: tropical cyclones where NHC and CPHC issue none (2026-12-19).

Added from the Cyclones layer of github.com/bilawalsidhu/gods-eye-view (MIT, commit 9b80995), rewritten for HAYAT.
JTWC covers the western North Pacific, the North Indian Ocean and the Southern Hemisphere. Its warnings are U.S.
government work (U.S. Navy / U.S. Air Force), keyless, and not the official regional warnings: those come from the
national services (JMA, IMD, BoM, Météo-France La Réunion, Fiji, ...). The cyclone tool says so in every answer.

| Product | What HAYAT reads |
|---|---|
| ``rss/jtwc.rss`` | which storms have warnings now (product prefixes such as ``sh0427``) |
| ``products/<prefix>.tcw`` | the warning: name, number, position, intensity, motion and the forecast points |
| ``products/<prefix>.kmz`` | the 34-knot danger swath (34-knot winds widened by forecast track error); not a cone |
| ``products/abpwweb.txt``, ``abioweb.txt`` | areas being watched for development, with JTWC's chance |

JTWC publishes no schema for any of these, so each reader takes only what it recognises and fails loudly on a
product without it. One storm that cannot be read never hides the others.
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import UTC, datetime, timedelta
from typing import Any

ORIGIN = "https://www.metoc.navy.mil"
RSS = f"{ORIGIN}/jtwc/rss/jtwc.rss"
PRODUCTS = f"{ORIGIN}/jtwc/products"
OUTLOOKS = {"abpwweb.txt": "Western and South Pacific", "abioweb.txt": "Indian Ocean"}
#: Product prefixes: basin, number, two-digit season year. EP/CP storms are NHC/CPHC's, read from their own feeds.
PREFIX = re.compile(r"^(wp|io|sh|ep|cp)(\d{2})(\d{2})$")
#: A warning is used for 13 hours after it was issued (some storms are on 12-hourly warnings).
USABLE = timedelta(hours=13)
BASINS = {"wp": "western North Pacific", "io": "North Indian Ocean", "sh": "Southern Hemisphere"}
#: JTWC's words for a storm, longest first.
KINDS = (("SUPER TYPHOON", "super typhoon"), ("SUBTROPICAL STORM", "subtropical storm"),
         ("SUBTROPICAL DEPRESSION", "subtropical depression"), ("TROPICAL CYCLONE", "tropical cyclone"),
         ("TROPICAL STORM", "tropical storm"), ("TROPICAL DEPRESSION", "tropical depression"), ("TYPHOON", "typhoon"),
         ("HURRICANE", "hurricane"))
TEXT = {"text/plain", "application/octet-stream", "binary/octet-stream"}
FEED_TYPES = {"application/rss+xml", "application/xml", "text/xml", "text/plain"}
KMZ_TYPES = {"application/vnd.google-earth.kmz", "application/zip", "application/octet-stream", "binary/octet-stream"}
KML_MAX_BYTES = 4 * 1024 * 1024


class JtwcError(ValueError):
    """A JTWC product without what HAYAT needs from it."""


def feed_prefixes(feed: str) -> list[str]:
    """The storms the feed lists, in feed order. Both feed forms are read: per-basin warning items, and the single
    "No Active Tropical Warnings" item JTWC serves when nothing is active anywhere (seen 2026-12-19)."""
    if not isinstance(feed, str) or "<rss" not in feed:
        raise JtwcError("The JTWC warning feed did not load as RSS.")
    found: list[str] = []
    for match in re.finditer(r"/jtwc/products/([a-z]{2}\d{4})(?:web\.txt|\.tcw|\.kmz)", feed):
        prefix = match.group(1)
        if PREFIX.match(prefix) and prefix not in found:
            found.append(prefix)
    if not found and not re.search(r"No (?:Active Tropical Warnings|Current Tropical Cyclone Warnings)", feed, re.IGNORECASE):
        raise JtwcError("The JTWC warning feed lists neither warnings nor 'no warnings'.")
    return found


def storm_id(prefix: str) -> str:
    """``sh0427`` → the ATCF id ``sh042027`` (the season year)."""
    match = PREFIX.match(prefix)
    if not match:
        raise JtwcError(f"Not a JTWC product prefix: {prefix!r}")
    return f"{match.group(1)}{match.group(2)}20{match.group(3)}"


def _coordinate(word: str, tenths: bool) -> float | None:
    """``115S`` / ``1642W`` (tenths of a degree) or ``11.6S`` (degrees); south and west are negative."""
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([NSEW])", word or "")
    if not match or (tenths and "." in match.group(1)):
        return None
    value = float(match.group(1)) / (10 if tenths else 1)
    if value > (90 if match.group(2) in "NS" else 180):
        return None
    return -value if match.group(2) in "SW" else value


def _nearest(dtg: str, near: datetime) -> datetime | None:
    """``ddhhmm`` (Z optional) as the time nearest ``near``, in the month before, of or after it."""
    match = re.fullmatch(r"(\d\d)(\d\d)(\d\d)Z?[.,]?", dtg or "")
    if not match:
        return None
    day, hour, minute = map(int, match.groups())
    best = None
    for offset in (-1, 0, 1):
        year, month = near.year, near.month + offset
        if month == 0:
            year, month = year - 1, 12
        elif month == 13:
            year, month = year + 1, 1
        try:
            moment = datetime(year, month, day, hour, minute, tzinfo=UTC)
        except ValueError:
            continue
        if best is None or abs(moment - near) < abs(best - near):
            best = moment
    return best


def parse_warning(prefix: str, text: str) -> dict[str, Any]:
    """One storm's ``.tcw`` (JMV 3.0 data plus the warning text) as HAYAT's storm record. Raises JtwcError on a
    warning without its header line, its hour-0 forecast line or its subject."""
    if not isinstance(text, str):
        raise JtwcError("The warning is not text.")
    lines = [line.rstrip() for line in text.splitlines()]
    first = lines[0].split() if lines else []
    header_at = next((index for index, line in enumerate(lines) if re.match(r"^\d{10}\s", line)), -1)
    if header_at < 0 or len(first) < 3:
        raise JtwcError("The warning has no header.")
    header = lines[header_at].split()
    try:
        synoptic = datetime.strptime(header[0], "%Y%m%d%H").replace(tzinfo=UTC)
    except ValueError as exc:
        raise JtwcError("The warning's synoptic time is not a time.") from exc
    number_code = header[1] if len(header) > 1 else ""
    at, words = 2, []
    while at < len(header) and not header[at].isdigit():
        words.append(header[at])
        at += 1
    numbers = header[at:]
    warning = re.fullmatch(r"0*(\d{1,3})", numbers[0] if numbers else "")
    if not warning or not number_code:
        raise JtwcError("The warning has no warning number.")
    issued = _nearest(first[2], synoptic)
    if issued is None:
        raise JtwcError("The warning's message time is not a time.")
    direction = int(numbers[2]) if len(numbers) > 2 and numbers[2].isdigit() and int(numbers[2]) <= 360 else None
    speed_kt = int(numbers[3]) if len(numbers) > 3 and numbers[3].isdigit() and int(numbers[3]) <= 200 else None
    forecast: list[dict[str, Any]] = []
    for line in lines[header_at + 1:]:
        parts = line.split()
        tau = re.fullmatch(r"T(\d{3})", parts[0]) if parts else None
        if not tau:
            break
        latitude = _coordinate(parts[1], True) if len(parts) > 1 else None
        longitude = _coordinate(parts[2], True) if len(parts) > 2 else None
        if latitude is None or longitude is None or len(parts) < 4 or not parts[3].isdigit():
            raise JtwcError("A forecast line of the warning cannot be read.")
        forecast.append({"hours": int(tau.group(1)), "latitude": latitude, "longitude": longitude,
                         "wind_kt": float(parts[3]) if int(parts[3]) <= 300 else None, "gust_kt": None})
    if not forecast or forecast[0]["hours"] != 0:
        raise JtwcError("The warning has no hour-0 position.")
    subject_at = next((index for index, line in enumerate(lines) if re.match(r"^\s*SUBJ", line)), -1)
    if subject_at < 0:
        raise JtwcError("The warning has no subject line.")
    subject = re.sub(r"/+$", "", re.sub(r"^\s*SUBJ[:/]?", "", lines[subject_at])).strip()
    end = next((index for index in range(subject_at + 1, len(lines)) if lines[index].strip() == "//"), len(lines))
    body = lines[subject_at:end]
    tau_now = None
    for line in body:  # each forecast block names its hour, then its gusts
        stripped = line.strip()
        hours = re.fullmatch(r"(\d+) HRS, VALID AT:", stripped)
        if stripped.startswith("WARNING POSITION"):
            tau_now = 0
        elif hours:
            tau_now = int(hours.group(1))
        elif (gust := re.search(r"GUSTS (\d+) KT", stripped)) and tau_now is not None:
            point = next((item for item in forecast if item["hours"] == tau_now), None)
            if point is not None and point["gust_kt"] is None:
                point["gust_kt"] = float(gust.group(1))
    remarks_at = next((index for index, line in enumerate(body) if re.match(r"^\s*REMARKS", line)), -1)
    remarks = " ".join(" ".join(body[remarks_at:]).split()) if remarks_at >= 0 else ""
    position = re.search(r"(\d{6})Z POSITION NEAR (\d+\.\d)([NS]) (\d+\.\d)([EW])", remarks)
    position_at = _nearest(position.group(1), synoptic) if position else None
    latitude = _coordinate(position.group(2) + position.group(3), False) if position and position_at else forecast[0]["latitude"]
    longitude = _coordinate(position.group(4) + position.group(5), False) if position and position_at else forecast[0]["longitude"]
    pressure = re.search(r"CENTRAL PRESSURE AT \d{6}Z IS (\d{3,4}) MB", remarks)
    pressure_mb = float(pressure.group(1)) if pressure and 800 <= int(pressure.group(1)) <= 1100 else None
    kind = next((name for words_, name in KINDS if words_ in subject.upper()), "tropical cyclone")
    ident = storm_id(prefix)
    basin = ident[:2]
    name = " ".join(word.capitalize() for word in " ".join(words).split()) if words else number_code
    outlook = ("abioweb.txt" if basin == "io" or (basin == "sh" and longitude is not None and 0 <= longitude < 135)
               else "abpwweb.txt" if basin in ("wp", "sh") else None)
    return {"name": name, "id": ident, "designation": number_code, "agency": "JTWC", "basin": BASINS.get(basin, basin.upper()),
            "kind": kind, "subject": subject, "advisory": str(int(warning.group(1))), "issued": issued.isoformat(timespec="minutes"),
            "synoptic": synoptic.isoformat(timespec="minutes"),  # forecast hours count from here
            "position_at": (position_at or synoptic).isoformat(timespec="minutes"),
            "latitude": latitude, "longitude": longitude, "wind_kt": forecast[0]["wind_kt"], "pressure_mb": pressure_mb,
            "moving_deg": direction, "speed_kt": speed_kt,
            "advisory_url": f"{PRODUCTS}/{prefix}web.txt", "outlook_url": f"{PRODUCTS}/{outlook}" if outlook else None,
            "forecast": forecast}


def wrap_longitude(longitude: float) -> float:
    """-180..180; JTWC writes rings that cross the date line with longitudes past ±180 (``181.5``)."""
    if abs(longitude) <= 180:
        return longitude
    return round(((longitude + 180) % 360 + 360) % 360 - 180, 6)


def _ring(text: str) -> list[list[float]] | None:
    points = []
    for item in text.split():
        values = item.split(",")
        try:
            lon, lat = float(values[0]), float(values[1])
        except (IndexError, ValueError):
            return None
        if abs(lon) > 540 or abs(lat) > 90:
            return None
        points.append([wrap_longitude(lon), lat])
    if points and points[0] != points[-1]:
        points.append(list(points[0]))
    return points if len(points) >= 4 else None


def parse_kml(kml: str) -> dict[str, Any]:
    """The warning number and 34-knot danger swath of a warning's KML overlay."""
    number = re.search(r"WARNING NR\s+0*(\d{1,3})\b", kml or "")
    if not number:
        raise JtwcError("The danger-swath overlay names no warning number.")
    polygons = []
    for part in kml.split("<Placemark")[1:]:
        placemark = part.split("</Placemark>")[0]
        name = re.search(r"<name>([^<]*)</name>", placemark)
        if not name or not re.match(r"\s*34 knot Danger Swath", name.group(1), re.IGNORECASE):
            continue
        for polygon in placemark.split("<Polygon")[1:]:
            rings = [ring for match in re.finditer(r"<coordinates>([\s\S]*?)</coordinates>", polygon.split("</Polygon>")[0])
                     if (ring := _ring(match.group(1)))]
            if rings:
                polygons.append(rings)
    area = None if not polygons else ({"type": "Polygon", "coordinates": polygons[0]} if len(polygons) == 1
                                      else {"type": "MultiPolygon", "coordinates": polygons})
    return {"advisory": str(int(number.group(1))), "danger_area": area}


def kml_from_kmz(content: bytes) -> str:
    """The first ``.kml`` file inside a KMZ (a zip), size-limited."""
    try:
        with zipfile.ZipFile(io.BytesIO(bytes(content))) as archive:
            for info in archive.infolist():
                if info.filename.lower().endswith(".kml"):
                    if info.file_size > KML_MAX_BYTES:
                        raise JtwcError("The danger-swath overlay is too large.")
                    return archive.read(info).decode("utf-8", "replace")
    except zipfile.BadZipFile as exc:
        raise JtwcError("The danger-swath overlay is not a KMZ file.") from exc
    raise JtwcError("The danger-swath overlay holds no KML.")


def parse_outlook(text: str, region: str) -> list[dict[str, Any]]:
    """Areas JTWC's significant tropical weather advisory is watching: an invest's name, position and JTWC's
    stated potential of becoming a significant tropical cyclone within 24 hours (LOW, MEDIUM or HIGH)."""
    flat = " ".join(str(text or "").split())
    areas = []
    for chunk in re.split(r"\(\d+\)\s+", flat)[1:]:
        if chunk.upper().startswith("NO OTHER SUSPECT AREAS"):
            continue
        invest = re.search(r"\(INVEST (\d{2}[A-Z])\)", chunk)
        where = re.findall(r"(?:NOW\s+)?LOCATED NEAR (\d+(?:\.\d)?)([NS]) (\d+(?:\.\d)?)([EW])", chunk)
        chance = re.search(r"WITHIN THE NEXT 24 HOURS IS (LOW|MEDIUM|HIGH)", chunk)
        if not where:
            continue
        lat_text, ns, lon_text, ew = where[-1]  # "previously located near A is now located near B": B
        latitude, longitude = _coordinate(lat_text + ns, False), _coordinate(lon_text + ew, False)
        if latitude is None or longitude is None:
            continue
        areas.append({"name": f"Invest {invest.group(1)}" if invest else "Area of convection", "region": region,
                      "latitude": latitude, "longitude": longitude,
                      "chance_24_hours": chance.group(1).lower() if chance else None})
    return areas


class Jtwc:
    """JTWC warnings through Explore's fetcher; text and overlays kept 10 minutes (warnings come every 6 hours)."""

    TTL = 600.0

    def __init__(self, explore: Any) -> None:
        self.explore = explore
        self._held: dict[str, tuple[float, Any]] = {}

    def _get(self, url: str, max_bytes: int, accept: set[str], binary: bool = False) -> Any:
        import time

        held = self._held.get(url)
        if held and time.time() - held[0] < self.TTL:
            return held[1]
        content = bytes(self.explore.fetcher.fetch(url, max_bytes, accept).content)
        value = content if binary else content.decode("utf-8", "replace")
        self._held[url] = (time.time(), value)
        if len(self._held) > 64:
            self._held.pop(next(iter(self._held)))
        return value

    def storms(self, now: datetime | None = None) -> dict[str, Any]:
        """{"storms": [...], "outlook": [...], "notes": [...]}; raises only when the feed itself cannot be read."""
        moment = now or datetime.now(UTC)
        prefixes = [prefix for prefix in feed_prefixes(self._get(RSS, 512 * 1024, FEED_TYPES)) if prefix[:2] not in ("ep", "cp")]
        storms, notes = [], []
        for prefix in prefixes:
            try:
                storm = parse_warning(prefix, self._get(f"{PRODUCTS}/{prefix}.tcw", 512 * 1024, TEXT))
            except Exception as exc:  # one storm's warning must not hide the others
                notes.append(f"{prefix}: warning not read ({str(exc)[:120] or type(exc).__name__})")
                continue
            issued = datetime.fromisoformat(storm["issued"])
            if moment - issued > USABLE or issued - moment > timedelta(minutes=90):
                notes.append(f"{storm['name']}: JTWC's latest warning ({storm['issued']}) is too old to use")
                continue
            try:
                overlay = parse_kml(kml_from_kmz(self._get(f"{PRODUCTS}/{prefix}.kmz", 8 * 1024 * 1024, KMZ_TYPES, binary=True)))
                storm["danger_area"] = overlay["danger_area"] if overlay["advisory"] == storm["advisory"] else None
                storm["danger_area_status"] = ("current" if storm["danger_area"] else
                                               "for another warning" if overlay["advisory"] != storm["advisory"] else "none drawn")
            except Exception as exc:
                storm["danger_area"], storm["danger_area_status"] = None, f"unavailable ({str(exc)[:80] or type(exc).__name__})"
            if not any(held["id"] == storm["id"] for held in storms):
                storms.append(storm)
        if prefixes and not storms and len(notes) == len(prefixes) and all("not read" in note for note in notes):
            raise JtwcError("No JTWC warning could be read: " + "; ".join(notes)[:300])
        outlook = []
        for name, region in OUTLOOKS.items():
            try:
                outlook += parse_outlook(self._get(f"{PRODUCTS}/{name}", 256 * 1024, TEXT), region)
            except Exception as exc:
                notes.append(f"{region} outlook not read ({str(exc)[:80] or type(exc).__name__})")
        return {"storms": storms, "outlook": outlook, "notes": notes}
