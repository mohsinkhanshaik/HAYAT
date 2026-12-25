"""Onion pages, single pages through Tor, and what is asked about onion sites (app/research/onion.py, onion_directory.py)."""
from __future__ import annotations

import base64
import hashlib
from types import SimpleNamespace

import httpx
import pytest

from app.intent.router import IntentRouter
from app.research import linked_pages as pages
from app.research.fetcher import RobotsDisallowed
from app.research.onion import OnceThroughTor, is_onion, onion_problem, parse_onion_request, reader_for
from app.research.onion_directory import OnionDirectory, report, request
from app.research.page_data import PageData
from app.session import SessionState
from tests.test_linked_pages import Fetcher, research

PROXY = "socks5://127.0.0.1:9"


def address(seed: int) -> str:
    """A complete v3 onion address (its check letters fit), of nobody."""
    key = bytes([seed]) * 32
    check = hashlib.sha3_256(b".onion checksum" + key + b"\x03").digest()[:2]
    return base64.b32encode(key + check + b"\x03").decode().lower() + ".onion"


NEWS = f"http://{address(1)}/"
PAGE = "<html><head><title>The Sample Post</title><meta name='description' content='News without tracking.'></head><body><main><h1>Today</h1><p>" + "The harbour reopened. " * 30 + "</p></main></body></html>"


class ThroughTor(Fetcher):
    route_kind = "tor"

    def _route(self):
        return PROXY, 0


def with_tor(answers, direct=None):
    """HAYAT's research on the direct route, with Tor to be had for single pages; what each of the two was asked for."""
    held = research(direct or {})
    held.brought_up = []
    held.tor_once = lambda: held.brought_up.append(1) or PROXY
    held.once_through_tor = ThroughTor(answers)
    return held


# ---------------------------------------------------------------------- which route
def test_an_onion_address_goes_through_tor_and_everything_else_keeps_its_route():
    held = with_tor({})
    assert reader_for(held, "https://example.com/") is held.fetcher and not held.brought_up
    assert reader_for(held, NEWS) is held.once_through_tor and reader_for(held, "https://example.com/", True) is held.once_through_tor
    held.fetcher.route_kind = "tor"                                                                 # the mask is on: HAYAT's own reader goes through it already
    assert reader_for(held, NEWS) is held.fetcher
    held = research({})
    with pytest.raises(PermissionError):
        reader_for(held, NEWS)
    held.tor_once = lambda: PROXY
    once = reader_for(held, NEWS)
    assert isinstance(once, OnceThroughTor) and once.route_kind == "tor" and "@" not in once.user_agent and reader_for(held, NEWS) is once
    assert once.request_allowed() is True and is_onion(address(2)) and not is_onion("https://onion.example.com/")


def test_the_page_is_read_and_the_reply_says_how_and_whose_it_is():
    held = with_tor({NEWS: PAGE})
    held.vouch_onion = lambda url: {"verdict": "listed", "site": {"name": "The Sample Post"}, "text": "Listed"}
    page = pages.PageReader(held).read(NEWS)
    assert "harbour reopened" in page["content"] and page["through_tor"] and held.fetcher.asked == [] and held.once_through_tor.asked == [NEWS]
    said = pages.said_of_sources([_event(page)])
    assert "Read just now through Tor: [The Sample Post]" in said and "This is The Sample Post's own onion address" in said
    assert pages.PageReader(held).read(address(1) + "/")["title"] == "The Sample Post"                      # without http:// it is still http
    held.vouch_onion = lambda url: {"verdict": "unknown"}
    assert "Nothing shows who runs this onion site" in pages.said_of_sources([_event(pages.PageReader(held).read(NEWS))])
    held.vouch_onion = lambda url: 1 / 0                                                              # the directory could not be had: the page still stands
    assert pages.PageReader(held).read(NEWS)["onion"]["verdict"] == "unknown"


def _event(page):
    return {"tool": pages.TOOL_NAME, "arguments": {"url": page["url"]}, "result": {"success": True, "output": page}, "verification": {"passed": True}}


def test_a_copy_of_a_known_address_is_named_before_the_answer():
    held = with_tor({NEWS: PAGE})
    held.vouch_onion = lambda url: {"verdict": "lookalike", "site": {"name": "The Sample Post"}, "text": "Warning: this looks like The Sample Post's address but is a different one."}
    event = _event(pages.PageReader(held).read(NEWS))
    assert pages.warned_of([event]).startswith("Warning: this looks like") and "own onion address" not in pages.said_of_sources([event])


@pytest.mark.parametrize("failure, said", [
    (RobotsDisallowed(NEWS, "ProxyError", unreachable=True), "did not answer through Tor"),
    (httpx.ProxyError("Host unreachable"), "did not answer through Tor"), (httpx.ReadTimeout("slow"), "did not answer through Tor"), (OSError("closed"), "did not answer through Tor"),
])
def test_an_onion_site_that_is_offline_is_said_to_be(failure, said):
    held = with_tor({NEWS: failure})
    with pytest.raises(pages.PageUnread, match=said):
        pages.PageReader(held).read(NEWS)
    assert held.fetcher.asked == []


def test_a_mistyped_address_starts_no_tor():
    held = with_tor({})
    wrong = NEWS.replace(address(1)[:3], "zzz", 1)
    with pytest.raises(pages.PageUnread, match="typing mistake"):
        pages.PageReader(held).read(wrong)
    with pytest.raises(pages.PageUnread, match="not a complete onion address"):
        pages.PageReader(held).read("http://expyuzz4wqqyqhjn.onion/")
    assert not held.brought_up and onion_problem(NEWS) == ""


def test_a_page_asked_for_through_tor_is_never_read_without_it():
    site = "https://shop.example/terms"
    held = with_tor({site: PAGE}, direct={site: PAGE})
    page = pages.PageReader(held).read(site, True)
    assert page["through_tor"] and "onion" not in page and held.fetcher.asked == []
    held = with_tor({}, direct={site: PAGE})
    with pytest.raises(pages.PageUnread, match="I did not try it without Tor"):
        pages.PageReader(held).read(site, True)
    held.tor_once = lambda: (_ for _ in ()).throw(PermissionError('Tor is not set up yet: say "set up tor" first (about 21 MB).'))
    with pytest.raises(pages.PageUnread, match="you asked for it through Tor, and that did not work: Tor is not set up yet"):
        pages.PageReader(held).read(site, True)
    assert held.fetcher.asked == []


def test_the_rows_of_an_onion_page_come_through_tor_too():
    table = "<table><tr><th>Name</th><th>Price</th></tr>" + "".join(f"<tr><td>Item {n}</td><td>£{n}.00</td></tr>" for n in range(1, 6)) + "</table>"
    held = with_tor({NEWS: f"<html><head><title>List</title></head><body>{table}</body></html>"})

    class Reads(ThroughTor):
        def fetch(self, url, max_bytes=None, accept=None):
            return super().fetch(url, max_bytes)
    held.once_through_tor = Reads(held.once_through_tor.answers)
    reader = PageData(held.fetcher)
    reader.reader_for = lambda url: reader_for(held, url)
    assert len(reader.read(address(1) + "/")["rows"]) == 5 and held.fetcher.asked == []


# ---------------------------------------------------------------------- what is said
def routed(text):
    return IntentRouter(None).route(text, SessionState())


@pytest.mark.parametrize("text, masked, asked", [
    (f"what does {NEWS} say about the harbour?", False, f"what does {NEWS} say about the harbour?"), (f"open {NEWS}", False, pages.WHOLE_PAGE),
    ("read https://example.com/terms through Tor", True, pages.WHOLE_PAGE),
    ("does https://example.com/terms mention refunds? read it over tor", True, "does https://example.com/terms mention refunds? read it"),
])
def test_page_questions_with_tor_are_read_as_such(text, masked, asked):
    known = routed(text).entities
    assert known["modality"] == pages.MODALITY and known["asked"] == asked and bool(known.get("through_tor")) is masked
    plan = pages.direct_plan(SimpleNamespace(entities=known), {pages.TOOL_NAME})
    assert plan[0]["arguments"].get("through_tor", False) is masked


@pytest.mark.parametrize("text, query", [
    ("What onion address does the BBC have?", "BBC"), ("does the New York Times have an onion site?", "New York Times"), ("what is Facebook's onion link?", "Facebook"),
    ("give me the DuckDuckGo onion link", "DuckDuckGo"), ("is Reddit on the dark web?", "Reddit"), ("does bbc.com have a tor version?", "bbc"), ("find the onion site of The Guardian", "Guardian"),
    ("what are the best onion sites?", ""), ("show me some safe onion sites", ""),
])
def test_whose_onion_site_is_asked_for(text, query):
    assert request(text) == {"query": query}
    assert routed(text).entities.get("modality") == "onion_sites"


@pytest.mark.parametrize("text", ["how do i find an onion site?", "do you have an onion site?", "are onion sites safe?", "what is an onion site?", "what is tor?", "is the dark web dangerous?", "are you on tor?",
                                  "how do I cut an onion?", "what is the best onion soup recipe?"])
def test_general_questions_are_no_look_up(text):
    assert request(text) is None


def test_an_organisation_that_is_not_listed_gets_no_invented_address():
    told = report([{"tool": "onion_sites", "result": {"success": True, "output": {"onion_sites_view": True, "query": "Reddit", "directory": [], "categories": [("News", 9)]}}}])
    assert 'lists no onion site for "Reddit"' in told and "I name none" in told and ".onion" not in told


def test_an_onion_link_is_checked_against_the_directory_not_as_an_ordinary_link():
    assert request(f"is this onion link real? {NEWS}") == {"check_url": NEWS}
    assert routed(f"is this onion link real? {NEWS}").entities.get("modality") == "onion_sites"
    assert routed("is https://examp1e.com safe?").entities.get("modality") == "link_check"
    known = OnionDirectory(None)
    known._sites = [{"name": "The Sample Post", "url": NEWS, "category": "News", "about": "News.", "proof": "https://sample.example/onion", "up": 9, "checks": 10}]
    assert known.check(NEWS)["verdict"] == "listed" and known.check(f"http://{address(1)[:6]}{address(7)[6:]}")["verdict"] == "lookalike"


@pytest.mark.parametrize("text, query", [
    ("what is on the dark web about data leaks?", "data leaks"), ("is there anything on the dark web about hospital data?", "hospital data"), ("search tor for whistleblower sites", "whistleblower sites"),
    ("look for press freedom on tor", "press freedom"), ("what suspicious activity is on the dark web", "suspicious activity"), ("what's on the dark web?", "notable public onion services and recent activity"),
    ("what is new on the dark web?", "notable public onion services and recent activity"), ("what is the dark web used for?", None), ("how do i get on the dark web?", None),
])
def test_the_topic_of_a_dark_web_search(text, query):
    assert parse_onion_request(text) == query


@pytest.mark.parametrize("said, arguments", [
    ("what onion sites are there for news?", {"query": "", "category": "News"}), ("which newspapers have an onion site?", {"query": "", "category": "News"}), ("list onion news sites", {"query": "", "category": "News"}),
    ("which news sites have an onion address?", {"query": "", "category": "News"}), ("what tor sites exist for whistleblowers?", {"query": "", "category": "SecureDrop"}), ("are there any onion links for whistleblowing?", {"query": "", "category": "SecureDrop"}), ("what onion sites are there?", {"query": ""}),
    ("which vpn has an onion site?", {"query": "vpn"}), ("best onion sites", {"query": ""}),
])
def test_a_kind_of_onion_site_is_looked_up_in_the_verified_list(said, arguments):
    """These went to a web search, whose onion addresses are as likely a thief's copy (2026-12-22)."""
    from app.intent.router import IntentRouter
    from app.research.onion_directory import request
    from app.session import SessionState

    assert request(said) == arguments
    routed = IntentRouter(None).route(said, SessionState())
    assert routed.entities.get("modality") == "onion_sites", routed


def test_a_question_about_onions_is_no_look_up():
    from app.research.onion_directory import request

    assert [said for said in ("what is an onion site?", "what are onion sites?", "what onion soup is best?", "which onions are there for soup?", "how do onion sites work?", "are onion sites legal?") if request(said)] == []
