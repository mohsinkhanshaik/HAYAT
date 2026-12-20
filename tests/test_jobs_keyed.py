"""Job APIs read with the owner's own free keys: Jooble (US, India), Adzuna and USAJOBS (2026-12-19).

Keys here are made up and assembled at run time (a key-shaped literal would be refused by GitHub's push protection).
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest

from app.jobs import keyed

FAKE = {name: "test" + "-" + suffix for name, suffix in (
    ("HAYAT_KEY_JOOBLE", "jooble-0000-1111"), ("HAYAT_KEY_JOOBLE_IN", "jooblein-2222-3333"),
    ("HAYAT_KEY_ADZUNA_ID", "adzid4444"), ("HAYAT_KEY_ADZUNA_KEY", "adzkey55556666"),
    ("HAYAT_KEY_USAJOBS", "usajobs77778888"))}
EMAIL = "owner" + "@" + "example.org"


@pytest.fixture
def no_keys(monkeypatch, tmp_path):
    from app import keys
    for name in [*FAKE, "HAYAT_KEY_USAJOBS_EMAIL", "HAYAT_KEY_ADZUNA_COUNTRY"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(keys, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(keys, "read_env", lambda path=None: {})
    keyed._used.clear()


@pytest.fixture
def with_keys(no_keys, monkeypatch):
    for name, value in FAKE.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("HAYAT_KEY_USAJOBS_EMAIL", EMAIL)


class Fetcher:
    """Answers each API with one page of jobs and records every call."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def keyed_json(self, method, url, *, secrets=(), json_body=None, request_headers=None, **_options):
        self.calls.append({"method": method, "url": url, "secrets": secrets, "body": json_body, "headers": request_headers})
        host = httpx.URL(url).host
        return self.answers[host]


JOOBLE_PAGE = {"totalCount": 2, "jobs": [
    {"id": 101, "title": "Delivery Driver", "company": "QuickMove", "location": "Hyderabad, Telangana",
     "snippet": "Two-wheeler delivery across the city.", "salary": "₹15,000 - ₹20,000 a month", "type": "Full-time",
     "link": "https://in.jooble.org/desc/101", "updated": "2026-12-18T09:00:00.000", "source": "naukri"},
    {"id": 102, "title": "Python Developer", "company": "Acme", "location": "Remote", "snippet": "Django APIs.",
     "salary": "", "type": "Remote", "link": "https://in.jooble.org/desc/102", "updated": "2026-12-17T09:00:00"}]}
ADZUNA_PAGE = {"results": [
    {"id": "4001", "title": "Data Analyst", "company": {"display_name": "Globex"}, "location": {"display_name": "Bengaluru, Karnataka"},
     "redirect_url": "https://www.adzuna.in/details/4001", "description": "SQL and dashboards.", "created": "2026-12-16T10:00:00Z",
     "salary_min": 900000, "salary_max": 1200000, "salary_is_predicted": "0", "contract_time": "full_time",
     "category": {"label": "IT Jobs"}},
    {"id": "4002", "title": "Accountant", "company": {"display_name": "Initech"}, "location": {"display_name": "Mumbai"},
     "redirect_url": "https://www.adzuna.in/details/4002", "description": "Ledgers.", "created": "2026-12-15T10:00:00Z",
     "salary_min": 500000, "salary_max": 500000, "salary_is_predicted": "1"}]}
USAJOBS_PAGE = {"SearchResult": {"SearchResultItems": [{"MatchedObjectId": "9001", "MatchedObjectDescriptor": {
    "PositionID": "DOT-26-01", "PositionTitle": "IT Specialist", "OrganizationName": "Department of Transportation",
    "PositionLocationDisplay": "San Francisco, California", "PositionURI": "https://www.usajobs.gov/job/9001",
    "ApplyURI": ["https://www.usajobs.gov/job/9001/apply"], "PublicationStartDate": "2026-12-10",
    "ApplicationCloseDate": "2027-01-10", "PositionSchedule": [{"Name": "Full-time"}],
    "PositionRemuneration": [{"MinimumRange": "98000", "MaximumRange": "127000", "RateIntervalCode": "PA"}],
    "UserArea": {"Details": {"JobSummary": "Keeps the region's systems running."}}}}]}}
ANSWERS = {"jooble.org": JOOBLE_PAGE, "in.jooble.org": JOOBLE_PAGE, "api.adzuna.com": ADZUNA_PAGE, "data.usajobs.gov": USAJOBS_PAGE}


def test_without_keys_no_keyed_source_is_used_and_asking_one_says_where_the_key_goes(no_keys):
    assert keyed.usable_sources() == []
    with pytest.raises(ValueError, match="Studios → Keys"):
        keyed.read("jooble", Fetcher(ANSWERS), ["driver"])


def test_jooble_posts_the_terms_and_place_to_its_own_host_and_hides_the_key(with_keys):
    fetcher = Fetcher(ANSWERS)
    with keyed.searching("Hyderabad"):
        rows = keyed.read("jooble_in", fetcher, ["driver"])
    call = fetcher.calls[0]
    assert call["method"] == "POST" and call["url"] == "https://in.jooble.org/api/" + FAKE["HAYAT_KEY_JOOBLE_IN"]
    assert call["secrets"] == (FAKE["HAYAT_KEY_JOOBLE_IN"],)
    assert call["body"] == {"keywords": "driver", "location": "Hyderabad", "page": "1"}
    driver = next(row for row in rows if row["title"] == "Delivery Driver")
    assert driver["source"] == "jooble_in" and driver["source_name"] == "Jooble India"
    assert (driver["salary_min"], driver["salary_max"], driver["currency"], driver["salary_period"]) == (15000, 20000, "INR", "month")
    assert next(row for row in rows if row["title"] == "Python Developer")["remote"] is True
    # The US key goes to jooble.org, never to the Indian host.
    keyed.read("jooble", fetcher, ["driver"])
    assert fetcher.calls[-1]["url"] == "https://jooble.org/api/" + FAKE["HAYAT_KEY_JOOBLE"]


def test_adzuna_picks_the_country_from_the_place_and_leaves_estimated_pay_out(with_keys):
    fetcher = Fetcher(ANSWERS)
    with keyed.searching("Bengaluru"):
        rows = keyed.read("adzuna", fetcher, ["data analyst"])
    url = httpx.URL(fetcher.calls[0]["url"])
    assert url.path == "/v1/api/jobs/in/search/1" and url.params["where"] == "Bengaluru" and url.params["what"] == "data analyst"
    assert set(fetcher.calls[0]["secrets"]) == {FAKE["HAYAT_KEY_ADZUNA_ID"], FAKE["HAYAT_KEY_ADZUNA_KEY"]}
    analyst = next(row for row in rows if row["title"] == "Data Analyst")
    assert (analyst["salary_min"], analyst["currency"], analyst["salary_period"]) == (900000, "INR", "year")
    accountant = next(row for row in rows if row["title"] == "Accountant")
    assert accountant["salary_min"] is None and accountant["currency"] == ""  # Adzuna's estimate, not the employer's pay
    assert keyed.adzuna_country("India") == ("in", "") and keyed.adzuna_country("London")[0] == "gb"
    assert keyed.adzuna_country("San Francisco, California")[0] == "us"


def test_usajobs_sends_the_key_and_registered_email_only_in_its_headers(with_keys):
    fetcher = Fetcher(ANSWERS)
    with keyed.searching("San Francisco, California"):
        rows = keyed.read("usajobs", fetcher, ["it specialist"])
    call = fetcher.calls[0]
    assert call["headers"] == {"Authorization-Key": FAKE["HAYAT_KEY_USAJOBS"], "User-Agent": EMAIL}
    assert FAKE["HAYAT_KEY_USAJOBS"] not in call["url"] and EMAIL not in call["url"]
    assert httpx.URL(call["url"]).params["LocationName"] == "San Francisco, California"
    row = rows[0]
    assert (row["title"], row["company"], row["apply_url"]) == ("IT Specialist", "Department of Transportation",
                                                                 "https://www.usajobs.gov/job/9001/apply")
    assert (row["salary_min"], row["salary_max"], row["salary_period"], row["currency"]) == (98000, 127000, "year", "USD")
    assert row["expires_at"].startswith("2027-01-10")


def test_apis_closed_by_robots_are_asked_only_for_the_owners_own_searches(with_keys):
    from app.execution import execution_scope
    from app.safety.authority import Principal

    with execution_scope(principal=Principal.BACKGROUND_LEARNER.value, turn_id=None, explicitly_requested=False):
        assert keyed.usable_sources() == ["jooble", "jooble_in"]  # automatic rounds: Jooble only
    with execution_scope(explicitly_requested=True):
        assert keyed.usable_sources() == ["jooble", "jooble_in", "adzuna", "usajobs"]

    class Refusing(Fetcher):
        def keyed_json(self, method, url, **options):
            raise PermissionError(f"robots.txt disallows {url}")

    with pytest.raises(PermissionError, match="Skip robots.txt for my own requests") as refusal:
        keyed.read("adzuna", Refusing(ANSWERS), ["analyst"])
    assert FAKE["HAYAT_KEY_ADZUNA_KEY"] not in str(refusal.value)


def test_a_daily_ceiling_keeps_each_free_plan_from_being_used_up(with_keys, monkeypatch):
    monkeypatch.setitem(keyed.DAILY_LIMIT, "jooble", 2)
    fetcher = Fetcher(ANSWERS)
    keyed.read("jooble", fetcher, ["a"])
    keyed.read("jooble", fetcher, ["b"])
    with pytest.raises(keyed.DailyLimitReached, match="asked again tomorrow"):
        keyed.read("jooble", fetcher, ["c"])
    assert len(fetcher.calls) == 2
    # Only the first three terms are sent, one page each at normal depth.
    keyed._used.clear()
    monkeypatch.setitem(keyed.DAILY_LIMIT, "jooble", 300)
    keyed.read("jooble", fetcher, ["a", "b", "c", "d", "e"])
    assert len(fetcher.calls) == 5


def test_an_aggregators_copy_of_a_posting_is_noted_not_stored_twice():
    board = {"source": "greenhouse:acme", "title": "Data Analyst", "company": "Globex", "location": "Bengaluru, Karnataka"}
    copy = {"source": "adzuna", "title": "Data Analyst", "company": "Globex", "location": "Bengaluru Karnataka"}
    assert keyed.republished(copy, board)
    assert not keyed.republished({**copy, "location": "Pune"}, board)
    assert not keyed.republished({**board, "source": "greenhouse:acme"}, board)  # one board's own requisitions stay apart
    assert not keyed.republished({**copy, "source": "himalayas"}, board)  # neither is an aggregator


def test_the_keys_window_lists_the_job_keys_and_checks_the_email_row(no_keys):
    from app import keys
    names = {item["name"]: item for item in keys.catalog()}
    for name in [*FAKE, "HAYAT_KEY_USAJOBS_EMAIL", "HAYAT_KEY_ADZUNA_COUNTRY"]:
        assert names[name]["group"] == "Jobs" and names[name]["test"].startswith("jobs:")
    assert keys._valid("HAYAT_KEY_USAJOBS_EMAIL", EMAIL) == EMAIL
    with pytest.raises(ValueError):
        keys._valid("HAYAT_KEY_USAJOBS_EMAIL", "not an email")
    with pytest.raises(ValueError):
        keys._valid("HAYAT_KEY_JOOBLE", "has spaces in it")
    assert keys._valid("HAYAT_KEY_ADZUNA_COUNTRY", "in") == "in"


def test_the_fetcher_keeps_a_key_in_the_address_out_of_the_transfer_log_and_errors(monkeypatch):
    from app.research.fetcher import PublicFetcher

    secret = "test" + "-" + "secret-key-9999"
    logged = []
    monkeypatch.setattr("app.transfers.transfers", lambda: SimpleNamespace(web=lambda url, **kw: logged.append(url)))

    def answer(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path.endswith("/fail"):
            return httpx.Response(404, text="no such key")
        return httpx.Response(200, json={"jobs": [], "seen": json.loads(request.content or b"{}")})

    fetcher = PublicFetcher("HAYAT-Jobs/1.0", timeout=5, delay=0)
    fetcher.client = httpx.Client(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(fetcher, "validate_url", lambda url: url)
    value = fetcher.keyed_json("POST", f"https://jooble.org/api/{secret}", secrets=(secret,), json_body={"keywords": "x"})
    assert value["seen"] == {"keywords": "x"}
    with pytest.raises(httpx.HTTPStatusError) as failure:
        fetcher.keyed_json("GET", f"https://jooble.org/api/{secret}/fail", secrets=(secret,))
    assert failure.value.response.status_code == 404  # still readable for cooldowns
    assert secret not in str(failure.value) and failure.value.__context__ is None
    assert logged and all(secret not in url for url in logged)
