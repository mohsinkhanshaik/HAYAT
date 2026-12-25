"""How many people live in a town: "how many people live in Nairobi?", "population of Leeds", "and Mombasa?"

The World Bank's figures are about countries, so a town went to a web search that read four pages for one number, or to
the brain, which remembers one without its year (2026-12-24). GeoNames says which town is meant (through Open-Meteo's
place search), Wikidata has its figure with the year and how it was counted. Cities are counted within different
borders, so where the two are far apart both are said.
"""
from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

from app.logging import log_swallowed

_log = logging.getLogger(__name__)

PLACES = "https://geocoding-api.open-meteo.com/v1/search?count=10&language=en&format=json&name="

_NAME = r"(?P<town>[^\W\d_][\w'’. -]{1,40}?(?:\s*,\s*[^\W\d_][\w'’. -]{1,30}?)?)"
_NAME_2 = _NAME.replace("<town>", "<town2>")
_NOW = r"(?:\s+(?:now|today|nowadays|currently|these\s+days|at\s+the\s+moment|right\s+now))?"
_LEAD = r"^(?:(?:and|so|ok(?:ay)?|please|tell\s+me|do\s+you\s+know|can\s+you\s+tell\s+me)[\s,]+)*"
_PEOPLE = r"(?:people|inhabitants|residents|citizens|souls)"
_ASKED = tuple(re.compile(_LEAD + form + _NOW + r"\s*[?.!]*$", re.I) for form in (
    rf"(?:about\s+|roughly\s+|around\s+)?how\s+many\s+{_PEOPLE}\s+(?:are\s+)?(?:currently\s+)?(?:live|living|there\s+are|are\s+there|reside)\s+in\s+(?:the\s+(?:city|town)\s+of\s+)?{_NAME}",
    rf"how\s+many\s+{_PEOPLE}\s+(?:does|do|has)\s+(?:the\s+(?:city|town)\s+of\s+)?{_NAME}(?:\s+have|\s+got)?",
    rf"(?:(?:what(?:['’]s|\s+is|\s+was)|how\s+(?:big|large|high)\s+is)\s+)?(?:the\s+)?(?:current\s+|total\s+)?population\s+(?:of|in)\s+(?:the\s+(?:city|town)\s+of\s+)?{_NAME}",
    rf"(?:what(?:['’]s|\s+is)\s+)?{_NAME}(?:['’]s)?\s+population(?:\s+(?:size|figure|number))?",
))
_AGAIN = re.compile(rf"^(?:(?:and|what\s+about|how\s+about|and\s+(?:what|how)\s+about)\s+)(?:in\s+)?{_NAME}\s*[?.!]*$", re.I)
#: What people live in that is no town.
_NO_TOWN = re.compile(r"(?i)^(?:the\b.*|my\b.*|your\b.*|our\b.*|this\b.*|that\b.*|a\b.*|an\b.*|it|there|here|one|poverty|space|peace|fear|slums?|cities|towns|villages|prisons?|jails?|apartments?|houses?|tents?|total|general|history|hayat|"
                      r"(?:rural|urban|extreme|big|large|small|social)\b.*|antarctica|mars|heaven|hell)$")


def _is_town(name: str) -> bool:
    """A name as it is written, or one of the towns HAYAT knows."""
    from app.intelligence.gazetteer import CITIES, COUNTRIES
    from app.jobs.places import country_for
    from app.two_questions import ONE_PLACE

    plain = " ".join(name.split()).strip(" .,'’")
    if not plain or _NO_TOWN.match(plain) or len(plain.split()) > 5 or (re.search(r"(?i)\s(?:and|or)\s", plain) and not ONE_PLACE.search(plain)):
        return False
    if plain.casefold() in COUNTRIES and plain.casefold() not in CITIES:     # Taiwan is in no list of the World Bank, and no town
        return False
    return plain[0].isupper() or plain.casefold().split(",")[0].strip() in CITIES or bool(country_for(plain))


def again_place(text: str) -> str:
    """The place of "and Mombasa?", "what about Kenya?" right after a town's people; "" for anything else."""
    from app.intelligence.gazetteer import COUNTRIES

    match = _AGAIN.match(" ".join(str(text or "").split()))
    name = match["town"].strip(" .,") if match else ""
    return name if name and (_is_town(name) or name.casefold() in COUNTRIES) else ""


def town_request(text: str) -> str:
    """The town whose people are asked for, or ""."""
    value = " ".join(str(text or "").split())
    if not 5 <= len(value) <= 140:
        return ""
    for form in _ASKED:
        if match := form.match(value):
            return match["town"].strip(" .,") if _is_town(match["town"]) else ""
    return ""


class TownPeople:
    def __init__(self, fetcher: Callable[[], Any]) -> None:
        self.fetcher = fetcher
        self._kept: dict[str, tuple[float, Any]] = {}

    def _read(self, url: str, headers: dict[str, str] | None = None) -> Any:
        kept = self._kept.get(url)
        if kept and time.monotonic() - kept[0] < 86_400:
            return kept[1]
        more = {"request_headers": headers} if headers else {}
        value = json.loads(bytes(self.fetcher().fetch(url, 2_000_000, accept=None, timeout=12, **more).content))
        if len(self._kept) > 200:
            self._kept.clear()
        self._kept[url] = (time.monotonic(), value)
        return value

    def look_up(self, town: str) -> dict[str, Any] | None:
        """The town's people, or None when GeoNames has no town of this name with a number of people."""
        name, _comma, where = (part.strip() for part in re.sub(r"(?i)\s+in\s+", ", ", " ".join(str(town).split()), count=1).partition(","))
        hits = [hit for hit in (self._read(PLACES + quote(name)) or {}).get("results") or []
                if isinstance(hit, dict) and str(hit.get("feature_code") or "").startswith("PPL") and int(hit.get("population") or 0) > 0]
        if where:
            hits = [hit for hit in hits if where.casefold() in {str(hit.get(key) or "").casefold() for key in ("country", "country_code", "admin1", "admin2")}] or hits
        if not hits:
            return None
        first = max(hits, key=lambda hit: int(hit["population"])) if not where else hits[0]
        others = [hit for hit in hits if hit is not first and not where and str(hit.get("name")).casefold() == str(first.get("name")).casefold() and int(hit["population"]) >= max(100_000, int(first["population"]) // 20)]
        value: dict[str, Any] = {"country_figures": True, "town": str(first["name"]), "country": str(first.get("country") or ""), "geonames": int(first["population"]), "people": int(first["population"]), "year": 0, "how": "", "item": "",
                                 "others": [{"country": str(hit.get("country") or ""), "region": str(hit.get("admin1") or ""), "people": int(hit["population"])} for hit in others[:2]]}
        try:
            value |= self._dated(int(first["id"]))
        except Exception:                                              # GeoNames' own figure stands without a year
            log_swallowed(_log, "asking Wikidata for the people of a town")
        return value

    def _dated(self, geonames: int) -> dict[str, Any]:
        """Wikidata's figure for this GeoNames number: the one its editors prefer, or the newest, with its year."""
        from app.research.people_finder import SPARQL, WIKIMEDIA_HEADERS

        query = (f'SELECT ?item ?people ?when ?rank ?how WHERE {{ ?item wdt:P1566 "{geonames}" ; p:P1082 ?s . ?s ps:P1082 ?people ; wikibase:rank ?rank ; pq:P585 ?when . '
                 'FILTER(?rank != wikibase:DeprecatedRank) OPTIONAL { ?s pq:P459 ?m . ?m rdfs:label ?how . FILTER(lang(?how) = "en") } } ORDER BY DESC(?when) LIMIT 12')
        rows = (self._read(f"{SPARQL}?format=json&query={quote(query)}", WIKIMEDIA_HEADERS).get("results") or {}).get("bindings") or []
        said = lambda row, key: str((row.get(key) or {}).get("value") or "")
        rows = [row for row in rows if re.fullmatch(r"\+?\d+(?:\.0*)?", said(row, "people")) and re.match(r"\d{4}-", said(row, "when"))]
        best = next((row for row in rows if said(row, "rank").endswith("PreferredRank")), rows[0] if rows else None)
        if best is None:
            return {}
        return {"people": int(float(said(best, "people"))), "year": int(said(best, "when")[:4]), "how": said(best, "how"), "item": said(best, "item").rsplit("/", 1)[-1]}


def _about(count: int) -> str:
    return f"{count / 1e6:.1f} million".replace(".0 ", " ") if count >= 1_000_000 else f"{round(count, -3):,}" if count >= 10_000 else f"{count:,}"


def town_lines(value: dict[str, Any]) -> list[str]:
    people, year, listed = int(value["people"]), int(value.get("year") or 0), int(value.get("geonames") or 0)
    how = str(value.get("how") or "").casefold()
    when = f" ({'census of ' if 'census' in how else 'estimate for ' if how.startswith('estimat') else ''}{year})" if year else ""
    place = ", ".join(part for part in (value["town"], value["country"] if value["country"] != value["town"] else "") if part)
    lines = [f"About {_about(people)} people live in {place}: {people:,}{when}." if people >= 10_000 else f"{people:,} people live in {place}{when}."]
    if year and listed and abs(listed - people) > .08 * people:
        lines.append(f"GeoNames lists {listed:,}. Cities are counted within different borders, so figures differ.")
    for other in value.get("others") or []:
        there = ", ".join(part for part in (other["region"], other["country"]) if part)
        lines.append(f"The {value['town']} in {there} has {other['people']:,}.")
    lines.append(f"Source: {'Wikidata (' + value['item'] + ') and ' if year else ''}GeoNames{'' if year else ', which gives no year'}.")
    return lines
