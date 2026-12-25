"""Opt-in checks against public employer boards; no application is submitted."""
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

from app.jobs.sources import ashby, discover, lever
from app.research.fetcher import PublicFetcher


@pytest.mark.skipif(os.environ.get("HAYAT_LIVE_JOBS") != "1", reason="opt-in public employer board retrieval")
def test_actual_employer_boards_and_url_discovery(tmp_path):
    from app.jobs.understand import understand
    fetcher = PublicFetcher("HAYAT public jobs verification", timeout=20, delay=.35)
    report = {"application_submitted": False, "boards": []}
    try:
        for ats, slug, reader in (("ashby", "ashby", ashby), ("lever", "palantir", lever)):
            rows = reader(fetcher, slug)
            assert rows and all(row["title"] and row["url"].startswith("https://") for row in rows)
            pay = [understand(row)["salary"] for row in rows if row.get("salary_min") or row.get("salary_max")]
            assert all(item["currency"] and item["min"] <= item["max"] for item in pay)
            report["boards"].append({"ats": ats, "slug": slug, "public_roles": len(rows),
                                     "structured_pay_roles": len(pay), "sample_pay": pay[:2]})
        found = discover(fetcher, "https://jobs.ashbyhq.com/ashby")
        assert found and found[0]["follow"] == "ashby:ashby"
        report["url_discovery"] = found
        path = Path(".test-runs/live-job-source-verification.json")
        path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    finally:
        fetcher.close()


@pytest.mark.skipif(os.environ.get("HAYAT_LIVE_JOBS") != "1", reason="opt-in public employer board retrieval")
@pytest.mark.parametrize("name, term, place", [
    ("recruitee:bunq", "", ""), ("personio:personio", "", ""), ("breezy:breezy", "", ""), ("pinpoint:workwithus", "", ""),
    ("teamtailor:career", "", ""), ("rippling:rippling", "", ""), ("bamboohr:semble", "", ""),
    ("weworkremotely", "", ""), ("remotefirstjobs", "data analyst", ""), ("fourdayweek", "engineer", "United Kingdom"), ("authenticjobs", "", ""),
    ("jobspresso", "", ""), ("devitjobs", "", "Leeds"), ("nhsjobs", "nurse", "Leeds"), ("teachingvacancies", "", ""),
    ("jobbank_ca", "electrician", ""), ("pythonorg", "", ""), ("cryptojobslist", "", ""),
])
def test_each_open_source_answers_with_whole_postings(name, term, place):
    """One read of each source added on 2026-12-21, through the same fetcher HAYAT uses (robots.txt, pace, address checks)."""
    from app.jobs import keyed
    from app.jobs.sources import read_source

    fetcher = PublicFetcher("HAYAT public jobs verification", timeout=30, delay=.35)
    try:
        with keyed.searching(place):
            rows = read_source(fetcher, name, [term] if term else [])
    finally:
        fetcher.close()
    assert rows and all(row["title"] and row["url"].startswith("https://") for row in rows)
    assert sum(bool(row["company"]) for row in rows) >= .9 * len(rows)
    paid = [row for row in rows if row["salary_min"]]
    assert all(row["currency"] and row["salary_period"] for row in paid)
    print(f"\n{name}: {len(rows)} postings, {len(paid)} with pay, {sum(bool(row['posted_at']) for row in rows)} dated, "
          f"{sum(bool(row['location']) for row in rows)} with a place")


@pytest.mark.skipif(os.environ.get("HAYAT_LIVE_JOBS") != "1", reason="opt-in public employer board retrieval")
@pytest.mark.parametrize("query, place, depth", [("python developer", "Leeds", "normal"), ("nurse", "Leeds", "normal"),
                                                 ("electrician", "Toronto, ON", "normal"), ("data analyst", "", "deep")])
def test_a_whole_search_reads_the_sources_that_fit_and_says_how_long_it_took(tmp_path, query, place, depth):
    from app.jobs.center import JobCenter

    fetcher = PublicFetcher("HAYAT public jobs verification", timeout=30, delay=.35)
    try:
        found = JobCenter(tmp_path / "jobs", fetcher).search(query, location=place, depth=depth)
    finally:
        fetcher.close()
    assert (found["matching_total"] or found["wider"]) and found["source_summary"]["succeeded"] >= 8
    print(f"\n{query} in {place or 'any place'} ({depth}): {found['matching_total']} matches, elsewhere {found['wider']}, {found['coverage'].get('requests')} requests in "
          f"{found['coverage'].get('seconds')} s, {found['source_summary']}")
    from app.jobs.tools import report_lines
    lines = report_lines({**found, "matches": found["matches"][:6]})
    print("\n".join(line[:260] for line in lines))


@pytest.mark.skipif(os.environ.get("HAYAT_LIVE_JOB_BROWSER") != "1", reason="opt-in visible public job browser check")
@pytest.mark.parametrize("engine", ["Google", "Bing", "DuckDuckGo"])
def test_actual_visible_browser_job_search(tmp_path, engine):
    from app.jobs.center import JobCenter
    from app.safety.permissions import PermissionManager
    from app.tools.browser import BrowserTools
    from app.tools.browser_host import PlaywrightHost
    host = PlaywrightHost("jobs-live-browser-check")
    browser = BrowserTools(PermissionManager({"default": "ALLOW"}, tmp_path), host=host)
    center = JobCenter(tmp_path / "jobs", object(), browser=browser)
    try:
        result = center.browser_search("Employer boards", "analyst", "Japan", True, engine=engine)
        page = result["page"]
        assert page["title"] and page["text"] and page["retrieved_at"]
        if result["manual_interaction_required"]:
            assert result["status"] == "manual_interaction_required" and "scroll" not in result
            resumed = center.browser_search(resume=True)
            assert resumed["resumed"] and resumed["manual_interaction_required"]
        else:
            assert result["scroll"]["scrolls"] > 0
        assert not result["application_submitted"] and result["imported_jobs"] == 0
        assert center.store.counts()["jobs"] == 0
        final = urlsplit(page["url"])
        sample = re.sub(r"(?im)^\s*IP address:.*$", "IP address: [redacted]", page["text"][:5000])
        report = {"requested_url": result["url"], "engine": engine, "status": result["status"],
                  "final_url": urlunsplit((final.scheme, final.netloc, final.path, "", "")),
                  "retrieved_at": page["retrieved_at"], "text_sample": sample,
                  "links_seen": len(page.get("links", [])), "scrolls": (result.get("scroll") or {}).get("scrolls", 0),
                  "application_submitted": False, "owner_profile_accessed": False, "paid_api_used": False}
        suffix = "" if engine == "Google" else "-" + engine.lower()
        Path(f".test-runs/live-job-browser-verification{suffix}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    finally:
        browser.close()
        host.shutdown()


@pytest.mark.skipif(os.environ.get("HAYAT_LIVE_JOB_AUTO") != "1", reason="opt-in public browser fallback verification")
def test_actual_automatic_public_provider_fallback(tmp_path, monkeypatch):
    from app.jobs.center import JobCenter
    from app.safety.permissions import PermissionManager
    from app.tools.browser import BrowserTools
    from app.tools.browser_host import PlaywrightHost
    from app.jobs import browser_fallback
    # Exercise the observed blocked route first. Only ranking is controlled;
    # the browser pages and access outcomes are genuine network responses.
    monkeypatch.setattr(browser_fallback, "PROVIDERS", ("Google", "DuckDuckGo", "Bing"))
    host = PlaywrightHost("jobs-live-automatic-fallback")
    browser = BrowserTools(PermissionManager({"default": "ALLOW"}, tmp_path), host=host)
    center = JobCenter(tmp_path / "jobs", object(), browser=browser)
    try:
        result = center.browser_search(query="analyst", location="Japan", engine="Auto", scan=True)
        assert result["automatic_fallback"] and 1 <= len(result["attempts"]) <= 3
        assert result["attempts"][0]["engine"] == "Google"
        if result["status"] == "page_read":
            assert result["page"]["title"] and result["page"]["text"]
        assert result["imported_jobs"] == 0 and not result["application_submitted"]
        assert center.store.counts()["jobs"] == 0
        report = {key: result.get(key) for key in ("status", "engine", "attempts", "automatic_fallback")}
        report.update(links_seen=len((result.get("page") or {}).get("links", [])),
                      provider_order_controlled=True, page_responses_simulated=False,
                      owner_profile_accessed=False, application_submitted=False, paid_api_used=False)
        Path(".test-runs/live-job-auto-fallback.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    finally:
        browser.close()
        host.shutdown()
