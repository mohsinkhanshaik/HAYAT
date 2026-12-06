"""Research access: RFC 9309 robots, publisher pauses, refusal diagnosis, permitted alternatives, owner choices.

Every page here is served by an httpx MockTransport; nothing leaves the machine.
"""
import json
import urllib.robotparser

import httpx
import pytest

from app.research import access_routes, fetcher as fetcher_module
from app.research.access import classify_answer, diagnose, no_archive, page_refusal, paywalled
from app.research.access_routes import (AccessRecovery, Credentials, access_lines, access_request, announced_feeds,
                                        feed_item_html, host_delay, owner_settings, publisher_for, research_user_agent,
                                        valid_contact, wordpress_api, _github, _mastodon, _nytimes, _stack_exchange,
                                        _work_ids)
from app.research.extractor import ContentExtractor
from app.research.fetcher import AccessRefused, FetchedResource, PublicFetcher, PublisherCooldown, RobotsDisallowed
from app.research.knowledge import KnowledgeStore
from app.research.robots import RobotsRules

AGENT = "AI-Research/1.0 (+local personal assistant)"
ARTICLE = (b"<html><head><title>Widget guide</title></head><body><article><h1>Widget guide</h1>"
           + b"<p>The widget API returns JSON and supports pagination with a cursor.</p>" * 40 + b"</article></body></html>")


def make_fetcher(monkeypatch, handler, sleeps=None, **kwargs):
    fetcher = PublicFetcher(AGENT, delay=0, **kwargs)
    fetcher.client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(fetcher_module, "validate_public_url", lambda url, **_kwargs: url)
    monkeypatch.setattr(fetcher_module.time, "sleep", lambda seconds: (sleeps if sleeps is not None else []).append(seconds))
    return fetcher


def resource(url, body, content_type="text/html; charset=utf-8", headers=None):
    return FetchedResource(url, url, 200, {"content-type": content_type, **(headers or {})}, body, 1, "2026-11-15T00:00:00+00:00", "x")


# ----------------------------------------------------------------------------------------------- RFC 9309 robots
def test_longest_rule_wins_where_urllib_robotparser_let_the_page_through():
    text = "User-agent: *\nAllow: /\nDisallow: /private/\n"
    rules = RobotsRules.parse(text)
    assert rules.verdict(AGENT, "https://example.org/private/page") == (False, "Disallow: /private/")
    assert rules.verdict(AGENT, "https://example.org/public")[0] is True
    # The bug this replaces: the first rule in file order decided.
    legacy = urllib.robotparser.RobotFileParser()
    legacy.parse(text.splitlines())
    assert legacy.can_fetch(AGENT, "https://example.org/private/page") is True


def test_wildcards_anchors_ties_and_percent_encoding():
    rules = RobotsRules.parse("User-agent: *\nDisallow: /*.pdf$\nDisallow: /page\nAllow: /page\nDisallow: /caf%c3%a9\n")
    assert rules.verdict(AGENT, "https://e.org/docs/report.pdf")[0] is False
    assert rules.verdict(AGENT, "https://e.org/docs/report.pdf?download=1")[0] is True    # $ anchors the end
    assert rules.verdict(AGENT, "https://e.org/docs/report.pdfx")[0] is True
    assert rules.verdict(AGENT, "https://e.org/page")[0] is True                          # Allow wins a tie
    assert rules.verdict(AGENT, "https://e.org/café/menu")[0] is False                    # %C3%A9 == é


def test_groups_match_the_exact_product_token_and_combine():
    text = ("User-agent: *\nDisallow: /\n\nUser-agent: research\nAllow: /\n\n"
            "User-agent: AI-Research\nAllow: /open/\n\nUser-agent: ai-research\nCrawl-delay: 7\nAllow: /also/\n")
    rules = RobotsRules.parse(text)
    # "research" is some other bot's group; it must not open what "*" closed for us.
    assert [group.agents for group in rules.groups_for(AGENT)] == [["ai-research"], ["ai-research"]]
    assert rules.verdict(AGENT, "https://e.org/open/x")[0] is True
    assert rules.verdict(AGENT, "https://e.org/also/y")[0] is True
    assert rules.verdict(AGENT, "https://e.org/elsewhere")[0] is True     # our groups have no rule for it
    assert rules.crawl_delay(AGENT) == 7
    assert rules.verdict("Other-Bot/1.0", "https://e.org/open/x")[0] is False


def test_unreadable_and_missing_robots_states():
    assert RobotsRules.unreachable("HTTP 503").verdict(AGENT, "https://e.org/a")[0] is False
    assert RobotsRules.unavailable("HTTP 404").verdict(AGENT, "https://e.org/a")[0] is True
    assert RobotsRules.unreachable().verdict(AGENT, "https://e.org/robots.txt")[0] is True
    assert RobotsRules.parse("Disallow: /\n").verdict(AGENT, "https://e.org/a")[0] is True   # rules outside any group


def test_fetcher_reads_robots_once_per_origin_follows_redirects_and_honours_disallow(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(301, headers={"location": "https://example.org/real-robots.txt"})
        if request.url.path == "/real-robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /closed\n")
        return httpx.Response(200, content=ARTICLE, headers={"content-type": "text/html"})

    fetcher = make_fetcher(monkeypatch, handler)
    fetcher.fetch("https://example.org/open")
    fetcher.fetch("https://example.org/open2")
    with pytest.raises(RobotsDisallowed) as refused:
        fetcher.fetch("https://example.org/closed/page")
    assert refused.value.rule == "Disallow: /closed" and "robots.txt disallows" in str(refused.value)
    assert seen.count("/robots.txt") == 1 and "/closed/page" not in seen


def test_server_error_robots_means_closed_and_is_checked_again(monkeypatch):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(503)
        return httpx.Response(200, content=ARTICLE, headers={"content-type": "text/html"})

    fetcher = make_fetcher(monkeypatch, handler)
    with pytest.raises(RobotsDisallowed) as refused:
        fetcher.fetch("https://example.org/page")
    assert refused.value.unreachable and refused.value.rule == "HTTP 503"
    found = diagnose(refused.value, "https://example.org/page")
    assert found.kind == "robots_unreachable" and found.retry_at and "RFC 9309" in found.sentence()
    origin_entry = fetcher._robots_rules[fetcher._robots_key("https://example.org")]
    assert origin_entry[0] - fetcher_module.time.monotonic() <= fetcher_module.ROBOTS_RETRY_SECONDS


def test_direct_robots_diagnostic_validates_the_target_before_network(monkeypatch):
    sent = []
    fetcher = make_fetcher(monkeypatch, lambda req: sent.append(req))
    def refuse(url, **kwargs):
        raise ValueError("private address")
    monkeypatch.setattr(fetcher_module, "validate_public_url", refuse)
    with pytest.raises(ValueError, match="private address"):
        fetcher.robots_rules("http://127.0.0.1/private")
    assert sent == []


def test_robots_rules_are_rechecked_after_route_changes(monkeypatch):
    seen = []
    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(404)
    fetcher = make_fetcher(monkeypatch, handler)
    route = [(None, 0)]
    monkeypatch.setattr(fetcher, "_route", lambda: route[0])
    fetcher.robots_rules("https://example.org/page")
    fetcher.robots_rules("https://example.org/page")
    route[0] = (None, 1)
    fetcher.robots_rules("https://example.org/page")
    assert len(seen) == 2


def test_crawl_delay_longer_than_the_request_may_wait_refuses_before_sending(monkeypatch):
    sent = []

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nCrawl-delay: 30\n")
        sent.append(request.url.path)
        return httpx.Response(200, content=ARTICLE, headers={"content-type": "text/html"})

    sleeps = []
    fetcher = make_fetcher(monkeypatch, handler, sleeps)
    fetcher.fetch("https://example.org/one", timeout=5)
    with pytest.raises(PublisherCooldown) as paused:
        fetcher.fetch("https://example.org/two", timeout=5)
    assert sent == ["/one"] and paused.value.seconds > 20
    assert diagnose(paused.value, "https://example.org/two").kind == "crawl_delay"


# ----------------------------------------------------------------------------------------------- pauses
def test_short_retry_after_is_waited_out_once_then_read(monkeypatch):
    calls, sleeps = [], []

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "2"})
        return httpx.Response(200, json={"ok": True})

    fetcher = make_fetcher(monkeypatch, handler, sleeps)
    assert fetcher.get_json("https://api.example.org/v1") == {"ok": True}
    assert len(calls) == 2 and 2 in sleeps


def test_long_retry_after_becomes_a_cooldown_that_sends_nothing(monkeypatch):
    calls = []

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "120"}, text="Slow down please")

    fetcher = make_fetcher(monkeypatch, handler)
    with pytest.raises(AccessRefused) as refused:
        fetcher.fetch("https://api.example.org/a")
    assert refused.value.snippet == "Slow down please"
    with pytest.raises(PublisherCooldown) as paused:
        fetcher.fetch("https://api.example.org/b")
    assert len(calls) == 1 and 100 < paused.value.seconds <= 120
    assert paused.value.response.status_code == 429 and paused.value.response.headers["retry-after"]
    diagnosis = diagnose(paused.value, "https://api.example.org/b")
    assert diagnosis.kind == "waiting" and diagnosis.retry_at


def test_github_style_rate_limit_reset_is_respected(monkeypatch):
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        reset = int(fetcher_module.time.time()) + 600
        return httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(reset)},
                              json={"message": "API rate limit exceeded"})

    fetcher = make_fetcher(monkeypatch, handler)
    with pytest.raises(AccessRefused) as refused:
        fetcher.fetch("https://api.github.com/repos/a/b")
    assert diagnose(refused.value, "https://api.github.com/repos/a/b").kind == "rate_limited"
    assert fetcher.cooldown("api.github.com")[0] > 500


# ----------------------------------------------------------------------------------------------- diagnosis
def test_cloudflare_and_datadome_checks_are_named_and_never_worked_around():
    cloudflare = classify_answer("https://stackoverflow.com/questions/1", 403, {"cf-mitigated": "challenge", "server": "cloudflare"},
                                 "<html><head><title>Just a moment...</title></head><body>...</body></html>")
    assert (cloudflare.kind, cloudflare.vendor) == ("bot_check", "Cloudflare")
    assert "doesn't solve or get around" in cloudflare.sentence()
    assert cloudflare.next_steps[:2] == ["publisher_api", "publisher_feed"]
    datadome = classify_answer("https://www.nytimes.com/x", 403, {"server": "DataDome"},
                               "<p id=cmsg>Please enable JS and disable any ad blocker</p><script>var dd={'rt':'c'}</script>")
    assert (datadome.kind, datadome.vendor) == ("bot_check", "DataDome")


def test_wikimedia_contact_policy_quotes_the_publisher_and_names_the_owner_choice():
    said = ("Please respect our robot policy https://w.wiki/4wJS when crawling us. Contact bot-traffic@wikimedia.org "
            "if you need higher volumes. (30224bb)")
    found = classify_answer("https://en.wikipedia.org/wiki/Alan_Turing", 403, {"content-type": "text/plain", "server": "HAProxy"},
                            said, route="tor")
    assert found.kind == "identify_required"
    assert found.publisher_said.startswith("Please respect our robot policy")
    assert "research contact" in found.owner_action


@pytest.mark.parametrize("status,headers,body,kind", [
    (401, {"www-authenticate": "Bearer realm=api"}, "", "sign_in_required"),
    (429, {"retry-after": "30"}, "", "rate_limited"),
    (451, {}, "Unavailable for legal reasons", "legal_block"),
    (451, {}, "This content is not available in your country", "region_blocked"),
    (403, {}, "Your IP address has been blocked", "network_refused"),
    (404, {}, "", "not_found"),
    (410, {}, "", "gone"),
    (502, {}, "", "server_error"),
    (403, {}, "<title>403 Forbidden</title>", "forbidden"),
])
def test_status_and_words_classify(status, headers, body, kind):
    assert classify_answer("https://e.org/a", status, headers, body).kind == kind


def test_rejected_credentials_and_tor_wording():
    assert classify_answer("https://api.github.com/x", 401, {}, "", with_credentials=True).kind == "credentials_rejected"
    tor = classify_answer("https://e.org/a", 403, {}, "Access from your network is not allowed", route="tor")
    assert "Tor exit" in tor.sentence() and "doesn't switch addresses" in tor.sentence()


def test_robots_refusal_offers_separately_checked_apis_and_other_sources():
    found = diagnose(RobotsDisallowed("https://e.org/a", "Disallow: /a"), "https://e.org/a")
    assert found.kind == "robots_disallowed" and found.next_steps == ["publisher_api", "other_sources"]
    assert "(Disallow: /a)" in found.sentence()


def test_refusal_pages_served_as_200_are_caught_but_articles_pass():
    challenge = resource("https://e.org/a", b"<html><head><title>Just a moment...</title></head><body>Checking your browser</body></html>")
    assert page_refusal(challenge).kind == "bot_check"
    login = resource("https://e.org/b", b"<html><title>Sign in</title><form><input type=\"password\"></form>Please sign in to continue</html>")
    assert page_refusal(login).kind == "sign_in_required"
    assert page_refusal(resource("https://e.org/c", ARTICLE)) is None
    assert page_refusal(resource("https://e.org/d", b'{"a": 1}', "application/json")) is None


def test_noarchive_and_paywall_signals():
    assert no_archive(resource("https://e.org/a", ARTICLE, headers={"x-robots-tag": "noarchive"}))
    assert no_archive(resource("https://e.org/a", b'<meta name="robots" content="noindex, noarchive">' + ARTICLE))
    assert not no_archive(resource("https://e.org/a", ARTICLE))
    assert paywalled(resource("https://e.org/a", b'<script type="application/ld+json">{"isAccessibleForFree": false}</script>'))


# ----------------------------------------------------------------------------------------------- publishers
def test_publisher_routes_map_the_page_to_its_own_channel():
    se = _stack_exchange("https://stackoverflow.com/questions/11227809/why-is-it-faster")[0]
    assert se.urls[0] == "https://api.stackexchange.com/2.3/questions/11227809?site=stackoverflow&filter=withbody"
    assert _stack_exchange("https://math.stackexchange.com/q/42")[0].urls[0].endswith("site=math&filter=withbody")
    assert _work_ids("https://onlinelibrary.wiley.com/doi/full/10.1002/anie.201915678") == [("doi:10.1002/anie.201915678", "10.1002/anie.201915678")]
    assert _work_ids("https://pubmed.ncbi.nlm.nih.gov/31452104/") == [("pmid:31452104", "")]
    assert _work_ids("https://arxiv.org/abs/1706.03762v7")[0][1] == "10.48550/arxiv.1706.03762"
    assert _github("https://github.com/python/cpython")[0].urls == ("https://api.github.com/repos/python/cpython",
                                                                     "https://api.github.com/repos/python/cpython/readme")
    assert _github("https://github.com/python/cpython/issues/123")[0].urls[0].endswith("/issues/123")
    assert _github("https://github.com/topics/python") == []
    assert _mastodon("https://mastodon.social/@Gargron/109318214785404151")[0].urls == (
        "https://mastodon.social/api/v1/statuses/109318214785404151",)
    assert _nytimes("https://www.nytimes.com/2026/11/14/technology/ai-chips.html")[0].urls == (
        "https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml",)
    assert publisher_for("en.wikipedia.org").name == "Wikimedia" and publisher_for("old.reddit.com").name == "Reddit"
    assert publisher_for("api.github.com").name == "GitHub API"


def test_feed_item_is_found_by_link_and_full_content_preferred():
    rss = (b'<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>'
           b"<item><title>Other</title><link>https://blog.example.org/other</link><description>no</description></item>"
           b"<item><title>Widget launch</title><link>https://blog.example.org/widget-launch?source=rss----1</link>"
           b"<description>Short summary</description><content:encoded><![CDATA[<p>The full widget launch story.</p>]]>"
           b"</content:encoded></item></channel></rss>")
    title, body = feed_item_html([resource("https://blog.example.org/feed", rss, "application/rss+xml")],
                                 "https://blog.example.org/widget-launch")
    assert title == "Widget launch" and "full widget launch story" in body and "<script" not in body
    assert feed_item_html([resource("https://blog.example.org/feed", rss, "application/rss+xml")],
                          "https://blog.example.org/missing") is None


def test_announced_feeds_and_wordpress_api_are_read_from_the_page():
    page = ('<link rel="alternate" type="application/rss+xml" href="/feed/"><link rel="alternate" '
            'type="application/atom+xml" href="https://e.org/atom.xml"><link rel="https://api.w.org/" href="https://e.org/wp-json/">'
            '<link rel="stylesheet" href="/s.css">')
    assert announced_feeds(page, "https://e.org/post/1") == ["https://e.org/feed/", "https://e.org/atom.xml"]
    assert wordpress_api(page, "https://e.org/") == "https://e.org/wp-json/"


# ----------------------------------------------------------------------------------------------- recovery
SE_QUESTION = {"items": [{"title": "Why is processing a sorted array faster?", "score": 27000, "tags": ["java", "c++"],
                          "body": "<p>Branch prediction question body.</p>"}]}
SE_ANSWERS = {"items": [{"score": 34000, "is_accepted": True, "body": "<p>You are a victim of branch prediction failure.</p>"}]}


def stack_overflow_handler(log):
    def handler(request):
        log.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "stackoverflow.com":
            return httpx.Response(403, headers={"cf-mitigated": "challenge", "server": "cloudflare", "content-type": "text/html"},
                                  text="<html><title>Just a moment...</title></html>")
        if request.url.host == "api.stackexchange.com":
            return httpx.Response(200, json=SE_ANSWERS if "/answers" in request.url.path else SE_QUESTION)
        return httpx.Response(404)
    return handler


def test_bot_check_is_recovered_through_the_publishers_api(monkeypatch, tmp_path):
    log = []
    fetcher = make_fetcher(monkeypatch, stack_overflow_handler(log))
    recovery = AccessRecovery(fetcher, ContentExtractor(), KnowledgeStore(tmp_path / "k.db"))
    recovery.knowledge.initialize()
    url = "https://stackoverflow.com/questions/11227809/why-is-it-faster"
    with pytest.raises(AccessRefused) as refused:
        fetcher.fetch(url)
    diagnosis = diagnose(refused.value, url)
    document, note = recovery.recover(url, diagnosis, "sorted array branch prediction", 2_000_000)
    assert document is not None and "branch prediction failure" in document.text
    assert document.final_url == url and document.metadata["access"]["read_via"] == "the Stack Exchange API"
    assert "Cloudflare" in note.line() and "Stack Exchange API instead" in note.line()
    recovery.remember(note)
    remembered = recovery.remembered(url)
    assert remembered is not None and remembered.diagnosis.kind == "bot_check" and remembered.remembered
    assert not recovery.allows_browser(url)


def test_robots_refusal_can_read_a_separately_permitted_publisher_api(monkeypatch):
    log = []
    fetcher = make_fetcher(monkeypatch, stack_overflow_handler(log))
    recovery = AccessRecovery(fetcher, ContentExtractor())
    url = "https://stackoverflow.com/questions/1/x"
    document, note = recovery.recover(url, diagnose(RobotsDisallowed(url, "Disallow: /"), url), "q", 1_000_000)
    assert document is not None and note.alternative == "the Stack Exchange API"
    assert all(url.startswith("https://api.stackexchange.com/") for url in log)


def test_robots_refusal_never_ignores_the_alternative_apis_own_rules(monkeypatch):
    log = []
    def handler(req):
        log.append(str(req.url))
        return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
    recovery = AccessRecovery(make_fetcher(monkeypatch, handler), ContentExtractor())
    url = "https://stackoverflow.com/questions/1/x"
    document, note = recovery.recover(url, diagnose(RobotsDisallowed(url), url), "q", 1_000_000)
    assert document is None
    assert log == ["https://api.stackexchange.com/robots.txt"]


def test_access_check_obeys_owner_skip_before_any_network(monkeypatch, tmp_path):
    from app.research.access_routes import check_access
    monkeypatch.setattr(access_routes, "SETTINGS_FILE", tmp_path / "access.json")
    access_routes.save_owner_settings({"domains": {"blocked.example.org": {"skip": True}}})
    log = []
    manager = research_manager(monkeypatch, tmp_path, site_handler(log), [])
    try:
        result = check_access(manager, BLOCKED)
        assert result["diagnosis"]["kind"] == "owner_skipped"
        assert not result["robots"]["consulted"] and log == []
    finally:
        manager.close()


def test_unknown_site_is_recovered_from_the_feed_its_home_page_announces(monkeypatch):
    rss = ('<?xml version="1.0"?><rss version="2.0"><channel><item><title>Widget launch</title>'
           '<link>https://news.example.org/2026/widget-launch</link><description>The widget launched on Friday with '
           'a public API.</description></item></channel></rss>')

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/2026/widget-launch":
            return httpx.Response(403, text="Forbidden")
        if request.url.path == "/":
            return httpx.Response(200, headers={"content-type": "text/html"},
                                  text='<html><link rel="alternate" type="application/rss+xml" href="/rss.xml"></html>')
        if request.url.path == "/rss.xml":
            return httpx.Response(200, headers={"content-type": "application/rss+xml"}, text=rss)
        return httpx.Response(404)

    fetcher = make_fetcher(monkeypatch, handler)
    recovery = AccessRecovery(fetcher, ContentExtractor())
    url = "https://news.example.org/2026/widget-launch"
    with pytest.raises(AccessRefused) as refused:
        fetcher.fetch(url)
    document, note = recovery.recover(url, diagnose(refused.value, url), "widget launch", 1_000_000)
    assert document is not None and "launched on Friday" in document.text
    assert note.alternative == "the site's own feed"


def test_owner_sign_in_goes_only_to_the_providers_api_and_only_when_allowed(monkeypatch, tmp_path):
    class Accounts:
        def status(self, key):
            return {"connected": True}

        def bearer(self, key):
            return "token-123"

    monkeypatch.setattr(access_routes, "SETTINGS_FILE", tmp_path / "research-access.json")
    route = _github("https://github.com/a/b")[0]
    credentials = Credentials(Accounts())
    assert credentials.headers(route, "https://api.github.com/repos/a/b") == {}          # not allowed yet
    access_routes.save_owner_settings({"contact": "", "accounts": ["github"], "domains": {}})
    assert credentials.headers(route, "https://api.github.com/repos/a/b") == {"Authorization": "Bearer token-123"}
    assert credentials.headers(route, "https://evil.example.org/repos/a/b") == {}         # never another host
    assert Credentials(None).headers(route, "https://api.github.com/repos/a/b") == {}


# ----------------------------------------------------------------------------------------------- owner choices
def test_contact_validation_identity_and_domain_rules(monkeypatch, tmp_path):
    monkeypatch.setattr(access_routes, "SETTINGS_FILE", tmp_path / "research-access.json")
    assert owner_settings() == {"contact": "", "accounts": [], "domains": {}, "robots": "obey"}
    assert research_user_agent(AGENT) == AGENT
    with pytest.raises(ValueError):
        valid_contact("not a contact (x)")
    assert valid_contact("https://example.org/hayat") == "https://example.org/hayat"
    access_routes.save_owner_settings({"contact": "https://example.org/hayat", "accounts": [],
                                       "domains": {"slow.example.org": {"min_delay": 9, "skip": False}}})
    assert research_user_agent(AGENT) == "AI-Research/1.0 (+https://example.org/hayat)"
    assert host_delay("news.slow.example.org") == 9 and host_delay("api.stackexchange.com") == .1


def test_settings_tool_saves_and_applies_identity(monkeypatch, tmp_path):
    monkeypatch.setattr(access_routes, "SETTINGS_FILE", tmp_path / "research-access.json")

    class Research:
        def __init__(self):
            self.agent = AGENT

        def refresh_identity(self):
            self.agent = research_user_agent(AGENT)
            return self.agent

    research = Research()
    value = access_routes.apply_settings(research, contact="owner@example.org", allow_account="github",
                                         domain="https://www.Example.org/path", skip=True)
    assert value["contact"] == "owner@example.org" and value["accounts"] == ["github"]
    assert value["domains"] == {"example.org": {"skip": True}}
    assert research.agent == "AI-Research/1.0 (+owner@example.org)"
    assert access_routes.skipped_by_owner("https://news.example.org/a").diagnosis.kind == "owner_skipped"
    with pytest.raises(ValueError):
        access_routes.apply_settings(research, allow_account="facebook")
    assert "Research contact: owner@example.org." in access_routes.report(
        [{"tool": "research_access_settings", "result": {"success": True, "output": value}}])


@pytest.mark.parametrize("text,tool,arguments", [
    ("Why can't you read stackoverflow.com/questions/1?", "research_access_check", {"url": "https://stackoverflow.com/questions/1"}),
    ("can you read https://en.wikipedia.org/wiki/Alan_Turing", "research_access_check",
     {"url": "https://en.wikipedia.org/wiki/Alan_Turing"}),
    ("check access to nytimes.com", "research_access_check", {"url": "https://nytimes.com"}),
    ("which sites refused you", "research_access_history", {}),
    ("show the access history for wikipedia.org", "research_access_history", {"host": "wikipedia.org"}),
    ("set my research contact to https://example.org/me", "research_access_settings", {"contact": "https://example.org/me"}),
    ("remove my research contact", "research_access_settings", {"contact": ""}),
    ("let research use my GitHub sign-in", "research_access_settings", {"allow_account": "github"}),
    ("never read example.com", "research_access_settings", {"domain": "example.com", "skip": True}),
    ("wait 10 seconds between requests to example.org", "research_access_settings", {"domain": "example.org", "min_delay": 10.0}),
])
def test_chat_phrasings_route_to_the_access_tools(text, tool, arguments):
    assert access_request(text) == {"tool": tool, "arguments": arguments}


@pytest.mark.parametrize("text", ["can you read my email", "can you read this file", "why can't you read it",
                                  "never read my messages aloud", "set my research topic to cats"])
def test_other_requests_are_not_taken(text):
    assert access_request(text) is None


def test_access_lines_put_recovered_sources_first_and_add_owner_actions_once():
    wiki = classify_answer("https://en.wikipedia.org/wiki/X", 403, {"content-type": "text/plain"},
                           "Please respect our robot policy https://w.wiki/4wJS")
    so = classify_answer("https://stackoverflow.com/questions/1", 403, {"cf-mitigated": "challenge"}, "")
    notes = [access_routes.AccessNote(wiki).to_dict(), access_routes.AccessNote(so, "the Stack Exchange API").to_dict(),
             access_routes.AccessNote(wiki).to_dict()]
    lines = access_lines(notes)
    assert lines[0].startswith("stackoverflow.com") and len([line for line in lines if "wikipedia" in line]) == 1
    assert lines[-1].startswith("You can: ") and "research contact" in lines[-1]


def test_knowledge_store_keeps_refusals_per_route_until_they_expire(tmp_path):
    store = KnowledgeStore(tmp_path / "k.db")
    store.initialize()
    note = access_routes.AccessNote(classify_answer("https://e.org/a", 403, {"cf-mitigated": "challenge"}, "", route="tor"))
    store.remember_access(note.to_dict(), "2999-01-01T00:00:00+00:00")
    assert store.access_refusal("https://e.org/a", "tor")["diagnosis"]["kind"] == "bot_check"
    assert store.access_refusal("https://e.org/a", "direct") is None
    store.remember_access(note.to_dict(), "2000-01-01T00:00:00+00:00")
    assert store.access_refusal("https://e.org/a", "tor") is None
    assert store.access_history(host="e.org")[0]["diagnosis"]["host"] == "e.org"
    assert json.loads(json.dumps(store.access_history()))  # serialisable for the tool result


# ----------------------------------------------------------------------------------------------- whole research runs
from app.research.jobs import compose_answer  # noqa: E402
from app.research.manager import ResearchManager  # noqa: E402
from app.research.models import SearchResult  # noqa: E402

BLOCKED = "https://blocked.example.org/widget-api-pagination"
SPARE = "https://spare.example.org/notes"


class Search:
    def __init__(self, results):
        self.results = results

    def search(self, query, limit=10, recency=None, domains=None):
        return self.results[:limit]


def research_manager(monkeypatch, tmp_path, handler, results, pages=1):
    settings = {"database": str(tmp_path / "knowledge.db"), "user_agent": AGENT, "respect_robots_txt": True,
                "max_concurrency": 2, "model_synthesis": False, "second_look": False,
                "budgets": {"fast": {"searches": 1, "pages": pages, "max_seconds": 30, "max_bytes": 5_000_000}}}
    manager = ResearchManager(settings, model=None, search_provider=Search(results),
                              knowledge=KnowledgeStore(tmp_path / "knowledge.db"))
    manager.fetcher.close()
    manager.fetcher = make_fetcher(monkeypatch, handler)
    return manager


def site_handler(log, spare_headers=None):
    def handler(request):
        log.append(f"{request.url.host}{request.url.path}")
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "blocked.example.org":
            return httpx.Response(403, headers={"cf-mitigated": "challenge", "content-type": "text/html"},
                                  text="<title>Just a moment...</title>")
        if request.url.host == "spare.example.org":
            return httpx.Response(200, content=ARTICLE, headers={"content-type": "text/html", **(spare_headers or {})})
        return httpx.Response(404)
    return handler


RESULTS = [SearchResult("Widget API pagination guide", BLOCKED, "widget api pagination", "blocked.example.org", rank=1,
                        provider="fake", quality=.9),
           SearchResult("Notes", SPARE, "notes", "spare.example.org", rank=2, provider="fake", quality=.2)]


def test_refused_page_gives_its_slot_to_the_next_source_and_the_answer_says_why(monkeypatch, tmp_path):
    log = []
    manager = research_manager(monkeypatch, tmp_path, site_handler(log, {"x-robots-tag": "noarchive"}), RESULTS)
    try:
        result = manager.research("widget api pagination", "fast")
        assert result.trace["replacement_sources"] == [SPARE]
        assert [source.final_url for source in result.sources] == [SPARE]
        access = result.trace["access"]
        assert len(access) == 1 and access[0]["diagnosis"]["kind"] == "bot_check" and not access[0]["alternative"]
        answer = compose_answer("widget api pagination", "widget api pagination", result)
        assert "supports pagination" in answer and "blocked.example.org" not in answer
        from types import SimpleNamespace
        from app.research.jobs import diagnostics_text
        assert "blocked.example.org" in diagnostics_text(SimpleNamespace(result=result))
        # noarchive: read for this answer, never kept in the source cache.
        assert manager.knowledge.source_cache_entry(SPARE) is None
        # The refusal is remembered on this route: the next run doesn't ask blocked.example.org again.
        before = sum(entry.startswith("blocked.example.org/widget") for entry in log)
        again = manager.research("widget api pagination", "fast")
        assert sum(entry.startswith("blocked.example.org/widget") for entry in log) == before == 1
        assert again.trace["access"][0]["remembered"] is True
    finally:
        manager.close()


def test_no_browser_is_sent_past_a_bot_check(monkeypatch, tmp_path):
    class Browser:
        calls = 0

        def __getattr__(self, name):
            Browser.calls += 1
            raise AssertionError(f"browser used: {name}")

    log = []
    manager = research_manager(monkeypatch, tmp_path, site_handler(log), RESULTS[:1])
    manager.attach_browser(Browser())
    try:
        result = manager.research("widget api pagination", "fast")
        assert not result.sources and Browser.calls == 0
        assert any("Browser fallback skipped" in error for error in result.errors)
    finally:
        manager.close()


def test_a_successful_page_does_not_spend_the_replacement_reserve(monkeypatch, tmp_path):
    log = []
    results = [RESULTS[1], SearchResult("Unrelated", "https://unused.example.org/notes", "", "unused.example.org", rank=9)]
    manager = research_manager(monkeypatch, tmp_path, site_handler(log), results)
    try:
        result = manager.research("widget api pagination", "fast")
        assert [source.final_url for source in result.sources] == [SPARE]
        assert not result.trace.get("replacement_sources")
        assert not any(entry.startswith("unused.example.org") for entry in log)
        assert result.metrics.pages_attempted == 1
    finally:
        manager.close()


def test_robots_equivalent_unreserved_escapes_and_reserved_slashes():
    from app.research.robots import RobotsRules
    rules = RobotsRules.parse("User-agent: *\nDisallow: /foo\nDisallow: /a%2Fb\nCrawl-delay: inf\n")
    assert not rules.verdict(AGENT, "https://example.org/%66oo")[0]
    assert not rules.verdict(AGENT, "https://example.org/a%2fb")[0]
    assert rules.verdict(AGENT, "https://example.org/a/b")[0]
    assert rules.crawl_delay(AGENT) is None


@pytest.mark.parametrize("raw", ["[]", "null", '{"accounts": 3, "domains": []}'])
def test_malformed_access_settings_have_safe_defaults(monkeypatch, tmp_path, raw):
    path = tmp_path / "access.json"
    path.write_text(raw, encoding="utf-8")
    monkeypatch.setattr(access_routes, "SETTINGS_FILE", path)
    assert access_routes.owner_settings() == {"contact": "", "accounts": [], "domains": {}, "robots": "obey"}


def test_owner_skipped_site_is_not_requested(monkeypatch, tmp_path):
    monkeypatch.setattr(access_routes, "SETTINGS_FILE", tmp_path / "research-access.json")
    access_routes.save_owner_settings({"contact": "", "accounts": [], "domains": {"blocked.example.org": {"skip": True}}})
    log = []
    manager = research_manager(monkeypatch, tmp_path, site_handler(log), RESULTS)
    try:
        result = manager.research("widget api pagination", "fast")
        assert not any(entry.startswith("blocked.example.org") for entry in log)
        assert result.trace["access"][0]["diagnosis"]["kind"] == "owner_skipped"
    finally:
        manager.close()


def test_page_tool_reads_through_the_publisher_or_explains(monkeypatch, tmp_path):
    from app.research.access_routes import AccessExplained, check_access, read_or_explain

    log = []
    manager = research_manager(monkeypatch, tmp_path, stack_overflow_handler(log), [])
    try:
        url = "https://stackoverflow.com/questions/11227809/why"
        resource_, document, _ms, note = read_or_explain(manager, url, 2_000_000)
        assert resource_ is None and "branch prediction failure" in document.text and note.alternative
        checked = check_access(manager, url)
        assert checked["readable"] is False and checked["diagnosis"]["vendor"] == "Cloudflare"
        assert checked["alternative"] == "the Stack Exchange API" and checked["robots"]["allows"] is True
        lines = access_routes.access_report_lines(checked)
        assert "Stack Exchange API instead" in lines[0] and lines[1].startswith("robots.txt: allows it")
        with pytest.raises(AccessExplained) as explained:
            read_or_explain(manager, "https://stackoverflow.com/users/1/someone", 1_000_000)
        assert "Cloudflare" in str(explained.value)
    finally:
        manager.close()


def test_no_answer_sentences_cover_every_refusal_and_failure_kind():
    """Every kind gets the right sentence. Before 2026-11-20 two kinds named here did not exist and a DNS failure,
    a contact-details policy or a region block fell through to the generic "no readable evidence"."""
    from app.research.access import KINDS, AccessDiagnosis

    def notes(*kinds):
        return [access_routes.AccessNote(AccessDiagnosis(f"https://e{index}.org/a", kind))
                for index, kind in enumerate(kinds)]

    why = ResearchManager._unanswered_because
    assert ResearchManager.UNREACHABLE <= set(KINDS) and access_routes.PROTECTIVE <= set(KINDS)
    assert "could not be reached" in why(notes("dns", "refused", "network", "timeout", "server_error"))
    for kind in sorted(access_routes.PROTECTIVE - {"owner_skipped"}):
        assert "restricted access" in why(notes(kind)), kind
    assert "your access policy" in why(notes("owner_skipped")).lower()
    mixed = why(notes("timeout", "identify_required"))
    assert "could not be reached" in mixed and "restricted access" in mixed
    assert why(notes("not_found")) == "" and why([]) == ""
    recovered = notes("bot_check")
    recovered[0].alternative = "the Stack Exchange API"
    assert why(recovered) == ""
