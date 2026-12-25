"""A search index that answers about one word of the question has not answered (app/research/on_topic.py, 22 December 2026)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest

from app.research import search as search_module
from app.research.models import SearchResult
from app.research.on_topic import OFF_TOPIC, answering, subject_words


def found(*rows: tuple[str, str]) -> list[SearchResult]:
    return [SearchResult(title, url, "What the page says.", url.split("/")[2], None, index + 1, "fake") for index, (title, url) in enumerate(rows)]


DICTIONARIES = found(("Card - Wikipedia", "https://en.wikipedia.org/wiki/Card"), ("CARD | English meaning", "https://dictionary.cambridge.org/dictionary/english/card"),
                     ("Cardmarket: Buy and Sell Trading Card Games", "https://www.cardmarket.com/en"), ("The Comprehensive Antibiotic Resistance Database", "https://card.mcmaster.ca/"))
CASINOS = found(("Is card counting legal in Atlantic City?", "https://law.example/card-counting-new-jersey"), ("Casinos in New Jersey", "https://nj.example/casinos"))


@pytest.mark.parametrize("query, results, answered, kept", [
    ("card counting legal in New Jersey casinos", DICTIONARIES, False, 0),
    ("card counting legal in New Jersey casinos", CASINOS, True, 2),
    ("card counting legal in New Jersey casinos", [*DICTIONARIES, CASINOS[0]], False, 1),                 # one fits; it is kept
    ("card counting legal in New Jersey casinos", [*DICTIONARIES[:2], *CASINOS], True, 4),                 # a mixed list stays whole
    ("card", DICTIONARIES, True, 4), ("what is a card", DICTIONARIES, True, 4),                            # one word names the subject
    ("best electric bike under 1500", found(*[("Best Buy | Official Online Store", f"https://www.bestbuy.com/{number}") for number in range(4)]), False, 0),
    ("best electric bike under 1500", found(("Best Buy | Official Online Store", "https://www.bestbuy.com/")), True, 1),                          # one result says too little about the list
    ("card counting legal in New Jersey casinos", [SearchResult("Untitled", f"https://a.example/{number}") for number in range(9)], True, 9),       # nothing to judge by
    ("iphone 17 battery capacity", found(("iPhone 17 - Technical Specifications", "https://support.apple.example/iphone-17")), True, 1),
    ("latest rust version release notes", found(("Rust Release Notes", "https://doc.rust-lang.example/releases.html"), ("Rust 1.94 release", "https://blog.example/"), ("CNN", "https://cnn.example/"), ("Fox", "https://fox.example/")), True, 4),
    ("¿qué precio tiene el café en méxico?", found(("Precio del cafe en Mexico hoy", "https://precios.example/cafe")), True, 1),     # accents are not a difference
    ("وزن کم کرنے کا طریقہ", found(("How to lose weight", "https://nhs.example/lose-weight")), True, 1),           # another alphabet is not judged
    ("site:sos.state.tx.us security deposits", found(("Rules", "https://www.sos.state.tx.us/rules"), ("Texas deposits", "https://blog.example/deposits")), True, 1),
    ("site:sos.state.tx.us security deposits", found(("Security deposits in Texas", "https://blog.example/deposits")), False, 0),
    ("card counting legal in New Jersey casinos", [], True, 0),
])
def test_which_answers_are_about_what_was_asked(query, results, answered, kept):
    rows, is_answer = answering(query, results)
    assert (is_answer, len(rows)) == (answered, kept)


COURTS = found(("Court - Wikipedia", "https://en.wikipedia.example/wiki/Court"), ("COURT | English meaning: a case is heard in court", "https://dictionary.example/court"),
               ("Court: what a civil case and a criminal case are", "https://encyclopedia.example/court-law"), ("Supreme Court: today's cases", "https://supremecourt.example/"),
               ("Court records and case files", "https://courts.example/court-records"))


def test_two_words_of_six_in_every_result_are_still_only_its_first_words():
    """Ten pages on what a court is passed for an answer, and "the sources don't say" was the reply (22 December 2026)."""
    question = "court cases where card counters sued a casino"
    assert answering(question, COURTS) == ([], False)
    ruling = found(("Uston v. Resorts: a casino cannot bar a card counter", "https://cases.example/court/uston"))
    assert answering(question, [*COURTS, *ruling]) == ([*COURTS, *ruling], True)                  # together they speak of the question


def test_small_words_years_and_operators_are_not_what_a_page_is_about():
    assert subject_words("What are the best electric bikes of 2026 -site:amazon.com") == ["electric", "bike"]
    assert subject_words("latest news today") == ["news"]


def provider(name, rows):
    return SimpleNamespace(name=name, search=lambda *_: rows)


def test_the_next_index_is_asked_and_the_few_that_fit_are_kept():
    chain = search_module.SearchProviderChain([provider("bing_rss", [*DICTIONARIES, CASINOS[0]]), provider("mwmbl", [CASINOS[1]])])
    rows = chain.search("card counting legal in New Jersey casinos")
    assert [row.url for row in rows] == [CASINOS[1].url, CASINOS[0].url] and [row.rank for row in rows] == [1, 2]
    assert chain.last_errors == [f"bing_rss: {OFF_TOPIC}"]


def test_a_search_answered_only_about_something_else_is_not_a_search_that_found_nothing():
    chain = search_module.SearchProviderChain([provider("bing_rss", DICTIONARIES)])
    assert chain.search("card counting legal in New Jersey casinos") == []
    assert search_module.unreached(chain.last_errors) == [f"bing_rss: {OFF_TOPIC}"]
    from app.research.jobs import plain_errors

    assert plain_errors(chain.last_errors[0]) == f"Bing failed: {OFF_TOPIC}."


def reply(payload, status=200):
    return httpx.Response(status, headers={"content-type": "application/json"}, content=json.dumps(payload).encode(), request=httpx.Request("GET", "https://api.mwmbl.org/"))


@pytest.fixture
def unpaced(monkeypatch):
    monkeypatch.setattr(search_module.MwmblSearch, "_next", 0.0)
    monkeypatch.setattr(search_module.MwmblSearch, "_rest_until", 0.0)
    return []


@pytest.fixture
def clock(monkeypatch, unpaced):
    """A clock that only moves when somebody waits, or when the test moves it."""
    now = SimpleNamespace(time=1000.0, waited=0.0)

    def sleep(seconds):
        now.time += seconds
        now.waited += seconds
    monkeypatch.setattr(search_module, "time", SimpleNamespace(monotonic=lambda: now.time, sleep=sleep))
    return now


def test_nobody_waits_for_an_index_that_cannot_be_reached(monkeypatch, clock):
    """The certificate of 24 December 2026: with the network cut, a search for freelance work took 37 seconds instead of 2."""
    tried = []

    def cut(url, **options):
        tried.append(url)
        raise httpx.ConnectError("no route")
    monkeypatch.setattr(search_module, "_search_get", cut)
    with pytest.raises(httpx.ConnectError):
        search_module.MwmblSearch().search("card counting")
    for _ in range(30):
        with pytest.raises(ValueError, match="could not be reached a moment ago"):
            search_module.MwmblSearch().search("card counting")
    assert len(tried) == 1 and clock.waited == 0
    clock.time += search_module.MwmblSearch.UNREACHED_SECONDS
    monkeypatch.setattr(search_module, "_search_get", lambda url, **options: reply({"results": [{"url": "https://a.example/x", "title": "A"}]}))
    assert [row.title for row in search_module.MwmblSearch().search("card counting")] == ["A"]


def test_a_fault_of_the_index_itself_is_not_asked_about_again_at_once(monkeypatch, clock):
    tried = []
    monkeypatch.setattr(search_module, "_search_get", lambda url, **options: tried.append(url) or reply({}, 503))
    with pytest.raises(httpx.HTTPStatusError):
        search_module.MwmblSearch().search("card counting")
    with pytest.raises(ValueError, match="fault of its own a moment ago"):
        search_module.MwmblSearch().search("card counting")
    assert len(tried) == 1


def test_a_job_of_many_searches_takes_only_a_few_of_the_free_requests(monkeypatch, clock):
    sent = []
    monkeypatch.setattr(search_module, "_search_get", lambda url, **options: sent.append(url) or reply({"results": []}))
    refused = 0
    for _ in range(30):
        try:
            search_module.MwmblSearch().search("card counting")
        except ValueError as problem:
            assert "often enough for this minute" in str(problem)
            refused += 1
    assert len(sent) == search_module.MwmblSearch.BURST and refused == 30 - len(sent)
    assert clock.waited < search_module.MwmblSearch.BURST                    # and not half a minute of waiting
    clock.time += search_module.MwmblSearch.BURST_SECONDS
    search_module.MwmblSearch().search("card counting")
    assert len(sent) == search_module.MwmblSearch.BURST + 1


@pytest.mark.parametrize("kind", ["refused", "timeout", "server_error", "changed_schema"])
def test_thirty_searches_without_a_network_end_at_once_and_say_that_nothing_was_searched(monkeypatch, unpaced, kind):
    from app.evaluation.certification import network_cut

    waits = []
    monkeypatch.setattr(search_module.time, "sleep", waits.append)
    monkeypatch.delenv("AI_SEARXNG_URL", raising=False)
    chain = search_module.build_search_provider({})
    with network_cut(kind):
        for number in range(30):
            assert chain.search(f"solar installers {number}") == []
            assert search_module.unreached(chain.last_errors)
    assert sum(waits) <= 6


def test_mwmbl_is_read_once_a_second_and_never_for_a_site_filter(monkeypatch, unpaced):
    pauses = []
    monkeypatch.setattr(search_module.time, "sleep", pauses.append)
    monkeypatch.setattr(search_module, "_search_get", lambda url, **options: reply({"results": [{"url": "https://a.example/x", "title": "A", "content": "b"}, {"url": "ftp://no"}, None]}))
    first = search_module.MwmblSearch()
    assert [(row.title, row.snippet, row.provider, row.domain) for row in first.search("card counting")] == [("A", "b", "mwmbl", "a.example")]
    search_module.MwmblSearch().search("card counting")                                      # another object: the same address and the same pace
    assert len(pauses) == 1 and 0 < pauses[0] <= 1
    assert first.supports("card counting") and not first.supports("site:nj.gov casinos") and not first.supports("(site:a.com OR site:b.com) casinos")


def test_mwmbl_rests_once_its_free_requests_are_used(monkeypatch, unpaced):
    sent = []
    monkeypatch.setattr(search_module, "_search_get", lambda url, **options: sent.append(url) or reply({}, 429))
    for _ in range(2):
        with pytest.raises(ValueError, match="free Mwmbl requests are used up"):
            search_module.MwmblSearch().search("card counting")
    assert len(sent) == 1
    monkeypatch.setattr(search_module.MwmblSearch, "_rest_until", 0.0)
    monkeypatch.setattr(search_module.MwmblSearch, "_next", 0.0)
    monkeypatch.setattr(search_module, "_search_get", lambda url, **options: reply({"detail": "changed"}))
    with pytest.raises(ValueError, match="no results list"):
        search_module.MwmblSearch().search("card counting")


def test_the_free_indexes_are_asked_in_this_order(monkeypatch):
    monkeypatch.delenv("AI_SEARCH_PROVIDER", raising=False)
    monkeypatch.delenv("AI_SEARXNG_URL", raising=False)
    assert [item.name for item in search_module.build_search_provider({}).providers][:3] == ["duckduckgo_html", "bing_rss", "mwmbl"]
    assert [item.name for item in search_module.build_search_provider({"search_provider": "duckduckgo"}).providers] == ["duckduckgo_html"]
