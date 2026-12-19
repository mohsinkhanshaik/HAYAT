"""Fan-outs that ran without their caller's context now carry it (docs/execution-context.md, the audit table).

Each test runs one real fan-out inside an owner's request (identity, an explicit request, Stop and a research budget)
and records what the work on the other thread saw."""
from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from app.execution import current_context, execution_scope
from app.models.streaming import cancel_events, cancel_scope
from app.research import request_budget


@pytest.fixture
def request_in_flight():
    stop = threading.Event()
    budget = request_budget.RequestBudget(60, 50, lambda: True)
    with execution_scope(principal="LOCAL_OWNER", turn_id="turn-7", explicitly_requested=True), cancel_scope(stop):
        token = request_budget.active.set(budget)
        try:
            yield SimpleNamespace(stop=stop, budget=budget, seen=[], lock=threading.Lock())
        finally:
            request_budget.active.reset(token)


def record(request, *answer):
    """A stand-in for the network that writes down the context it was called in, then answers ``answer``."""
    def call(*_args, **_kwargs):
        context = current_context()
        with request.lock:
            request.seen.append({"thread": threading.current_thread().name, "turn": context.turn_id,
                                 "principal": context.principal, "explicit": context.explicitly_requested,
                                 "stop": request.stop in cancel_events(), "budget": request_budget.active.get()})
        return answer[0] if answer else None
    return call


def assert_all_carried(request, at_least=1):
    assert len(request.seen) >= at_least, request.seen
    off_thread = [row for row in request.seen if row["thread"] != threading.current_thread().name]
    assert off_thread, "the work ran on the caller's own thread, so nothing was tested"
    for row in request.seen:
        assert (row["turn"], row["principal"], row["explicit"], row["stop"]) == ("turn-7", "LOCAL_OWNER", True, True), row
        assert row["budget"] is request.budget, "the research time and request limits must reach the worker"


def test_people_research_sources_read_inside_the_research_limits_with_stop_and_the_robots_choice(request_in_flight):
    from app.research.people_finder import PeopleFinder

    finder = PeopleFinder(get_json=record(request_in_flight, {"items": []}))
    finder.find(role="engineer", field="python", sources=["github", "openalex"], limit=1, seconds=10)
    assert_all_carried(request_in_flight)


def test_the_deep_people_search_reaches_contact_pages_in_the_callers_context(request_in_flight):
    from app.research.people_finder import PeopleFinder

    finder = PeopleFinder(get_json=lambda *_a, **_k: {}, contacts=record(request_in_flight, {"errors": []}))
    people = [{"name": f"Person {number}", "organization": "Example Org", "organization_site": "https://example.org",
               "routes": []} for number in range(3)]
    finder._reach(people)
    assert_all_carried(request_in_flight, at_least=3)


def test_prospect_homepages_are_read_in_the_callers_context(request_in_flight, tmp_path):
    from app.tools.prospects import ProspectFinder

    results = [{"title": f"Sun Co {number}", "url": f"https://sunworks{number}.com/about",
                "snippet": "solar installers"} for number in range(3)]
    finder = ProspectFinder(search=lambda _query, _limit: results, fetch_text=record(request_in_flight, "<title>Sun</title>"),
                            ledger=None, output=tmp_path)
    finder.find("solar installers", limit=3, check_websites=True, save_to_leads=False)
    assert_all_carried(request_in_flight, at_least=3)


def test_account_checks_run_in_the_callers_context(request_in_flight):
    from app.accounts import AccountManager

    accounts = SimpleNamespace(status=lambda name="": {"accounts": [{"key": key, "connected": True}
                                                                   for key in ("github", "notion", "slack")]},
                               check=record(request_in_flight, {"ok": True}))
    AccountManager.check_all(accounts)
    assert_all_carried(request_in_flight, at_least=3)


def test_mail_record_lookups_run_in_the_callers_context(request_in_flight):
    from app.email_check import EmailAddressCheck

    lookup = record(request_in_flight, [])

    def resolve(name, kind):
        lookup()
        return ["10 mail.example.org."] if kind == "MX" else []

    EmailAddressCheck(resolve=resolve).mail_setup("example.org")
    assert_all_carried(request_in_flight, at_least=3)


def test_goal_research_starts_its_searches_as_the_owner_who_asked(request_in_flight):
    from app.dialogue_turn import _start_facet_research

    started = threading.Event()
    seen = record(request_in_flight)

    def start(question, **_options):
        seen()
        started.set()
        # A finished search: the loop reads its status, and a cancelled one ends it (tests/test_stop_reaches_workers.py).
        return SimpleNamespace(status="done", _done=SimpleNamespace(wait=lambda _seconds: True))

    runtime = SimpleNamespace(session=SimpleNamespace(effective_modes=[]), authority=SimpleNamespace(privacy_mode=False),
                              research_jobs=SimpleNamespace(start=start, release=lambda _job: None))
    reply = _start_facet_research(SimpleNamespace(runtime=runtime), "is my plan sound?", ["Is the market growing?"])
    assert "Searching now" in reply
    assert started.wait(5)
    assert_all_carried(request_in_flight)
