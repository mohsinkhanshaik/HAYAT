"""Free developer keys the owner can add: which exist, what each unlocks, and safe local storage.

HAYAT cannot register these accounts: each is the owner's own sign-up with the provider
(a free form and an email). Once a key is pasted into Studios → Keys it is written to the
project's .env (local, git-ignored), applied at once, and tested for real. Keys are never
shown again in full, sent anywhere else, or put in chat or tool results.
"""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import Any

from app.config import PROJECT_ROOT

ENV_PATH = PROJECT_ROOT / ".env"
_NAME = re.compile(r"HAYAT_KEY_[A-Z0-9_]{2,40}")
_lock = threading.Lock()


def catalog() -> list[dict[str, Any]]:
    """Every key HAYAT knows how to use, with where to get it and what it unlocks."""
    from app.intelligence.feeds import KEYED_511
    keys = [{"name": "HAYAT_KEY_FINNHUB", "title": "Finnhub · exact stock prices", "group": "Markets",
             "unlocks": "The exchange's own price beside each tokenized stock in the Trade Center and chat.",
             "signup": "https://finnhub.io/register", "test": "finnhub"},
            {"name": "HAYAT_KEY_QLDTRAFFIC", "title": "Queensland · traffic cameras", "group": "Cameras",
             "unlocks": "Published Queensland road camera locations and snapshots.",
             "signup": "https://www.data.qld.gov.au/dataset/131940-traffic-and-travel-information-geojson-api",
             "test": "feed:cameras_queensland"},
            {"name": "HAYAT_KEY_WSDOT", "title": "WSDOT · Washington highway cameras (access code)", "group": "Cameras",
             "unlocks": "Washington State's HighwayCameras API, alongside the keyless WSDOT map catalog.",
             "signup": "https://wsdot.wa.gov/traffic/api/", "test": "feed:cameras_wsdot"}]
    # Jobs (2026-12-19): each joins job searches once saved (app/jobs/keyed.py). USAJOBS asks for the email its key was
    # registered with, sent only to data.usajobs.gov; Adzuna's country is used when a search names no place it knows.
    keys += [
        {"name": "HAYAT_KEY_JOOBLE", "title": "Jooble · jobs in the United States", "group": "Jobs",
         "unlocks": "Jooble's job search for the United States (a key from jooble.org), in searches and automatic rounds.",
         "signup": "https://jooble.org/api/about", "test": "jobs:jooble"},
        {"name": "HAYAT_KEY_JOOBLE_IN", "title": "Jooble India · local, labour and skilled jobs", "group": "Jobs",
         "unlocks": "Jooble's job search for India (a key from in.jooble.org): helper, driver, factory and office jobs.",
         "signup": "https://in.jooble.org/api/about", "test": "jobs:jooble_in"},
        {"name": "HAYAT_KEY_ADZUNA_ID", "title": "Adzuna · app ID", "group": "Jobs",
         "unlocks": "Adzuna's jobs in 19 countries, for searches you make (with the app key below).",
         "signup": "https://developer.adzuna.com/signup", "test": "jobs:adzuna"},
        {"name": "HAYAT_KEY_ADZUNA_KEY", "title": "Adzuna · app key", "group": "Jobs",
         "unlocks": "The second half of Adzuna's free sign-up.", "signup": "https://developer.adzuna.com/signup",
         "test": "jobs:adzuna"},
        {"name": "HAYAT_KEY_ADZUNA_COUNTRY", "title": "Adzuna · your country (in, us, gb, ...)", "group": "Jobs",
         "unlocks": "Adzuna's country site to use when a search names no place: two letters, such as in or us.",
         "signup": "https://developer.adzuna.com/docs/search", "test": "jobs:adzuna", "pattern": r"[A-Za-z]{2}"},
        {"name": "HAYAT_KEY_USAJOBS", "title": "USAJOBS · US federal jobs (API key)", "group": "Jobs",
         "unlocks": "Official US federal jobs from USAJOBS, for searches you make (with your registered email below).",
         "signup": "https://developer.usajobs.gov/apirequest/", "test": "jobs:usajobs"},
        {"name": "HAYAT_KEY_USAJOBS_EMAIL", "title": "USAJOBS · the email you registered with", "group": "Jobs",
         "unlocks": "USAJOBS requires it with every request; it is sent only to data.usajobs.gov.",
         "signup": "https://developer.usajobs.gov/apirequest/", "test": "jobs:usajobs",
         "pattern": r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,180}\.[A-Za-z]{2,24}"},
        # 2026-12-21
        {"name": "HAYAT_KEY_FINDWORK", "title": "Findwork · tech and remote jobs", "group": "Jobs",
         "unlocks": "Findwork's collected developer, design and data jobs, in searches and automatic rounds.",
         "signup": "https://findwork.dev/developers/", "test": "jobs:findwork"},
        {"name": "HAYAT_KEY_REED", "title": "Reed · jobs in the United Kingdom", "group": "Jobs",
         "unlocks": "Reed.co.uk's jobs, for searches you make in the UK.",
         "signup": "https://www.reed.co.uk/developers/jobseeker", "test": "jobs:reed"},
        {"name": "HAYAT_KEY_JSEARCH", "title": "JSearch · LinkedIn, Indeed and others through Google for Jobs", "group": "Jobs",
         "unlocks": "Jobs from many boards at once, for searches you make: HAYAT asks at most 6 times a day, inside the free plan's 200 a month.",
         "signup": "https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch", "test": "jobs:jsearch"},
        {"name": "HAYAT_KEY_SERPAPI", "title": "SerpApi · Google Jobs", "group": "Jobs",
         "unlocks": "Google's job search, for searches you make: HAYAT asks at most 8 times a day, inside the free plan's 250 a month.",
         "signup": "https://serpapi.com/users/sign_up", "test": "jobs:google_jobs"},
        {"name": "HAYAT_KEY_CAREERONESTOP_ID", "title": "CareerOneStop · user ID", "group": "Jobs",
         "unlocks": "The US Department of Labor's job search: state job banks and employers across the US (with the token below).",
         "signup": "https://www.careeronestop.org/Developers/WebAPI/registration.aspx", "test": "jobs:careeronestop"},
        {"name": "HAYAT_KEY_CAREERONESTOP_TOKEN", "title": "CareerOneStop · API token", "group": "Jobs",
         "unlocks": "The second half of CareerOneStop's free registration.",
         "signup": "https://www.careeronestop.org/Developers/WebAPI/registration.aspx", "test": "jobs:careeronestop"},
    ]
    for name, host, title in KEYED_511:
        keys.append({"name": f"HAYAT_KEY_511_{name.upper()}", "title": f"{title} · traffic cameras", "group": "Cameras",
                     "unlocks": f"Every public camera on {title}.", "signup": f"https://{host}/developers/doc",
                     "test": f"feed:cameras_511_{name}"})
    return keys


def _valid(name: str, value: str) -> str:
    if not _NAME.fullmatch(name) or name not in {item["name"] for item in catalog()}:
        raise ValueError("Unknown key name.")
    value = str(value or "").strip()
    pattern = next((item.get("pattern") for item in catalog() if item["name"] == name), None)
    if pattern and (len(value) > 254 or not re.fullmatch(pattern, value)):
        raise ValueError("That does not look like what this row asks for; check it and paste it again.")
    if not pattern and (not value or len(value) > 200 or not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", value)):
        raise ValueError("Paste the key exactly as the provider shows it (letters, digits and - _ . only, no spaces).")
    return value


def mask(value: str | None) -> str:
    if not value:
        return "not set"
    return "set · ends …" + value[-4:] if len(value) > 8 else "set"


def status(path: Path | None = None) -> list[dict[str, Any]]:
    values = read_env(path)
    return [{**item, "state": mask(os.environ.get(item["name"]) or values.get(item["name"]))} for item in catalog()]


def read_env(path: Path | None = None) -> dict[str, str]:
    """The saved keys. Without a path: the project's .env, looked up at each call, so that a test's own file is the one that is read."""
    values = {}
    try:
        for line in (path or ENV_PATH).read_text(encoding="utf-8").splitlines():
            key, separator, value = line.partition("=")
            if separator and _NAME.fullmatch(key.strip()):
                values[key.strip()] = value.strip().strip('"')
    except FileNotFoundError:
        pass
    return values


def save(name: str, value: str, path: Path | None = None) -> str:
    """Write one key into .env (other lines untouched) and apply it now. Returns the masked state."""
    path = path or ENV_PATH
    value = _valid(name, value)
    with _lock:
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        kept = [line for line in lines if line.partition("=")[0].strip() != name]
        kept.append(f"{name}={value}")
        partial = path.with_suffix(".partial")
        partial.write_text("\n".join(kept) + "\n", encoding="utf-8")
        partial.replace(path)
        os.environ[name] = value
    return mask(value)


def remove(name: str, path: Path | None = None) -> None:
    path = path or ENV_PATH
    if name not in {item["name"] for item in catalog()}:
        raise ValueError("Unknown key name.")
    with _lock:
        if path.exists():
            lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.partition("=")[0].strip() != name]
            partial = path.with_suffix(".partial")
            partial.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
            partial.replace(path)
        os.environ.pop(name, None)


def test(name: str, runtime: Any) -> str:
    """Use the key for real once: a stock quote, or a refresh of the camera network it unlocks."""
    item = next((entry for entry in catalog() if entry["name"] == name), None)
    if item is None:
        raise ValueError("Unknown key name.")
    if item["test"].startswith("jobs:"):
        from app.jobs.keyed import test_provider
        return test_provider(item["test"].split(":", 1)[1], runtime.jobs.fetcher)
    if item["test"] == "finnhub":
        quote = runtime.markets.exchange_quote("AAPL")
        if not quote:
            return "Finnhub answered without a price; check the key on finnhub.io."
        return f"Works: Apple {quote['price']:.2f} USD on the exchange ({quote['at'][11:16]} UTC)."
    feed = item["test"].split(":", 1)[1]
    result = runtime.intelligence.refresh([feed])
    source = next((entry for entry in result.get("sources", []) if entry.get("feed") == feed), {})
    if source.get("status") == "ok":
        return f"Works: {source.get('count', 0):,} cameras connected."
    if result.get("refresh_in_progress"):
        return "Not tested yet: the feeds are being refreshed right now. Test again in a minute."
    # Key tests respect publisher cooldowns like any refresh. A network that was not asked used to read
    # "Did not work yet: no answer", a failure that never happened (and with a working key, a false one).
    def clock(value: Any) -> str:
        text = str(value or "")[11:16]
        return f"{text} UTC" if text else ""

    next_try = f"after {clock(source.get('next_attempt_at'))}" if clock(source.get("next_attempt_at")) else "later"
    status = source.get("status")
    if source.get("cached") and not status:
        read = clock(source.get("last_success_at"))
        return (f"Not tested yet: this network was read successfully{' at ' + read if read else ''} and is asked "
                f"again {next_try}. Test again then.")
    waiting = {"waiting_after_failure": f"the last try failed ({str(source.get('error') or 'no reason given')[:120]}), "
                                        f"and the next try is {next_try}",
               "waiting_after_outage": f"this computer was offline at the last try; the next try is {next_try}",
               "not_due": f"it is next asked {next_try}",
               "still_fetching": "it is still downloading for an earlier refresh; test again in a minute",
               "not_reached": "the refresh ran out of time before reaching it; test again",
               "skipped_offline": "this computer is offline"}
    if status in waiting:
        return f"Not tested yet: {waiting[status]}."
    return f"Did not work yet: {str(source.get('error') or status or 'no answer')[:160]}"
