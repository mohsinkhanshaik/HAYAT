"""More employer boards, more feeds and more keyed job APIs (2026-12-21): app/jobs/open_feeds.py, keyed.py, search_depth.py.

Every answer below has the shape the real address gave on 2026-12-21, cut to a few fields. The five keyed APIs could
not be asked without the owner's key: theirs follow each provider's documentation.
"""
from __future__ import annotations

import base64
import json
import threading
import time
from types import SimpleNamespace

import httpx
import pytest

from app.jobs import keyed, open_feeds
from app.jobs.center import JobCenter, source_catalog
from app.jobs.places import country_code, country_for
from app.jobs.search_depth import DEPTHS, SearchBudget, SearchStopped, SourceLimit, requests_needed, shares
from app.jobs.sources import (BOARD, BOARD_SYSTEMS, FEEDS, SOURCES, board_from_url, board_home, board_named, collect, cooldown_key,
                              discover, read_source, source_named)
from app.jobs.tools import job_request, report_lines
from tests.test_job_hunting_upgrade import hunting as hunting, jobs_window as jobs_window, pump

RECRUITEE = {"offers": [{"id": 28, "title": "Branch Manager", "company_name": "bunq", "location": "Paris, France", "remote": False,
                         "description": "<p>Lead the branch.</p>", "requirements": "<ul><li>French</li></ul>", "department": "Operations",
                         "careers_url": "https://careers.bunq.com/o/branch-manager", "published_at": "2026-12-15 10:26:39 UTC",
                         "salary": {"min": "50000", "max": "60000", "period": "yearly", "currency": "EUR"},
                         "employment_type_code": "fulltime_permanent", "tags": ["Retail"]}]}
PERSONIO = """<?xml version="1.0" encoding="UTF-8"?><workzag-jobs><position><id>291</id><subcompany>Acme SE</subcompany><office>Munich</office>
<additionalOffices><office>Berlin</office></additionalOffices><department>Sales</department><name>Account Manager</name>
<jobDescriptions><jobDescription><name>Your role</name><value><![CDATA[<p>Look after customers.</p>]]></value></jobDescription></jobDescriptions>
<employmentType>permanent</employmentType><seniority>entry-level</seniority><schedule>full-time</schedule>
<yearsOfExperience>2-5</yearsOfExperience><createdAt>2026-12-03T10:48:46+00:00</createdAt></position></workzag-jobs>"""
BREEZY = [{"id": "98ab", "name": "Line Cook", "url": "https://acme.breezy.hr/p/98ab", "published_date": "2026-12-01T14:37:22.000Z",
           "type": {"name": "Full-Time"}, "location": {"name": "Austin, TX", "is_remote": False}, "department": "Kitchen",
           "salary": "$18 – $22 / hour", "company": {"name": "Acme Diner"}}]
PINPOINT = {"data": [{"id": "61", "title": "Success Engineer", "url": "https://acme.pinpointhq.com/en/postings/61", "description": "<p>Help.</p>",
                      "key_responsibilities_header": "What you'll do", "key_responsibilities": "<p>Answer.</p>", "workplace_type": "remote",
                      "employment_type_text": "Full Time", "location": {"name": "London", "city": "London", "province": "England"},
                      "compensation_visible": False, "compensation_minimum": 40000, "compensation_currency": "GBP",
                      "job": {"department": {"name": "Support"}}}]}
TEAMTAILOR = {"title": "Acme", "items": [{"id": "7bb9", "title": "Senior Designer", "url": "https://career.acme.com/jobs/1", "content_html": "<p>Design.</p>",
              "date_published": "2026-12-18T10:07:01+01:00", "_jobposting": {
                  "@type": "JobPosting", "hiringOrganization": {"name": "Acme AB"}, "employmentType": "FULL_TIME",
                  "jobLocation": [{"address": {"addressLocality": "Stockholm", "addressCountry": "SE"}}],
                  "baseSalary": {"currency": "SEK", "value": {"unitText": "MONTH", "minValue": 45000, "maxValue": 55000}}}}]}
RIPPLING = [{"uuid": "9660", "name": "Account Executive", "department": {"label": "Sales"}, "url": "https://ats.rippling.com/acme/jobs/9660",
             "workLocation": {"label": place}} for place in ("New York, NY", "Remote (United States)", "New York, NY")]
BAMBOO = {"meta": {"totalCount": 1}, "result": [{"id": "117", "jobOpeningName": "Clinical Lead", "departmentLabel": "Clinical",
          "employmentStatusLabel": "Full-Time", "location": {"city": "London", "state": None}, "locationType": "2",
          "atsLocation": {"country": "United Kingdom", "city": "London"}, "isRemote": None}]}
BOARDS = {"recruitee.com": RECRUITEE, "jobs.personio.de": PERSONIO, "breezy.hr": BREEZY, "pinpointhq.com": PINPOINT,
          "teamtailor.com": TEAMTAILOR, "api.rippling.com": RIPPLING, "bamboohr.com": BAMBOO}

WWR = """<?xml version="1.0"?><rss><channel><item><title>Garden3D: Motion Designer</title><region>Anywhere in the World</region>
<country>\U0001F1F8\U0001F1EC Singapore, and \U0001F1FA\U0001F1F8 United States of America</country><category>Design</category><type>Contract</type>
<skills>Figma, After Effects and Blender</skills><description>&lt;p&gt;Move things.&lt;/p&gt;</description><pubDate>Sun, 20 Dec 2026 16:23:58 +0000</pubDate>
<expires_at>Tue, 19 Jan 2027 16:23:58 +0000</expires_at><guid>https://weworkremotely.com/remote-jobs/garden3d-motion-designer</guid></item></channel></rss>"""
PYTHON_ORG = """<?xml version="1.0"?><rss><channel><item><title>Backend Engineer, Data, Adanos Software, Inc.</title>
<link>https://www.python.org/jobs/8239/</link><guid>https://www.python.org/jobs/8239/</guid><description>Remote, Berlin, Germany
Own the pipeline.</description></item></channel></rss>"""
NHS = """<?xml version="1.0"?><nhsJobs><totalPages>1</totalPages><totalResults>2</totalResults>
<vacancyDetails><id>9</id><reference>C9-26</reference><title>District Nurse</title><description>Care at home.</description>
<employer>Leeds NHS Trust</employer><type>Permanent</type><salary>&#163;39959.00 to &#163;48117.00</salary><closeDate>2026-12-28</closeDate>
<postDate>2026-12-15T09:10:42</postDate><url>https://beta.jobs.nhs.uk/candidate/jobadvert/C9-26</url>
<locations><location>Leeds, LS1 3EX</location></locations></vacancyDetails>
<vacancyDetails><id>10</id><reference>C10-26</reference><title>Bank Nurse</title><salary>&#163;18.50</salary><employer>Trust</employer>
<url>https://beta.jobs.nhs.uk/candidate/jobadvert/C10-26</url><locations><location>Leeds, LS2</location></locations></vacancyDetails></nhsJobs>"""
TEACHING = {"data": [{"title": "Teaching Assistant", "url": "https://teaching-vacancies.service.gov.uk/jobs/teaching-assistant-acme",
             "description": "<p>Year 2.</p>", "occupationalCategory": "teaching_assistant", "datePosted": "2026-12-21", "validThrough": "2027-01-08T09:00:00+00:00",
             "employmentType": ["PART_TIME"], "hiringOrganization": {"name": "Acme Primary"},
             "jobLocation": {"address": {"addressLocality": "Leeds", "addressRegion": "Yorkshire", "addressCountry": "GB"}},
             "baseSalary": {"currency": "GBP", "value": {"unitText": "YEAR", "value": "£25,614.00 - £26,847.00 Annually (FTE)\r\n£13.28 - £13.92 per hour"}}}],
            "links": {"next": None}}
JOB_BANK = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry><title>electrician</title>
<link href="https://www.jobbank.gc.ca/jobsearch/jobposting/50"/><updated>2026-12-21T06:10:00Z</updated>
<summary type="html">&lt;strong&gt;Job number:&lt;/strong&gt; 3746319&lt;br&gt;&lt;strong&gt;Location:&lt;/strong&gt; Trenton (ON)&lt;br&gt;
&lt;strong&gt;Employer:&lt;/strong&gt; Ops Ltd&lt;br&gt;&lt;strong&gt;Salary:&lt;/strong&gt; $50.00 to $55.00 hourly</summary></entry></feed>"""
CRYPTO = """<?xml version="1.0"?><rss xmlns:media="http://search.yahoo.com/mrss/" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><item>
<title>Solidity Engineer</title><dc:creator>Chain Ltd</dc:creator><media:location>Remote</media:location><link>https://cryptojobslist.com/jobs/1</link>
<description>Contracts.</description></item></channel></rss>"""
DEVIT = [{"_id": "6b1c", "jobUrl": "Acme-Python-Developer", "name": "Python Developer", "company": "Acme", "actualCity": "Leeds", "workplace": "hybrid",
          "annualSalaryFrom": 60000, "annualSalaryTo": 90000, "technologies": ["Python", "AWS"], "expLevel": "Regular", "jobType": "Full-Time",
          "language": "English", "hasVisaSponsorship": "No", "activeFrom": "2026-12-11T23:00:00.000Z", "redirectJobUrl": "https://acme.example/jobs/1"},
         {"_id": "paused", "jobUrl": "x", "name": "Paused", "isPaused": True}]
FOUR_DAY = {"data": [{"id": "01a2", "title": "Data Analyst", "url": "https://4dayweek.io/job/data-analyst", "company": {"name": "Acme"},
            "salary_min": 4000000, "salary_max": 5000000, "salary_currency": "GBP", "salary_period": "year", "schedule_type": "4_day_week",
            "work_arrangement": "remote", "locations": [{"city": "Leeds", "state": None, "country": "United Kingdom"}], "skills": [{"name": "SQL"}],
            "description": "Charts.", "posted_at": "2026-12-20T04:42:26Z"}], "total": 150, "has_more": True}
REMOTE_FIRST = {"jobs": [{"id": f"job-{number}", "url": f"https://remotefirstjobs.com/jobs/{number}", "company_name": "Acme", "title": "Data Analyst",
                "category": "data", "seniority": "senior", "description": "<p>Charts.</p>", "salary_min": 90000, "salary_max": 0, "locations": ["India"],
                "published_at": "2026-12-21T02:34:48Z"} for number in range(100)]}


class Answers:
    """Answers each address by a part of it; anything else is a 404. Records what was asked, and by how many at once."""

    def __init__(self, answers, wait=0.0):
        self.answers, self.wait, self.calls = answers, wait, []
        self.lock, self.now, self.most = threading.Lock(), 0, 0

    def fetch(self, url, max_bytes=0, accept=None, **_options):
        with self.lock:
            self.calls.append(url)
            self.now += 1
            self.most = max(self.most, self.now)
        try:
            time.sleep(self.wait)
            for part, answer in self.answers.items():
                if part in url:
                    if isinstance(answer, Exception):
                        raise answer
                    answer = answer(url) if callable(answer) else answer
                    return SimpleNamespace(content=answer.encode() if isinstance(answer, str) else json.dumps(answer).encode())
            raise refusal(404)
        finally:
            with self.lock:
                self.now -= 1


def refusal(status):
    request = httpx.Request("GET", "https://example.org")
    return httpx.HTTPStatusError(str(status), request=request, response=httpx.Response(status, request=request))


# ---------------------------------------------------------------------- employers' boards
@pytest.mark.parametrize("system, expected", [
    ("recruitee", {"title": "Branch Manager", "company": "bunq", "location": "Paris, France", "salary_min": 50000, "salary_period": "year", "currency": "EUR",
                   "employment_type": "fulltime permanent"}),
    ("personio", {"title": "Account Manager", "company": "Acme SE", "location": "Munich; Berlin", "seniority": "entry-level",
                  "url": "https://acme.jobs.personio.de/job/291", "employment_type": "full-time, permanent"}),
    ("breezy", {"title": "Line Cook", "company": "Acme Diner", "location": "Austin, TX", "salary_min": 18, "salary_max": 22, "salary_period": "hour"}),
    ("pinpoint", {"title": "Success Engineer", "company": "Acme", "location": "London, England", "remote": True, "salary_min": None}),
    ("teamtailor", {"title": "Senior Designer", "company": "Acme AB", "location": "Stockholm, Sweden", "salary_min": 45000, "salary_period": "month",
                    "currency": "SEK"}),
    ("rippling", {"title": "Account Executive", "company": "Acme", "location": "New York, NY; Remote (United States)", "remote": True}),
    ("bamboohr", {"title": "Clinical Lead", "company": "Acme", "location": "London, United Kingdom", "remote": None,
                  "url": "https://acme.bamboohr.com/careers/117"}),
])
def test_each_new_board_system_gives_its_postings_in_one_shape(system, expected):
    rows = read_source(Answers(BOARDS), f"{system}:acme", [])
    assert len(rows) == 1  # Rippling lists a role once per place: one posting here, with all its places
    row = rows[0]
    assert {name: row[name] for name in expected} == expected
    assert row["source"] == f"{system}@acme" and row["source_name"] == SOURCES[system]["name"] and row["url"].startswith("https://")


def test_a_posting_says_what_its_board_says_and_no_more():
    personio = read_source(Answers(BOARDS), "personio:acme", [])[0]
    assert "Look after customers." in personio["description"] and "2-5 years of experience" in personio["description"]
    pinpoint = read_source(Answers(BOARDS), "pinpoint:acme", [])[0]
    assert "What you'll do" in pinpoint["description"] and not pinpoint["currency"]  # pay the employer keeps hidden stays hidden


@pytest.mark.parametrize("url, board", [
    ("https://bunq.recruitee.com/o/branch-manager", ("recruitee", "bunq")), ("https://acme.jobs.personio.com/job/1", ("personio", "acme")),
    ("https://acme.breezy.hr/p/98ab", ("breezy", "acme")), ("https://acme.pinpointhq.com/en/postings/1", ("pinpoint", "acme")),
    ("https://acme.teamtailor.com/jobs/1", ("teamtailor", "acme")), ("https://ats.rippling.com/en-GB/acme/jobs/1", ("rippling", "acme")),
    ("https://acme.bamboohr.com/careers/117", ("bamboohr", "acme")), ("https://jobs.lever.co/acme/1", ("lever", "acme")),
    ("https://www.bamboohr.com/pricing", None), ("https://help.recruitee.com/x", None), ("https://acme.breezy.hr.evil.example/x", None),
    ("https://a.b.teamtailor.com/x", None), ("https://notbreezy.hr/x", None), ("https://api.rippling.com/platform", None), ("http://acme.breezy.hr/", None),
])
def test_board_addresses_are_recognised_and_lookalikes_are_not(url, board):
    assert board_from_url(url) == board


def test_every_board_system_has_a_page_a_follow_name_and_its_own_pause():
    for system in BOARD_SYSTEMS:
        assert board_from_url(board_home(system, "acme")) == (system, "acme")
        assert BOARD.fullmatch(f"{system}:acme") and board_named(SOURCES[system]["name"]) == system
    # Lever's boards share one address and pause together; each Personio customer has its own.
    assert cooldown_key("lever:acme") == "lever" and cooldown_key("rippling:acme") == "rippling"
    assert cooldown_key("personio:acme") == "personio:acme" and cooldown_key("remoteok") == "remoteok"


def test_a_company_name_is_looked_for_on_every_system_at_once():
    fetcher = Answers({"https://ghost.teamtailor.com/": TEAMTAILOR}, wait=0.01)
    boards = discover(fetcher, "Ghost")
    assert [board["follow"] for board in boards] == ["teamtailor:ghost"]
    assert len(fetcher.calls) == len(BOARD_SYSTEMS) and fetcher.most > 1  # one question to each system, side by side
    nobody = Answers({})
    assert discover(nobody, "Nobody Here Ltd") == [] and len(nobody.calls) <= 24


# ---------------------------------------------------------------------- feeds
def read(name, answers, terms=("python developer",), place=""):
    fetcher = Answers(answers)
    with keyed.searching(place):
        return read_source(fetcher, name, list(terms)), fetcher.calls


def test_we_work_remotely_splits_company_and_role_and_reads_the_countries():
    rows, calls = read("weworkremotely", {"weworkremotely.com": WWR})
    row = rows[0]
    assert (row["company"], row["title"], row["location"]) == ("Garden3D", "Motion Designer", "Singapore, United States")
    assert row["remote"] is True and row["tags"] == ["Design", "Figma", "After Effects", "Blender"]
    assert row["posted_at"] == "2026-12-20T16:23:58+00:00" and row["expires_at"].startswith("2027-01-19") and len(calls) == 1


def test_python_org_keeps_a_company_ending_with_its_company_and_takes_the_place_line():
    rows, _calls = read("pythonorg", {"python.org": PYTHON_ORG})
    assert (rows[0]["title"], rows[0]["company"], rows[0]["location"]) == ("Backend Engineer, Data", "Adanos Software, Inc.", "Remote, Berlin, Germany")
    assert rows[0]["remote"] is True and rows[0]["description"] == "Own the pipeline."


def test_nhs_jobs_searches_around_a_town_and_leaves_unclear_pay_as_text():
    rows, calls = read("nhsjobs", {"jobs.nhs.uk": NHS}, ["nurse"], "Leeds, UK")
    query = httpx.URL(calls[0]).params
    assert (query["keyword"], query["location"], query["distance"]) == ("nurse", "Leeds", "20")
    nurse, bank = rows
    assert (nurse["salary_min"], nurse["salary_max"], nurse["currency"], nurse["salary_period"]) == (39959, 48117, "GBP", "year")
    assert nurse["location"] == "Leeds, LS1 3EX, United Kingdom" and nurse["expires_at"].startswith("2026-12-28")
    assert bank["salary_min"] is None and "Pay: £18.50" in bank["description"]  # £18.50 per what is not said
    assert "location" not in httpx.URL(read("nhsjobs", {"jobs.nhs.uk": NHS}, ["nurse"], "England")[1][0]).params


def test_teaching_vacancies_reads_the_first_pay_range_of_free_text():
    rows, _calls = read("teachingvacancies", {"teaching-vacancies": TEACHING})
    row = rows[0]
    assert (row["salary_min"], row["salary_max"], row["salary_period"], row["currency"]) == (25614, 26847, "year", "GBP")
    assert row["location"] == "Leeds, Yorkshire, United Kingdom" and row["employment_type"] == "part time" and row["company"] == "Acme Primary"


def test_job_bank_reads_place_employer_and_pay_from_the_summary():
    rows, calls = read("jobbank_ca", {"jobbank.gc.ca": JOB_BANK}, ["electrician"], "Toronto, ON")
    row = rows[0]
    assert (row["title"], row["company"], row["location"]) == ("electrician", "Ops Ltd", "Trenton, ON, Canada")
    assert (row["salary_min"], row["salary_max"], row["currency"], row["salary_period"]) == (50, 55, "CAD", "hour")
    assert row["url"] == "https://www.jobbank.gc.ca/jobsearch/jobposting/50"
    assert dict(httpx.URL(calls[0]).params) == {"sort": "D", "searchstring": "electrician", "fprov": "ON"}  # it takes a province, not a town
    assert "fprov" not in read("jobbank_ca", {"jobbank.gc.ca": JOB_BANK}, ["electrician"], "Toronto")[1][0]


def test_devitjobs_reads_the_site_of_the_place_and_skips_paused_postings():
    rows, calls = read("devitjobs", {"/api/jobsLight": DEVIT}, place="Leeds")
    assert calls == ["https://devitjobs.uk/api/jobsLight"] and [row["title"] for row in rows] == ["Python Developer"]
    row = rows[0]
    assert (row["location"], row["currency"], row["salary_period"], row["seniority"]) == ("Leeds, United Kingdom", "GBP", "year", "mid")
    assert row["apply_url"] == "https://acme.example/jobs/1" and "No visa sponsorship." in row["description"]
    assert read("devitjobs", {"/api/jobsLight": DEVIT}, place="India")[1] == []  # no site there: nothing is asked
    assert len(read("devitjobs", {"/api/jobsLight": DEVIT})[1]) == 2  # no place: North America and the UK


def test_pay_in_cents_is_converted_and_pay_without_a_currency_stays_text():
    row = read("fourdayweek", {"4dayweek.io": FOUR_DAY}, place="Leeds")[0][0]
    assert (row["salary_min"], row["salary_max"], row["currency"], row["salary_period"]) == (40000, 50000, "GBP", "year")
    assert row["description"].startswith("Four-day week.") and row["remote"] is True and "SQL" in row["tags"]
    row = read("remotefirstjobs", {"remotefirstjobs.com": REMOTE_FIRST})[0][0]
    assert row["salary_min"] is None and "90,000 to 90,000 (the feed does not name the currency)" in row["description"]


def test_a_crypto_feed_and_the_two_small_feeds_give_whole_rows():
    row = read("cryptojobslist", {"cryptojobslist": CRYPTO})[0][0]
    assert (row["company"], row["location"], row["remote"]) == ("Chain Ltd", "Remote", True)
    feed = """<rss><channel><item><title>Engineer, Look at Me at Acme</title><link>https://{0}/1</link><company xmlns="https://x">Acme</company>
    <location xmlns="https://x">Asia-Pacific</location><description>Build.</description></item></channel></rss>"""
    row = read("authenticjobs", {"authenticjobs.com": feed.format("authenticjobs.com")})[0][0]
    assert (row["title"], row["company"]) == ("Engineer, Look at Me", "Acme")
    row = read("jobspresso", {"jobspresso.co": feed.format("jobspresso.co")})[0][0]
    assert (row["company"], row["location"], row["remote"]) == ("Acme", "Asia-Pacific", True)


def test_an_xml_feed_with_entities_is_refused():
    bomb = '<!DOCTYPE rss [<!ENTITY a "x">]><rss><channel><item><title>&a;</title></item></channel></rss>'
    found = collect(Answers({"weworkremotely.com": bomb}), ["weworkremotely"], ["x"])
    assert found["jobs"] == [] and found["sources"][0]["error"]


# ---------------------------------------------------------------------- which searches a national source joins
@pytest.mark.parametrize("terms, places, joined", [
    (["nurse"], ["Leeds"], {"nhsjobs"}), (["maths teacher"], ["England"], {"nhsjobs", "teachingvacancies"}),
    (["electrician"], ["Toronto, ON"], {"jobbank_ca"}), (["python developer"], [], {"devitjobs", "pythonorg"}),
    (["web3 developer"], ["Berlin"], {"devitjobs", "cryptojobslist"}), (["cook"], ["Stockholm"], {"jobtech"}),
    (["driver"], ["Hyderabad"], set()), (["python"], ["Worldwide"], {"devitjobs", "pythonorg"}), (["marketing manager"], [], set()),
    (["accountant"], ["India", "Leeds"], {"nhsjobs"}),
])
def test_a_national_or_single_trade_source_joins_only_the_searches_it_fits(terms, places, joined):
    assert set(open_feeds.fitting(terms, places)) == joined


@pytest.mark.parametrize("place, country", [
    ("Leeds", "UK"), ("Bangalore", "India"), ("Stockholm", "Sweden"), ("Detroit, MI", "US"), ("Zurich", "Switzerland"), ("Scotland", "UK"),
    ("Hyderabad, India", "India"), ("Remote", ""), ("", ""), ("Nowhereville", ""),
])
def test_the_country_of_a_place_is_known_or_left_unknown(place, country, monkeypatch, tmp_path):
    monkeypatch.setattr("app.location_privacy.PLACES_FILE", tmp_path / "none.csv")
    country_for.cache_clear()
    assert country_for(place) == country
    assert country_code("Leeds") == "gb" and country_code("Nowhereville") == ""


def test_a_town_in_the_local_places_list_counts_when_one_country_has_it(monkeypatch, tmp_path):
    places = tmp_path / "places.csv"
    places.write_text("lat,lon,name,admin1,admin2,cc\n53.9,-1.8,Ilkley,England,,GB\n39.8,-89.6,Springfield,Illinois,,US\n"
                      "-27.6,152.9,Springfield,Queensland,,AU\n", encoding="utf-8")
    monkeypatch.setattr("app.location_privacy.PLACES_FILE", places)
    country_for.cache_clear()
    assert country_for("Ilkley") == "UK"
    assert country_for("Springfield") == ""  # two countries have one: not guessed
    country_for.cache_clear()


def test_a_country_or_a_region_is_no_town_of_the_same_name(monkeypatch, tmp_path):
    """With the list installed a posting from Morocco was one from the United States: Morocco is a town in Indiana (2026-12-24)."""
    places = tmp_path / "places.csv"
    places.write_text("lat,lon,name,admin1,admin2,cc\n40.9,-87.5,Morocco,Indiana,,US\n13.7,123.5,Goa,Bicol,,PH\n15.5,73.8,Panaji,Goa,,IN\n42.4,43.9,Java,Mtskheta-Mtianeti,,GE\n-7.0,110.4,Semarang,Central Java,,ID\n"
                      "10.0,76.3,Kochi,Kerala,,IN\n", encoding="utf-8")
    monkeypatch.setattr("app.location_privacy.PLACES_FILE", places)
    country_for.cache_clear()
    assert country_for("Morocco") == "Morocco" and country_for("Kerala") == "India" and country_for("Kochi") == "India"
    assert country_for("Goa") == "" and country_for("Java") == ""       # a town in one country, a region of another: not guessed
    assert country_for("UAE") == "UAE" and country_for("are") == ""       # "deaths in Germany are from cancer"
    country_for.cache_clear()


# ---------------------------------------------------------------------- several sources at once
def test_different_providers_are_read_side_by_side_and_one_providers_boards_in_turn():
    def lever(url):
        return [{"id": url, "text": "Python Developer", "hostedUrl": "https://jobs.lever.co/x", "categories": {}}]

    fetcher = Answers({"api.lever.co": lever, "weworkremotely.com": WWR, "python.org": PYTHON_ORG, "breezy.hr": BREEZY, "recruitee.com": RECRUITEE},
                      wait=0.05)
    started = time.monotonic()
    names = ["lever:a", "lever:b", "lever:c", "weworkremotely", "pythonorg", "breezy:a", "recruitee:a"]
    found = collect(fetcher, names, ["developer", "designer", "engineer"])
    assert [item["source"] for item in found["sources"]] == names  # told in the order asked, whichever answered first
    assert fetcher.most > 2 and time.monotonic() - started < 0.05 * len(names)
    assert found["coverage"]["stop_reason"] == "configured sources checked" and not found["coverage"]["unvisited_sources"]
    lever_calls = [url for url in fetcher.calls if "lever" in url]
    assert lever_calls == sorted(lever_calls)  # one after another, in order


def test_a_refused_provider_pauses_its_own_boards_only():
    fetcher = Answers({"api.lever.co": refusal(429), "a.breezy.hr": refusal(429), "b.breezy.hr": BREEZY, "weworkremotely.com": WWR})
    found = collect(fetcher, ["lever:a", "lever:b", "breezy:a", "breezy:b", "weworkremotely"], ["cook"])
    assert [item["source"] for item in found["deferred_sources"]] == ["lever:b"]  # not asked again on the refusing host
    assert [row["title"] for row in found["jobs"]] == ["Line Cook"]  # another customer's own address still answers
    assert len([url for url in fetcher.calls if "lever" in url]) == 1


def test_a_stop_reaches_every_source_and_keeps_what_was_read():
    go = threading.Event()
    fetcher = Answers({"weworkremotely.com": WWR, "python.org": PYTHON_ORG, "breezy.hr": BREEZY, "recruitee.com": RECRUITEE, "teamtailor": TEAMTAILOR})
    names = ["weworkremotely", "pythonorg", "lever:a", "lever:b", "lever:c", "lever:d", "lever:e"]
    found = collect(fetcher, names, ["designer"], "deep", check=lambda: not go.is_set(), progress=lambda _event: go.set())
    assert found["coverage"]["stop_reason"] == "stopped by user" and found["coverage"]["unvisited_sources"]
    assert found["coverage"]["requests"] == len(fetcher.calls) < len(names)


def test_each_source_is_promised_what_it_can_use_and_leftovers_are_shared():
    needs = {"a": 1, "b": 2, "c": 30, "d": 30}
    assert shares(list(needs), needs, 23) == {"a": 1, "b": 2, "c": 10, "d": 10}
    assert shares(["a", "b", "c"], {"a": 5, "b": 5, "c": 5}, 2) == {"a": 1, "b": 1, "c": 0}  # fewer requests than sources
    budget = SearchBudget(None, {"requests": 4, "seconds": 60}, None, None, {"a": 1, "b": 3})
    budget.take("a")
    with pytest.raises(SourceLimit, match="per-source"):
        budget.take("a")
    budget.give_back("b")  # b finished early: its three are free for anyone
    assert [budget.take("a") for _ in range(3)] == [2, 3, 4]
    with pytest.raises(SourceLimit, match="request budget reached"):
        budget.take("a")
    with pytest.raises(SearchStopped, match="first"):
        budget.stop("first")
    with pytest.raises(SearchStopped, match="first"):
        budget.stop("second")


def test_paged_feeds_go_deeper_only_when_asked_and_stop_at_the_last_page():
    def pages(url):
        page = int(httpx.URL(url).params["page"])
        return {**FOUR_DAY, "data": [{**FOUR_DAY["data"][0], "id": f"p{page}"}], "has_more": page < 3}

    fetcher = Answers({"4dayweek.io": pages})
    assert len(collect(fetcher, ["fourdayweek"], ["analyst"])["jobs"]) == 1 and len(fetcher.calls) == 1
    fetcher.calls.clear()
    found = collect(fetcher, ["fourdayweek"], ["analyst"], "deep")
    assert len(found["jobs"]) == 3 and found["sources"][0]["pages"] == 3 and len(fetcher.calls) == 3
    assert requests_needed("fourdayweek", 2, 5) == 10 and requests_needed("weworkremotely", 6, 5) == 1 and requests_needed("lever:x", 6, 5) == 1
    assert DEPTHS["normal"]["requests"] < DEPTHS["deep"]["requests"] < DEPTHS["maximum"]["requests"]


# ---------------------------------------------------------------------- the whole search
ANSWERS = {"jobs.nhs.uk": NHS, "remotefirstjobs.com": {"jobs": [
    {"id": "copy", "url": "https://remotefirstjobs.com/jobs/copy", "company_name": "Acme Diner", "title": "Line Cook", "locations": ["Austin, TX"],
     "description": "Cook."}]}, "breezy.hr": BREEZY}


def test_a_search_in_the_uk_reads_nhs_jobs_until_the_owner_pauses_it(tmp_path):
    center = JobCenter(tmp_path / "jobs", Answers(ANSWERS))
    center.set_preferences({"sources": ["remotefirstjobs"]})
    found = center.search("nurse", location="Leeds")
    assert [item["source"] for item in found["joined_sources"]] == ["nhsjobs"] and "searches in the UK" in found["joined_sources"][0]["when"]
    assert {row["title"] for row in found["matches"]} == {"District Nurse", "Bank Nurse"}
    assert center.search("nurse", location="Hyderabad")["joined_sources"] == []
    switched = center.switch_source("nhsjobs", False)
    assert "NHS Jobs is paused" in report_lines(switched)[0] and "use NHS Jobs again" in report_lines(switched)[0]
    assert center.search("nurse", location="Leeds")["joined_sources"] == []
    back = center.switch_source("nhsjobs", True)
    assert report_lines(back)[0] == "NHS Jobs is on: HAYAT reads it for searches in the UK."
    assert "nhsjobs" not in center.profile.load()["preferences"]["sources"]  # back to the searches it is for, not to every one
    assert center.search("nurse", location="Leeds")["joined_sources"]


def test_the_employers_own_posting_is_kept_and_the_copy_noted_on_it(tmp_path):
    center = JobCenter(tmp_path / "jobs", Answers(ANSWERS))
    center.set_preferences({"sources": ["remotefirstjobs"], "companies": ["breezy:acme"]})
    found = center.search("line cook")
    assert [(row["source_name"], row["also_listed"]) for row in found["matches"]] == [("Breezy HR", ["Remote First Jobs"])]


def test_the_list_says_when_each_source_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(keyed, "key", lambda name: "")
    center = JobCenter(tmp_path / "jobs", Answers({}))
    center.switch_source("remoteok", False)
    preferences = center.profile.load()["preferences"]
    used = {item["name"]: (item["used"], item["when"]) for item in source_catalog(preferences)}
    assert used["remoteok"] == ("paused", "paused by you") and used["weworkremotely"] == ("every", "every search")
    assert used["jobbank_ca"] == ("fits", "searches in Canada") and used["reed"][0] == "needs_key" and used["themuse"] == ("off", "off")
    assert used["personio"][0] == "board"
    monkeypatch.setattr(keyed, "key", lambda name: "saved")
    used = {item["name"]: (item["used"], item["when"]) for item in source_catalog(preferences)}
    assert used["reed"] == ("key", "searches you make") and used["findwork"] == ("key", "every search")
    text = "\n".join(report_lines({"jobs_view": True, "sources_view": True, "catalog": source_catalog(preferences), "enabled": [],
                                   "companies": [], "state": {}, "cooldowns": {}, "basis": "Basis."}))
    assert "When the search fits (7):" in text and "Job Bank Canada: Canada's official job board" in text and "Paused or off (2):" in text
    with pytest.raises(ValueError, match="No job source called"):
        center.switch_source("no such site", True)


def test_several_places_in_one_search_each_reach_the_source_they_are_for(tmp_path):
    fetcher = Answers({**ANSWERS, "jobbank.gc.ca": JOB_BANK})
    center = JobCenter(tmp_path / "jobs", fetcher)
    center.set_preferences({"sources": ["remotefirstjobs"]})
    found = center.search("nurse", location="Toronto; Leeds")
    assert {item["source"] for item in found["joined_sources"]} == {"nhsjobs", "jobbank_ca"}
    nhs = next(url for url in fetcher.calls if "nhs" in url)
    assert httpx.URL(nhs).params["location"] == "Leeds"  # not "Toronto; Leeds", and not the Canadian one
    with keyed.searching("Toronto; Leeds"):
        assert keyed.search_place() == "Toronto" and keyed.search_place("UK") == "Leeds" and keyed.places_asked() == ["Toronto", "Leeds"]


def test_jobs_at_the_place_come_first_and_the_rest_of_the_country_is_only_counted(tmp_path):
    rows = [("Leeds", False), ("London", False), ("United Kingdom", True), ("Germany", True), ("Remote", True)]
    offers = {"offers": [{**RECRUITEE["offers"][0], "id": number, "title": "Python Developer", "company_name": f"Firm {number}", "location": place,
                          "remote": remote, "careers_url": f"https://careers.example/{number}", "salary": None,
                          "description": f"<p>Python. Notice {number}.</p>"} for number, (place, remote) in enumerate(rows)]}
    center = JobCenter(tmp_path / "jobs", Answers({"recruitee.com": offers}))
    center.set_preferences({"sources": [], "companies": ["recruitee:acme"], "paused_sources": ["devitjobs", "nhsjobs", "pythonorg"]})
    found = center.search("python developer", location="Leeds")
    places = [row["location"] for row in found["matches"]]
    assert places[0] == "Leeds" and set(places[1:]) == {"United Kingdom", "Remote"}  # Germany's remote job is not open to Leeds
    assert found["wider"] == {"UK": 1}  # the one in London
    text = "\n".join(report_lines(found))
    assert text.startswith("Searched for python developer in Leeds: 3 jobs fit, 5 new to HAYAT.")
    assert "1 more is elsewhere in the UK: search there to see it." in text
    assert "Recruitee (acme) 5" in text and text.index("Best matches:") < text.index("Read 5 postings")


def test_show_more_jobs_continues_the_last_list(tmp_path):
    offers = {"offers": [{**RECRUITEE["offers"][0], "id": number, "company_name": f"Firm {number}", "careers_url": f"https://careers.example/{number}",
                          "description": f"<p>Notice {number}.</p>"} for number in range(7)]}
    center = JobCenter(tmp_path / "jobs", Answers({"recruitee.com": offers}))
    center.set_preferences({"sources": [], "companies": ["recruitee:acme"], "paused_sources": ["nhsjobs"]})
    first = center.search("branch manager", limit=3)
    assert "“show more jobs” gives the next ones" in "\n".join(report_lines(first))
    assert job_request("show me more jobs") == job_request("next jobs") == {"tool": "job_matches", "arguments": {"more": True}}
    assert job_request("find more python jobs")["tool"] == "job_search" and job_request("tell me more") is None
    second, third, done = center.more(3), center.more(3), center.more(3)
    told = [row["number"] for value in (first, second, third) for row in value["matches"]]
    assert len(told) == len(set(told)) == 7 and report_lines(second)[0] == "Jobs 4–6 of 7:"
    assert report_lines(done)[0] == "That was the whole list: 7 jobs."


def test_pay_and_places_are_written_to_be_read():
    from app.jobs.tools import _row_line
    from app.jobs.understand import pay_text

    pay = lambda low, high, period="year": pay_text({"min": low, "max": high, "currency": "GBP", "period": period})
    assert [pay(39959, 48117), pay(40000, 46500), pay(18.5, None, "hour"), pay(2500, 3000, "month")] == \
        ["£39,959–£48,117 per year", "£40k–£46.5k per year", "£18.5 per hour", "£2,500–£3,000 per month"]
    row = {"number": 1, "title": "Engineer", "company": "Acme", "score": 50, "verdict": "stretch", "mode": "remote", "source_name": "Himalayas",
           "location": "Australia, Brazil, Canada, Germany, India, United Kingdom, United States"}
    assert "Australia, Brazil, Canada and 4 more (can be done from Leeds)" in _row_line(row, "Leeds")
    assert "·  ·" not in _row_line({**row, "location": ""}, "Leeds")


def test_boards_found_during_a_search_are_not_called_read_an_hour_ago(tmp_path, monkeypatch):
    monkeypatch.setattr("app.jobs.discovery.probe_companies", lambda *_args: ["breezy:acme"])
    center = JobCenter(tmp_path / "jobs", Answers({"weworkremotely.com": WWR, "breezy.hr": BREEZY}))
    center.set_preferences({"sources": ["weworkremotely", "company_boards"]})
    found = center.search("line cook")
    assert "breezy:acme" in [item["source"] for item in found["read"]] and found["skipped_recent"] == [] and found["source_summary"]["cached"] == 0


def test_one_slow_source_does_not_hold_up_the_search(monkeypatch):
    from app.research.request_budget import request_timeout

    monkeypatch.setitem(DEPTHS, "normal", {**DEPTHS["normal"], "source_seconds": 0.2})

    class Slow(Answers):
        def fetch(self, url, *args, **kwargs):
            if "python.org" in url:  # as the real fetcher does: it waits no longer than the reading may take
                for _ in range(50):
                    time.sleep(min(.05, request_timeout(30)))
            return super().fetch(url, *args, **kwargs)

    started = time.monotonic()
    found = collect(Slow({"weworkremotely.com": WWR, "python.org": PYTHON_ORG, "breezy.hr": BREEZY, "recruitee.com": RECRUITEE}),
                    ["pythonorg", "weworkremotely", "breezy:a", "recruitee:a"], ["designer"])
    assert time.monotonic() - started < 2 and [row["title"] for row in found["jobs"]] == ["Motion Designer"]
    assert "no full answer within 0.2 seconds" in found["sources"][0]["error"] and not any(item.get("error") for item in found["sources"][1:])


def test_an_unreadable_robots_txt_is_a_failure_of_today_not_a_refusal():
    from app.jobs.access import failure_details
    from app.research.fetcher import RobotsDisallowed

    failed, closed = failure_details(RobotsDisallowed("https://a.example/x", unreachable=True)), failure_details(RobotsDisallowed("https://a.example/x"))
    assert (failed["access_status"], failed["retry_after_seconds"]) == ("temporarily_unavailable", 120)
    assert (closed["access_status"], closed["retry_after_seconds"]) == ("robots_disallowed", 3600)


@pytest.mark.parametrize("text, arguments", [
    ("pause NHS Jobs", {"action": "pause_source", "source": "nhsjobs"}), ("use 4 Day Week again", {"action": "use_source", "source": "fourdayweek"}),
    ("stop using Remote OK for jobs", {"action": "pause_source", "source": "remoteok"}), ("turn on python.org jobs", {"action": "use_source", "source": "pythonorg"}),
    ("follow acme on breezy hr", {"action": "follow", "company": "breezy:acme"}), ("unfollow acme on personio", {"action": "unfollow", "company": "personio:acme"}),
])
def test_sources_and_boards_are_switched_by_name_in_chat(text, arguments):
    assert job_request(text) == {"tool": "job_profile", "arguments": arguments}


@pytest.mark.parametrize("text", ["pause the music", "use my camera", "turn off the lights", "follow acme on twitter", "stop using jargon"])
def test_other_things_to_pause_or_follow_are_not_job_sources(text):
    assert job_request(text) is None


def test_every_feed_is_found_by_its_own_title():
    assert all(source_named(SOURCES[name]["name"]) == name for name in FEEDS)


# ---------------------------------------------------------------------- the owner's keys
KEYS = {name: "test" + "-" + name.casefold()[-8:] + "-0000" for name in
        ("HAYAT_KEY_FINDWORK", "HAYAT_KEY_REED", "HAYAT_KEY_JSEARCH", "HAYAT_KEY_SERPAPI", "HAYAT_KEY_CAREERONESTOP_ID", "HAYAT_KEY_CAREERONESTOP_TOKEN")}
KEYED = {
    "findwork.dev": {"count": 1, "results": [{"id": "E8", "role": "Backend Engineer", "company_name": "Acme", "employment_type": "full time",
                     "location": None, "remote": True, "url": "https://findwork.dev/E8/x", "text": "<p>Python.</p>", "date_posted": "2026-12-19T13:47:06Z",
                     "keywords": ["python"], "source": "Hn"}]},
    "www.reed.co.uk": {"results": [
        {"jobId": 5, "employerName": "Acme", "jobTitle": "Data Analyst", "locationName": "Leeds", "minimumSalary": 32000.0, "maximumSalary": 38000.0,
         "currency": "GBP", "date": "03/12/2026", "expirationDate": "14/01/2027", "jobDescription": "Charts...", "jobUrl": "https://www.reed.co.uk/jobs/5"},
        {"jobId": 6, "employerName": "Acme", "jobTitle": "Temp Analyst", "locationName": "Leeds", "minimumSalary": 15.5, "maximumSalary": 18.0,
         "currency": "GBP", "date": "03/12/2026", "expirationDate": "14/01/2027", "jobDescription": "Charts...", "jobUrl": "https://www.reed.co.uk/jobs/6"}]},
    "jsearch.p.rapidapi.com": {"status": "OK", "data": [{"job_id": "J1", "job_title": "Data Analyst", "employer_name": "Acme", "job_publisher": "LinkedIn",
                               "job_employment_type": "FULLTIME", "job_apply_link": "https://www.linkedin.com/jobs/view/1", "job_description": "Charts.",
                               "job_is_remote": False, "job_posted_at_datetime_utc": "2026-12-18T00:00:00.000Z", "job_city": "Leeds", "job_country": "GB",
                               "job_min_salary": 40000, "job_max_salary": 50000, "job_salary_period": "YEAR"}]},
    "serpapi.com": {"jobs_results": [{"title": "Data Analyst", "company_name": "Acme", "location": "Leeds", "via": "Indeed", "description": "Charts.",
                    "job_id": "G1", "apply_options": [{"title": "Indeed", "link": "https://uk.indeed.com/viewjob?jk=1"}],
                    "detected_extensions": {"posted_at": "3 days ago", "schedule_type": "Full-time", "salary": "£30K–£35K a year"}}]},
    "api.careeronestop.org": {"JobCount": 1, "Jobs": [{"JvId": "C1", "JobTitle": "Data Analyst", "Company": "Acme", "DescriptionSnippet": "Charts.",
                              "AcquisitionDate": "12/20/2026 12:00:00 AM", "URL": "https://jobcenterofwisconsin.com/1", "Location": "Madison, WI"}]},
}


class KeyedAnswers:
    def __init__(self):
        self.calls = []

    def keyed_json(self, method, url, *, secrets=(), json_body=None, request_headers=None, **_options):
        self.calls.append(SimpleNamespace(method=method, url=httpx.URL(url), secrets=secrets, headers=request_headers or {}))
        return KEYED[httpx.URL(url).host]


@pytest.fixture
def five_keys(monkeypatch, tmp_path):
    from app import keys
    monkeypatch.setattr(keys, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(keys, "read_env", lambda path=None: {})
    for name, value in KEYS.items():
        monkeypatch.setenv(name, value)
    keyed._used.clear()


def ask(provider, place="Leeds", terms=("data analyst",), depth="normal"):
    fetcher = KeyedAnswers()
    with keyed.searching(place, depth):
        return keyed.read(provider, fetcher, list(terms)), fetcher.calls


def test_findwork_and_reed_send_the_key_in_a_header_only(five_keys):
    rows, calls = ask("findwork")
    assert calls[0].headers == {"Authorization": "Token " + KEYS["HAYAT_KEY_FINDWORK"]} and KEYS["HAYAT_KEY_FINDWORK"] not in str(calls[0].url)
    assert (rows[0]["title"], rows[0]["location"], rows[0]["remote"]) == ("Backend Engineer", "Remote", True)
    rows, calls = ask("reed")
    sign_in = base64.b64encode((KEYS["HAYAT_KEY_REED"] + ":").encode()).decode()
    assert calls[0].headers == {"Authorization": "Basic " + sign_in} and set(calls[0].secrets) == {KEYS["HAYAT_KEY_REED"], sign_in}
    assert calls[0].url.params["locationName"] == "Leeds"
    yearly, hourly = rows
    assert (yearly["salary_min"], yearly["currency"], yearly["salary_period"], yearly["posted_at"][:10]) == (32000, "GBP", "year", "2026-12-03")
    assert hourly["salary_min"] is None and "£15.5 to £18.0" in hourly["description"]  # never ranked as £15.50 a year


def test_national_keyed_apis_are_not_asked_about_another_country(five_keys):
    assert ask("reed", "Hyderabad") == ([], []) and ask("careeronestop", "Leeds") == ([], [])
    rows, calls = ask("careeronestop", "Madison, WI")
    assert "/data%20analyst/Madison%2C%20WI/25/0/0/0/50/30" in str(calls[0].url) and calls[0].headers["Authorization"].startswith("Bearer ")
    assert set(calls[0].secrets) == {KEYS["HAYAT_KEY_CAREERONESTOP_ID"], KEYS["HAYAT_KEY_CAREERONESTOP_TOKEN"]}
    assert (rows[0]["location"], rows[0]["posted_at"][:10]) == ("Madison, WI", "2026-12-20")
    assert "/US/25/" in str(ask("careeronestop", "")[1][0].url)


def test_google_jobs_and_jsearch_name_the_publisher_and_the_country(five_keys):
    rows, calls = ask("jsearch")
    assert calls[0].url.params["country"] == "gb" and calls[0].url.params["query"] == "data analyst in Leeds"
    assert rows[0]["tags"] == ["via LinkedIn"] and (rows[0]["salary_min"], rows[0]["currency"], rows[0]["salary_period"]) == (40000, "GBP", "year")
    rows, calls = ask("google_jobs", depth="maximum")
    assert len(calls) == 1 and calls[0].url.params["gl"] == "uk"  # a deeper search does not spend more of the month's searches
    assert rows[0]["url"].startswith("https://uk.indeed.com/") and rows[0]["tags"] == ["via Indeed"]
    assert (rows[0]["salary_min"], rows[0]["salary_max"], rows[0]["currency"]) == (30000, 35000, "GBP") and rows[0]["posted_at"]


def test_the_small_free_plans_last_the_month(five_keys):
    assert keyed.DAILY_LIMIT["jsearch"] * 31 <= 200 and keyed.DAILY_LIMIT["google_jobs"] * 31 <= 250
    for _ in range(3):
        ask("jsearch", terms=("a", "b"))
    with pytest.raises(keyed.DailyLimitReached):
        ask("jsearch")


def test_the_keys_window_offers_the_new_keys():
    from app import keys
    rows = {item["name"]: item for item in keys.catalog()}
    for name in KEYS:
        assert rows[name]["group"] == "Jobs" and rows[name]["test"].removeprefix("jobs:") in keyed.PROVIDERS and rows[name]["signup"].startswith("https://")
    assert {name for provider in keyed.PROVIDERS.values() for name in provider.keys} <= set(rows)


# ---------------------------------------------------------------------- the Sources tab
def test_the_sources_tab_groups_the_sources_and_names_what_its_button_does(jobs_window, monkeypatch):
    window = jobs_window
    monkeypatch.setattr(keyed, "key", lambda name: "")
    opened = []
    window.gui._open_keys = opened.append
    window.tabs.select(5)
    tree = window.source_tree
    pump(window, lambda: tree.exists("nhsjobs"))
    assert tree.parent("remoteok") == "group:every" and tree.parent("nhsjobs") == "group:fits" and tree.parent("reed") == "group:needs_key"
    assert tree.item("nhsjobs", "text").startswith("◐") and tree.set("nhsjobs", "when") == "searches in the UK"
    tree.selection_set("reed")
    pump(window, lambda: window.toggle_button.cget("text") == "Add its key…")
    window.toggle_button.invoke()
    assert opened == ["HAYAT_KEY_REED"]
    tree.selection_set("nhsjobs")
    pump(window, lambda: window.toggle_button.cget("text") == "Pause selected")
    window.toggle_button.invoke()
    pump(window, lambda: tree.exists("nhsjobs") and tree.parent("nhsjobs") == "group:paused")
    assert window.center.profile.load()["preferences"]["paused_sources"] == ["nhsjobs"]
    pump(window, lambda: window.toggle_button.cget("text") == "Use selected")
    tree.item("group:fits", open=False)
    window.toggle_button.invoke()
    pump(window, lambda: tree.exists("nhsjobs") and tree.parent("nhsjobs") == "group:fits")
    assert not tree.getboolean(tree.item("group:fits", "open"))  # a folded group stays folded after a refresh
    tree.selection_set("group:every")
    window.update()
    assert str(window.toggle_button.cget("state")) == "disabled" and str(window.open_source_button.cget("state")) == "disabled"
