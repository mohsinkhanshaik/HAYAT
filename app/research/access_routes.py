"""Domain access policies, and the publisher's own permitted ways to read something a page refused.

When a page refuses HAYAT, the order of preference is:
1. the same publisher's documented API, or its own RSS/Atom/JSON feed, when that channel's robots.txt allows it;
2. another independent source (the research run takes the next search result instead).

A robots.txt refusal is the publisher's statement about automated reading of that page, not about its documented
API, so for that one HAYAT tries only the API (never a feed or the site's home page), on the API's own address and
under the API's own robots.txt; otherwise it reads other sources.

Every built-in route below was checked on 2026-11-15 through HAYAT's Tor route: it answers, and its robots.txt
allows it. Routes that were closed are not built in, and the publisher entry says why:
- export.arxiv.org and NCBI E-utilities: `Disallow: /`;
- Reddit, including oauth.reddit.com: `Disallow: /`;
- X's oEmbed: `Disallow: /oembed`.

Credentials are used only when the owner has allowed research to use that account. The request must be a GET to
that provider's API host, and the token is refreshed by app/accounts.py. A refused token is reported, never retried.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urljoin, urlsplit

import logging

from app.config import PROJECT_ROOT
from app.research.access import AccessDiagnosis, diagnose
from app.localtime import minute as local_minute

_log = logging.getLogger(__name__)
SETTINGS_FILE = PROJECT_ROOT / "data" / "research-access.json"
JSON = frozenset({"application/json", "application/*+json", "text/json", "text/javascript"})
FEEDS = frozenset({"application/rss+xml", "application/atom+xml", "application/xml", "text/xml", "application/rdf+xml",
                   "application/feed+json", "application/json", "text/html"})
#: Which hosts an owner account may be sent to.
ACCOUNT_HOSTS = {"github": frozenset({"api.github.com"})}
#: Kinds after which the whole host is better skipped for the rest of a run, rather than tried page by page.
HOST_WIDE = frozenset({"bot_check", "network_refused", "identify_required", "rate_limited", "waiting", "crawl_delay",
                       "robots_unreachable"})
#: Refusals a browser must not be sent to either: rendering a page past these would be getting around them.
PROTECTIVE = frozenset({"robots_disallowed", "robots_unreachable", "bot_check", "network_refused", "identify_required",
                        "sign_in_required", "credentials_rejected", "region_blocked", "forbidden", "rate_limited",
                        "waiting", "crawl_delay", "paywall", "legal_block", "owner_skipped"})
#: How long a refusal is remembered, so a run goes straight to an alternative instead of asking again. Network
#: trouble (timeouts, a refused connection, DNS) is not remembered: it says nothing about the publisher, and
#: remembering it would leave every page skipped for a while after the connection came back.
REMEMBER_SECONDS = {"robots_disallowed": 86400, "bot_check": 6 * 3600, "network_refused": 6 * 3600,
                    "identify_required": 6 * 3600, "forbidden": 6 * 3600, "sign_in_required": 6 * 3600,
                    "region_blocked": 6 * 3600, "legal_block": 86400, "not_found": 3 * 86400, "gone": 7 * 86400}
#: The owner's robots.txt choice. "obey" (the default) applies robots.txt to every read. "skip_for_owner" (asked for
#: on 2026-11-20: "allow robots.txt") lets research the owner asks for read pages a robots.txt closes, while HAYAT's
#: unattended work keeps obeying it. Neither changes how access controls are treated (ROBOTS_KINDS only).
ROBOTS_CHOICES = ("obey", "skip_for_owner")
ROBOTS_KINDS = frozenset({"robots_disallowed", "robots_unreachable"})
#: Who does unattended work: robots.txt keeps applying to them whatever the owner chose.
UNATTENDED_PRINCIPALS = frozenset({"BACKGROUND_LEARNER", "SYSTEM_INTERNAL", "UNTRUSTED_EXTERNAL_CONTENT"})
OWNER_PRINCIPALS = frozenset({"LOCAL_OWNER", "REMOTE_OWNER"})


# ----------------------------------------------------------------------------------------------- owner settings
_settings_lock = threading.Lock()
_settings_cache: tuple[tuple[str, int, int], dict[str, Any]] | None = None


def owner_settings() -> dict[str, Any]:
    """The owner's choices: a research contact, which accounts research may use, per-domain rules, robots.txt.

    {"contact": "", "accounts": [], "domains": {"example.org": {"min_delay": 5, "skip": false, "note": ""}},
     "robots": "obey"}"""
    global _settings_cache
    path = Path(SETTINGS_FILE)
    try:
        stat = path.stat()
        stamp = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return {"contact": "", "accounts": [], "domains": {}, "robots": "obey"}
    with _settings_lock:
        if _settings_cache is not None and _settings_cache[0] == stamp:
            return json.loads(json.dumps(_settings_cache[1]))
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        value = {}
    if not isinstance(value, dict):
        value = {}
    if not isinstance(value.get("domains", {}), dict):
        value["domains"] = {}
    if not isinstance(value.get("accounts", []), list):
        value["accounts"] = []
    value = {"contact": str(value.get("contact") or ""), "accounts": [str(item) for item in value.get("accounts") or []],
             "domains": {str(key).lower(): dict(item) for key, item in (value.get("domains") or {}).items()
                         if isinstance(item, dict)},
             "robots": value.get("robots") if value.get("robots") in ROBOTS_CHOICES else "obey"}
    with _settings_lock:
        _settings_cache = (stamp, value)
    return json.loads(json.dumps(value))


def save_owner_settings(value: dict[str, Any]) -> dict[str, Any]:
    path = Path(SETTINGS_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(value, indent=1), encoding="utf-8")
    os.replace(partial, path)
    return owner_settings()


def valid_contact(value: str) -> str:
    """An https address or an e-mail address the owner chose; nothing else goes into a User-Agent."""
    value = " ".join(str(value or "").split())
    if not value:
        return ""
    if len(value) > 120 or any(ord(char) < 32 for char in value) or any(char in value for char in "()\\\"<>"):
        raise ValueError("Give a web address (https://...) or an e-mail address, up to 120 characters.")
    if re.fullmatch(r"https://[\w.-]+\.[a-z]{2,}(/[\w./%~+-]*)?", value, re.I) or \
            re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", value):
        return value
    raise ValueError("Give a web address (https://...) or an e-mail address, up to 120 characters.")


def research_user_agent(base: str) -> str:
    """HAYAT's research identity, with the owner's contact when the owner set one (never otherwise)."""
    contact = owner_settings().get("contact", "")
    product = base.split(" ", 1)[0]
    return f"{product} (+{contact})" if contact else base


def route_of(fetcher: Any) -> str:
    """"tor" or "direct" for any fetcher, including stand-ins that do not say."""
    return str(getattr(fetcher, "route_kind", "") or "direct")


def owner_rule(host: str) -> dict[str, Any]:
    """The owner's rule for this host or the nearest parent domain they named."""
    domains = owner_settings().get("domains", {})
    labels = host.lower().split(".")
    for index in range(len(labels) - 1):
        rule = domains.get(".".join(labels[index:]))
        if rule is not None:
            return rule
    return {}


def for_owner_request() -> bool:
    """Whether the read in flight was caused by the owner: an owner principal, a chat turn, or an explicit request.

    An unset principal alone is not evidence: some background loops (source discovery) bind no scope at all. Every
    desktop and phone turn binds its turn id, and research jobs carry the turn that started them."""
    from app.execution import current_context

    context = current_context()
    principal = str(getattr(context.principal, "value", context.principal) or "")
    if principal in UNATTENDED_PRINCIPALS:
        return False
    return principal in OWNER_PRINCIPALS or bool(context.turn_id) or bool(context.explicitly_requested)


def robots_waived() -> bool:
    """True when robots.txt does not apply to this read: the owner chose "skip_for_owner" and the read is theirs.

    Only robots.txt. Rate limits, automated-traffic checks, sign-ins, paywalls and region blocks are refusals HAYAT
    never gets around, whoever asked."""
    return owner_settings().get("robots") == "skip_for_owner" and not _CRAWLING.get() and for_owner_request()


_CRAWLING: ContextVar[bool] = ContextVar("research_crawling", default=False)


@contextmanager
def crawling():
    """Inside a crawl that follows links by itself robots.txt applies, whoever started it: that is what it is for."""
    token = _CRAWLING.set(True)
    try:
        yield
    finally:
        _CRAWLING.reset(token)


# ----------------------------------------------------------------------------------------------- publishers
@dataclass(frozen=True, slots=True)
class Alternative:
    """A publisher's own documented channel that can carry the same item: its API, feed or oEmbed."""
    name: str
    kind: str                                   # "api" | "feed" | "oembed"
    urls: tuple[str, ...]                       # the first is required, the rest add detail when they answer
    accept: frozenset[str]
    to_html: Callable[[list[Any], str], tuple[str, str] | None]
    account: str = ""                           # an owner account that raises this API's limits, when allowed
    headers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Publisher:
    name: str
    hosts: tuple[str, ...]                       # host names, matched with their subdomains
    min_delay: float = 0.0                       # the spacing its terms ask for
    note: str = ""                               # what its terms or answers say about automated reading
    owner_action: str = ""
    alternatives: Callable[[str], list[Alternative]] | None = None


def _json(resource: Any) -> Any:
    return json.loads(bytes(resource.content or b"").decode("utf-8", "replace") or "null")


def _page(title: str, body: str) -> tuple[str, str]:
    return title, f"<html><head><title>{html.escape(title)}</title></head><body><article><h1>{html.escape(title)}</h1>{body}</article></body></html>"


# Stack Exchange ------------------------------------------------------------------------------------------------
_SE_SITES = {"stackoverflow.com": "stackoverflow", "superuser.com": "superuser", "serverfault.com": "serverfault",
             "askubuntu.com": "askubuntu", "mathoverflow.net": "mathoverflow.net", "stackapps.com": "stackapps"}


def _stack_exchange(url: str) -> list[Alternative]:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().removeprefix("www.")
    site = _SE_SITES.get(host) or (host.removesuffix(".stackexchange.com") if host.endswith(".stackexchange.com") else "")
    match = re.match(r"/(?:questions|q)/(\d+)", parts.path)
    if not site or not match:
        return []
    base, question = "https://api.stackexchange.com/2.3", match.group(1)
    return [Alternative("the Stack Exchange API", "api",
                        (f"{base}/questions/{question}?site={site}&filter=withbody",
                         f"{base}/questions/{question}/answers?site={site}&filter=withbody&sort=votes&order=desc&pagesize=5"),
                        JSON, _stack_exchange_html)]


def _stack_exchange_html(resources: list[Any], target: str) -> tuple[str, str] | None:
    items = (_json(resources[0]) or {}).get("items") or []
    if not items:
        return None
    question = items[0]
    title = html.unescape(str(question.get("title") or "Question"))
    body = f"<p>Question score {question.get('score', 0)}; tags: {', '.join(question.get('tags') or [])}.</p>"
    body += str(question.get("body") or "")
    answers = ((_json(resources[1]) or {}).get("items") or []) if len(resources) > 1 else []
    for answer in answers:
        accepted = ", accepted" if answer.get("is_accepted") else ""
        body += f"<h2>Answer (score {answer.get('score', 0)}{accepted})</h2>{answer.get('body') or ''}"
    body += "<p>Content from Stack Exchange, licensed CC BY-SA, read through the Stack Exchange API.</p>"
    return _page(title, body)


# Scholarly works: OpenAlex and Crossref ---------------------------------------------------------------------------
_DOI = re.compile(r"(10\.\d{4,9}/[^\s?#\"<>]+)", re.I)


def _work_ids(url: str) -> list[tuple[str, str]]:
    """("openalex id", "doi or empty") pairs that name the scholarly work this address is about."""
    parts = urlsplit(url)
    host, path = (parts.hostname or "").lower(), unquote(parts.path)
    found: list[tuple[str, str]] = []
    if host.endswith("pubmed.ncbi.nlm.nih.gov") and (match := re.match(r"/(\d{4,10})", path)):
        found.append((f"pmid:{match.group(1)}", ""))
    if host.endswith("arxiv.org") and (match := re.match(r"/(?:abs|pdf|html)/(\d{4}\.\d{4,5})", path)):
        doi = f"10.48550/arxiv.{match.group(1)}"
        found.append((f"doi:{doi}", doi))
    if host.endswith("nature.com") and (match := re.match(r"/articles/(s?\d[\w.-]+)", path)):
        doi = f"10.1038/{match.group(1)}"
        found.append((f"doi:{doi}", doi))
    if match := _DOI.search(path):
        doi = re.sub(r"(/(full|abstract|pdf|epdf|html|summary))+/?$|\.pdf$", "", match.group(1).rstrip("/."), flags=re.I)
        found.append((f"doi:{doi}", doi))
    seen, unique = set(), []
    for item in found:
        if item[0].lower() not in seen:
            seen.add(item[0].lower())
            unique.append(item)
    return unique


def _scholarly(url: str) -> list[Alternative]:
    routes = []
    for work, doi in _work_ids(url)[:2]:
        routes.append(Alternative("OpenAlex (the work's open catalogue record)", "api",
                                  (f"https://api.openalex.org/works/{quote(work, safe=':/')}",), JSON, _openalex_html))
        if doi:
            routes.append(Alternative("Crossref (the publisher's registered metadata)", "api",
                                      (f"https://api.crossref.org/works/{quote(doi, safe='/')}",), JSON, _crossref_html))
    return routes


def _openalex_html(resources: list[Any], target: str) -> tuple[str, str] | None:
    work = _json(resources[0]) or {}
    title = str(work.get("display_name") or work.get("title") or "")
    if not title:
        return None
    index = work.get("abstract_inverted_index") or {}
    words: dict[int, str] = {}
    for word, positions in index.items():
        for position in positions:
            words[int(position)] = word
    abstract = " ".join(words[key] for key in sorted(words))
    authors = ", ".join(str((item.get("author") or {}).get("display_name") or "")
                        for item in (work.get("authorships") or [])[:12])
    venue = str(((work.get("primary_location") or {}).get("source") or {}).get("display_name") or "")
    open_copy = (work.get("best_oa_location") or {}).get("landing_page_url") or ""
    body = (f"<p>{html.escape(authors)}{'. ' if authors else ''}{html.escape(venue)} {work.get('publication_year') or ''}."
            f" DOI: {html.escape(str(work.get('doi') or ''))}</p>")
    body += f"<h2>Abstract</h2><p>{html.escape(abstract)}</p>" if abstract else "<p>No abstract in the catalogue record.</p>"
    if open_copy:
        body += f'<p>Open-access copy: <a href="{html.escape(open_copy)}">{html.escape(open_copy)}</a></p>'
    body += "<p>Record from OpenAlex (CC0).</p>"
    return _page(title, body)


def _crossref_html(resources: list[Any], target: str) -> tuple[str, str] | None:
    message = (_json(resources[0]) or {}).get("message") or {}
    title = " ".join(message.get("title") or [])
    if not title:
        return None
    authors = ", ".join(" ".join(filter(None, (item.get("given"), item.get("family"))))
                        for item in (message.get("author") or [])[:12])
    venue = " ".join(message.get("container-title") or [])
    abstract = re.sub(r"(?s)<[^>]+>", " ", str(message.get("abstract") or ""))
    year = ((message.get("issued") or {}).get("date-parts") or [[None]])[0][0]
    body = f"<p>{html.escape(authors)}. {html.escape(venue)} {year or ''}. DOI: {html.escape(str(message.get('DOI') or ''))}</p>"
    body += f"<h2>Abstract</h2><p>{html.escape(' '.join(abstract.split()))}</p>" if abstract.strip() else \
        "<p>The publisher registered no abstract.</p>"
    body += f"<p>Publisher: {html.escape(str(message.get('publisher') or ''))}. Metadata from Crossref.</p>"
    return _page(title, body)


# GitHub ----------------------------------------------------------------------------------------------------------
_GITHUB_RESERVED = {"orgs", "topics", "marketplace", "features", "about", "login", "settings", "search", "explore",
                    "sponsors", "collections", "trending", "enterprise", "pricing", "site", "security", "apps",
                    "users", "readme", "customer-stories", "notifications", "pulls", "issues", "codespaces"}


def _github(url: str) -> list[Alternative]:
    parts = urlsplit(url)
    segments = [segment for segment in parts.path.split("/") if segment]
    if (parts.hostname or "").lower() not in {"github.com", "www.github.com"} or len(segments) < 2 \
            or segments[0].lower() in _GITHUB_RESERVED:
        return []
    owner, repo = segments[0], segments[1].removesuffix(".git")
    base = f"https://api.github.com/repos/{quote(owner)}/{quote(repo)}"
    if len(segments) >= 4 and segments[2] in {"issues", "pull"} and segments[3].isdigit():
        return [Alternative("the GitHub API", "api", (f"{base}/issues/{segments[3]}",
                                                       f"{base}/issues/{segments[3]}/comments?per_page=20"),
                            JSON, _github_issue_html, account="github")]
    if len(segments) >= 5 and segments[2] == "blob":
        path = "/".join(quote(segment) for segment in segments[4:])
        return [Alternative("the GitHub API", "api", (f"{base}/contents/{path}?ref={quote(segments[3])}",),
                            JSON, _github_file_html, account="github")]
    return [Alternative("the GitHub API", "api", (base, f"{base}/readme"), JSON, _github_repo_html, account="github")]


def _decoded(item: dict[str, Any]) -> str:
    if item.get("encoding") == "base64":
        return base64.b64decode(str(item.get("content") or "")).decode("utf-8", "replace")
    return str(item.get("content") or "")


def _github_repo_html(resources: list[Any], target: str) -> tuple[str, str] | None:
    repo = _json(resources[0]) or {}
    if not repo.get("full_name"):
        return None
    licence = (repo.get("license") or {}).get("spdx_id") or "no licence stated"
    body = (f"<p>{html.escape(str(repo.get('description') or ''))}</p><p>Stars {repo.get('stargazers_count', 0)}, "
            f"forks {repo.get('forks_count', 0)}, open issues {repo.get('open_issues_count', 0)}; licence {licence}; "
            f"last push {repo.get('pushed_at') or 'unknown'}; topics: {', '.join(repo.get('topics') or [])}.</p>")
    if len(resources) > 1:
        readme = _decoded(_json(resources[1]) or {})
        body += f"<h2>README</h2><pre>{html.escape(readme[:60_000])}</pre>"
    return _page(str(repo["full_name"]), body)


def _github_issue_html(resources: list[Any], target: str) -> tuple[str, str] | None:
    issue = _json(resources[0]) or {}
    if not issue.get("title"):
        return None
    body = (f"<p>#{issue.get('number')} by {html.escape(str((issue.get('user') or {}).get('login') or ''))}, "
            f"{issue.get('state')}, opened {issue.get('created_at')}.</p><pre>{html.escape(str(issue.get('body') or '')[:40_000])}</pre>")
    comments = (_json(resources[1]) or []) if len(resources) > 1 else []
    for comment in comments[:20] if isinstance(comments, list) else []:
        body += (f"<h2>Comment by {html.escape(str((comment.get('user') or {}).get('login') or ''))}</h2>"
                 f"<pre>{html.escape(str(comment.get('body') or '')[:8_000])}</pre>")
    return _page(str(issue["title"]), body)


def _github_file_html(resources: list[Any], target: str) -> tuple[str, str] | None:
    item = _json(resources[0]) or {}
    if item.get("type") != "file":
        return None
    return _page(str(item.get("path") or "file"), f"<pre>{html.escape(_decoded(item)[:120_000])}</pre>")


# Mastodon and other fediverse servers ------------------------------------------------------------------------------
def _mastodon(url: str) -> list[Alternative]:
    parts = urlsplit(url)
    match = re.fullmatch(r"/@[\w.]+(?:@[\w.-]+)?/(\d{6,20})/?", parts.path)
    if not match or not parts.hostname:
        return []
    return [Alternative(f"{parts.hostname}'s Mastodon API", "api",
                        (f"https://{parts.hostname}/api/v1/statuses/{match.group(1)}",), JSON, _mastodon_html)]


def _mastodon_html(resources: list[Any], target: str) -> tuple[str, str] | None:
    status = _json(resources[0]) or {}
    if not status.get("content") or not status.get("uri"):
        return None
    account = status.get("account") or {}
    title = f"Post by {account.get('display_name') or account.get('acct') or 'unknown'} ({status.get('created_at', '')[:10]})"
    return _page(title, str(status["content"]) + f"<p>Account: {html.escape(str(account.get('acct') or ''))}.</p>")


# Feeds: Medium, Substack, the New York Times, and any site that announces one ----------------------------------------
_NYT_SECTIONS = {"us": "US", "nyregion": "NYRegion", "world": "World", "business": "Business", "technology": "Technology",
                 "science": "Science", "health": "Health", "sports": "Sports", "arts": "Arts", "books": "Books",
                 "style": "FashionandStyle", "travel": "Travel", "magazine": "Magazine", "realestate": "RealEstate",
                 "upshot": "Upshot", "climate": "Climate", "opinion": "Opinion", "politics": "Politics",
                 "movies": "Movies", "theater": "Theater", "education": "Education", "your-money": "YourMoney",
                 "well": "Well", "dining": "DiningandWine", "obituaries": "Obituaries"}


def feed_route(feed_url: str, name: str) -> Alternative:
    return Alternative(name, "feed", (feed_url,), FEEDS, feed_item_html)


def _medium(url: str) -> list[Alternative]:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    segments = [segment for segment in parts.path.split("/") if segment]
    if host == "medium.com" and segments:
        return [feed_route(f"https://medium.com/feed/{segments[0]}", "Medium's RSS feed")]
    if host.endswith(".medium.com"):
        return [feed_route(f"https://{host}/feed", "Medium's RSS feed")]
    return []


def _substack(url: str) -> list[Alternative]:
    host = (urlsplit(url).hostname or "").lower()
    return [feed_route(f"https://{host}/feed", "the newsletter's RSS feed")] if host.endswith(".substack.com") else []


def _nytimes(url: str) -> list[Alternative]:
    segments = [segment for segment in urlsplit(url).path.split("/") if segment]
    section = next((segment for segment in segments if segment in _NYT_SECTIONS), "")
    routes = []
    if section:
        routes.append(feed_route(f"https://rss.nytimes.com/services/xml/rss/nyt/{_NYT_SECTIONS[section]}.xml",
                                 "the New York Times' RSS feed"))
    routes.append(feed_route("https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml", "the New York Times' RSS feed"))
    return routes


def _oembed(endpoint: str, name: str) -> Callable[[str], list[Alternative]]:
    def build(url: str) -> list[Alternative]:
        return [Alternative(name, "oembed", (f"{endpoint}?url={quote(url, safe='')}&format=json",), JSON, _oembed_html)]
    return build


def _oembed_html(resources: list[Any], target: str) -> tuple[str, str] | None:
    data = _json(resources[0]) or {}
    title = str(data.get("title") or "")
    if not title:
        return None
    return _page(title, f"<p>By {html.escape(str(data.get('author_name') or 'unknown'))} on "
                        f"{html.escape(str(data.get('provider_name') or ''))}. Only the title and author are published "
                        f"through the embed service.</p>")


def _hacker_news(url: str) -> list[Alternative]:
    parts = urlsplit(url)
    match = re.search(r"(?:^|&)id=(\d+)", parts.query)
    if (parts.hostname or "").lower() != "news.ycombinator.com" or parts.path != "/item" or not match:
        return []
    return [Alternative("the Hacker News API", "api", (f"https://hacker-news.firebaseio.com/v0/item/{match.group(1)}.json",),
                        JSON, _hacker_news_html)]


def _hacker_news_html(resources: list[Any], target: str) -> tuple[str, str] | None:
    item = _json(resources[0]) or {}
    if not item or item.get("deleted") or item.get("dead"):
        return None
    title = str(item.get("title") or f"Comment by {item.get('by', 'unknown')}")
    body = f"<p>By {html.escape(str(item.get('by') or ''))}; score {item.get('score', 0)}; {len(item.get('kids') or [])} replies.</p>"
    body += str(item.get("text") or "")
    if item.get("url"):
        body += f'<p>Link: <a href="{html.escape(item["url"])}">{html.escape(item["url"])}</a></p>'
    return _page(title, body)


PUBLISHERS: tuple[Publisher, ...] = (
    Publisher("Stack Exchange", ("stackoverflow.com", "stackexchange.com", "superuser.com", "serverfault.com",
                                 "askubuntu.com", "mathoverflow.net", "stackapps.com"),
              note="Stack Exchange offers its content to programs through its API (CC BY-SA); its pages often put "
                   "automated readers through a Cloudflare check.", alternatives=_stack_exchange),
    Publisher("Stack Exchange API", ("api.stackexchange.com",), min_delay=.1,
              note="Keyless use is limited to 300 requests a day per address."),
    Publisher("Scholarly publishers", ("doi.org", "pubmed.ncbi.nlm.nih.gov", "arxiv.org", "nature.com", "sciencedirect.com",
                                       "wiley.com", "tandfonline.com", "springer.com", "sagepub.com", "acm.org",
                                       "science.org", "pnas.org", "cell.com", "academic.oup.com", "jstor.org",
                                       "researchgate.net", "ieee.org"),
              note="Paper pages are often for subscribers or behind automated-traffic checks; the open catalogue "
                   "record (OpenAlex) and the registered metadata (Crossref) are published for programs.",
              alternatives=_scholarly),
    Publisher("OpenAlex", ("api.openalex.org",), min_delay=.1),
    Publisher("Crossref", ("api.crossref.org",), min_delay=.1),
    Publisher("GitHub", ("github.com",), note="GitHub's API answers 60 anonymous requests an hour; with your GitHub "
                                              "sign-in allowed for research it answers 5,000.", alternatives=_github),
    Publisher("GitHub API", ("api.github.com",), min_delay=.25),
    Publisher("Medium", ("medium.com",), alternatives=_medium),
    Publisher("Substack", ("substack.com",), alternatives=_substack),
    Publisher("The New York Times", ("nytimes.com",),
              note="nytimes.com answers automated readers with a DataDome check; its RSS feeds are open.",
              alternatives=_nytimes),
    Publisher("TikTok", ("tiktok.com",), alternatives=_oembed("https://www.tiktok.com/oembed", "TikTok's embed service")),
    Publisher("YouTube", ("youtube.com", "youtu.be"),
              note="YouTube's embed service answers directly but refuses Tor exit addresses.",
              alternatives=_oembed("https://www.youtube.com/oembed", "YouTube's embed service")),
    Publisher("Hacker News", ("news.ycombinator.com",),
              note="Its robots.txt asks for 30 seconds between requests; the API refuses Tor connections.",
              alternatives=_hacker_news),
    Publisher("Wikimedia", ("wikipedia.org", "wikimedia.org", "wikidata.org", "wiktionary.org", "wikibooks.org",
                            "wikiquote.org", "wikisource.org", "wikivoyage.org", "wikinews.org", "mediawiki.org"),
              note="Wikimedia refuses automated readers that do not identify themselves with contact details "
                   "(its User-Agent policy); its APIs are refused the same way.",
              owner_action="Set a research contact if you want HAYAT to identify itself to Wikimedia: in Research access, or by saying "
                           '"set my research contact to" and a web page or address you choose.'),
    Publisher("Reddit", ("reddit.com", "redd.it"),
              note="Reddit's robots.txt closes the site and its API (oauth.reddit.com) to automated readers."),
    Publisher("X", ("x.com", "twitter.com", "t.co"),
              note="X shows posts only to signed-in visitors, and its embed endpoint is closed by robots.txt."),
    Publisher("LinkedIn", ("linkedin.com",), note="LinkedIn shows profiles and posts only to signed-in members."),
    Publisher("Meta", ("facebook.com", "instagram.com", "threads.net", "threads.com"),
              note="Meta shows this only to signed-in visitors; its embed API needs a Meta app token."),
    Publisher("FOSSGIS routing servers", ("routing.openstreetmap.de", "valhalla1.openstreetmap.de"), min_delay=1.0,
              note="FOSSGIS's routing policy asks for at most one request a second, a valid User-Agent and no heavy "
                   "use (routing.openstreetmap.de/about.html)."),
    Publisher("U.S. SEC", ("sec.gov",), min_delay=.1,
              note="The SEC asks automated tools to declare who runs them in the User-Agent and to stay under 10 "
                   "requests a second.", owner_action="Set a research contact if the SEC refuses HAYAT."),
)


def publisher_for(host: str) -> Publisher | None:
    host = host.lower().removeprefix("www.")
    best: Publisher | None = None
    best_length = -1
    for publisher in PUBLISHERS:
        for name in publisher.hosts:
            if (host == name or host.endswith("." + name)) and len(name) > best_length:
                best, best_length = publisher, len(name)
    return best


def host_delay(host: str) -> float:
    """The spacing a host asks for: its publisher's documented rate, or the owner's rule for it."""
    publisher = publisher_for(host)
    spacing = publisher.min_delay if publisher else 0.0
    try:
        spacing = max(spacing, float(owner_rule(host).get("min_delay") or 0))
    except (TypeError, ValueError):
        pass
    return spacing


# ----------------------------------------------------------------------------------------------- feeds
_FEED_LINK = re.compile(r"<link\b[^>]*>", re.I)
_COMMON_FEEDS = ("/feed", "/rss", "/feed.xml", "/rss.xml", "/atom.xml", "/index.xml")


def announced_feeds(page_html: str, base: str) -> list[str]:
    """Feeds a page announces with <link rel="alternate" type="application/rss+xml"> and the like."""
    found = []
    for tag in _FEED_LINK.findall(page_html[:300_000]):
        if not re.search(r"rel\s*=\s*[\"']?[^\"'>]*alternate", tag, re.I):
            continue
        if not re.search(r"type\s*=\s*[\"']?application/(rss|atom|feed)\+(xml|json)", tag, re.I):
            continue
        href = re.search(r"href\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
        if href:
            address = urljoin(base, html.unescape(href.group(1)))
            if urlsplit(address).scheme in {"http", "https"} and address not in found:
                found.append(address)
    return found


def wordpress_api(page_html: str, base: str) -> str:
    """The WordPress REST API root a page announces (<link rel="https://api.w.org/">), or ""."""
    for tag in _FEED_LINK.findall(page_html[:300_000]):
        if "api.w.org" in tag:
            href = re.search(r"href\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
            if href:
                return urljoin(base, html.unescape(href.group(1)))
    return ""


def _same_item(link: str, target: str) -> bool:
    from app.research.deduplication import canonicalize_url

    if not link:
        return False
    if canonicalize_url(link) == canonicalize_url(target):
        return True
    left, right = urlsplit(link), urlsplit(target)
    same_site = (left.hostname or "").lower().removeprefix("www.") == (right.hostname or "").lower().removeprefix("www.")
    return same_site and left.path.rstrip("/") == right.path.rstrip("/") and len(right.path.strip("/")) > 3


def feed_item_html(resources: list[Any], target: str) -> tuple[str, str] | None:
    """The feed entry for `target`, with its full content where the feed carries it; None if it isn't in the feed."""
    resource = resources[0]
    content_type = str((resource.headers or {}).get("content-type", "")).lower()
    raw = bytes(resource.content or b"")
    if "json" in content_type:
        try:
            data = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            return None
        for item in data.get("items") or [] if isinstance(data, dict) else []:
            if _same_item(str(item.get("url") or item.get("id") or ""), target):
                title = str(item.get("title") or "")
                return _page(title, str(item.get("content_html") or html.escape(str(item.get("content_text") or
                                                                                      item.get("summary") or ""))))
        return None
    import feedparser

    parsed = feedparser.parse(raw)
    for entry in parsed.entries:
        if _same_item(str(entry.get("link") or ""), target) or _same_item(str(entry.get("id") or ""), target):
            content = ""
            if entry.get("content"):
                content = max((str(part.get("value") or "") for part in entry["content"]), key=len)
            content = content or str(entry.get("summary") or "")
            title = str(entry.get("title") or "")
            byline = str(entry.get("author") or "")
            dated = str(entry.get("published") or entry.get("updated") or "")
            meta = f"<p>{html.escape(byline)}{' · ' if byline and dated else ''}{html.escape(dated)}</p>"
            return _page(title, meta + content)
    return None


def _wordpress_html(resources: list[Any], target: str) -> tuple[str, str] | None:
    posts = _json(resources[0]) or []
    for post in posts if isinstance(posts, list) else []:
        if _same_item(str(post.get("link") or ""), target):
            title = html.unescape(re.sub(r"<[^>]+>", "", str((post.get("title") or {}).get("rendered") or "")))
            return _page(title, str((post.get("content") or {}).get("rendered") or ""))
    return None


# ----------------------------------------------------------------------------------------------- credentials
class Credentials:
    """Owner sign-ins for research, used only when the owner allowed that account, for GETs to its API host."""

    def __init__(self, accounts: Any = None) -> None:
        self.accounts = accounts

    def allowed(self, account: str) -> bool:
        return account in owner_settings().get("accounts", [])

    def headers(self, alternative: Alternative, url: str) -> dict[str, str]:
        account = alternative.account
        if not account or self.accounts is None or not self.allowed(account):
            return {}
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.port not in {None, 443} or (parts.hostname or "").lower() not in ACCOUNT_HOSTS.get(account, frozenset()):
            return {}
        try:
            if not (self.accounts.status(account) or {}).get("connected"):
                return {}
            return {"Authorization": f"Bearer {self.accounts.bearer(account)}"}
        except Exception:   # an expired sign-in that cannot refresh: read anonymously, the note says so
            return {}


# ----------------------------------------------------------------------------------------------- recovery
@dataclass(slots=True)
class AccessNote:
    """One refusal in a research run: the diagnosis, what was read instead (if anything) and what was tried."""
    diagnosis: AccessDiagnosis
    alternative: str = ""
    alternative_url: str = ""
    tried: list[str] = field(default_factory=list)
    remembered: bool = False                    # this run skipped the request because the refusal was known

    def line(self) -> str:
        text = self.diagnosis.sentence()
        if self.alternative:
            return f"{text} HAYAT read the same item through {self.alternative} instead."
        if "other_sources" in self.diagnosis.next_steps and self.tried:
            return f"{text} The publisher's own alternatives didn't carry it ({'; '.join(self.tried[:3])}), so the answer uses other sources."
        return f"{text} The answer uses other sources."

    def to_dict(self) -> dict[str, Any]:
        return {"diagnosis": self.diagnosis.to_dict(), "alternative": self.alternative,
                "alternative_url": self.alternative_url, "tried": list(self.tried), "remembered": self.remembered,
                "line": self.line()}

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> AccessNote:
        diagnosis = dict(value.get("diagnosis") or {})
        known = {name for name in AccessDiagnosis.__dataclass_fields__}
        return cls(AccessDiagnosis(**{key: item for key, item in diagnosis.items() if key in known}),
                   str(value.get("alternative") or ""), str(value.get("alternative_url") or ""),
                   list(value.get("tried") or []), bool(value.get("remembered")))


class AccessFailure(PermissionError):
    """A page known to refuse HAYAT on this route, skipped without a request; carries its note."""

    def __init__(self, note: AccessNote) -> None:
        super().__init__(note.line())
        self.access_note = note
        self.diagnosis = note.diagnosis


class AccessRecovery:
    """Turns a refusal into the publisher's best permitted alternative, or an honest note, and remembers both."""

    #: At most this many alternative requests for one refused page, so recovery never eats a run's budget.
    MAX_REQUESTS = 4

    def __init__(self, fetcher: Any, extractor: Any, knowledge: Any = None, accounts: Any = None) -> None:
        self.fetcher = fetcher
        self.extractor = extractor
        self.knowledge = knowledge
        self.credentials = Credentials(accounts)
        self._feeds: dict[str, list[str]] = {}      # host -> feeds it announced or answered on, this session
        self._lock = threading.Lock()

    @property
    def route_kind(self) -> str:
        return route_of(self.fetcher)

    # -- memory --------------------------------------------------------------------------------------------------
    def remembered(self, url: str) -> AccessNote | None:
        if self.knowledge is None:
            return None
        try:
            value = self.knowledge.access_refusal(url, self.route_kind)
        except Exception:
            return None
        if not value:
            return None
        note = AccessNote.from_dict(value)
        if note.diagnosis.kind in ROBOTS_KINDS and robots_waived():
            return None      # the owner chose not to apply robots.txt to their own reads
        note.remembered = True
        return note

    def remember(self, note: AccessNote) -> None:
        if self.knowledge is None or note.remembered:
            return
        diagnosis = note.diagnosis
        seconds = REMEMBER_SECONDS.get(diagnosis.kind, 0)
        if diagnosis.retry_at:
            try:
                seconds = max(seconds, (datetime.fromisoformat(diagnosis.retry_at) - datetime.now(UTC)).total_seconds())
            except ValueError:
                pass
        if seconds <= 0:
            return
        try:
            self.knowledge.remember_access(note.to_dict(), (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat())
        except Exception:
            from app.logging import log_swallowed
            log_swallowed(_log, "remembering a research refusal")

    def allows_browser(self, url: str) -> bool:
        """False when the page refused HAYAT for a reason a browser must not be used to get past."""
        note = self.remembered(url)
        return note is None or note.diagnosis.kind not in PROTECTIVE

    # -- alternatives ------------------------------------------------------------------------------------------------
    def alternatives(self, url: str, diagnosis: AccessDiagnosis) -> list[Alternative]:
        routes: list[Alternative] = []
        if not {"publisher_api", "publisher_feed"} & set(diagnosis.next_steps):
            return routes
        publisher = publisher_for(diagnosis.host or (urlsplit(url).hostname or ""))
        if publisher is not None and publisher.alternatives is not None:
            routes.extend(publisher.alternatives(url))
        if not publisher or publisher.alternatives is None:
            routes.extend(_mastodon(url))
        if "publisher_feed" in diagnosis.next_steps:
            with self._lock:
                known = list(self._feeds.get(diagnosis.host, []))
            for feed in known:
                if not any(feed in route.urls for route in routes):
                    routes.append(feed_route(feed, "the site's own feed"))
        return [route for route in routes if route.kind == "api"] if diagnosis.kind == "robots_disallowed" else routes

    def _discover(self, url: str, deadline: float) -> list[Alternative]:
        """The site's announced feeds and WordPress API, read from its home page when that page is readable.

        One request (the home page), once per host per session; what it announced is reused for later pages."""
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        with self._lock:
            if host in self._feeds:
                return []
            self._feeds[host] = []
        home = f"{parts.scheme}://{parts.netloc}/"
        routes: list[Alternative] = []
        try:
            page = self.fetcher.fetch(home, 1_500_000, {"text/html", "application/xhtml+xml"},
                                      timeout=max(1.0, min(10.0, deadline - time.monotonic())))
            text = bytes(page.content or b"").decode("utf-8", "replace")
            feeds = announced_feeds(text, page.final_url or home)
            api = wordpress_api(text, page.final_url or home)
        except Exception:
            feeds, api = [], ""
        with self._lock:
            self._feeds[host] = feeds[:4]
        routes.extend(feed_route(feed, "the site's own feed") for feed in feeds[:3])
        slug = [segment for segment in parts.path.split("/") if segment][-1:] if parts.path.strip("/") else []
        if api and slug:
            routes.append(Alternative("the site's WordPress API", "api",
                                      (urljoin(api.rstrip("/") + "/", f"wp/v2/posts?slug={quote(slug[0])}"
                                               "&_fields=title,content,link,date,modified"),), JSON, _wordpress_html))
        if not feeds:
            routes.extend(feed_route(f"{parts.scheme}://{parts.netloc}{path}", "the site's own feed")
                          for path in _COMMON_FEEDS[:2])
        return routes

    def recover(self, url: str, diagnosis: AccessDiagnosis, query: str, max_bytes: int,
                seconds: float = 20.0) -> tuple[Any | None, AccessNote]:
        """The same item through a permitted alternative, as a SourceDocument, or None, with the note either way."""
        from app.research.fetcher import FetchedResource

        note = AccessNote(diagnosis)
        deadline = time.monotonic() + max(1.0, seconds)
        routes = self.alternatives(url, diagnosis)
        requests = 0
        publisher = publisher_for(diagnosis.host)
        if "publisher_feed" in diagnosis.next_steps and (publisher is None or publisher.alternatives is None):
            with self._lock:
                fresh = diagnosis.host not in self._feeds
            routes.extend(self._discover(url, deadline))
            requests += int(fresh)
        for route in routes:
            if requests >= self.MAX_REQUESTS or time.monotonic() >= deadline:
                break
            resources = []
            for index, address in enumerate(route.urls):
                if requests >= self.MAX_REQUESTS or time.monotonic() >= deadline:
                    break
                requests += 1
                headers = self.credentials.headers(route, address)
                try:
                    resources.append(self.fetcher.fetch(address, min(max_bytes, 4 * 1024 * 1024), set(route.accept),
                                                        request_headers=headers or None,
                                                        timeout=max(1.0, min(15.0, deadline - time.monotonic()))))
                except Exception as exc:
                    found = diagnose(exc, address, route=self.route_kind, with_credentials=bool(headers))
                    if headers and found.kind == "credentials_rejected":
                        note.diagnosis.owner_action = found.owner_action   # say so; read anonymously next time
                    if index == 0:
                        note.tried.append(f"{route.name}: {found.title}")
                        break
            if not resources:
                continue
            try:
                converted = route.to_html(resources, url)
            except Exception:
                converted = None
            if not converted:
                note.tried.append(f"{route.name}: didn't include this item")
                continue
            title, body = converted
            content = body.encode("utf-8")
            resource = FetchedResource(url, url, 200, {"content-type": "text/html; charset=utf-8"}, content, 0,
                                       datetime.now(UTC).isoformat(), hashlib.sha256(content).hexdigest())
            document, _ms = self.extractor.extract(resource, query)
            document.title = document.title or title
            document.metadata["access"] = {"read_via": route.name, "via_url": route.urls[0], "via_kind": route.kind,
                                           "page_refused": diagnosis.kind, "page_status": diagnosis.status,
                                           "route": diagnosis.route}
            document.quality_reasons = [*document.quality_reasons, f"read_via_publisher_{route.kind}"]
            note.alternative, note.alternative_url = route.name, route.urls[0]
            return document, note
        return None, note


class AccessExplained(PermissionError):
    """A page refused HAYAT and nothing its publisher offers carried it: the plain explanation is the error."""

    for_owner = True

    def __init__(self, note: AccessNote) -> None:
        super().__init__(note.line())
        self.access_note = note
        self.diagnosis = note.diagnosis


def skipped_by_owner(url: str, route: str = "direct") -> AccessNote | None:
    """The owner's policy says not to read this site: a note, without a request."""
    host = (urlsplit(url).hostname or "").lower()
    if owner_rule(host).get("skip"):
        from app.research.access import _with_next_steps
        return AccessNote(_with_next_steps(AccessDiagnosis(url, "owner_skipped", None, route)))
    return None


def read_or_explain(research: Any, url: str, max_bytes: int) -> tuple[Any, Any, int, AccessNote | None]:
    """One page for a tool. (resource, document, ms, None) when it reads; (None, document, 0, note) when the
    publisher's permitted channel carried the item instead. A refusal with no permitted alternative is raised as
    AccessExplained (its message says why, in plain words); network trouble and missing pages are raised as they are."""
    from app.research.access import page_refusal, RefusalPage

    route = route_of(research.fetcher)
    skip = skipped_by_owner(url, route)
    if skip is not None:
        raise AccessExplained(skip)
    try:
        resource = research.fetcher.fetch(url, max_bytes)
        refusal = page_refusal(resource, route)
        if refusal is not None:
            raise RefusalPage(refusal)
        document, extraction_ms = research.extractor.extract(resource)
        return resource, document, extraction_ms, None
    except Exception as exc:
        diagnosis = diagnose(exc, url, route=route)
        if diagnosis.kind not in PROTECTIVE:
            raise
        document, note = research.access.recover(url, diagnosis, "", max_bytes, 20.0)
        research.access.remember(note)
        if document is not None:
            return None, document, 0, note
        raise AccessExplained(note) from exc


def check_access(research: Any, url: str) -> dict[str, Any]:
    """May HAYAT read this address, can it now, and if not, why not and what it may read instead."""
    from app.research.access import page_refusal, RefusalPage
    from app.research.fetcher import RobotsDisallowed

    url = str(url or "").strip()
    if urlsplit(url).scheme not in {"http", "https"} or not urlsplit(url).hostname:
        raise ValueError("Give a full web address starting with http:// or https://.")
    fetcher = research.fetcher
    host = (urlsplit(url).hostname or "").lower()
    route = route_of(fetcher)
    publisher = publisher_for(host)
    result: dict[str, Any] = {"research_access_view": True, "url": url, "host": host, "route": route,
                              "identity": fetcher.user_agent,
                              "publisher": {"name": publisher.name, "note": publisher.note,
                                            "owner_action": publisher.owner_action} if publisher else None,
                              "owner_rule": owner_rule(host)}
    robots: dict[str, Any] = {"consulted": bool(fetcher.respect_robots), "waived": robots_waived()}
    diagnosis: AccessDiagnosis | None = None
    status = None
    try:
        skip = skipped_by_owner(url, route)
        if skip is not None:
            robots["consulted"] = False
            diagnosis = skip.diagnosis
        elif fetcher.respect_robots:
            rules = fetcher.robots_rules(url)
            allowed, why = rules.verdict(fetcher.user_agent, url)
            robots.update(state=rules.state, allows=allowed, rule=why,
                          crawl_delay=rules.crawl_delay(fetcher.user_agent), sitemaps=rules.sitemaps[:5])
            if not allowed and not robots["waived"]:
                raise RobotsDisallowed(url, rules.detail if rules.state == "unreachable" else why,
                                       unreachable=rules.state == "unreachable")
        if skip is None:
            resource = fetcher.fetch(url, 2 * 1024 * 1024)
            status = resource.status_code
            refusal = page_refusal(resource, route)
            if refusal is not None:
                raise RefusalPage(refusal)
    except Exception as exc:
        diagnosis = diagnose(exc, url, route=route)
    result["robots"] = robots
    result["status"] = status if diagnosis is None else diagnosis.status
    paused = fetcher.cooldown(host)
    result["pause_seconds_left"] = round(paused[0]) if paused else 0
    if diagnosis is None:
        through = "Tor" if route == "tor" else "a direct connection"
        if robots.get("waived") and robots.get("allows") is False:
            sentence = (f"{host}'s robots.txt asks automated readers not to fetch this page; you chose not to apply "
                        f"robots.txt to research you ask for, and the page answered just now through {through}.")
        else:
            sentence = f"HAYAT may read {host}, and the page answered just now through {through}."
        result.update(readable=True, sentence=sentence)
        return result
    result["readable"] = False
    result["diagnosis"] = diagnosis.to_dict()
    document, note = research.access.recover(url, diagnosis, "", 2 * 1024 * 1024, 25.0)
    research.access.remember(note)
    result.update(alternative=note.alternative, alternative_url=note.alternative_url, tried=note.tried,
                  alternative_characters=len(document.text) if document is not None else 0,
                  sentence=note.line())
    return result


def access_report_lines(value: dict[str, Any]) -> list[str]:
    """A check or a history, as lines a person reads."""
    if value.get("research_access_view"):
        lines = [value.get("sentence", "")]
        robots = value.get("robots") or {}
        if robots.get("consulted") and "allows" in robots:
            line = f"robots.txt: {'allows' if robots['allows'] else 'disallows'} it ({robots.get('rule')})"
            line += f"; asks for {robots['crawl_delay']:g} s between requests" if robots.get("crawl_delay") else ""
            if robots.get("waived") and not robots["allows"]:
                line += "; you chose not to apply it to research you ask for"
            lines.append(line + ".")
        publisher = value.get("publisher") or {}
        if publisher.get("note"):
            lines.append(f"{publisher['name']}: {publisher['note']}")
        action = (value.get("diagnosis") or {}).get("owner_action") or publisher.get("owner_action")
        if action and not value.get("readable"):
            lines.append(f"You can: {action}")
        if value.get("pause_seconds_left"):
            lines.append(f"A pause the site asked for has {value['pause_seconds_left']} s left.")
        return [line for line in lines if line]
    rows = value.get("history") or []
    if not rows:
        return ["No page has refused HAYAT's research recently." if not value.get("host")
                else f"{value['host']} hasn't refused HAYAT's research recently."]
    return [f"{local_minute(row.get('observed_at'))} — {row.get('line', '')}" for row in rows]


def access_history(research: Any, host: str = "", limit: int = 10) -> dict[str, Any]:
    host = (urlsplit(host).hostname if "://" in host else host).strip().lower().removeprefix("www.") if host else ""
    rows = research.knowledge.access_history(max(1, min(int(limit), 50)), host)
    return {"research_access_history": True, "host": host, "history": rows}


def apply_settings(research: Any, contact: str | None = None, allow_account: str = "", disallow_account: str = "",
                   domain: str = "", min_delay: float | None = None, skip: bool | None = None, note: str | None = None,
                   clear_domain: bool = False, robots: str | None = None, approvals: Any = None) -> dict[str, Any]:
    """Change the owner's research access choices; with no arguments, show them.

    Turning robots.txt off for the owner's research asks the approval broker once, so the model cannot switch it off
    by itself; turning it back on never asks."""
    settings = owner_settings()
    changes: list[str] = []
    if robots is not None:
        robots = str(robots).strip().lower()
        if robots not in ROBOTS_CHOICES:
            raise ValueError("Choose obey or skip_for_owner for robots.txt.")
        if robots == "skip_for_owner" and settings.get("robots") != "skip_for_owner":
            reason = ("Let research you ask for read pages whose robots.txt asks automated readers not to? HAYAT's "
                      "background learning and other unattended work keep obeying robots.txt, and rate limits, "
                      "automated-traffic checks, sign-ins, paywalls and region blocks stay respected.")
            if approvals is None or not approvals.authorize("research_robots_choice", reason, {"robots": robots}):
                raise PermissionError("robots.txt stays obeyed: turning it off for research you ask for needs your "
                                      "approval at this computer.")
        if settings.get("robots") != robots:
            settings["robots"] = robots
            changes.append("robots.txt is obeyed for every read again" if robots == "obey" else
                           "robots.txt no longer applies to research you ask for; HAYAT's background work still obeys it")
    if contact is not None:
        settings["contact"] = valid_contact(contact)
        changes.append(f"research contact {'set to ' + settings['contact'] if settings['contact'] else 'removed'}")
    for name, add in ((allow_account, True), (disallow_account, False)):
        if not name:
            continue
        name = name.strip().lower()
        if name not in ACCOUNT_HOSTS:
            raise ValueError(f"Research can use these sign-ins: {', '.join(sorted(ACCOUNT_HOSTS))}.")
        accounts = [item for item in settings["accounts"] if item != name] + ([name] if add else [])
        settings["accounts"] = accounts
        changes.append(f"research {'may' if add else 'may not'} use your {name} sign-in")
    if domain:
        domain = (urlsplit(domain).hostname if "://" in domain else domain).strip().lower().removeprefix("www.").rstrip(".")
        if not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", domain or ""):
            raise ValueError("Give a site name such as example.org.")
        if clear_domain:
            settings["domains"].pop(domain, None)
            changes.append(f"rule for {domain} removed")
        else:
            rule = settings["domains"].setdefault(domain, {})
            if min_delay is not None:
                if not 0 <= float(min_delay) <= 3600:
                    raise ValueError("Use between 0 and 3600 seconds between requests.")
                rule["min_delay"] = float(min_delay)
            if skip is not None:
                rule["skip"] = bool(skip)
            if note is not None:
                rule["note"] = " ".join(str(note).split())[:200]
            changes.append(f"rule for {domain}: {json.dumps(rule)}")
    if changes:
        settings = save_owner_settings(settings)
    identity = research.refresh_identity() if hasattr(research, "refresh_identity") else ""
    return {"research_access_settings": True, **settings, "identity": identity, "changes": changes,
            "basis": "A research contact is sent to every site research reads, through Tor too. A sign-in allowed "
                     "here is used only for reads, only on that provider's API. robots.txt set to skip_for_owner does not "
                     "apply to research you ask for; HAYAT's unattended work still obeys it."}


_TARGET = r"(?P<target>https?://\S+|(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/\S*)?)"
_SITE = r"(?P<site>(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,})"


def access_request(text: str) -> dict[str, Any] | None:
    """Chat phrasings for the access tools: check one address, show refusals, change the owner's choices."""
    raw = " ".join(str(text or "").split()).strip(" ?.!")
    value = raw.lower()
    if match := re.fullmatch(r"(?:please\s+)?(?:why\s+(?:can'?t|couldn'?t|didn'?t|won'?t|cannot|could\s+not)\s+(?:you|hayat)\s+"
                             r"(?:read|open|access|fetch|load|get\s+into)|can\s+(?:you|hayat)\s+(?:read|access|open|fetch)|"
                             r"(?:are\s+you|is\s+hayat)\s+(?:allowed|permitted)\s+to\s+read|(?:check|test|diagnose)\s+"
                             r"(?:your\s+|hayat'?s\s+|the\s+)?(?:access|robots(?:\.txt)?)\s+(?:to|for|of)|"
                             r"(?:what\s+does|check)\s+(?:the\s+)?robots\.txt\s+(?:of|for|on)?\s*say\s+(?:about|for)?)\s+"
                             + _TARGET + r"(?:\s+now)?", value):
        target = raw[match.start("target"):match.end("target")]
        return {"tool": "research_access_check",
                "arguments": {"url": target if "://" in target else f"https://{target}"}}
    if match := re.fullmatch(r"(?:(?:which|what)\s+(?:sites|websites|pages|sources)\s+(?:have\s+)?(?:refused|blocked|denied|rejected)"
                             r"\s+(?:you|hayat|your\s+research)(?:\s+recently)?|(?:show|list)\s+(?:me\s+)?(?:the\s+|your\s+)?"
                             r"(?:access|refusal|blocked)\s+(?:history|log|problems|list)|why\s+(?:did|do|does)\s+(?:sites|"
                             r"websites|pages|sources)\s+(?:refuse|block)\s+(?:you|hayat))(?:\s+(?:on|from|at|for)\s+" + _SITE + r")?",
                             value):
        site = match.group("site") or ""
        return {"tool": "research_access_history", "arguments": {"host": site} if site else {}}
    if match := re.fullmatch(r"(?:please\s+)?(?:set|use|make|add)\s+(?:my\s+|a\s+|the\s+)?research\s+contact\s+(?:to\s+|as\s+)?"
                             r"(?P<contact>\S+)", value):
        contact = raw[match.start("contact"):match.end("contact")]
        return {"tool": "research_access_settings", "arguments": {"contact": contact}}
    if re.fullmatch(r"(?:please\s+)?(?:remove|clear|delete|drop)\s+(?:my\s+|the\s+)?research\s+contact", value):
        return {"tool": "research_access_settings", "arguments": {"contact": ""}}
    if match := re.fullmatch(r"(?:please\s+)?(?:let|allow)\s+(?:the\s+)?research\s+(?:to\s+)?use\s+my\s+(github)"
                             r"(?:\s+(?:sign-?in|account|login|token))?", value):
        return {"tool": "research_access_settings", "arguments": {"allow_account": match.group(1)}}
    if match := re.fullmatch(r"(?:please\s+)?(?:stop\s+(?:letting\s+)?(?:the\s+)?research\s+(?:from\s+)?us(?:e|ing)|"
                             r"(?:don'?t|do\s+not)\s+let\s+(?:the\s+)?research\s+use)\s+my\s+(github)"
                             r"(?:\s+(?:sign-?in|account|login|token))?", value):
        return {"tool": "research_access_settings", "arguments": {"disallow_account": match.group(1)}}
    robots_file = r"\s+(?:the\s+)?robots?(?:\.|\s)?txt(?:\s+(?:again|anymore|any\s+more))?(?:\s+(?:for|in)\s+(?:all\s+|my\s+)?research)?"
    if re.fullmatch(r"(?:please\s+)?(?:allow|ignore|skip|disregard|bypass|turn\s+off|switch\s+off|disable|"
                    r"stop\s+(?:obeying|following|respecting|using|checking|honou?ring)|(?:don'?t|do\s+not)\s+"
                    r"(?:obey|follow|respect|use|check|honou?r))" + robots_file, value):
        return {"tool": "research_access_settings", "arguments": {"robots": "skip_for_owner"}}
    if re.fullmatch(r"(?:please\s+)?(?:obey|follow|respect|honou?r|use|turn\s+on|switch\s+on|enable)" + robots_file, value):
        return {"tool": "research_access_settings", "arguments": {"robots": "obey"}}
    if match := re.fullmatch(r"(?:please\s+)?(?:never|don'?t|do\s+not|stop)\s+(?:read(?:ing)?|crawl(?:ing)?|visit(?:ing)?|"
                             r"us(?:e|ing))\s+" + _SITE + r"(?:\s+(?:for|in)\s+research)?", value):
        return {"tool": "research_access_settings", "arguments": {"domain": match.group("site"), "skip": True}}
    if match := re.fullmatch(r"(?:please\s+)?(?:wait|leave|use)\s+(?P<seconds>\d{1,4}(?:\.\d+)?)\s+seconds?\s+between\s+"
                             r"requests\s+(?:to|on|for|at)\s+" + _SITE, value):
        return {"tool": "research_access_settings",
                "arguments": {"domain": match.group("site"), "min_delay": float(match.group("seconds"))}}
    if re.fullmatch(r"(?:show|what\s+are)\s+(?:me\s+)?(?:my\s+|the\s+)?research\s+access\s+(?:settings|choices|rules)", value):
        return {"tool": "research_access_settings", "arguments": {}}
    return None


def report(history: list[dict[str, Any]]) -> str | None:
    """The access tools' results as the reply, in words (the assistant asks each module in turn)."""
    sections = []
    for event in history or []:
        if not str(event.get("tool", "")).startswith("research_access_"):
            continue
        result = event.get("result") or {}
        if not result.get("success"):
            continue
        value = result.get("output") or {}
        if value.get("research_access_view") or value.get("research_access_history"):
            sections.append("\n".join(access_report_lines(value)))
        elif value.get("research_access_settings"):
            lines = ["Done: " + "; ".join(value["changes"]) + "."] if value.get("changes") else []
            lines.append("Research contact: " + (value.get("contact") or "none, so HAYAT identifies itself only by "
                                                 "name") + ".")
            lines.append("Sign-ins research may use: " + (", ".join(value.get("accounts") or []) or "none") + ".")
            lines.append("robots.txt: " + ("obeyed for every read." if value.get("robots", "obey") == "obey" else
                                           "not applied to research you ask for; HAYAT's background work still obeys "
                                           "it."))
            rules = value.get("domains") or {}
            if rules:
                lines.append("Site rules: " + "; ".join(
                    f"{name}: " + ", ".join(f"{key} {item}" for key, item in rule.items()) for name, rule in rules.items()) + ".")
            lines.append(value.get("basis", ""))
            sections.append("\n".join(line for line in lines if line))
    return "\n\n".join(sections) or None


def direct_access_plan(text: str, names: Any) -> list[dict[str, Any]] | None:
    request = access_request(text)
    if not request or request["tool"] not in set(names):
        return None
    return [{"description": "Research access: " + request["tool"].replace("_", " ") + ".", "tool": request["tool"],
             "arguments": request["arguments"], "expected": {"type": "tool_success"}, "max_retries": 0}]


def register_access_tools(registry: Any, research: Any) -> None:
    obj = lambda props, required=None: {"type": "object", "properties": props, "required": required or [],
                                        "additionalProperties": False}
    registry.register(
        "research_access_check",
        "Check whether HAYAT may and can read one public web address now: its robots.txt verdict (RFC 9309) and "
        "Crawl-delay, a live read through the active privacy route, and if the page refuses, why (rate limit, sign-in, "
        "automated-traffic check, contact-details policy, region, robots.txt) with the publisher's own permitted "
        "alternative (API or feed) when one carries it. Never gets around a refusal.",
        obj({"url": {"type": "string", "format": "uri", "maxLength": 2048}}, ["url"]),
        "low", "public_web_read", lambda url: check_access(research, url))
    registry.register(
        "research_access_history",
        "Recent pages that refused HAYAT's research, why each refused, and what was read instead; optionally for one site.",
        obj({"host": {"type": "string", "maxLength": 253}, "limit": {"type": "integer", "minimum": 1, "maximum": 50}}),
        "low", "system_read", lambda host="", limit=10: access_history(research, host, limit))
    registry.register(
        "research_access_settings",
        "The owner's research access choices. contact: a web address or e-mail for HAYAT's research User-Agent, which "
        "some publishers (Wikimedia, the SEC) require; it is sent to every site research reads, even through Tor; empty "
        "removes it. allow_account/disallow_account: whether research may use the owner's signed-in account (github) "
        "for reads, only on its API. domain with min_delay (seconds between requests), skip (never read it), note, or "
        "clear_domain. robots: 'obey' (the default: robots.txt applies to every read) or 'skip_for_owner' (research the "
        "owner asks for may read pages robots.txt closes; unattended background work still obeys it; switching it off "
        "asks for the owner's approval). With no arguments, shows the current choices.",
        obj({"contact": {"type": "string", "maxLength": 120}, "allow_account": {"type": "string", "maxLength": 40},
             "disallow_account": {"type": "string", "maxLength": 40}, "domain": {"type": "string", "maxLength": 253},
             "min_delay": {"type": "number", "minimum": 0, "maximum": 3600}, "skip": {"type": "boolean"},
             "note": {"type": "string", "maxLength": 200}, "clear_domain": {"type": "boolean"},
             "robots": {"type": "string", "enum": list(ROBOTS_CHOICES)}}),
        "medium", "application_launch",
        lambda **kwargs: apply_settings(research, approvals=getattr(registry, "approvals", None), **kwargs))


def access_lines(notes: list[dict[str, Any]], limit: int = 4) -> list[str]:
    """The run's refusals for the answer: one line each, most useful first, then what only the owner can do."""
    ordered = sorted(notes, key=lambda note: (not note.get("alternative"), note.get("diagnosis", {}).get("host", "")))
    lines, seen = [], set()
    for note in ordered:
        line = str(note.get("line") or "")
        host = note.get("diagnosis", {}).get("host", "")
        key = (host, note.get("diagnosis", {}).get("kind"), note.get("alternative"))
        if line and key not in seen:
            seen.add(key)
            lines.append(line)
    extra = len(lines) - limit
    lines = lines[:limit] + ([f"…and {extra} more refused source(s)."] if extra > 0 else [])
    actions = []
    for note in notes:
        action = str(note.get("diagnosis", {}).get("owner_action") or "")
        publisher = publisher_for(note.get("diagnosis", {}).get("host", ""))
        action = action or (publisher.owner_action if publisher else "")
        if action and action not in actions:
            actions.append(action)
    return lines + [f"You can: {action}" for action in actions[:2]]
