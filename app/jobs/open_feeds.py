"""More open job feeds and more employer boards (2026-12-21).

Seven more systems employers publish their own openings on (Recruitee, Personio, Breezy HR, Pinpoint, Teamtailor,
Rippling, BambooHR) and eleven more feeds. Each address was read on 2026-12-21: its robots.txt lets HAYAT read it, it
needs no key, and it answered with current postings. The fetcher checks robots.txt again on every read, and an
employer may close its own board (one Personio customer does): that board is then left alone.

What a posting does not say stays unsaid here too: 4 Day Week gives pay in cents, Remote First Jobs gives an amount
without its currency (kept as a line of text, never ranked as pay), and a board that gives no description says so.

Most feeds suit every search. A national one, or one for a single trade, is read only when the search fits it
(``FITS``): NHS Jobs for work in the UK, Job Bank for Canada, Python.org for Python work. That keeps every search short
without asking the owner to switch sources on and off.

Not here, and why: Remotive, Landing.jobs, SmartRecruiters and ReliefWeb close their APIs to automated readers;
Germany's Arbeitsagentur and Climatebase refuse HAYAT's requests (403); Real Work From Anywhere's feed is not valid XML;
MyCareersFuture (Singapore) answers, but its terms of use could not be confirmed.
"""
from __future__ import annotations

import json
import re
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Iterable
from urllib.parse import quote, urlencode

XML = {"application/xml", "text/xml", "application/rss+xml", "application/atom+xml", "text/plain"}
JSON_FEED = {"application/json", "application/feed+json", "text/json", "text/plain"}
MB = 1024 * 1024

#: Employers' board systems read here -> how a company's public board address looks.
BOARD_HOMES = {
    "recruitee": "https://{}.recruitee.com/", "personio": "https://{}.jobs.personio.de/", "breezy": "https://{}.breezy.hr/",
    "pinpoint": "https://{}.pinpointhq.com/", "teamtailor": "https://{}.teamtailor.com/jobs",
    "rippling": "https://ats.rippling.com/{}/jobs", "bamboohr": "https://{}.bamboohr.com/careers",
}
#: Systems that give each employer a web address of its own: one closed or failing board says nothing about the others.
OWN_ADDRESS = frozenset(BOARD_HOMES) - {"rippling"}
_HOST_SUFFIXES = {".recruitee.com": "recruitee", ".jobs.personio.de": "personio", ".jobs.personio.com": "personio",
                  ".breezy.hr": "breezy", ".pinpointhq.com": "pinpoint", ".teamtailor.com": "teamtailor",
                  ".bamboohr.com": "bamboohr"}
#: Names the providers use for themselves, never an employer's board.
_NOT_AN_EMPLOYER = frozenset("www app api apps help support docs developer developers blog status go info learn mail email cdn "
                             "assets static media images login auth accounts partners marketplace marketing community "
                             "resources academy trust security legal admin demo sandbox staging".split())


# ---------------------------------------------------------------------- reading helpers
def _job(*args: Any, **kwargs: Any) -> dict[str, Any]:
    from app.jobs.sources import job
    return job(*args, **kwargs)


def _json(fetcher: Any, url: str, max_bytes: int = 16 * MB, types: set[str] | None = None) -> Any:
    return json.loads(bytes(fetcher.fetch(url, max_bytes, types or JSON_FEED).content))


def _xml(fetcher: Any, url: str, max_bytes: int = 8 * MB) -> Any:
    from app.security import xml  # refuses document types and entities
    return xml.fromstring(bytes(fetcher.fetch(url, max_bytes, XML).content))


def _fields(element: Any) -> dict[str, str]:
    """An item's own values by plain tag name ("{https://jobspresso.co}company" is "company"); the first of each wins."""
    fields: dict[str, str] = {}
    for child in element:
        if isinstance(child.tag, str):
            fields.setdefault(child.tag.rsplit("}", 1)[-1], (child.text or "").strip())
    return fields


def _items(root: Any, name: str = "item") -> list[Any]:
    return [element for element in root.iter() if isinstance(element.tag, str) and element.tag.rsplit("}", 1)[-1] == name]


def _mail_date(value: Any) -> str:
    """"Tue, 22 Dec 2026 04:09:26 +0000" -> ISO; '' when it is not such a date."""
    try:
        return parsedate_to_datetime(str(value or "")).isoformat()
    except (TypeError, ValueError, IndexError):
        return ""


def _words(value: Any) -> str:
    """"FULL_TIME", "fulltime_permanent", ["PART_TIME"] -> plain words."""
    if isinstance(value, (list, tuple)):
        return ", ".join(filter(None, (_words(item) for item in value)))
    return re.sub(r"[_\s]+", " ", str(value or "")).strip().lower()


def _name(slug: str) -> str:
    return slug.replace("-", " ").title()


def _place(*parts: Any) -> str:
    """"Stockholm, Sweden": the parts given, each once."""
    seen: dict[str, str] = {}
    for part in parts:
        text = " ".join(str(part or "").split())
        if text:
            seen.setdefault(text.casefold(), text)
    return ", ".join(seen.values())


def _remote(*texts: Any) -> bool | None:
    return True if re.search(r"(?i)\b(?:remote|anywhere|work\s+from\s+home)\b", " ".join(str(text or "") for text in texts)) else None


def _period(value: Any) -> str:
    from app.jobs.sources import _pay_period
    return _pay_period(str(value or "").replace("_", " ").strip())


def _text_pay(text: Any, currency: str = "") -> dict[str, Any]:
    from app.jobs.keyed import salary_from_text
    return salary_from_text(text, currency)


def _country(code: Any) -> str:
    """"GB" -> "United Kingdom"; a name stays a name."""
    value = str((code or {}).get("name") if isinstance(code, dict) else code or "").strip()
    if len(value) == 2:
        from app.location_privacy import country_name
        return country_name(value)
    return value


def _posting(posting: dict[str, Any]) -> dict[str, Any]:
    """Employer, place, remote, pay, dates and kind of work from a schema.org JobPosting."""
    places = posting.get("jobLocation") or []
    out: list[str] = []
    for place in places if isinstance(places, list) else [places]:
        address = (place or {}).get("address") or {}
        if isinstance(address, str):
            out.append(address)
        else:
            out.append(_place(address.get("addressLocality"), address.get("addressRegion"), _country(address.get("addressCountry"))))
    remote = str(posting.get("jobLocationType") or "").upper() == "TELECOMMUTE"
    if remote:
        allowed = posting.get("applicantLocationRequirements") or []
        out += [_country(item) for item in (allowed if isinstance(allowed, list) else [allowed])]
    pay = posting.get("baseSalary") or {}
    amount = pay.get("value") if isinstance(pay, dict) else None
    amount = amount if isinstance(amount, dict) else {"value": amount}
    currency = str(pay.get("currency") or "") if isinstance(pay, dict) else ""
    low, high = amount.get("minValue") or amount.get("value"), amount.get("maxValue") or amount.get("value")
    period = _period(amount.get("unitText"))
    if isinstance(low, str) and not re.fullmatch(r"[\d.,]+", low.strip()):  # "£25,614.00 - £26,847.00 Annually (FTE) …"
        read = _text_pay(low.split("\r")[0].split("\n")[0], currency)
        low, high, period = read.get("salary_min"), read.get("salary_max"), read.get("period") or period
    return {"company": (posting.get("hiringOrganization") or {}).get("name") or "",
            "location": "; ".join(dict.fromkeys(filter(None, out)))[:500], "remote": True if remote else None,
            "posted": posting.get("datePosted"), "expires": posting.get("validThrough"),
            "employment_type": _words(posting.get("employmentType")), "salary_min": low, "salary_max": high,
            "currency": currency if low or high else "", "period": period if low or high else ""}


# ---------------------------------------------------------------------- employers' own boards
def recruitee(fetcher: Any, company: str) -> list[dict[str, Any]]:
    rows = []
    for item in _json(fetcher, f"https://{company}.recruitee.com/api/offers/").get("offers") or []:
        pay = item.get("salary") or {}
        rows.append(_job(f"recruitee@{company}", item.get("id") or item.get("guid"), item.get("title"),
                         item.get("company_name") or _name(company), url=item.get("careers_url") or "",
                         apply_url=item.get("careers_apply_url") or "",
                         location=item.get("location") or _place(item.get("city"), item.get("country")),
                         remote=True if item.get("remote") else None,
                         description="\n".join(part for part in (item.get("description"), item.get("requirements")) if part),
                         tags=[item.get("department") or "", *(str(tag) for tag in item.get("tags") or [])],
                         posted=item.get("published_at"), expires=item.get("close_at"),
                         employment_type=_words(item.get("employment_type_code")), seniority=_words(item.get("experience_code")),
                         salary_min=pay.get("min"), salary_max=pay.get("max"), currency=pay.get("currency") or "",
                         period=_period(pay.get("period"))))
    return rows


def personio(fetcher: Any, company: str) -> list[dict[str, Any]]:
    rows = []
    for position in _items(_xml(fetcher, f"https://{company}.jobs.personio.de/xml?language=en", 16 * MB), "position"):
        item = _fields(position)
        offices = [item.get("office", "")] + [(node.text or "").strip() for node in position.findall("additionalOffices/office")]
        text = "\n\n".join("\n".join(filter(None, (part.get("name"), part.get("value"))))
                           for part in (_fields(node) for node in position.findall("jobDescriptions/jobDescription")))
        years = item.get("yearsOfExperience", "")
        if re.fullmatch(r"\d+-\d+", years):
            text += f"\n\n{years} years of experience"
        url = f"https://{company}.jobs.personio.de/job/{item.get('id')}"
        rows.append(_job(f"personio@{company}", item.get("id"), item.get("name", ""), item.get("subcompany") or _name(company),
                         url=url, apply_url=item.get("applyUrl") or url, location="; ".join(dict.fromkeys(filter(None, offices))),
                         remote=_remote(*offices), description=text, posted=item.get("createdAt"),
                         tags=[item.get("department", ""), item.get("recruitingCategory", "")],
                         employment_type=", ".join(filter(None, (item.get("schedule"), item.get("employmentType")))),
                         seniority=item.get("seniority", "")))
    return rows


def breezy(fetcher: Any, company: str) -> list[dict[str, Any]]:
    data = _json(fetcher, f"https://{company}.breezy.hr/json", 8 * MB)
    rows = []
    for item in data if isinstance(data, list) else []:
        place = item.get("location") or {}
        rows.append(_job(f"breezy@{company}", item.get("id"), item.get("name"), (item.get("company") or {}).get("name") or _name(company),
                         url=item.get("url") or "", remote=True if place.get("is_remote") else None,
                         location="; ".join(dict.fromkeys(filter(None, [str(place.get("name") or "")]
                                                                 + [str(spot.get("name") or "") for spot in item.get("locations") or []]))),
                         description=item.get("department") or "", tags=[item.get("department") or ""],
                         posted=item.get("published_date"), employment_type=_words((item.get("type") or {}).get("name")),
                         **_text_pay(item.get("salary"))))
    return rows


def pinpoint(fetcher: Any, company: str) -> list[dict[str, Any]]:
    rows = []
    for item in _json(fetcher, f"https://{company}.pinpointhq.com/postings.json").get("data") or []:
        parts = [item.get("description")]
        for key in ("key_responsibilities", "skills_knowledge_expertise", "benefits"):
            if item.get(key):
                parts += [item.get(key + "_header") or key.replace("_", " ").title(), item[key]]
        place, public = item.get("location") or {}, bool(item.get("compensation_visible"))
        rows.append(_job(f"pinpoint@{company}", item.get("id"), item.get("title"), _name(company), url=item.get("url") or "",
                         location=_place(place.get("name"), place.get("city"), place.get("province")),
                         remote=True if item.get("workplace_type") == "remote" else None,
                         description="\n".join(part for part in parts if part),
                         tags=[((item.get("job") or {}).get("department") or {}).get("name") or ""],
                         employment_type=item.get("employment_type_text") or "", expires=item.get("deadline_at"),
                         salary_min=item.get("compensation_minimum") if public else None,
                         salary_max=item.get("compensation_maximum") if public else None,
                         currency=(item.get("compensation_currency") or "") if public else "",
                         period=_period(item.get("compensation_frequency")) if public else ""))
    return rows


def teamtailor(fetcher: Any, company: str) -> list[dict[str, Any]]:
    data = _json(fetcher, f"https://{company}.teamtailor.com/jobs.json")
    rows = []
    for item in data.get("items") or []:
        found = _posting(item.get("_jobposting") or {})
        rows.append(_job(f"teamtailor@{company}", item.get("id"), item.get("title"), found.pop("company") or data.get("title") or _name(company),
                         url=item.get("url") or "", description=item.get("content_html") or "",
                         **{**found, "posted": found["posted"] or item.get("date_published")}))
    return rows


def rippling(fetcher: Any, company: str) -> list[dict[str, Any]]:
    """The list names each role once for every place it is open in: one role here, with all its places."""
    data = _json(fetcher, f"https://api.rippling.com/platform/api/ats/v1/board/{quote(company)}/jobs")
    roles: dict[str, tuple[dict[str, Any], list[str]]] = {}
    for item in data if isinstance(data, list) else []:
        places = roles.setdefault(str(item.get("uuid")), (item, []))[1]
        place = str((item.get("workLocation") or {}).get("label") or "")
        if place and place not in places:
            places.append(place)
    return [_job(f"rippling@{company}", uuid, item.get("name"), _name(company), url=item.get("url") or "",
                 location="; ".join(places), remote=_remote(*places), description=(item.get("department") or {}).get("label") or "",
                 tags=[(item.get("department") or {}).get("label") or ""])
            for uuid, (item, places) in roles.items()]


def bamboohr(fetcher: Any, company: str) -> list[dict[str, Any]]:
    rows = []
    for item in _json(fetcher, f"https://{company}.bamboohr.com/careers/list", 8 * MB).get("result") or []:
        near, wide = item.get("location") or {}, item.get("atsLocation") or {}
        remote = bool(item.get("isRemote")) or str(item.get("locationType")) == "1"
        rows.append(_job(f"bamboohr@{company}", item.get("id"), item.get("jobOpeningName"), _name(company),
                         url=f"https://{company}.bamboohr.com/careers/{item.get('id')}", remote=True if remote else None,
                         location=_place(near.get("city") or wide.get("city"), near.get("state") or wide.get("state") or wide.get("province"),
                                         wide.get("country")) or ("Remote" if remote else ""),
                         description=item.get("departmentLabel") or "", tags=[item.get("departmentLabel") or ""],
                         employment_type=item.get("employmentStatusLabel") or ""))
    return rows


def board_address(host: str, path: str) -> tuple[str, str] | None:
    """(system, company) for a public board address of these systems; provider pages and lookalikes are None."""
    host = host.casefold()
    if host == "ats.rippling.com":
        parts = [part for part in path.strip("/").split("/") if part]
        if parts and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]):  # ats.rippling.com/en-GB/acme/jobs
            parts = parts[1:]
        return ("rippling", parts[0].lower()) if parts and parts[0] not in ("api", "assets", "static") else None
    for suffix, system in _HOST_SUFFIXES.items():
        if host.endswith(suffix):
            company = host[: -len(suffix)]
            return (system, company) if company and "." not in company and company not in _NOT_AN_EMPLOYER else None
    return None


# ---------------------------------------------------------------------- feeds read in one piece
_FLAG = re.compile("[\U0001F1E6-\U0001F1FF]{2}")
_SHORT_NAMES = {"United States of America": "United States", "Viet Nam": "Vietnam", "Korea (Republic of)": "South Korea",
                "United Kingdom of Great Britain and Northern Ireland": "United Kingdom"}


def _flagged_countries(text: str) -> str:
    """"(flag) Singapore, and (flag) United States of America" -> "Singapore, United States": each name follows its flag."""
    names = []
    for part in _FLAG.split(text) if _FLAG.search(text) else [text]:
        name = re.sub(r"(?:,?\s+and|,)?\s*$", "", part).strip()
        names.append(re.sub(r"\s*\([^)]*\)$", "", _SHORT_NAMES.get(name, name)))
    return ", ".join(filter(None, names))


def weworkremotely(fetcher: Any, terms: list[str]) -> list[dict[str, Any]]:
    rows = []
    for element in _items(_xml(fetcher, "https://weworkremotely.com/remote-jobs.rss")):
        item = _fields(element)
        company, colon, role = item.get("title", "").partition(": ")
        link = item.get("guid") if item.get("guid", "").startswith("https://weworkremotely.com/") else item.get("link", "")
        rows.append(_job("weworkremotely", link, role if colon else company, company if colon else "", url=link,
                         location=_flagged_countries(item.get("country", "")) or item.get("region", ""), remote=True,
                         description=item.get("description", ""),
                         tags=[item.get("category", ""), *re.split(r",\s*(?:and\s+)?|\s+and\s+", item.get("skills", ""))],
                         posted=_mail_date(item.get("pubDate")), expires=_mail_date(item.get("expires_at")),
                         employment_type=item.get("type", "")))
    return rows


def authenticjobs(fetcher: Any, terms: list[str]) -> list[dict[str, Any]]:
    rows = []
    for element in _items(_xml(fetcher, "https://authenticjobs.com/job-feed.xml")):
        item = _fields(element)
        role, _at, company = item.get("title", "").rpartition(" at ")
        rows.append(_job("authenticjobs", item.get("guid") or item.get("link"), role or company, company if role else "",
                         url=item.get("link", ""), description=item.get("description", ""), posted=_mail_date(item.get("pubDate")),
                         remote=_remote(item.get("title"))))
    return rows


def jobspresso(fetcher: Any, terms: list[str]) -> list[dict[str, Any]]:
    rows = []
    for element in _items(_xml(fetcher, "https://jobspresso.co/feed/job_feed/")):
        item = _fields(element)
        rows.append(_job("jobspresso", item.get("guid") or item.get("link"), item.get("title", ""), item.get("company", ""),
                         url=item.get("link", ""), location=item.get("location") or "Remote", remote=True,
                         description=item.get("encoded") or item.get("description", ""), tags=[item.get("job_type", "")],
                         employment_type=item.get("job_category", ""), posted=_mail_date(item.get("pubDate"))))
    return rows


_COMPANY_END = re.compile(r"(?i)^(?:inc|llc|ltd|limited|gmbh|corp|co|s\.?a|s\.?r\.?l|b\.?v|ag|plc|pty|oy|ab|as)\.?$")


def pythonorg(fetcher: Any, terms: list[str]) -> list[dict[str, Any]]:
    """Titles read "Role, Company"; the description starts with the place on a line of its own."""
    rows = []
    for element in _items(_xml(fetcher, "https://www.python.org/jobs/feed/rss/")):
        item = _fields(element)
        parts = [part.strip() for part in item.get("title", "").split(",")]
        cut = 2 if len(parts) > 2 and _COMPANY_END.match(parts[-1]) else 1
        place, _line, text = item.get("description", "").partition("\n")
        rows.append(_job("pythonorg", item.get("guid") or item.get("link"), ", ".join(parts[:-cut]) if len(parts) > cut else item.get("title", ""),
                         ", ".join(parts[-cut:]) if len(parts) > cut else "", url=item.get("link", ""), description=text or place,
                         location=place if text and len(place) < 160 else "", remote=_remote(item.get("title"), place), tags=["Python"]))
    return rows


def cryptojobslist(fetcher: Any, terms: list[str]) -> list[dict[str, Any]]:
    rows = []
    for element in _items(_xml(fetcher, "https://api.cryptojobslist.com/jobs.rss")):
        item = _fields(element)
        place = _place(*item.get("location", "").split(","))
        rows.append(_job("cryptojobslist", item.get("guid") or item.get("link"), item.get("title", ""), item.get("creator", ""),
                         url=item.get("link", ""), location=place, remote=_remote(place), description=item.get("description", ""),
                         posted=_mail_date(item.get("pubDate")), tags=["Web3", "Crypto"]))
    return rows


#: DevITjobs' national sites: what each covers, its address and the currency its yearly pay is in.
DEVIT_SITES = {
    "US": ("https://devitjobs.com", "USD"), "Canada": ("https://devitjobs.com", "CAD"), "UK": ("https://devitjobs.uk", "GBP"),
    "Germany": ("https://germantechjobs.de", "EUR"), "Netherlands": ("https://devitjobs.nl", "EUR"),
    "France": ("https://devitjobs.fr", "EUR"), "Switzerland": ("https://swissdevjobs.ch", "CHF"), "Romania": ("https://devjob.ro", "EUR"),
}


def devitjobs(fetcher: Any, terms: list[str]) -> list[dict[str, Any]]:
    """IT jobs from the national site of the place searched; with no place, the North American site and the UK's."""
    from app.jobs.keyed import places_asked
    from app.jobs.places import country_for

    countries = {country_for(place) for place in places_asked()} - {""}
    sites = [name for name in DEVIT_SITES if name in countries] if countries else ["US", "UK"]
    rows = []
    for name in sites:
        site, currency = DEVIT_SITES[name]
        for item in _json(fetcher, site + "/api/jobsLight", 24 * MB):
            if item.get("isPaused") or item.get("deactivatedOn") or not item.get("jobUrl"):
                continue
            canadian = item.get("stateCategory") == "Canada"
            tools = [str(tool) for tool in item.get("technologies") or []]
            facts = ["Technologies: " + ", ".join(tools) + "." if tools else "",
                     f"Level: {item['expLevel']}." if item.get("expLevel") else "",
                     f"Working language: {item['language']}." if item.get("language") else "",
                     {"Yes": "Visa sponsorship is offered.", "No": "No visa sponsorship."}.get(str(item.get("hasVisaSponsorship")), "")]
            rows.append(_job("devitjobs", item.get("_id") or item["jobUrl"], item.get("name"), item.get("company") or "",
                             url=f"{site}/jobs/{quote(item['jobUrl'])}", apply_url=item.get("redirectJobUrl") or "",
                             location=_place(item.get("actualCity"), "Canada" if canadian else {"US": "United States", "Canada": "Canada",
                                                                                               "UK": "United Kingdom"}.get(name, name)),
                             remote=True if item.get("workplace") == "remote" else None, description="\n".join(filter(None, facts)),
                             tags=[item.get("techCategory") or "", *tools], posted=item.get("activeFrom"),
                             employment_type=item.get("jobType") or "",
                             seniority={"Regular": "mid"}.get(str(item.get("expLevel")), str(item.get("expLevel") or "").lower()),
                             salary_min=item.get("annualSalaryFrom"), salary_max=item.get("annualSalaryTo"),
                             currency=("CAD" if canadian else currency) if item.get("annualSalaryFrom") else "", period="year"))
    return rows


# ---------------------------------------------------------------------- feeds read page by page: (rows, more pages)
Page = tuple[list[dict[str, Any]], bool]


def remotefirstjobs_page(fetcher: Any, term: str, page: int) -> Page:
    query = {"page": page - 1, **({"query": term} if term else {})}
    items = _json(fetcher, "https://remotefirstjobs.com/api/search-jobs?" + urlencode(query)).get("jobs") or []
    rows = []
    for item in items:
        low, high = int(item.get("salary_min") or 0), int(item.get("salary_max") or 0)
        pay = f"\n\nPay on the listing: {low:,} to {high or low:,} (the feed does not name the currency)." if low or high else ""
        rows.append(_job("remotefirstjobs", item.get("id"), item.get("title"), item.get("company_name") or "", url=item.get("url") or "",
                         location=", ".join(str(place) for place in item.get("locations") or []) or "Remote", remote=True,
                         description=(item.get("description") or "") + pay, tags=[_words(item.get("category"))],
                         seniority=_words(item.get("seniority")), posted=item.get("published_at")))
    return rows, len(items) >= 100 and page < 5


_FULL_NAMES = {"US": "United States", "UK": "United Kingdom", "UAE": "United Arab Emirates"}


def fourdayweek_page(fetcher: Any, term: str, page: int) -> Page:
    from app.jobs.keyed import places_asked
    from app.jobs.places import country_for

    countries = {country_for(place) for place in places_asked()}  # its search takes one country
    country = next(iter(countries)) if len(countries) == 1 else ""
    query = {"limit": 100, "page": page, **({"q": term} if term else {}), **({"country": _FULL_NAMES.get(country, country)} if country else {})}
    data = _json(fetcher, "https://4dayweek.io/api/v2/jobs?" + urlencode(query))
    rows = []
    for item in data.get("data") or []:
        low, high = item.get("salary_min"), item.get("salary_max")
        places = [_place(spot.get("city"), spot.get("state"), spot.get("country")) for spot in item.get("locations") or []]
        named = [str(entry.get("name") or "") for key in ("skills", "stack", "tools") for entry in item.get(key) or []]
        week = {"4_day_week": "Four-day week.", "9_day_fortnight": "Nine-day fortnight."}.get(str(item.get("schedule_type")), "")
        rows.append(_job("fourdayweek", item.get("id") or item.get("slug"), item.get("title"), (item.get("company") or {}).get("name") or "",
                         url=item.get("url") or "", location="; ".join(dict.fromkeys(filter(None, places))) or "Remote",
                         remote=True if item.get("work_arrangement") == "remote" else None,
                         description="\n".join(filter(None, (week, item.get("description")))), tags=[_words(item.get("category")), *named],
                         posted=item.get("posted_at"), expires=item.get("expires_at"), employment_type=_words(item.get("contract_type")),
                         seniority=_words(item.get("level")), salary_min=low / 100 if low else None, salary_max=high / 100 if high else None,
                         currency=(item.get("salary_currency") or "") if low or high else "", period=item.get("salary_period") or ""))
    return rows, bool(data.get("has_more"))


def nhsjobs_page(fetcher: Any, term: str, page: int) -> Page:
    from app.jobs.keyed import search_place
    from app.jobs.places import country_of

    place = search_place("UK").split(",")[0].strip()
    query = {"limit": 100, "page": page, **({"keyword": term} if term else {})}
    if place and not country_of(place) and place.casefold() not in {"england", "wales", "scotland", "northern ireland"}:
        query.update(location=place, distance=20)  # a town: its area; the whole country needs no place
    root = _xml(fetcher, "https://www.jobs.nhs.uk/api/v1/search_xml?" + urlencode(query))
    rows = []
    for element in _items(root, "vacancyDetails"):
        item = _fields(element)
        spots = [(node.text or "").strip() for node in _items(element, "location")]
        pay = _text_pay(item.get("salary"), "GBP")
        if pay.get("salary_min") and not pay.get("period"):  # NHS pay bands are yearly amounts; a small one says no more
            pay = {**pay, "period": "year"} if pay["salary_min"] >= 5000 else {}
        rows.append(_job("nhsjobs", item.get("reference") or item.get("id"), item.get("title", ""), item.get("employer", ""),
                         url=item.get("url", ""), location="; ".join(filter(None, spots)) + ", United Kingdom" if any(spots) else "United Kingdom",
                         description="\n\n".join(filter(None, (item.get("description"), item.get("salary") and f"Pay: {item['salary']}"))),
                         posted=item.get("postDate"), expires=item.get("closeDate"),
                         employment_type=item.get("type", ""), **pay))
    return rows, page < int(root.findtext("totalPages") or 1)


def teachingvacancies_page(fetcher: Any, term: str, page: int) -> Page:
    data = _json(fetcher, f"https://teaching-vacancies.service.gov.uk/api/v1/jobs.json?page={page}")
    rows = []
    for item in data.get("data") or []:
        rows.append(_job("teachingvacancies", str(item.get("url") or "").rsplit("/", 1)[-1], item.get("title"), url=item.get("url") or "",
                         description=item.get("description") or "", tags=[_words(item.get("occupationalCategory"))], **_posting(item)))
    return rows, bool((data.get("links") or {}).get("next"))


def jobbank_page(fetcher: Any, term: str, page: int) -> Page:
    """Canada's Job Bank: an Atom feed of the newest postings for the words; each summary holds place, employer and pay.

    The feed ignores a town but takes a province ("Toronto, ON" -> ``fprov=ON``); the towns are compared afterwards.
    """
    from app.jobs.keyed import search_place
    from app.jobs.places import province_code

    province = province_code(search_place("Canada"))
    query = {"sort": "D", **({"searchstring": term} if term else {}), **({"fprov": province} if province else {})}
    rows = []
    for element in _items(_xml(fetcher, "https://www.jobbank.gc.ca/jobsearch/feed/jobSearchRSSfeed?" + urlencode(query)), "entry"):
        item = _fields(element)
        link = next((node.get("href") for node in element if str(node.tag).endswith("}link")), "") or ""
        facts = dict(re.findall(r"<strong>([^:<]+):</strong>\s*([^<]*)", item.get("summary", "")))
        place = re.sub(r"\s*\(([A-Z]{2})\)", r", \1", facts.get("Location", "")).strip()
        rows.append(_job("jobbank_ca", facts.get("Job number") or link, item.get("title", ""), facts.get("Employer", "").strip(), url=link,
                         location=_place(*place.split(","), "Canada"), description="", posted=item.get("updated"),
                         **_text_pay(facts.get("Salary"), "CAD") | ({"currency": "CAD"} if facts.get("Salary") else {})))
    return rows, False


def _first_pages(paged: Callable[[Any, str, int], Page], by_term: bool) -> Callable[[Any, list[str]], list[dict[str, Any]]]:
    def read(fetcher: Any, terms: list[str]) -> list[dict[str, Any]]:
        found: dict[str, dict[str, Any]] = {}
        for term in (terms[:3] or [""]) if by_term else [""]:
            for row in paged(fetcher, term, 1)[0]:
                found[row["key"]] = row
        return list(found.values())
    return read


# ---------------------------------------------------------------------- what each source is for
_IT = (r"software|developer|programmer|coder|dev\s?(?:sec)?ops|sre|site\s+reliability|q\.?a|(?:software|automation|manual)\s+test(?:er|ing)?|"
       r"data\s+(?:scien\w+|engineer\w*|analyst|architect|warehouse)|machine\s+learning|deep\s+learning|ml\s?ops|(?:ai|ml)(?:\s+engineer)?|"
       r"cloud|cyber\s?security|(?:information|network|application|it)\s+security|penetration\s+tester|network\s+(?:engineer|administrator)|"
       r"systems?\s+(?:engineer|administrator|analyst)|sys\s?admin|it\s+(?:support|manager|specialist|technician|consultant|jobs?)|help\s?desk|"
       r"front[\s-]?end|back[\s-]?end|full[\s-]?stack|web\s+(?:designer|engineer|dev)|android|ios|python|java|javascript|typescript|react|angular|"
       r"vue|node(?:\.?js)?|php|ruby|rails|golang|rust|kotlin|scala|c\+\+|c#|\.net|sql|embedded|firmware|(?:solutions?|software|cloud)\s+architect|"
       r"scrum\s+master|product\s+owner|ux|ui|business\s+analyst|sap|salesforce")
_SCHOOL = (r"teach(?:er|ing)?|tutor|lecturer|head\s?teacher|principal|school|classroom|education(?:al)?|learning\s+support|senco|"
           r"teaching\s+assistant|early\s+years|nursery|exams?\s+officer|caretaker")
_CRYPTO = r"crypto(?:currency)?|web\s?3|blockchain|solidity|defi|nft|smart\s+contracts?|ethereum|bitcoin|dao|token(?:omics)?"

#: When a source is read on its own: where the search looks, and what for. A source not named here suits every search.
FITS: dict[str, dict[str, Any]] = {
    "devitjobs": {"countries": tuple(DEVIT_SITES), "or_nowhere": True, "words": _IT,
                  "when": "IT searches in North America, the UK, Germany, the Netherlands, France, Switzerland or Romania"},
    "nhsjobs": {"countries": ("UK",), "when": "searches in the UK"},
    "teachingvacancies": {"countries": ("UK",), "words": _SCHOOL, "when": "school jobs in England"},
    "jobbank_ca": {"countries": ("Canada",), "when": "searches in Canada"},
    "jobtech": {"countries": ("Sweden",), "when": "searches in Sweden"},
    "pythonorg": {"words": r"python|django|flask|fastapi", "when": "Python searches"},
    "cryptojobslist": {"words": _CRYPTO, "when": "Web3 and crypto searches"},
}


def fits(name: str, terms: Iterable[str], places: Iterable[str] = ()) -> bool:
    """Whether a search for these words in these places is one this source is for."""
    from app.jobs.places import country_for, split_places

    rule = FITS.get(name)
    if rule is None:
        return False
    if words := rule.get("words"):
        if not any(re.search(rf"(?i)(?<![\w.])(?:{words})(?![\w+#])", term) for term in terms):
            return False
    if countries := rule.get("countries"):
        named = [place for text in places for place in split_places(text)
                 if place.casefold() not in {"remote", "worldwide", "anywhere", "global", "world", "whole world", "all locations"}]
        if not named:
            return bool(rule.get("or_nowhere"))
        return any(country_for(place) in countries for place in named)
    return True


def fitting(terms: Iterable[str], places: Iterable[str] = ()) -> list[str]:
    """The national and single-trade sources worth asking for this search."""
    terms, places = list(terms), list(places)
    return [name for name in FITS if fits(name, terms, places)]


def _feed(name: str, site: str, about: str, reader: Any = None, pages: Any = None, by_term: bool = False) -> dict[str, Any]:
    entry = {"name": name, "site": site, "about": about, "reader": reader or _first_pages(pages, by_term)}
    return {**entry, "pages": pages, "by_term": by_term} if pages else entry


OPEN_FEEDS: dict[str, dict[str, Any]] = {
    "weworkremotely": _feed("We Work Remotely", "https://weworkremotely.com", "the newest 100 remote jobs, every field", weworkremotely),
    "remotefirstjobs": _feed("Remote First Jobs", "https://remotefirstjobs.com", "remote jobs with full descriptions, searched by your terms",
                             pages=remotefirstjobs_page, by_term=True),
    "fourdayweek": _feed("4 Day Week", "https://4dayweek.io", "employers with shorter weeks or strong leave, worldwide, searched by your terms",
                         pages=fourdayweek_page, by_term=True),
    "authenticjobs": _feed("Authentic Jobs", "https://authenticjobs.com", "design, creative and web roles, mostly in the US", authenticjobs),
    "jobspresso": _feed("Jobspresso", "https://jobspresso.co", "a few hand-picked remote jobs", jobspresso),
    "devitjobs": _feed("DevITjobs", "https://devitjobs.com", "IT jobs with published pay: North America, UK, Germany, Netherlands, France, "
                       "Switzerland, Romania", devitjobs),
    "nhsjobs": _feed("NHS Jobs", "https://www.jobs.nhs.uk", "the health service in England and Wales: clinical, office and IT jobs", pages=nhsjobs_page, by_term=True),
    "teachingvacancies": _feed("Teaching Vacancies", "https://teaching-vacancies.service.gov.uk", "schools in England, the government's own service",
                               pages=teachingvacancies_page),
    "jobbank_ca": _feed("Job Bank Canada", "https://www.jobbank.gc.ca", "Canada's official job board, newest postings for your terms",
                        pages=jobbank_page, by_term=True),
    "pythonorg": _feed("Python.org jobs", "https://www.python.org/jobs/", "Python jobs worldwide, checked by volunteers", pythonorg),
    "cryptojobslist": _feed("Crypto Jobs List", "https://cryptojobslist.com", "Web3 and crypto companies", cryptojobslist),
}
_BOARD_READERS = {"recruitee": ("Recruitee", "https://recruitee.com", recruitee), "personio": ("Personio", "https://www.personio.com", personio),
                  "breezy": ("Breezy HR", "https://breezy.hr", breezy), "pinpoint": ("Pinpoint", "https://www.pinpointhq.com", pinpoint),
                  "teamtailor": ("Teamtailor", "https://www.teamtailor.com", teamtailor),
                  "rippling": ("Rippling", "https://www.rippling.com", rippling), "bamboohr": ("BambooHR", "https://www.bamboohr.com", bamboohr)}
OPEN_BOARDS: dict[str, dict[str, Any]] = {
    key: {"name": name, "site": site, "board": reader, "about": "a company's own careers board"}
    for key, (name, site, reader) in _BOARD_READERS.items()}
