"""Job APIs the owner holds free keys for: Jooble (the United States, India), Adzuna and USAJOBS (2026-12-19).

Each is optional. A source joins job searches once its key is saved in Studios → Keys, and leaving the key out leaves
HAYAT as it was; removing the key stops it. Keys go only to their own API: ``PublicFetcher.keyed_json`` keeps them
out of the transfer log and out of any error, which is why these APIs had stayed out (docs/jobs.md). USAJOBS also
needs the email its key was registered with; its terms ask for it as the User-Agent, so it goes to data.usajobs.gov
and nowhere else.

robots.txt, read 2026-12-19: Jooble's closes no part of /api/, so Jooble also feeds the automatic job rounds. The
API hosts of Adzuna (api.adzuna.com) and USAJOBS (data.usajobs.gov) answer "Disallow: /" to every automated reader:
HAYAT asks them only for searches the owner makes, and only when the owner chose to skip robots.txt for their own
requests in Research access, as for Radio Browser.

Jooble's job links lead to jooble.org pages its robots.txt closes (/desc/, /away/): HAYAT shows them for the owner to
open and never reads them. Adzuna's estimated salaries ("salary_is_predicted") are left out: only pay an employer
published is shown as pay. Every job names the API it came from. Requests stay under HAYAT's own daily ceiling per
API (``DAILY_LIMIT``), so automatic rounds never use up a free plan, and only the first ``MAX_TERMS`` search terms
are sent.
"""
from __future__ import annotations

import os
import re
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Iterator
from urllib.parse import urlencode


@dataclass(frozen=True)
class Provider:
    name: str
    title: str
    keys: tuple[str, ...]
    robots_open: bool
    site: str
    signup: str


PROVIDERS: dict[str, Provider] = {
    "jooble": Provider("jooble", "Jooble (United States)", ("HAYAT_KEY_JOOBLE",), True, "https://jooble.org",
                       "https://jooble.org/api/about"),
    "jooble_in": Provider("jooble_in", "Jooble India", ("HAYAT_KEY_JOOBLE_IN",), True, "https://in.jooble.org",
                          "https://in.jooble.org/api/about"),
    "adzuna": Provider("adzuna", "Adzuna", ("HAYAT_KEY_ADZUNA_ID", "HAYAT_KEY_ADZUNA_KEY"), False,
                       "https://www.adzuna.com", "https://developer.adzuna.com/signup"),
    "usajobs": Provider("usajobs", "USAJOBS (US federal jobs)", ("HAYAT_KEY_USAJOBS", "HAYAT_KEY_USAJOBS_EMAIL"), False,
                        "https://www.usajobs.gov", "https://developer.usajobs.gov/apirequest/"),
}
JOOBLE_HOSTS = {"jooble": "jooble.org", "jooble_in": "in.jooble.org"}
#: Sources that republish other sites' postings: a copy of a posting another source gave is not stored twice.
AGGREGATORS = frozenset({"jooble", "jooble_in", "adzuna"})
#: HAYAT's own ceiling of requests a day per API, kept well inside each free plan.
DAILY_LIMIT = {"jooble": 300, "jooble_in": 300, "adzuna": 150, "usajobs": 500}
MAX_TERMS = 3
PAGES = {"normal": 1, "deep": 2, "maximum": 3}
PER_PAGE = 50

#: Adzuna's country sites, by the country names app/jobs/understand.py knows and by city.
ADZUNA_COUNTRIES = {"US": "us", "UK": "gb", "Canada": "ca", "India": "in", "Germany": "de", "France": "fr",
                    "Australia": "au", "Brazil": "br", "Spain": "es", "Mexico": "mx", "Netherlands": "nl",
                    "Poland": "pl", "Singapore": "sg"}
ADZUNA_CODES = frozenset({"gb", "us", "at", "au", "be", "br", "ca", "ch", "de", "es", "fr", "in", "it", "mx", "nl",
                          "nz", "pl", "sg", "za"})
ADZUNA_CURRENCY = {"gb": "GBP", "us": "USD", "at": "EUR", "au": "AUD", "be": "EUR", "br": "BRL", "ca": "CAD",
                   "ch": "CHF", "de": "EUR", "es": "EUR", "fr": "EUR", "in": "INR", "it": "EUR", "mx": "MXN",
                   "nl": "EUR", "nz": "NZD", "pl": "PLN", "sg": "SGD", "za": "ZAR"}
CITY_COUNTRY = {
    **dict.fromkeys(("bengaluru", "bangalore", "mumbai", "bombay", "delhi", "new delhi", "hyderabad", "chennai",
                     "madras", "kolkata", "calcutta", "pune", "gurgaon", "gurugram", "noida", "ahmedabad", "jaipur",
                     "kochi", "lucknow", "chandigarh", "indore", "coimbatore", "visakhapatnam", "nagpur"), "in"),
    **dict.fromkeys(("london", "manchester", "birmingham", "edinburgh", "glasgow", "leeds", "bristol"), "gb"),
    **dict.fromkeys(("new york", "new york city", "nyc", "san francisco", "sf", "los angeles", "chicago", "seattle",
                     "austin", "boston", "houston", "dallas", "atlanta", "denver", "washington dc", "washington d c",
                     "miami", "san jose", "san diego", "philadelphia", "phoenix", "detroit"), "us"),
    **dict.fromkeys(("berlin", "munich", "hamburg", "frankfurt", "cologne"), "de"),
    **dict.fromkeys(("toronto", "vancouver", "montreal", "ottawa", "calgary"), "ca"),
    **dict.fromkeys(("sydney", "melbourne", "brisbane", "perth"), "au"),
    "paris": "fr", "lyon": "fr", "amsterdam": "nl", "rotterdam": "nl", "singapore": "sg", "madrid": "es",
    "barcelona": "es", "warsaw": "pl", "krakow": "pl", "mexico city": "mx", "sao paulo": "br", "zurich": "ch",
    "geneva": "ch", "vienna": "at", "brussels": "be", "milan": "it", "rome": "it", "auckland": "nz",
    "wellington": "nz", "johannesburg": "za", "cape town": "za",
}
_CURRENCY_SIGNS = {"$": "USD", "₹": "INR", "£": "GBP", "€": "EUR"}

_PLACE: ContextVar[str] = ContextVar("hayat_jobs_place", default="")
_DEPTH: ContextVar[str] = ContextVar("hayat_jobs_depth", default="normal")
_used: dict[tuple[str, str], int] = {}
_used_lock = threading.Lock()


class DailyLimitReached(RuntimeError):
    pass


@contextmanager
def searching(location: str = "", depth: str = "normal") -> Iterator[None]:
    """The place and depth of the job search in progress, for the APIs that search by place."""
    place, deep = _PLACE.set(str(location or "").strip()), _DEPTH.set(depth if depth in PAGES else "normal")
    try:
        yield
    finally:
        _DEPTH.reset(deep)
        _PLACE.reset(place)


def key(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if value:
        return value
    from app import keys
    return keys.read_env().get(name, "").strip()


def configured(provider: str) -> bool:
    return all(key(name) for name in PROVIDERS[provider].keys)


def usable_sources() -> list[str]:
    """The keyed sources this search may ask: their keys are saved, and an API whose robots.txt closes it to automated
    readers only for the owner's own searches (its robots choice is applied by the fetcher)."""
    from app.research.access_routes import for_owner_request

    owner = for_owner_request()
    return [name for name, provider in PROVIDERS.items() if configured(name) and (provider.robots_open or owner)]


def status() -> list[dict[str, Any]]:
    return [{"source": name, "title": provider.title, "configured": configured(name),
             "automatic_rounds": provider.robots_open, "signup": provider.signup} for name, provider in PROVIDERS.items()]


def republished(row: dict[str, Any], saved: dict[str, Any]) -> bool:
    """An aggregator's copy of a posting another source already gave. The caller groups rows by title and company;
    here the place must match too, the sources differ, and one of them republishes others' postings."""
    if row.get("source") == saved.get("source") or not ({row.get("source"), saved.get("source")} & AGGREGATORS):
        return False

    def place(value: dict[str, Any]) -> str:
        return " ".join(str(value.get("location") or "").casefold().replace(",", " ").split())

    return bool(place(row)) and place(row) == place(saved)


def adzuna_country(place: str) -> tuple[str, str]:
    """(Adzuna country site, the "where" to send): from the place, else the owner's default country, else the US."""
    from app.jobs.places import CITY_ALIASES, country_of

    text = " ".join(re.sub(r"[^\w\s,]", " ", place.casefold()).split())
    found = ADZUNA_COUNTRIES.get(country_of(place) or "")
    if not found:
        for part in [segment.strip() for segment in text.split(",")]:
            names = next((group for group in CITY_ALIASES if part in group), {part})
            found = next((CITY_COUNTRY[name] for name in names if name in CITY_COUNTRY), None)
            if found:
                break
    default = key("HAYAT_KEY_ADZUNA_COUNTRY").casefold()
    country = found or (default if default in ADZUNA_CODES else "us")
    where = "" if not place or (country_of(place) and "," not in place and found) else place
    return country, where


def salary_from_text(text: Any, fallback_currency: str = "") -> dict[str, Any]:
    """"$80k - $120k per year", "₹15,000 - ₹20,000 a month": the published range, else nothing."""
    value = str(text or "").strip()
    match = re.search(r"([$₹£€])?\s?(\d[\d,.]*)\s?(k)?\s*(?:[-–]|to)\s*([$₹£€])?\s?(\d[\d,.]*)\s?(k)?", value, re.I) or \
        re.search(r"([$₹£€])\s?(\d[\d,.]*)\s?(k)?", value, re.I)
    if not match:
        return {}

    def amount(digits: str | None, thousand: str | None) -> float | None:
        if not digits:
            return None
        try:
            number = float(digits.replace(",", ""))
        except ValueError:
            return None
        return number * 1000 if thousand else number

    groups = match.groups()
    low = amount(groups[1], groups[2])
    high = amount(groups[4], groups[5]) if len(groups) > 3 else None
    sign = groups[0] or (groups[3] if len(groups) > 3 else None)
    words = value.casefold()
    period = next((label for word, label in (("hour", "hour"), ("day", "day"), ("week", "week"), ("month", "month"),
                                              ("year", "year"), ("annum", "year")) if word in words), "")
    return {"salary_min": low, "salary_max": high or low, "currency": _CURRENCY_SIGNS.get(sign or "", fallback_currency),
            "period": period}


def _spend(provider: str) -> None:
    today = datetime.now(UTC).date().isoformat()
    with _used_lock:
        count = _used.get((provider, today), 0)
        if count >= DAILY_LIMIT[provider]:
            raise DailyLimitReached(f"{PROVIDERS[provider].title}: HAYAT's own limit of {DAILY_LIMIT[provider]} requests "
                                    "today is reached, so its free plan is not used up; it is asked again tomorrow.")
        _used[(provider, today)] = count + 1


def _require(provider: str) -> list[str]:
    values = [key(name) for name in PROVIDERS[provider].keys]
    if not all(values):
        raise ValueError(f"{PROVIDERS[provider].title} needs your free key: add it in Studios → Keys "
                         f"({PROVIDERS[provider].signup}).")
    return values


def _closed(provider: str, exc: Exception) -> Exception:
    if isinstance(exc, PermissionError) and "robots" in str(exc).casefold():
        return PermissionError(f"{PROVIDERS[provider].title}'s API closes robots.txt to automated readers. HAYAT asks it only "
                               "for searches you make, and only if you choose \"Skip robots.txt for my own requests\" in "
                               "Research access.")
    return exc


def _pages() -> range:
    return range(1, PAGES.get(_DEPTH.get(), 1) + 1)


def read(provider: str, fetcher: Any, terms: list[str]) -> list[dict[str, Any]]:
    """Jobs from one keyed API for the search terms, in the shape every job source has (app/jobs/sources.job)."""
    if provider not in PROVIDERS:
        raise ValueError(f"Unknown keyed job source {provider!r}.")
    values = _require(provider)
    reader = {"jooble": _jooble, "jooble_in": _jooble, "adzuna": _adzuna, "usajobs": _usajobs}[provider]
    rows: list[dict[str, Any]] = []
    try:
        for term in [term for term in terms if term.strip()][:MAX_TERMS]:
            for page in _pages():
                found = reader(provider, fetcher, values, term.strip(), page)
                rows.extend(found)
                if len(found) < PER_PAGE // 2:
                    break
    except Exception as exc:
        raise _closed(provider, exc) from None
    return rows


def _jooble(provider: str, fetcher: Any, values: list[str], term: str, page: int) -> list[dict[str, Any]]:
    from app.jobs.sources import job

    api_key = values[0]
    _spend(provider)
    data = fetcher.keyed_json("POST", f"https://{JOOBLE_HOSTS[provider]}/api/{api_key}", secrets=(api_key,),
                              json_body={"keywords": term, "location": _PLACE.get(), "page": str(page)},
                              request_headers={"Content-Type": "application/json"})
    rows = []
    currency = "INR" if provider == "jooble_in" else "USD"
    for item in (data or {}).get("jobs") or []:
        link = str(item.get("link") or "")
        if not link.startswith("https://") or not item.get("title"):
            continue
        place = str(item.get("location") or "")
        remote = True if re.search(r"(?i)\bremote\b", place + " " + str(item.get("type") or "")) else None
        rows.append(job(provider, item.get("id") or link, item.get("title") or "", item.get("company") or "", url=link,
                        location=place, remote=remote, description=item.get("snippet") or "", posted=item.get("updated"),
                        employment_type=item.get("type") or "", tags=[str(item.get("source") or "")[:40]],
                        **salary_from_text(item.get("salary"), currency)))
    return rows


def _adzuna(provider: str, fetcher: Any, values: list[str], term: str, page: int) -> list[dict[str, Any]]:
    from app.jobs.sources import job

    app_id, app_key = values
    country, where = adzuna_country(_PLACE.get())
    query = urlencode({"app_id": app_id, "app_key": app_key, "what": term, "where": where,
                       "results_per_page": PER_PAGE, "content-type": "application/json"})
    _spend(provider)
    data = fetcher.keyed_json("GET", f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}?{query}",
                              secrets=(app_id, app_key))
    rows = []
    for item in (data or {}).get("results") or []:
        link = str(item.get("redirect_url") or "")
        if not link.startswith("https://") or not item.get("title"):
            continue
        published = str(item.get("salary_is_predicted") or "0") != "1"  # an estimate is not the employer's pay
        rows.append(job(provider, item.get("id") or link, item.get("title") or "",
                        (item.get("company") or {}).get("display_name") or "", url=link,
                        location=(item.get("location") or {}).get("display_name") or "",
                        description=item.get("description") or "", posted=item.get("created"),
                        employment_type=" ".join(str(part) for part in (item.get("contract_time"), item.get("contract_type"))
                                                 if part).replace("_", " "),
                        tags=[str((item.get("category") or {}).get("label") or "")[:40]],
                        salary_min=item.get("salary_min") if published else None,
                        salary_max=item.get("salary_max") if published else None,
                        currency=ADZUNA_CURRENCY.get(country, "") if published and item.get("salary_min") else "",
                        period="year" if published and item.get("salary_min") else ""))
    return rows


USAJOBS_PERIODS = {"PA": "year", "PH": "hour", "PM": "month", "PD": "day", "BW": "2 weeks", "PW": "week"}


def _usajobs(provider: str, fetcher: Any, values: list[str], term: str, page: int) -> list[dict[str, Any]]:
    from app.jobs.sources import job

    api_key, email = values
    query = {"Keyword": term, "ResultsPerPage": PER_PAGE, "Page": page}
    if _PLACE.get():
        query["LocationName"] = _PLACE.get()
    _spend(provider)
    data = fetcher.keyed_json("GET", "https://data.usajobs.gov/api/search?" + urlencode(query), secrets=(api_key, email),
                              request_headers={"Authorization-Key": api_key, "User-Agent": email})
    rows = []
    for item in ((data or {}).get("SearchResult") or {}).get("SearchResultItems") or []:
        detail = item.get("MatchedObjectDescriptor") or {}
        link = str(detail.get("PositionURI") or "")
        if not link.startswith("https://") or not detail.get("PositionTitle"):
            continue
        pay = (detail.get("PositionRemuneration") or [{}])[0] or {}
        summary = ((detail.get("UserArea") or {}).get("Details") or {}).get("JobSummary") or detail.get("QualificationSummary") or ""
        apply = [address for address in detail.get("ApplyURI") or [] if str(address).startswith("https://")]
        rows.append(job(provider, detail.get("PositionID") or item.get("MatchedObjectId") or link,
                        detail.get("PositionTitle") or "", detail.get("OrganizationName") or detail.get("DepartmentName") or "",
                        url=link, apply_url=apply[0] if apply else "", location=detail.get("PositionLocationDisplay") or "",
                        description=summary, posted=detail.get("PublicationStartDate"), expires=detail.get("ApplicationCloseDate"),
                        employment_type=", ".join(str(part.get("Name") or "") for part in detail.get("PositionSchedule") or []),
                        salary_min=pay.get("MinimumRange"), salary_max=pay.get("MaximumRange"),
                        currency="USD" if pay.get("MinimumRange") else "",
                        period=USAJOBS_PERIODS.get(str(pay.get("RateIntervalCode") or ""), "")))
    return rows


def test_provider(provider: str, fetcher: Any) -> str:
    """Studios → Keys → Save & test: one small search with the saved key, as the owner's own request."""
    from app.execution import execution_scope

    if not configured(provider):
        missing = [name for name in PROVIDERS[provider].keys if not key(name)]
        return "Not tested yet: add " + " and ".join(missing) + " too."
    term, place = {"jooble_in": ("driver", "India"), "usajobs": ("analyst", "")}.get(provider, ("developer", ""))
    try:
        with execution_scope(explicitly_requested=True), searching(place):
            rows = read(provider, fetcher, [term])
    except Exception as exc:
        return f"Did not work yet: {str(exc)[:200]}"
    return f"Works: {len(rows)} jobs from {PROVIDERS[provider].title} for “{term}”."
