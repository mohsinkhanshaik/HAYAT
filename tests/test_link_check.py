"""Whether a link can be trusted: the address, the public records, the page, and what is asked in chat (app/link_check.py)."""
from __future__ import annotations

import base64
import json
import struct
from datetime import UTC, datetime
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app import link_check as links
from app.known_names import KNOWN, OPEN_HOSTS, RESERVED
from app.link_check import LinkCheck, belongs, link_check_request, links_in, owner_of, read_address, report, report_lines, steps
from app.research.fetcher import RobotsDisallowed

NOW = datetime(2026, 12, 22, 12, tzinfo=UTC).timestamp()


def _wire(numbers, code=0):
    """A DNS answer as RFC 8484 services send it: one question, one address record each."""
    name = b"\x04shop\x07example\x00"
    body = struct.pack(">HHHHHH", 0, 0x8180 | code, 1, len(numbers), 0, 0) + name + struct.pack(">HH", 1, 1)
    for number in numbers:
        body += b"\xc0\x0c" + struct.pack(">HHIH", 1, 1, 60, 4) + bytes(int(part) for part in number.split("."))
    return body


class Web:
    """The registry, the Internet Archive, the name services and the pages, as they would answer."""

    def __init__(self, registered=None, saved=None, blocked=(), missing=(), pages=None, forwards=None, closed=()):
        self.registered, self.saved, self.blocked, self.missing = registered or {}, saved or {}, set(blocked), set(missing)
        self.pages, self.forwards, self.closed, self.asked = pages or {}, forwards or {}, set(closed), []

    def fetch(self, url, most=0, kinds=None, headers=None, timeout=None):
        self.asked.append(url)
        parts = urlsplit(url)
        query = {name: values[0] for name, values in parse_qs(parts.query).items()}
        if url == LinkCheck.TABLE:
            return SimpleNamespace(content=json.dumps({"services": [[["com", "top", "example"], ["https://rdap.example/"]], [["uk"], ["https://closed.example/"]]]}).encode())
        if parts.hostname == "closed.example":
            raise RobotsDisallowed("robots.txt")
        if parts.hostname == "rdap.example":
            site = parts.path.rsplit("/", 1)[-1]
            if site not in self.registered:
                raise httpx.HTTPStatusError("missing", request=httpx.Request("GET", url), response=httpx.Response(404))
            return SimpleNamespace(content=json.dumps({
                "events": [{"eventAction": "registration", "eventDate": self.registered[site] + "T00:00:00Z"}] if self.registered[site] else [],
                "entities": [{"roles": ["registrar"], "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "Names Ltd"]]],
                              "entities": [{"roles": ["abuse"], "vcardArray": ["vcard", [["email", {}, "text", "abuse@names.example"]]]}]}]}).encode())
        if parts.hostname == "web.archive.org":
            stamp = self.saved.get(query["url"])
            return SimpleNamespace(content=json.dumps([["timestamp"], [stamp]] if stamp else []).encode())
        if parts.hostname in {"cloudflare-dns.com", "security.cloudflare-dns.com"}:
            host = query["name"]
            if host in self.missing:
                return SimpleNamespace(content=json.dumps({"Status": 3}).encode())
            number = "0.0.0.0" if host in self.blocked and parts.hostname.startswith("security") else "203.0.113.7"
            return SimpleNamespace(content=json.dumps({"Status": 0, "Answer": [{"type": 1, "data": number}]}).encode())
        if parts.hostname in {"doh.cleanbrowsing.org", "freedns.controld.com"}:
            asked = base64.urlsafe_b64decode(query["dns"] + "=" * (-len(query["dns"]) % 4))
            host, at = [], 12
            while asked[at]:
                host.append(asked[at + 1:at + 1 + asked[at]].decode())
                at += asked[at] + 1
            refused = ".".join(host) in self.blocked
            return SimpleNamespace(content=_wire([], 3) if refused and "cleanbrowsing" in url else _wire(["0.0.0.0" if refused else "203.0.113.7"]))
        if url in self.pages:
            return SimpleNamespace(content=self.pages[url].encode(), final_url=url)
        raise httpx.ConnectError("no such page")

    def forwards_to(self, url, timeout=None):
        self.asked.append(url)
        if url in self.closed:
            raise RobotsDisallowed("robots.txt")
        return self.forwards.get(url, "")


def _check(link, web=None, **more):
    return LinkCheck(web or Web(registered={read_address(link)["site"]: "2001-05-04"}), clock=lambda: NOW).check(link, **more)


# ---------------------------------------------------------------------- finding and reading addresses
def test_links_are_found_as_people_write_them():
    text = "Pay at hxxps://bad[.]site/a, or www.shop.example/x. See evri-help.info; not invoice.pdf, node.js, e.g. this, or me@mail.com."
    assert links_in(text) == ["hxxps://bad.site/a", "www.shop.example/x", "evri-help.info"]
    assert links_in("Open report.zip and run setup.exe, main.py or run.sh") == [] and links_in("allegro.pl") == ["allegro.pl"]
    assert read_address("hxxps://bad[.]site/a")["host"] == "bad.site"


@pytest.mark.parametrize("link, weight, says", [
    ("https://paypal.com.verify.top/login", 3, "stands only in front: this address belongs to verify.top"),
    ("paypa1.com", 3, "written to look like paypal.com"),
    ("https://xn--pypal-4ve.com", 3, "Cyrillic letters"),
    ("https://www.paypal.com@evil.top/a", 3, "before the @ is decoration"),
    ("https://shop.example/invoice.pdf.exe", 3, "dressed up as a document"),
    ("https://shop.example/tool.scr", 2, "It downloads a program"),
    ("javascript:alert(1)", 3, "It is no web address"),
    ("http://8.8.8.8/bank", 2, "a bare number"),
    ("https://shop.example:8081/a", 1, "unusual port 8081"),
    ("https://secure-hsbc-login.com", 2, "the name HSBC in it"),
    ("https://paypal.xyz", 2, "with another ending"),
    ("https://invoice.zip", 2, "looks like a file"),
    ("https://docs.google.com/forms/d/abc", 1, "something a user put up on docs.google.com"),
    ("https://3g2upl4pq6kufc4m.onion/", 1, "an onion address"),
])
def test_what_an_address_gives_away(link, weight, says):
    signs = read_address(link)["signs"]
    assert any(says in sign["text"] and sign["weight"] == weight for sign in signs), signs


@pytest.mark.parametrize("link", ["https://www.paypal.com/uk/home", "bbc.co.uk", "https://www.royalmail.com/track-your-item", "https://github.com/settings/keys", "https://en.wikipedia.org/wiki/Phishing", "https://www.nhs.uk/nhs-services/",
                                  "https://www.papal.com", "https://www.striped.org", "https://www.trevor.com", "https://www.boots.com", "https://myaccount.google.com/notifications"])
def test_real_names_and_ordinary_words_raise_nothing(link):
    assert not [sign for sign in read_address(link)["signs"] if sign["weight"]]


def test_owners_reserved_endings_and_home_devices():
    assert owner_of("smile.amazon.co.uk").name == "Amazon" and owner_of("amazon-help.com") is None
    assert owner_of("www.gov.uk").name == "GOV.UK" and owner_of("youtube.com").name == "YouTube", "a shared address goes to the one it is named after"
    assert any("nhs.uk" in fact for fact in read_address("https://leeds.nhs.uk")["facts"])
    home = read_address("http://192.168.1.1/admin")
    assert home["public"] is False and "home or office network" in home["facts"][0]
    assert read_address("http://3232235777")["public"] is False             # 192.168.1.1 written as one number


def test_the_list_of_names_is_sound():
    for known in KNOWN:
        assert known.own in known.domains and known.name, known
        assert len(known.domains) == len(set(known.domains)), known
        for domain in known.domains:
            assert domain == domain.lower() and "/" not in domain and ("." in domain or domain.isalpha()), domain   # "barclays" and "sbi" are endings of their own
            assert belongs(domain, known) and belongs("www." + domain, known)
    names = {known.name: known for known in KNOWN}
    assert belongs("www.gov.uk", names["HMRC"]) and belongs("www.gov.uk", names["DVLA"]), "names may share an address"
    assert not belongs("gov.uk.refund.top", names["HMRC"]) and not belongs("notpaypal.com", names["PayPal"])
    assert {domain for known in KNOWN for domain in known.domains} & {ending for ending, _who in RESERVED} <= {"gov.uk", "nhs.uk"}
    assert "github.io" in OPEN_HOSTS and "docs.google.com" in OPEN_HOSTS


# ---------------------------------------------------------------------- the public records
def test_an_old_name_without_marks_is_left_alone_and_only_its_name_leaves():
    web = Web(registered={"shop.example": "2001-05-04"})
    value = _check("https://shop.example/orders/77?token=PRIVATE-CODE", web)
    assert value["level"] == "none" and value["days_old"] > 9000 and value["registered"]["by"] == "Names Ltd"
    assert not any("PRIVATE" in url or "orders" in url for url in web.asked), "the rest of the link stays here"
    lines = report_lines(value)
    assert lines[0] == "**I found no warning signs.** The site is shop.example."
    assert any("no proof that it's safe" in line for line in lines) and "I didn't open it" in lines[-1]
    assert "Cloudflare, CleanBrowsing and Control D" in lines[-1]


def test_a_young_name_is_a_doubt_and_a_blocked_one_a_danger():
    young = _check("https://shop.example", Web(registered={"shop.example": "2026-12-10"}))
    assert young["level"] == "doubt" and "registered only 12 days ago (10 December 2026)" in young["signs"][-1]["text"]
    blocked = _check("https://shop.example", Web(registered={"shop.example": "2001-05-04"}, blocked={"shop.example"}))
    assert blocked["level"] == "danger" and blocked["listed"]["refused_by"] == ["Cloudflare", "CleanBrowsing", "Control D"]
    lines = report_lines(blocked)
    assert lines[0].startswith("**Don't open it.**") and any("abuse@names.example" in line for line in lines)


def test_a_name_nobody_has_and_a_registry_that_stays_closed():
    gone = _check("https://nobody.example", Web(missing={"nobody.example"}))
    assert "nothing there now" in report_lines(gone)[0]
    archived = _check("https://shop.co.uk", Web(saved={"shop.co.uk": "19990203040506"}))
    assert archived["level"] == "none" and any("first saved shop.co.uk on 3 February 1999" in fact for fact in archived["facts"])
    never = _check("https://shop.co.uk", Web())
    assert never["level"] == "doubt" and any("has never saved shop.co.uk" in sign["text"] for sign in never["signs"])


def test_a_short_link_is_followed_by_its_header_only():
    web = Web(registered={"verify.top": "2026-12-01"}, forwards={"https://bit.ly/abc": "https://paypal.com.verify.top/in?u=1"})
    value = _check("https://bit.ly/abc", web)
    assert value["level"] == "danger" and value["host"] == "paypal.com.verify.top" and value["leads_to"] == "https://paypal.com.verify.top/in"
    assert "https://paypal.com.verify.top/in?u=1" not in web.asked, "the target is not contacted"
    shut = _check("https://bit.ly/abc", Web(closed={"https://bit.ly/abc"}))
    assert shut["level"] == "doubt" and any("could not read where it leads" in note for note in shut["notes"])


def test_a_forwarder_of_a_known_site_is_judged_by_where_it_leads():
    value = _check("https://www.google.com/url?q=https://paypa1.com/login&sa=D", Web(registered={"paypa1.com": "2026-11-30"}))
    assert value["host"] == "paypa1.com" and value["level"] == "danger" and "only passes you on" in value["signs"][0]["text"] + value["signs"][1]["text"]


def test_a_name_like_a_known_one_that_has_stood_for_years_is_only_pointed_out():
    value = _check("https://paypal.example", Web(registered={"paypal.example": "2004-01-01"}))
    assert value["level"] == "mind" and "Make sure it is the one you mean" in report_lines(value)[0]


# ---------------------------------------------------------------------- the page, when it is asked for
def test_the_page_is_read_only_on_request_and_without_the_private_part():
    page = "<title>HSBC UK | Sign in</title><h1>Welcome to HSBC</h1><form action='https://collect.top/x'><input name='user'><input type='password' name='p'></form><script>steal()</script>"
    web = Web(registered={"shop.example": "2001-05-04", "collect.top": "2020-01-01"}, pages={"https://shop.example/in": page})
    shut = _check("https://shop.example/in?u=ME", web)
    assert not shut["opened"] and "https://shop.example/in" not in web.asked
    seen = _check("https://shop.example/in?u=ME", web, open_page=True)
    assert seen["opened"] and seen["level"] == "danger" and seen["page"]["asks"] == "a password"
    assert any("calls itself HSBC and asks for a password" in sign["text"] for sign in seen["signs"])
    assert any("goes to another site, collect.top" in sign["text"] for sign in seen["signs"])
    assert "https://shop.example/in?u=ME" not in web.asked and report_lines(seen)[-1].endswith("and read the page without scripts.")


def test_a_harmless_page_and_one_that_does_not_open():
    web = Web(registered={"shop.example": "2001-05-04"}, pages={"https://shop.example/": "<title>Bread</title><p>We bake.</p>"})
    assert any("nothing on it that asks for a password" in note for note in _check("https://shop.example", web, open_page=True)["notes"])
    assert any("could not read the page itself" in note for note in _check("https://shop.example/gone", web, open_page=True)["notes"])


# ---------------------------------------------------------------------- in chat
@pytest.mark.parametrize("text, expected", [
    ("is paypa1.com safe?", {"link": "paypa1.com"}),
    ("can i click on this https://t.co/abc", {"link": "https://t.co/abc"}),
    ("check this link for me https://secure-login-hsbc.top/abc", {"link": "https://secure-login-hsbc.top/abc"}),
    ("is https://shop.example legit, look at the page too", {"link": "https://shop.example", "open_page": True}),
    ("who owns bbc.co.uk?", {"link": "bbc.co.uk", "question": "owner"}),
    ("how old is openai.com", {"link": "openai.com", "question": "owner"}),
    ("are a.com and b.com safe?", {"link": "a.com", "more": ["b.com"]}),
])
def test_what_asks_about_a_link(text, expected):
    assert link_check_request(text) == expected


@pytest.mark.parametrize("text", ["is bbc.com down?", "summarize https://www.bbc.com/news", "open youtube.com", "what's on https://news.example", "is my website example.com up?", "is it safe to eat raw salmon?",
                                  "is it safe to buy from temu.com?", "is python.org a good source?", "what does https://a.example say?", "download https://a.example/file.csv"])
def test_what_is_another_question(text):
    assert link_check_request(text) is None


def test_look_at_the_page_means_the_link_just_checked():
    last = {"link": "shop.example", "at": 1}
    assert link_check_request("ok, look at the page", last) == {"link": "shop.example", "open_page": True}
    assert link_check_request("look at the page") is None and link_check_request("look at the weather", last) is None


def test_several_links_are_reported_worst_first():
    plan = steps(link_check_request("are https://shop.example and paypa1.com safe?"))
    assert [step["arguments"]["link"] for step in plan] == ["https://shop.example", "paypa1.com"] and all(step["max_retries"] == 0 for step in plan)
    history = [{"tool": links.TOOL_NAME, "result": {"success": True, "output": _check(link)}} for link in ("shop.example", "paypa1.com")]
    said = report(history)
    assert said.index("### paypa1.com") < said.index("### shop.example")


def test_who_owns_it_is_answered_from_the_registry():
    value = _check("shop.example") | {"question": "owner"}
    said = "\n".join(report_lines(value))
    assert "**shop.example was registered on 4 May 2001**, 25 years ago, through Names Ltd." in said and "I can't say who is behind it" in said
    known = _check("paypal.com", Web(registered={"paypal.com": "1999-07-15"})) | {"question": "owner"}
    assert report_lines(known)[0] == "**paypal.com is PayPal's own address.**"


def test_who_owns_it_says_whose_site_it_calls_itself():
    page = ("<title>Home</title><meta property='og:site_name' content='Shop of Shops'><p>Bread</p><footer>© 1998 - 2026 Bakers' Union Ltd. All rights reserved.</footer><script>© 2026 Hidden Name</script>")
    web = Web(registered={"shop.example": "2001-05-04"}, pages={"https://shop.example/": page})
    value = _check("https://shop.example/private?u=ME", web, question="owner")
    assert value["says"] == {"name": "Shop of Shops", "rights": "Bakers' Union Ltd"} and not any("private" in url for url in web.asked)
    lines = report_lines(value)
    assert lines[0] == "**shop.example calls itself “Shop of Shops”**; its copyright line names Bakers' Union Ltd."
    assert "I can't confirm it" in lines[-1] and "abuse@names.example" in lines[-1]
    assert "https://shop.example/" not in [url for url in web.asked[:-1] if url == "https://shop.example/"][1:], "asked for once"
    safe = Web(registered={"shop.example": "2001-05-04"}, pages={"https://shop.example/": page})
    assert "says" not in _check("shop.example", safe) and "https://shop.example/" not in safe.asked, "a safety question doesn't open the site"
    shut = _check("shop.example", Web(registered={"shop.example": "2001-05-04"}), question="owner")
    assert any("could not read its front page" in note for note in shut["notes"]) and "I can't say who is behind it" in report_lines(shut)[-1]


# ---------------------------------------------------------------------- reading only where a link forwards to
def test_a_redirect_is_read_from_its_header_alone(monkeypatch):
    from app.research import fetcher as module

    asked = []

    def answer(request):
        asked.append(str(request.url))
        if request.url.host == "bit.ly":
            return httpx.Response(302, headers={"location": "/deeper"} if request.url.path == "/near" else {"location": "https://target.example/a?b=1"})
        return httpx.Response(200, text="a page")

    fetcher = module.PublicFetcher("test", delay=0, respect_robots=False)
    fetcher.client.close()
    fetcher.client = httpx.Client(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(module, "validate_public_url", lambda url: url)
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)
    try:
        assert fetcher.forwards_to("https://bit.ly/x") == "https://target.example/a?b=1"
        assert fetcher.forwards_to("https://bit.ly/near") == "https://bit.ly/deeper"
        assert fetcher.forwards_to("https://plain.example/") == ""
        assert asked == ["https://bit.ly/x", "https://bit.ly/near", "https://plain.example/"], "no target was contacted"
    finally:
        fetcher.close()


def test_a_redirect_is_not_read_where_robots_txt_forbids_it(monkeypatch):
    from app.research import fetcher as module

    asked = []

    def answer(request):
        asked.append(request.url.path)
        return httpx.Response(200, text="User-agent: *\nDisallow: /", headers={"content-type": "text/plain"}) if request.url.path == "/robots.txt" else httpx.Response(302, headers={"location": "https://t.example"})

    fetcher = module.PublicFetcher("test", delay=0)
    fetcher.client.close()
    fetcher.client = httpx.Client(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(module, "validate_public_url", lambda url: url)
    try:
        with pytest.raises(RobotsDisallowed):
            fetcher.forwards_to("https://shut.example/x")
        assert "/x" not in asked
    finally:
        fetcher.close()
