"""Job APIs the owner holds free keys for: Jooble (the United States, India), Adzuna and USAJOBS (2026-12-19);
Findwork, Reed, JSearch, Google Jobs through SerpApi, and CareerOneStop (2026-12-21).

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
open and never reads them. Read on 2026-12-21: findwork.dev leaves its API open, so it also feeds the automatic rounds;
Reed, RapidAPI and SerpApi close theirs to automated readers, so HAYAT asks them only for searches the owner makes, as
for Adzuna; api.careeronestop.org publishes no robots.txt. The five added that day follow each provider's
documentation and are tested with answers in that shape; none could be tried live here, because that needs the owner's
own key: "Save & test" in Studios → Keys does it.

Adzuna's estimated salaries ("salary_is_predicted") are left out: only pay an employer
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
    "findwork": Provider("findwork", "Findwork (tech jobs)", ("HAYAT_KEY_FINDWORK",), True, "https://findwork.dev",
                         "https://findwork.dev/developers/"),
    "reed": Provider("reed", "Reed (United Kingdom)", ("HAYAT_KEY_REED",), False, "https://www.reed.co.uk",
                     "https://www.reed.co.uk/developers/jobseeker"),
    "jsearch": Provider("jsearch", "JSearch (Google for Jobs)", ("HAYAT_KEY_JSEARCH",), False, "https://www.openwebninja.com",
                        "https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch"),
    "google_jobs": Provider("google_jobs", "Google Jobs (SerpApi)", ("HAYAT_KEY_SERPAPI",), False, "https://serpapi.com",
                            "https://serpapi.com/users/sign_up"),
    "careeronestop": Provider("careeronestop", "CareerOneStop (US Department of Labor)",
                              ("HAYAT_KEY_CAREERONESTOP_ID", "HAYAT_KEY_CAREERONESTOP_TOKEN"), True, "https://www.careeronestop.org",
                              "https://www.careeronestop.org/Developers/WebAPI/registration.aspx"),
}
JOOBLE_HOSTS = {"jooble": "jooble.org", "jooble_in": "in.jooble.org"}
#: Sources that republish other sites' postings: a copy of a posting another source gave is not stored twice.
AGGREGATORS = frozenset({"jooble", "jooble_in", "adzuna", "findwork", "jsearch", "google_jobs", "careeronestop",
                         "remotefirstjobs", "fourdayweek", "authenticjobs", "jobspresso", "devitjobs"})
#: HAYAT's own ceiling of requests a day per API, kept well inside each free plan.
DAILY_LIMIT = {"jooble": 300, "jooble_in": 300, "adzuna": 150, "usajobs": 500, "findwork": 200, "reed": 300,
               "jsearch": 6, "google_jobs": 8, "careeronestop": 300}  # JSearch: 200 a month free; SerpApi: 250 a month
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
    **dict.fromkeys(("london", "manchester", "birmingham", "edinburgh", "glasgow", "leeds", "bristol", "liverpool",
                     "sheffield", "nottingham", "leicester", "cardiff", "belfast", "southampton", "coventry", "oxford",
                     "aberdeen", "brighton", "newcastle upon tyne"), "gb"),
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
_KIND: ContextVar[str] = ContextVar("hayat_jobs_kind", default="")
_used: dict[tuple[str, str], int] = {}
_used_lock = threading.Lock()


class DailyLimitReached(RuntimeError):
    pass


@contextmanager
def searching(location: str = "", depth: str = "normal", kind: str = "") -> Iterator[None]:
    """The place, depth and kind of work of the job search in progress, for the APIs that search by them."""
    place, deep, work = _PLACE.set(str(location or "").strip()), _DEPTH.set(depth if depth in PAGES else "normal"), _KIND.set(kind)
    try:
        yield
    finally:
        _KIND.reset(work)
        _DEPTH.reset(deep)
        _PLACE.reset(place)


def kind_asked() -> str:
    """The kind of work of the job search in progress (app/jobs/kinds.py); "" for any."""
    return _KIND.get()


def places_asked() -> list[str]:
    """The places of the job search in progress; none when it names none."""
    from app.jobs.places import split_places

    return split_places(_PLACE.get())


def search_place(*countries: str) -> str:
    """The place of the job search in progress, for the sources that search by place; "" when it names none.

    A search can name several ("Leeds; Toronto"). A national source names its countries and gets the place that lies
    there; the others get the first one.
    """
    from app.jobs.places import country_for

    places = places_asked()
    return next((place for place in places if countries and country_for(place) in countries), places[0] if places else "")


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
                                              ("year", "year"), ("annu", "year")) if word in words), "")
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
    reader = {"jooble": _jooble, "jooble_in": _jooble, "adzuna": _adzuna, "usajobs": _usajobs, "findwork": _findwork,
              "reed": _reed, "jsearch": _jsearch, "google_jobs": _google_jobs, "careeronestop": _careeronestop}[provider]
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
                              json_body={"keywords": term, "location": search_place(), "page": str(page)},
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
    country, where = adzuna_country(search_place())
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
    if place := search_place("US"):
        query["LocationName"] = place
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


def _elsewhere(*countries: str) -> bool:
    """The search names a place outside a national API's country: asking it would spend a request on nothing."""
    from app.jobs.places import country_for

    places = places_asked()
    return bool(places) and not any((country_for(place) or countries[0]) in countries for place in places)


def _findwork(provider: str, fetcher: Any, values: list[str], term: str, page: int) -> list[dict[str, Any]]:
    from app.jobs.sources import job

    query = {"search": term, "sort_by": "relevance", "page": page, **({"location": search_place()} if search_place() else {})}
    _spend(provider)
    data = fetcher.keyed_json("GET", "https://findwork.dev/api/jobs/?" + urlencode(query), secrets=(values[0],),
                              request_headers={"Authorization": f"Token {values[0]}"})
    rows = []
    for item in (data or {}).get("results") or []:
        link = str(item.get("url") or "")
        if not link.startswith("https://") or not item.get("role"):
            continue
        rows.append(job(provider, item.get("id") or link, item["role"], item.get("company_name") or "", url=link,
                        location=item.get("location") or ("Remote" if item.get("remote") else ""),
                        remote=True if item.get("remote") else None, description=item.get("text") or "",
                        posted=item.get("date_posted"), employment_type=item.get("employment_type") or "",
                        tags=[str(word) for word in item.get("keywords") or []]))
    return rows


def _reed(provider: str, fetcher: Any, values: list[str], term: str, page: int) -> list[dict[str, Any]]:
    """Reed's own API: the key is the user name of HTTP Basic sign-in, with an empty password."""
    import base64

    from app.jobs.places import country_of
    from app.jobs.sources import job

    if _elsewhere("UK"):
        return []
    place = search_place("UK")
    sign_in = base64.b64encode(f"{values[0]}:".encode()).decode()
    query = {"keywords": term, "resultsToTake": 100, "resultsToSkip": (page - 1) * 100,
             **({"locationName": place.split(",")[0], "distanceFromLocation": 15} if place and not country_of(place) else {})}
    _spend(provider)
    data = fetcher.keyed_json("GET", "https://www.reed.co.uk/api/1.0/search?" + urlencode(query), secrets=(values[0], sign_in),
                              request_headers={"Authorization": f"Basic {sign_in}"})

    def day(value: Any) -> str:  # "21/12/2026"
        found = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(value or "").strip())
        return f"{found[3]}-{int(found[2]):02}-{int(found[1]):02}" if found else ""

    rows = []
    for item in (data or {}).get("results") or []:
        link = str(item.get("jobUrl") or "")
        if not link.startswith("https://") or not item.get("jobTitle"):
            continue
        low, high = item.get("minimumSalary"), item.get("maximumSalary")
        yearly = bool(low and float(low) >= 5000)  # the search answer does not say per what; a small amount stays text
        small = f"\n\nPay on the listing: £{low} to £{high or low} (Reed's search does not say per hour or per day)." if low and not yearly else ""
        rows.append(job(provider, item.get("jobId") or link, item["jobTitle"], item.get("employerName") or "", url=link,
                        location=_uk(item.get("locationName")), description=str(item.get("jobDescription") or "") + small,
                        posted=day(item.get("date")), expires=day(item.get("expirationDate")),
                        salary_min=low if yearly else None, salary_max=high if yearly else None,
                        currency=(item.get("currency") or "GBP") if yearly else "", period="year" if yearly else ""))
    return rows


def _uk(place: Any) -> str:
    text = str(place or "").strip()
    return f"{text}, United Kingdom" if text and "united kingdom" not in text.casefold() else text or "United Kingdom"


def _jsearch(provider: str, fetcher: Any, values: list[str], term: str, page: int) -> list[dict[str, Any]]:
    """JSearch reads Google for Jobs, which gathers LinkedIn, Indeed and employers' own pages; each job names its publisher."""
    from app.jobs.places import country_code
    from app.jobs.sources import job

    place = search_place()
    country = country_code(place) or "us"
    query = {"query": f"{term} in {place}" if place else term, "page": page, "num_pages": 1, "country": country, "date_posted": "month"}
    _spend(provider)
    data = fetcher.keyed_json("GET", "https://jsearch.p.rapidapi.com/search?" + urlencode(query), secrets=(values[0],),
                              request_headers={"X-RapidAPI-Key": values[0], "X-RapidAPI-Host": "jsearch.p.rapidapi.com"})
    rows = []
    for item in (data or {}).get("data") or []:
        link = str(item.get("job_apply_link") or "")
        if not link.startswith("https://") or not item.get("job_title"):
            continue
        where = item.get("job_location") or ", ".join(str(item[part]) for part in ("job_city", "job_state", "job_country") if item.get(part))
        currency = item.get("job_salary_currency") or ADZUNA_CURRENCY.get(country, "")
        period = str(item.get("job_salary_period") or "").casefold()
        paid = item.get("job_min_salary") and period
        rows.append(job(provider, item.get("job_id") or link, item["job_title"], item.get("employer_name") or "", url=link,
                        location=where or "", remote=True if item.get("job_is_remote") else None, description=item.get("job_description") or "",
                        posted=item.get("job_posted_at_datetime_utc"), employment_type=str(item.get("job_employment_type") or "").lower(),
                        tags=[f"via {item['job_publisher']}"] if item.get("job_publisher") else [],
                        salary_min=item.get("job_min_salary") if paid else None, salary_max=item.get("job_max_salary") if paid else None,
                        currency=currency if paid else "", period=period if paid else ""))
    return rows


def _google_jobs(provider: str, fetcher: Any, values: list[str], term: str, page: int) -> list[dict[str, Any]]:
    """Google's own job search, read through SerpApi (a free plan of 250 searches a month): one page a term."""
    from app.jobs.places import country_code
    from app.jobs.sources import job

    if page > 1:  # the next page needs a token from this one, and every page is one of the month's searches
        return []
    place = search_place()
    code = country_code(place).replace("gb", "uk")  # Google's own code for the United Kingdom
    query = {"engine": "google_jobs", "q": f"{term} in {place}" if place else term, "hl": "en", **({"gl": code} if code else {}),
             "api_key": values[0]}
    _spend(provider)
    data = fetcher.keyed_json("GET", "https://serpapi.com/search?" + urlencode(query), secrets=(values[0],))
    rows = []
    for item in (data or {}).get("jobs_results") or []:
        found = item.get("detected_extensions") or {}
        applies = [str(choice.get("link") or "") for choice in item.get("apply_options") or []]
        link = next((address for address in [*applies, str(item.get("share_link") or "")] if address.startswith("https://")), "")
        if not link or not item.get("title"):
            continue
        pay = salary_from_text(found.get("salary"), "")
        if not (pay.get("currency") and pay.get("period")):
            pay = {}
        rows.append(job(provider, item.get("job_id") or link, item["title"], item.get("company_name") or "", url=link,
                        location=item.get("location") or "", remote=True if found.get("work_from_home") else None,
                        description=item.get("description") or "", posted=_days_ago(found.get("posted_at")),
                        employment_type=found.get("schedule_type") or "", tags=[f"via {item['via']}"] if item.get("via") else [], **pay))
    return rows


def _days_ago(text: Any) -> str:
    """"3 days ago" -> that day; '' when it says nothing HAYAT can read."""
    from datetime import timedelta

    found = re.match(r"(?i)\s*(\d+)\+?\s+(minute|hour|day|week|month)s?\s+ago", str(text or ""))
    if not found:
        return ""
    days = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30}[found[2].casefold()] * int(found[1])
    return (datetime.now(UTC) - timedelta(days=days)).date().isoformat()


def _careeronestop(provider: str, fetcher: Any, values: list[str], term: str, page: int) -> list[dict[str, Any]]:
    """The US Department of Labor's job search (National Labor Exchange): state job banks and employers' own postings."""
    from urllib.parse import quote

    from app.jobs.sources import job

    if _elsewhere("US"):
        return []
    user, token = values
    place = search_place("US").split(", United States")[0].strip()
    where = place if place and place.casefold() not in {"us", "usa", "united states", "remote"} else "US"
    path = "/".join(quote(str(part), safe="") for part in (user, term, where, 25, 0, 0, (page - 1) * PER_PAGE, PER_PAGE, 30))
    _spend(provider)
    data = fetcher.keyed_json("GET", f"https://api.careeronestop.org/v2/jobsearch/{path}?enableJobDescriptionSnippet=true",
                              secrets=(token, user), request_headers={"Authorization": f"Bearer {token}"})

    def day(value: Any) -> str:  # "12/20/2026 12:00:00 AM", or an ISO date
        found = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(value or "").strip())
        return f"{found[3]}-{int(found[1]):02}-{int(found[2]):02}" if found else str(value or "")

    rows = []
    for item in (data or {}).get("Jobs") or []:
        link = str(item.get("URL") or "")
        if not link.startswith("https://") or not item.get("JobTitle"):
            continue
        place = str(item.get("Location") or "")
        rows.append(job(provider, item.get("JvId") or link, item["JobTitle"], item.get("Company") or "", url=link, location=place,
                        remote=True if re.search(r"(?i)\bremote\b", place) else None, description=item.get("DescriptionSnippet") or "",
                        posted=day(item.get("AcquisitionDate") or item.get("AccquisitionDate"))))
    return rows


def test_provider(provider: str, fetcher: Any) -> str:
    """Studios → Keys → Save & test: one small search with the saved key, as the owner's own request."""
    from app.execution import execution_scope

    if not configured(provider):
        missing = [name for name in PROVIDERS[provider].keys if not key(name)]
        return "Not tested yet: add " + " and ".join(missing) + " too."
    term, place = {"jooble_in": ("driver", "India"), "usajobs": ("analyst", ""), "reed": ("developer", "London"),
                   "jsearch": ("developer", "Chicago")}.get(provider, ("developer", ""))
    try:
        with execution_scope(explicitly_requested=True), searching(place):
            rows = read(provider, fetcher, [term])
    except Exception as exc:
        return f"Did not work yet: {str(exc)[:200]}"
    return f"Works: {len(rows)} jobs from {PROVIDERS[provider].title} for “{term}”."
