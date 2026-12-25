"""The kind of work in a job search, and freelance work found and tracked (app/jobs/kinds.py, app/freelance.py)."""
from types import SimpleNamespace

import pytest

from app import freelance
from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.jobs.center import JobCenter
from app.jobs.kinds import asked, stated
from app.jobs.sources import relevant
from app.jobs.tools import job_request, register_job_tools, report_lines
from app.jobs.understand import pay_text, salary
from app.revenue import RevenueWorkspace
from app.revenue_reply import report
from app.safety.permissions import PermissionManager
from app.session import SessionState
from app.tools.business import BusinessLedger, register_business_tools
from app.tools.registry import ToolRegistry


@pytest.mark.parametrize("said,kind,rest", [
    ("part-time nurse", "part-time", "nurse"), ("nurse part time", "part-time", "nurse"), ("contract designer", "contract", "designer"),
    ("freelance writer", "contract", "writer"), ("python contract", "contract", "python"), ("marketing internship", "internship", "marketing"),
    ("paid summer internship", "internship", ""), ("full-time chef", "full-time", "chef"), ("temp receptionist", "temporary", "receptionist"),
    # A title of its own, or a word that only begins like one.
    ("contract manager", "", "contract manager"), ("contracts manager", "", "contracts manager"), ("international sales", "", "international sales"),
    ("internal auditor", "", "internal auditor"), ("temperature engineer", "", "temperature engineer"), ("python developer", "", "python developer"),
])
def test_the_kind_of_work_is_read_from_the_search(said, kind, rest):
    assert asked(said) == (kind, rest)


@pytest.mark.parametrize("row,kinds", [
    ({"employment_type": "Part Time", "title": "Nurse"}, ("part-time",)),
    ({"employment_type": "PART_TIME, CONTRACTOR", "title": "Tutor"}, ("part-time", "contract")),
    ({"employment_type": "Contractor", "title": "Web Designer"}, ("contract",)),
    ({"employment_type": "full time", "title": "Marketing Intern"}, ("internship", "full-time")),
    ({"employment_type": "Unbefristeter Arbeitsvertrag", "title": "Koch"}, ()),
    ({"title": "Freelance Brand Designer – AI Training"}, ("contract",)),
    ({"title": "Brand Designer, Marketing (Contract)"}, ("contract",)),
    ({"title": "Contract Manager"}, ()),
    # The text counts only where field and title are silent, and only when it speaks of this job.
    ({"title": "Designer", "description": "It is going to start as a short term contract (4 months)."}, ("contract",)),
    ({"title": "Barista", "description": "This is a part-time role, 16 hours a week."}, ("part-time",)),
    ({"title": "Engineer", "employment_type": "Full Time", "description": "Our part-time colleagues get the same benefits."}, ("full-time",)),
    ({"title": "Tester", "description": "You know API contract testing. Part-time students are welcome to read our blog."}, ()),
])
def test_a_posting_says_what_kind_of_work_it_is_or_nothing(row, kinds):
    assert stated(row) == kinds


def test_work_is_found_under_the_title_it_is_advertised_by():
    title = lambda text: {"title": text, "tags": []}                                                              # noqa: E731
    assert relevant(title("Senior Web Designer (Webflow)"), ["web design"]) and relevant(title("Japanese Translator"), ["translation"])
    assert relevant(title("Staff Nurse"), ["nurses"]) and relevant(title("Project Manager"), ["project management"])
    assert not relevant(title("Development Manager"), ["developer"]) and not relevant(title("Web Developer"), ["web design"])
    assert not relevant(title("Data Engineer"), ["analyst"])


def test_pay_by_the_hour_is_said_so():
    hourly = salary({"salary_min": 7, "salary_max": 7, "currency": "USD", "salary_period": "hourly"}, "")
    assert pay_text(hourly) == "$7 per hour"
    assert salary({"salary_min": 40000, "currency": "GBP", "salary_period": "yearly"}, "")["period"] == "year"       # held against the owner's minimum


def _posting(number, title, company, *, kind="", place="", posted="2026-12-20T00:00:00+00:00", text=""):
    from app.jobs.sources import job
    return job("himalayas", number, title, company, url=f"https://himalayas.app/companies/x/jobs/{number}", location=place, remote=True,
               description=text or "A posting.", posted=posted, employment_type=kind)


ROWS = [_posting(1, "Freelance Web Designer", "Hive", kind="Contractor", place="Jamaica", posted="2026-12-05T00:00:00+00:00"),
        _posting(2, "Freelance Web Designer", "Hive", kind="Contractor", place="India", posted="2026-12-04T00:00:00+00:00"),
        _posting(3, "Web Designer", "Dotted", kind="Contractor", place="Brazil", posted="2026-12-18T00:00:00+00:00"),
        _posting(4, "Senior Web Designer", "Steady", kind="Full Time", place="Germany"),
        _posting(5, "Web Designer", "Silent", place="Germany"),
        _posting(6, "UI Designer", "Panel", kind="Contractor", place="Spain", posted="2026-12-21T00:00:00+00:00")]


@pytest.fixture
def center(tmp_path, monkeypatch):
    from app.jobs import center as module
    asked_for = []

    def collect(_fetcher, due, terms, *_rest):
        from app.jobs.keyed import kind_asked
        asked_for.append((list(terms), kind_asked()))
        return {"jobs": [dict(row) for row in ROWS if relevant(row, terms)], "sources": [{"source": "himalayas", "read": 6, "kept": 6}]}
    monkeypatch.setattr(module, "collect", collect)
    made = JobCenter(tmp_path / "jobs", SimpleNamespace())
    made.asked_for = asked_for
    return made


def test_a_search_keeps_the_kind_asked_for_and_counts_the_silent(center):
    found = center.search("contract web design")
    assert {row["title"] for row in found["matches"]} == {"Freelance Web Designer", "Web Designer"} and found["matching_total"] == 3
    assert found["criteria"]["kind"] == "contract" and found["kind_not_said"] == 1 and center.asked_for == [(["web design"], "contract")]
    said = "\n".join(report_lines(found))
    assert "Searched for web design (contract): 3 jobs fit" in said and "remote · contract" in said
    assert "1 more fits the words but doesn't say whether it is contract work: “find web design jobs” lists it too." in said
    assert said.count("Freelance Web Designer") == 1 and "the same posting for other places: #" in said              # one line for Jamaica and India
    everything = center.search("web design")
    assert everything["matching_total"] == 5 and everything["criteria"]["kind"] == "" and not everything["kind_not_said"]


def test_a_search_for_internships_asks_the_feeds_for_interns(center):
    found = center.search("marketing internship")
    assert center.asked_for == [(["marketing intern", "marketing"], "internship")]
    assert not found["matches"] and "No job I found says it is an internship." in found["empty_reason"]
    with pytest.raises(ValueError, match="Tell me the work as well: “find part-time design jobs”"):
        center.search("part-time")
    with pytest.raises(ValueError, match="The kind of work can be part-time"):
        center.search("nurse", kind="weekend")


@pytest.mark.parametrize("text,arguments", [
    ("find part-time nurse jobs in Leeds", {"query": "part-time nurse", "location": "Leeds"}),
    ("find marketing internships in Berlin", {"query": "marketing internship", "location": "Berlin"}),
    ("find contract python jobs", {"query": "contract python"}),
])
def test_the_chat_asks_for_a_kind_of_work(text, arguments):
    assert job_request(text) == {"tool": "job_search", "arguments": arguments}


@pytest.mark.parametrize("text,goal,data", [
    ("Find freelance gigs for logo design and track them as leads", "logo design", {"track": True}),
    ("find freelance jobs for Python automation", "Python automation", {}),
    ("find me freelance work in web design", "web design", {}),
    ("look for freelance writing gigs", "writing", {}),
    ("any freelance gigs for a translator?", "translator", {}),
    ("find freelance translation work in Berlin", "translation", {"location": "Berlin"}),
    ("find gigs for logo design in Berlin", "logo design", {"location": "Berlin"}),
    ("find remote freelance jobs in data science and save them as leads", "data science", {"track": True, "remote": True}),
    ("search upwork for logo design jobs", "logo design", {"platforms": ["upwork"]}),
    ("find freelance logo design jobs on Upwork", "logo design", {"platforms": ["upwork"]}),
    ("find me freelance work for my wife as a seamstress", "seamstress", {}),
    ("are there any freelance copywriting projects?", "copywriting", {}),
    ("can you find freelance python projects, then add them to my leads", "python", {"track": True}),
])
def test_requests_for_freelance_work(text, goal, data):
    assert freelance.request(text) == {"goal": goal, "data": data}
    routed = IntentRouter(None).route(text, SessionState())
    assert routed.intent == IntentKind.ACTION and routed.entities["plain_steps"] == [("find_freelance_jobs", {"goal": goal, **({"data": data} if data else {})})]


@pytest.mark.parametrize("text", ["how do I find freelance clients?", "find a freelance designer for my website", "find freelancers for my website",
                                  "what is freelance work?", "is freelancing worth it?", "find gigs in Leeds tonight", "write a freelance contract"])
def test_other_sentences_about_freelancing_are_left_alone(text):
    assert freelance.request(text) is None


def test_freelance_work_without_a_trade_uses_the_owners_own():
    routed = IntentRouter(None).route("find freelance work", SessionState())
    assert routed.entities["plain_steps"] == [("job_search", {"kind": "contract"})]


PAGES = {"upwork.com": [("Logo Design Freelance Jobs", "https://www.upwork.com/freelance-jobs/logo-design/"),
                        ("Brand logo developer", "https://www.upwork.com/freelance-jobs/apply/Brand-Logo-Developer_~022135353/"),
                        ("Best logo designers for hire", "https://www.upwork.com/hire/logo-designers/")],
         "contra.com": [("Wrong host", "https://contra.com.attacker.example/opportunity/1")]}


@pytest.fixture
def workspace(tmp_path, center):
    permissions = PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path)
    registry = ToolRegistry(permissions)
    ledger = BusinessLedger(tmp_path / "business.db", tmp_path / "artifacts/business", permissions)
    register_business_tools(registry, ledger)
    register_job_tools(registry, center)

    def web_search(query, limit, domains):
        if domains == ["linkedin.com"]:
            raise RuntimeError("the search service asked for a check")
        return {"results": [{"title": title, "url": url} for title, url in PAGES.get(domains[0], [])]}
    registry.register("web_search", "Public search", {"type": "object"}, "low", "public_web_read", web_search)
    said = []

    def generate(messages, **_options):
        said.append(messages[-1].content)
        return SimpleNamespace(content="UI designer\nweb design\nA very long title nobody uses")
    made = RevenueWorkspace(ledger, registry, SimpleNamespace(generate=generate), output=tmp_path / "artifacts/revenue")
    made.asked = said
    return made


def test_postings_come_first_and_pages_that_list_work_are_named_as_such(workspace, center):
    found = freelance.search(workspace, "web design", {})
    assert [(row["title"], row.get("place", "")) for row in found["results"] if row["kind"] == "posting"] == [
        ("Web Designer", "Brazil"), ("Freelance Web Designer", "Jamaica, India"), ("UI Designer", "Spain"), ("Brand logo developer", "")]
    assert found["also_searched"] == ["ui designer"] and center.asked_for[0][0] == ["web design", "ui designer"]     # its own words and long titles left out
    assert [row["url"] for row in found["results"] if row["kind"] == "page_of_jobs"] == ["https://www.upwork.com/freelance-jobs/logo-design/"]
    assert len(found["gaps"]) == 1 and found["gaps"][0].startswith("LinkedIn: ") and "asked for a check" in found["gaps"][0]
    said = "\n".join(freelance.lines(found))
    assert "1. [Web Designer](https://himalayas.app/companies/x/jobs/3) at Dotted (Himalayas, posted 18 December, remote, Brazil)" in said
    assert "Pages that list such work, from a web search:" in said and "/hire/" not in said and "attacker" not in said
    assert "I also searched for ui designer." in said and "Not searched: LinkedIn" in said and "Check on the page that a job is still open." in said


def test_postings_are_tracked_once(workspace):
    first = freelance.search(workspace, "web design", {"track": True})
    assert first["tracked"]["added"] == 4 and first["tracked"]["already_there"] == 0
    leads = {lead["title"]: lead for lead in workspace.ledger.leads("all")["leads"]}
    assert leads["Freelance Web Designer at Hive"]["notes"] == "Posted 5 December, remote, Jamaica, India" and leads["Freelance Web Designer at Hive"]["source"] == "Himalayas"
    assert "may be closed" in leads["Brand logo developer"]["notes"]
    again = freelance.search(workspace, "web design", {"track": True})
    assert again["tracked"] == {"added": 0, "lead_ids": [], "already_there": 4} and len(workspace.ledger.leads("all")["leads"]) == 4
    assert "I added 0 postings to your leads; 4 were there already" in "\n".join(freelance.lines(again))


@pytest.mark.parametrize("said, places", [
    ("the first two", [1, 2]), ("the first", [1]), ("the first one", [1]), ("them", [1, 2, 3, 4, 5]), ("all of them", [1, 2, 3, 4, 5]), ("these jobs", [1, 2, 3, 4, 5]), ("all 5", [1, 2, 3, 4, 5]),
    ("number 3", [3]), ("number one", [1]), ("1, 3 and 5", [1, 3, 5]), ("the first, 3 and 5", [1, 3, 5]), ("the last two", [4, 5]), ("the last one", [5]), ("the second and the fourth", [2, 4]),
    ("top 3", [1, 2, 3]), ("it", []), ("this one", []), ("both", []), ("Harbour Cafe", None), ("my wife", None)])
def test_which_of_the_list_is_meant(said, places):
    assert freelance._which(said, 5) == places


@pytest.mark.parametrize("text", ["Track freelance jobs for logo design as leads", "Save the freelance jobs for logo design as leads", "keep track of freelance logo design jobs as leads"])
def test_tracking_can_be_said_first(text):
    assert freelance.request(text) == {"goal": "logo design", "data": {"track": True}}


def test_postings_are_picked_from_the_list_above(workspace):
    """"Save these jobs as my leads" after the list was not understood at all (2026-12-23)."""
    listed = "\n".join(freelance.lines(freelance.search(workspace, "web design", {})))
    for text in ("save them to the desktop", "Add Harbour Cafe to my leads", "what are leads?"):
        assert freelance.chosen(text, [listed]) is None
    assert freelance.chosen("save the first two to my leads", ["Paris is the capital of France.", listed]) is None and freelance.chosen("save them to my leads", []) is None
    which = freelance.chosen("save it to my leads", [listed])["say"]
    assert which.startswith("Which of the") and "There is no number 40" in freelance.chosen("add number 40 to my leads", [listed])["say"]
    assert freelance.chosen("the first two", [listed]) is None                                                    # HAYAT had asked nothing
    assert freelance.chosen("the first two", [which, listed]) == freelance.chosen("save the first two to my leads", [which, listed]) != None  # noqa: E711
    assert freelance.chosen("thanks", [which, listed]) is None and freelance.chosen("what is the capital of Peru?", [which, listed]) is None
    picked = freelance.chosen("OK, save the first two to my leads please", [listed])
    assert picked["goal"] == "web design" and len(picked["data"]["postings"]) == 2
    kept = freelance.search(workspace, picked["goal"], picked["data"])
    leads = workspace.ledger.leads("all")["leads"]
    assert kept["tracked"]["added"] == 2 and {lead["url"] for lead in leads} == {row["url"] for row in picked["data"]["postings"]}
    assert all(lead["source"] and lead["notes"] for lead in leads)
    assert "\n".join(freelance.lines(kept)).startswith("I added 2 to your leads.")
    again = freelance.search(workspace, picked["goal"], freelance.chosen("save the first three to my leads", [listed])["data"])
    assert "\n".join(freelance.lines(again)).startswith("I added it to your leads; 2 were there already.") and len(workspace.ledger.leads("all")["leads"]) == 3
    with pytest.raises(ValueError, match="web address"):
        freelance.search(workspace, "web design", {"postings": [{"title": "A job", "url": "javascript:alert(1)"}]})


def test_a_list_and_what_is_kept_of_it_in_the_chat(tmp_path, monkeypatch):
    from app.runtime import build_runtime

    rows = [{"title": f"Logo designer {number}", "company": "Hive", "url": f"https://jobs.example/{number}", "platform": "Himalayas", "posted_at": "2026-12-05", "place": "Brazil", "mode": "remote",
             "pay": "", "kind": "posting", "opening_verified": False} for number in (1, 2, 3)]
    monkeypatch.setattr(freelance, "_from_feeds", lambda *_args: ([dict(row) for row in rows], 0, []))
    monkeypatch.setattr(freelance, "_from_platform", lambda *_args: [])
    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        runtime.business.path, runtime.business.output = tmp_path / "business.db", tmp_path / "out"
        say = lambda text: runtime.assistant.handle(text).response.display_text
        assert "3. [Logo designer 3](https://jobs.example/3) at Hive" in say("Find freelance gigs for logo design")
        assert say("save it to my leads").startswith("Which of the 3?")
        assert say("the first two").startswith("I added 2 to your leads.")
        assert {lead["title"] for lead in runtime.business.leads("all")["leads"]} == {"Logo designer 1 at Hive", "Logo designer 2 at Hive"}
    finally:
        runtime.close()


def test_the_answer_reaches_the_chat(workspace):
    from app.revenue import register_revenue_tools
    register_revenue_tools(workspace.registry, workspace)
    result = workspace.registry.execute("find_freelance_jobs", {"goal": "web design", "data": {"track": True}})
    told = report([{"tool": "find_freelance_jobs", "result": {"success": result.success, "output": result.output}, "verification": {"passed": True}}])
    assert "**Freelance and contract work: web design**" in told and "I added 4 postings to your leads" in told


def test_nothing_found_is_said(workspace):
    found = freelance.search(workspace, "harpsichord tuning", {"platforms": ["contra"], "track": True})
    said = "\n".join(freelance.lines(found))
    assert "I found no posting that says it is freelance or contract work for “harpsichord tuning”." in said
    assert "There was no single posting to track" in said
    with pytest.raises(ValueError, match="platforms must be"):
        freelance.search(workspace, "design", {"platforms": ["elsewhere"]})


def test_other_titles_need_a_brain_and_usable_words():
    assert freelance.other_titles(None, "logo design") == []

    def fails(*_args, **_options):
        raise RuntimeError("no brain")
    assert freelance.other_titles(SimpleNamespace(generate=fails), "logo design") == []
    said = SimpleNamespace(generate=lambda *_args, **_options: SimpleNamespace(content="- Graphic Designer\n- Brand Designer\n- Illustrator"))
    assert freelance.other_titles(said, "logo design") == ["graphic designer", "brand designer"]
    assert freelance.other_titles(SimpleNamespace(generate=lambda *_a, **_o: SimpleNamespace(content="-")), "seamstress") == []
