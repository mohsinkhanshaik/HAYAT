"""The owner's robots.txt choice (asked for on 2026-11-20).

With "skip_for_owner", research the owner asks for (desktop or phone) reads pages a robots.txt closes. HAYAT's
unattended work (background learning, schedules, internal maintenance) and anything caused by untrusted content
keeps obeying robots.txt, and nothing that is an access control changes. Turning robots.txt off needs the owner's
approval; turning it back on never does. Every page here is served by an httpx MockTransport.
"""
import httpx
import pytest

from app.execution import execution_scope
from app.research import access_routes, fetcher as fetcher_module
from app.research.access import diagnose
from app.research.access_routes import (AccessNote, AccessRecovery, access_report_lines, access_request,
                                        apply_settings, check_access, owner_settings, robots_waived)
from app.research.extractor import ContentExtractor
from app.research.fetcher import PublicFetcher, RobotsDisallowed
from app.research.knowledge import KnowledgeStore

AGENT = "AI-Research/1.0 (+local personal assistant)"
CLOSED = "https://closed.example.org/widget-limits"
PAGE = (b"<html><head><title>Widget limits</title></head><body><article><h1>Widget limits</h1>"
        + b"<p>The widget limits explain how many widget requests a minute are accepted.</p>" * 30
        + b"</article></body></html>")


@pytest.fixture(autouse=True)
def settings_file(monkeypatch, tmp_path):
    path = tmp_path / "research-access.json"
    monkeypatch.setattr(access_routes, "SETTINGS_FILE", path)
    return path


def closed_site(log):
    def handler(request):
        log.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return httpx.Response(200, content=PAGE, headers={"content-type": "text/html; charset=utf-8"})
    return handler


def fetcher_for(monkeypatch, handler):
    fetcher = PublicFetcher(AGENT, delay=0)
    fetcher.client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(fetcher_module, "validate_public_url", lambda url, **_kwargs: url)
    monkeypatch.setattr(fetcher_module.time, "sleep", lambda seconds: None)
    return fetcher


def choose(value):
    access_routes.save_owner_settings({**owner_settings(), "robots": value})


class Broker:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def authorize(self, tool, reason, arguments):
        self.asked.append((tool, reason, arguments))
        return self.answer


class Research:
    def refresh_identity(self):
        return AGENT


def test_robots_txt_is_obeyed_by_default(monkeypatch):
    log = []
    fetcher = fetcher_for(monkeypatch, closed_site(log))
    assert owner_settings()["robots"] == "obey" and not robots_waived()
    with pytest.raises(RobotsDisallowed):
        fetcher.fetch(CLOSED)
    assert log == ["/robots.txt"]


#: What marks a read as the owner's: a desktop or phone turn (the assistant binds turn_id; research jobs carry it), an
#: owner principal, or an explicit request such as the Searches window.
FOR_THE_OWNER = [{"turn_id": "turn-1"}, {"principal": "LOCAL_OWNER"}, {"principal": "REMOTE_OWNER", "turn_id": "turn-2"},
                 {"explicitly_requested": True}]
#: Unattended work. The last is a background loop that binds no scope at all (source discovery runs that way).
UNATTENDED = [{"principal": "BACKGROUND_LEARNER"}, {"principal": "SYSTEM_INTERNAL"},
              {"principal": "UNTRUSTED_EXTERNAL_CONTENT", "turn_id": "turn-3"},
              {"principal": "BACKGROUND_LEARNER", "explicitly_requested": True}, {}]


@pytest.mark.parametrize("scope", FOR_THE_OWNER)
def test_a_read_for_the_owner_takes_a_page_robots_txt_closes(monkeypatch, scope):
    choose("skip_for_owner")
    log = []
    fetcher = fetcher_for(monkeypatch, closed_site(log))
    with execution_scope(**scope):
        assert robots_waived()
        resource = fetcher.fetch(CLOSED)
    assert resource.status_code == 200 and b"widget limits" in resource.content
    assert log == ["/widget-limits"]            # robots.txt was not even asked for


@pytest.mark.parametrize("scope", UNATTENDED)
def test_unattended_work_keeps_obeying_robots_txt(monkeypatch, scope):
    choose("skip_for_owner")
    log = []
    fetcher = fetcher_for(monkeypatch, closed_site(log))
    with execution_scope(**scope):
        assert not robots_waived()
        with pytest.raises(RobotsDisallowed):
            fetcher.fetch(CLOSED)
    assert "/widget-limits" not in log


def test_a_broken_settings_file_means_robots_txt_is_obeyed(settings_file):
    settings_file.write_text('{"robots": "skip_for_owner", "domains": [', encoding="utf-8")
    assert owner_settings()["robots"] == "obey" and not robots_waived()
    settings_file.write_text('{"robots": "whatever"}', encoding="utf-8")
    assert owner_settings()["robots"] == "obey"


def test_a_remembered_robots_refusal_no_longer_blocks_the_owners_read(monkeypatch, tmp_path):
    store = KnowledgeStore(tmp_path / "k.db")
    store.initialize()
    store.remember_access(AccessNote(diagnose(RobotsDisallowed(CLOSED, "Disallow: /"), CLOSED)).to_dict(),
                          "2999-01-01T00:00:00+00:00")
    recovery = AccessRecovery(fetcher_for(monkeypatch, closed_site([])), ContentExtractor(), store)
    with execution_scope(turn_id="turn-1"):
        assert recovery.remembered(CLOSED).diagnosis.kind == "robots_disallowed"
        assert not recovery.allows_browser(CLOSED)
        choose("skip_for_owner")
        assert recovery.remembered(CLOSED) is None and recovery.allows_browser(CLOSED)
    with execution_scope(principal="BACKGROUND_LEARNER"):
        assert recovery.remembered(CLOSED) is not None


def research_manager(monkeypatch, tmp_path, log):
    from app.research.manager import ResearchManager
    from app.research.models import SearchResult

    class Search:
        def search(self, query, limit=10, recency=None, domains=None):
            return [SearchResult("Widget limits", CLOSED, "widget limits", "closed.example.org", rank=1,
                                 provider="fake", quality=.9)]

    settings = {"database": str(tmp_path / "knowledge.db"), "user_agent": AGENT, "respect_robots_txt": True,
                "max_concurrency": 1, "model_synthesis": False, "second_look": False,
                "budgets": {"fast": {"searches": 1, "pages": 1, "max_seconds": 30, "max_bytes": 5_000_000}}}
    manager = ResearchManager(settings, model=None, search_provider=Search(),
                              knowledge=KnowledgeStore(tmp_path / "knowledge.db"))
    manager.fetcher.close()
    manager.fetcher = fetcher_for(monkeypatch, closed_site(log))
    return manager


def test_a_research_run_reads_the_closed_page_for_the_owner_only(monkeypatch, tmp_path):
    log = []
    manager = research_manager(monkeypatch, tmp_path, log)
    try:
        with execution_scope(principal="BACKGROUND_LEARNER"):
            learner = manager.research("widget limits", "fast", remember=False)
        assert not learner.sources
        assert learner.trace["access"][0]["diagnosis"]["kind"] == "robots_disallowed"
        choose("skip_for_owner")
        with execution_scope(principal="BACKGROUND_LEARNER"):
            assert not manager.research("widget limits", "fast", remember=False).sources
        assert "/widget-limits" not in log
        # A loop with no scope at all is not the owner either.
        assert not manager.research("widget limits", "fast", remember=False).sources
        with execution_scope(turn_id="turn-1"):
            owner = manager.research("widget limits", "fast", remember=False)
        assert [source.final_url for source in owner.sources] == [CLOSED]
        assert not owner.trace["access"]
    finally:
        manager.close()


def test_the_access_check_says_robots_txt_closes_it_and_that_the_owner_chose_to_read_it(monkeypatch, tmp_path):
    manager = research_manager(monkeypatch, tmp_path, [])
    try:
        with execution_scope(turn_id="turn-1"):
            refused = check_access(manager, CLOSED)
            assert not refused["readable"] and refused["diagnosis"]["kind"] == "robots_disallowed"
            assert refused["robots"]["waived"] is False
            choose("skip_for_owner")
            allowed = check_access(manager, CLOSED)
        assert allowed["readable"] and allowed["robots"]["allows"] is False and allowed["robots"]["waived"] is True
        assert any("you chose not to apply it to research you ask for" in line for line in access_report_lines(allowed))
    finally:
        manager.close()


def test_turning_robots_txt_off_needs_the_owners_yes_and_turning_it_back_on_never_does():
    refused = Broker(False)
    with pytest.raises(PermissionError, match="approval"):
        apply_settings(Research(), robots="skip_for_owner", approvals=refused)
    assert owner_settings()["robots"] == "obey" and len(refused.asked) == 1
    with pytest.raises(PermissionError):
        apply_settings(Research(), robots="skip_for_owner")          # no approval broker at all: refused
    approved = Broker(True)
    value = apply_settings(Research(), robots="skip_for_owner", approvals=approved)
    assert value["robots"] == "skip_for_owner" and "background" in " ".join(value["changes"])
    asked_again = Broker(False)
    assert apply_settings(Research(), robots="skip_for_owner", approvals=asked_again)["robots"] == "skip_for_owner"
    assert asked_again.asked == []                                   # already chosen: nothing to approve
    silent = Broker(False)
    assert apply_settings(Research(), robots="obey", approvals=silent)["robots"] == "obey" and silent.asked == []
    with pytest.raises(ValueError):
        apply_settings(Research(), robots="ignore")


def test_the_settings_report_states_the_robots_choice():
    shown = access_routes.report([{"tool": "research_access_settings", "result": {"success": True,
                                                                                  "output": apply_settings(Research())}}])
    assert "robots.txt: obeyed for every read" in shown
    choose("skip_for_owner")
    shown = access_routes.report([{"tool": "research_access_settings", "result": {"success": True,
                                                                                  "output": apply_settings(Research())}}])
    assert "not applied to research you ask for" in shown and "background" in shown


@pytest.mark.parametrize("text,value", [
    ("allow robot.txt", "skip_for_owner"),
    ("allow robots.txt", "skip_for_owner"),
    ("Ignore robots.txt", "skip_for_owner"),
    ("please stop obeying robots.txt", "skip_for_owner"),
    ("don't follow robots.txt for my research", "skip_for_owner"),
    ("obey robots.txt again", "obey"),
    ("respect robots.txt", "obey"),
    ("follow robots.txt again", "obey"),
])
def test_chat_phrasings_set_the_robots_choice(text, value):
    assert access_request(text) == {"tool": "research_access_settings", "arguments": {"robots": value}}


def test_the_settings_tool_offers_the_choice_with_both_values_only():
    class Registry:
        approvals = None

        def __init__(self):
            self.tools = {}

        def register(self, name, description, schema, risk, permission, handler):
            self.tools[name] = (description, schema, handler)

    registry = Registry()
    access_routes.register_access_tools(registry, Research())
    description, schema, _handler = registry.tools["research_access_settings"]
    assert schema["properties"]["robots"]["enum"] == ["obey", "skip_for_owner"]
    assert "robots" in description and "approval" in description


def test_a_crawl_that_follows_links_by_itself_keeps_obeying_robots_txt(monkeypatch):
    from app.research.access_routes import crawling
    from app.research.crawler import BoundedCrawler

    choose("skip_for_owner")
    log = []
    fetcher = fetcher_for(monkeypatch, closed_site(log))
    with execution_scope(turn_id="turn-1"):
        assert robots_waived()
        with crawling():
            assert not robots_waived()
        assert robots_waived()                       # the marker ends with the crawl
        sources, errors = BoundedCrawler(fetcher, ContentExtractor()).crawl(CLOSED, "widget limits", max_pages=2,
                                                                           max_depth=1)
    assert not sources and any("robots.txt" in error for error in errors)
    assert "/widget-limits" not in log
