"""Maritime security and ports: official warnings about threats to shipping, and where ports are.

Two keyless sources, checked live on 2026-12-12 through HAYAT's own fetcher (robots.txt honoured):

- US Maritime Administration (MARAD) MSCI advisories (maritime.dot.gov/msci-advisories, public domain):
  the US government's own warnings to shipping -- Houthi attacks in the Red Sea and Gulf of Aden, combat in
  the Black Sea, attacks near the Strait of Hormuz, piracy in the Gulf of Guinea. Each advisory page states
  its effective dates and which earlier advisory it cancels, so only advisories in force are shown. Advisories
  name sea areas, not coordinates: each area is placed at the centre of the named waters, and said to be.
- Fintraffic Digitraffic Marine's SafeSeaNet location list (CC BY 4.0): 18,660 UN/LOCODE shipping locations
  worldwide with coordinates, used to find ports by name or code. Downloaded once and kept beside the store.

Checked and left out: NGA Maritime Safety Information (ASAM incidents, World Port Index) -- its robots.txt
answered 503, and HAYAT treats an unreadable robots.txt as a refusal; UKMTO (403); UNECE UN/LOCODE files
(403); the IMB live piracy map (moved, 404).
"""

from __future__ import annotations

import html
import json
import logging
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Callable

from app.intelligence.feeds import event, text
from app.intelligence.live import distance_km
from app.logging import log_swallowed

_log = logging.getLogger(__name__)

#: Named waters in maritime advisories -> approximate centre (lat, lon). Longest names are matched first.
SEA_AREAS: dict[str, tuple[float, float]] = {
    "bab el mandeb": (12.6, 43.3), "bab al-mandeb": (12.6, 43.3), "bab-el-mandeb": (12.6, 43.3),
    "red sea": (20.0, 38.5), "gulf of aden": (12.5, 47.5), "arabian sea": (15.0, 63.0), "somali basin": (0.0, 52.0),
    "indian ocean": (-10.0, 75.0), "persian gulf": (26.5, 52.0), "arabian gulf": (26.5, 52.0),
    "strait of hormuz": (26.6, 56.3), "gulf of oman": (24.5, 58.5), "black sea": (43.4, 34.3),
    "sea of azov": (46.0, 36.5), "gulf of guinea": (2.0, 2.5), "eastern mediterranean": (33.8, 32.5),
    "mediterranean": (35.0, 18.0), "strait of malacca": (3.5, 100.5), "singapore strait": (1.2, 103.9),
    "sulu sea": (8.5, 120.5), "celebes sea": (3.5, 122.5), "south china sea": (12.0, 114.0),
    "taiwan strait": (24.5, 119.5), "east china sea": (29.0, 125.0), "sea of japan": (40.0, 135.0),
    "caribbean": (15.0, -75.0), "gulf of mexico": (25.0, -90.0), "baltic sea": (58.0, 20.0), "north sea": (56.0, 3.0),
    "english channel": (50.2, -1.0), "gulf of finland": (59.8, 25.5), "suez canal": (30.5, 32.35),
    "panama canal": (9.1, -79.7), "strait of gibraltar": (35.95, -5.6), "bosporus": (41.1, 29.05),
}
_AREA = re.compile(r"(?i)\b(" + "|".join(sorted((re.escape(name) for name in SEA_AREAS), key=len, reverse=True)) + r")\b")
_ADVISORY = re.compile(r'<a[^>]+href="(?P<href>/msci/(?P<number>\d{4}-\d{3})[^"]*)"[^>]*>(?P<title>[^<]+)</a>')
_EFFECTIVE = re.compile(r"Effective Date:\s*(\d{1,2})/(\d{1,2})/(\d{4})\s*-\s*(\d{1,2})/(\d{1,2})/(\d{4})")
_CANCELS = re.compile(r"(?i)cancels\s+(?:U\.S\.\s+)?Maritime\s+Advisor(?:y|ies)\s+([\d\-,\s and]+)")
_ISSUE = re.compile(r"(?s)Issue:\s*(.{20,700}?)(?:\s+\d\.\s+[A-Z][a-z]+:|$)")
#: Advisory wording -> (kind, severity). Combat and attacks on ships first.
THREATS = ((r"attack|combat|missile|drone|mine", "attacks on shipping", "high"),
           (r"piracy|armed robbery|kidnap", "piracy and armed robbery", "medium"),
           (r"gps|ais|interference|spoof|jamm", "navigation interference", "medium"),
           (r"seizure|detention|boarding|harass", "seizure or harassment of vessels", "medium"))


def split_title(title: str) -> tuple[str, str]:
    """'2026-013-Red Sea, Gulf of Aden-Houthi Attacks on Commercial Vessels' -> (areas, threat)."""
    rest = html.unescape(re.sub(r"^\d{4}-\d{3}-", "", title.strip()))
    for match in re.finditer(r"(?<=\S)-(?=[A-Z])", rest):
        left, right = rest[:match.start()], rest[match.end():]
        if _AREA.search(left) or re.search(r"(?i)\b(?:worldwide|global)\b", left):
            return left.strip(), right.strip()
    left, _, right = rest.rpartition("-")
    return (left.strip(), right.strip()) if left else ("", rest.strip())


def listing(content: bytes) -> list[dict[str, Any]]:
    """Advisories named on MARAD's MSCI advisory page, newest first, one per advisory number."""
    page = content.decode("utf-8", "replace")
    found: dict[str, dict[str, Any]] = {}
    for match in _ADVISORY.finditer(page):
        if match["number"] in found:
            continue
        areas, threat = split_title(match["title"])
        found[match["number"]] = {"number": match["number"], "title": html.unescape(match["title"].strip()),
                                  "areas": areas, "threat": threat,
                                  "url": "https://www.maritime.dot.gov" + match["href"]}
    return sorted(found.values(), key=lambda item: item["number"], reverse=True)


def details(content: bytes) -> dict[str, Any]:
    """Effective dates, cancelled advisories and the opening of the 'Issue' paragraph from one advisory page."""
    words = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", content.decode("utf-8", "replace"))))
    found: dict[str, Any] = {}
    if match := _EFFECTIVE.search(words):
        month, day, year, end_month, end_day, end_year = (int(part) for part in match.groups())
        found["effective_from"] = date(year, month, day).isoformat()
        found["effective_until"] = date(end_year, end_month, end_day).isoformat()
    if match := _CANCELS.search(words):
        found["cancels"] = re.findall(r"\d{4}-\d{3}", match[1])
    if match := _ISSUE.search(words):
        found["issue"] = match[1].strip()[:600]
    return found


def advisories_in_force(fetch: Callable[[str], bytes], content: bytes, cache_path: Path,
                        today: date | None = None, limit: int = 14) -> list[dict[str, Any]]:
    """The listing's advisories that are still in force, each read once (a page does not change after issue)."""
    today = today or datetime.now(UTC).date()
    try:
        cache = json.loads(Path(cache_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    items = listing(content)[:limit]
    for item in items:
        if item["number"] not in cache:
            try:
                cache[item["number"]] = details(fetch(item["url"]))
            except Exception as exc:  # one unreadable page leaves that advisory without dates, not the feed failed
                cache[item["number"]] = {"unread": f"{type(exc).__name__}"}
        item.update(cache[item["number"]])
    try:
        Path(cache_path).write_text(json.dumps(cache, indent=1), encoding="utf-8")
    except OSError:
        log_swallowed(_log, "keeping the maritime advisory pages read")
    cancelled = {number for item in items for number in item.get("cancels", [])}
    current = []
    for item in items:
        if item["number"] in cancelled:
            continue
        until = item.get("effective_until")
        if until and until < today.isoformat():
            continue
        if not until and int(item["number"][:4]) < today.year - 1:
            continue  # no dates could be read and it is from before last year: treat as lapsed
        current.append(item)
    return current


def threat(words: str) -> tuple[str, str]:
    for pattern, kind, severity in THREATS:
        if re.search(rf"(?i)\b(?:{pattern})", words):
            return kind, severity
    return "maritime security advisory", "low"


def advisory_rows(feed: Any, item: dict[str, Any]) -> list[dict[str, Any]]:
    """One map record per named sea area of an advisory in force (a worldwide advisory stays unplaced)."""
    kind, severity = threat(f"{item.get('threat', '')} {item.get('issue', '')}")
    areas = list(dict.fromkeys(match.lower() for match in _AREA.findall(item.get("areas") or "")))
    common = dict(provider="US Maritime Administration (MARAD)", advisory=item["number"], threat=item.get("threat"),
                  areas=item.get("areas"), summary=item.get("issue"), effective_from=item.get("effective_from"),
                  effective_until=item.get("effective_until"), advisory_severity=severity,
                  location_precision="sea area (centre of the named waters, not an incident position)")
    title = f"{item['number']} · {item.get('threat') or 'Maritime advisory'}"
    observed = f"{item['effective_from']}T00:00:00+00:00" if item.get("effective_from") else None
    if not areas:
        return [event(feed, item["number"], title, kind, observed, item["url"], None, place=item.get("areas") or "Worldwide", **common)]
    return [event(feed, f"{item['number']}:{area}", f"{title} — {area_name(area)}", kind, observed, item["url"],
                  [SEA_AREAS[area][1], SEA_AREAS[area][0]], place=area_name(area), **common) for area in areas]


def area_name(area: str) -> str:
    """'bab el mandeb' -> 'Bab el Mandeb', 'sea of azov' -> 'Sea of Azov'."""
    return " ".join(word if word in ("of", "el", "al", "the") else word[:1].upper() + word[1:] for word in area.split())


def normalize_maritime(feed: Any, payload: Any) -> tuple[dict[str, Any], int]:
    if not isinstance(payload, list):
        raise ValueError("MARAD advisories must arrive as a list.")
    rows: dict[str, Any] = {}
    rejected = 0
    for item in payload[:50]:
        try:
            for row in advisory_rows(feed, item):
                rows[row["id"]] = row
        except (KeyError, TypeError, ValueError):
            rejected += 1
    return rows, rejected


# ----------------------------------------------------------------------------------------------- ports
PORTS_SOURCE = "https://meri.digitraffic.fi/api/port-call/v1/ports"


def parse_ports(content: bytes) -> list[dict[str, Any]]:
    data = json.loads(content)
    found = []
    for feature in ((data.get("ssnLocations") or {}).get("features") or []) if isinstance(data, dict) else []:
        coordinates = (feature.get("geometry") or {}).get("coordinates") or []
        properties = feature.get("properties") or {}
        if len(coordinates) < 2 or not properties.get("locode"):
            continue
        found.append({"locode": properties["locode"], "name": text(properties.get("locationName"), 120),
                      "country": text(properties.get("country"), 80), "latitude": round(float(coordinates[1]), 4),
                      "longitude": round(float(coordinates[0]), 4)})
    return found


def ensure_ports(fetcher: Any, folder: Path) -> Path | None:
    """The cached shipping-location table, downloaded once (~5 MB) when missing. None when it cannot be had."""
    path = Path(folder) / "ports.json"
    if path.is_file():
        return path
    try:
        rows = parse_ports(fetcher.fetch(PORTS_SOURCE, 8 * 1024 * 1024, {"application/json"}).content)
    except Exception:
        return None
    if len(rows) < 1000:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, separators=(",", ":")), encoding="utf-8")
    return path


def ports(folder: Path) -> list[dict[str, Any]]:
    path = Path(folder) / "ports.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    except (OSError, ValueError):
        return []


def find_port(folder: Path, value: str) -> dict[str, Any] | None:
    """A shipping location by UN/LOCODE ('NLRTM') or name ('Rotterdam', 'port of Singapore').

    A name matches exactly first, then as the start of a listed name ('Singapore (GENERIC)'), then anywhere in
    one ('Jurong/Singapore'); the shortest such name wins."""
    wanted = re.sub(r"(?i)^(?:the\s+)?port\s+of\s+", "", str(value or "")).strip()
    if not wanted:
        return None
    rows = ports(folder)
    code = wanted.replace(" ", "").upper()
    for row in rows:
        if row["locode"] == code:
            return row
    lowered = wanted.lower()
    word = re.compile(rf"(?<![a-z]){re.escape(lowered)}(?![a-z])")
    for test in (lambda name: name == lowered, lambda name: name.startswith(lowered) and bool(word.match(name)),
                 lambda name: bool(word.search(name))):
        found = [row for row in rows if test(row["name"].lower())]
        if found:
            return min(found, key=lambda row: len(row["name"]))
    return None


def nearest_port(folder: Path, latitude: float, longitude: float, within_km: float = 50.0) -> dict[str, Any] | None:
    best = None
    for row in ports(folder):
        if abs(row["latitude"] - latitude) > 1 or abs(row["longitude"] - longitude) > 2:
            continue
        distance = distance_km(latitude, longitude, row["latitude"], row["longitude"])
        if distance <= within_km and (best is None or distance < best["distance_km"]):
            best = {**row, "distance_km": round(distance, 1)}
    return best


MARITIME_FEEDS = ("maritime_marad",)
