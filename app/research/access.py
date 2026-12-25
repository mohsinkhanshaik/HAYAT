"""Why a public read failed, in words the owner can act on, and what HAYAT may do next.

HAYAT never works around a refusal. It does not use a browser-like User-Agent. It does not switch Tor circuits,
proxies or routes to escape a block or a rate limit. It does not read caches, mirrors or archive copies of a page
that refused it. It does not solve CAPTCHAs or other human checks, and it uses no sign-in it was not given.

What it may do instead:
- wait the time a publisher asks for;
- read the same publisher's own API or feed, when that publisher's robots.txt allows it;
- use a key or sign-in the owner added for that publisher;
- read another source.

Every refusal becomes an AccessDiagnosis. It holds:
- what happened (a small vocabulary below);
- the publisher's own words, when it gave any;
- when a retry is allowed;
- what HAYAT may do next;
- what only the owner can do.
"""
from __future__ import annotations

import html
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx

#: kind -> (short title, whether a later retry can succeed without anyone changing anything)
KINDS: dict[str, tuple[str, bool]] = {
    "robots_disallowed": ("closed by robots.txt", False),
    "robots_unreachable": ("robots.txt unreadable", True),
    "sign_in_required": ("needs a sign-in", False),
    "credentials_rejected": ("sign-in refused", False),
    "identify_required": ("wants contact details", False),
    "bot_check": ("automated-traffic check", False),
    "network_refused": ("refuses this network", False),
    "region_blocked": ("not offered in this region", False),
    "forbidden": ("refused (403)", False),
    "rate_limited": ("asked to slow down", True),
    "waiting": ("pause still running", True),
    "crawl_delay": ("asks for long gaps", True),
    "paywall": ("subscribers only", False),
    "legal_block": ("withheld for legal reasons", False),
    "not_found": ("not found", False),
    "gone": ("removed", False),
    "server_error": ("server error", True),
    "timeout": ("no answer in time", True),
    "dns": ("address not found", True),
    "tls": ("secure connection unverified", False),
    "refused": ("connection refused", True),
    "network": ("network failure", True),
    "wrong_type": ("not a readable document", False),
    "too_large": ("too large", False),
    "route_changed": ("privacy route changed", True),
    "tor_required": ("Tor required", False),
    "owner_skipped": ("skipped by your policy", False),
    "other": ("could not be read", True),
}

#: Automated-traffic checks, by vendor: (name, header test, body test). Bodies are lower-cased first.
_VENDORS: tuple[tuple[str, Any, Any], ...] = (
    ("Cloudflare", lambda h: h.get("cf-mitigated") == "challenge",
     lambda b: "just a moment..." in b or "attention required! | cloudflare" in b or "/cdn-cgi/challenge-platform" in b),
    ("DataDome", lambda h: "datadome" in h.get("server", "").lower() or "x-datadome" in h or "x-dd-b" in h,
     lambda b: "captcha-delivery.com" in b or "var dd={" in b),
    ("PerimeterX", lambda h: False, lambda b: "px-captcha" in b or "_pxappid" in b or "press & hold" in b),
    ("Imperva", lambda h: "x-iinfo" in h or "incapsula" in h.get("x-cdn", "").lower(),
     lambda b: "_incapsula_resource" in b or "incapsula incident id" in b),
    ("Sucuri", lambda h: "x-sucuri-id" in h or "sucuri" in h.get("server", "").lower(),
     lambda b: "sucuri website firewall" in b),
    ("AWS WAF", lambda h: "x-amzn-waf-action" in h, lambda b: "awswaf" in b or "aws-waf-token" in b),
    ("Google", lambda h: False, lambda b: "unusual traffic from your computer network" in b or "/sorry/index" in b),
)
_CHALLENGE_WORDS = ("verify you are human", "verify that you are human", "are you a robot", "complete the captcha",
                    "checking your browser", "enable javascript and cookies to continue",
                    "please enable js and disable any ad blocker", "security check to access",
                    "please prove you're not a robot", "bot verification")
_NETWORK_WORDS = ("your ip address has been", "ip address has been blocked", "your ip has been", "tor exit",
                  "anonymous proxy", "anonymizer", "vpn or proxy", "access from your network",
                  "used cloudflare to restrict access", "error code: 1020", "error 1006", "error 1005")
_REGION_WORDS = ("not available in your country", "not available in your region", "unavailable in your country",
                 "unavailable in your region", "not available in your location", "geo-restricted", "geoblock")
_IDENTIFY_WORDS = ("respect our robot policy", "user-agent policy", "user agent policy",
                   "undeclared automated tool", "declare your traffic", "set a user-agent", "set a user agent",
                   "identify your bot", "contact information in the user-agent")
_LOGIN_WORDS = ("sign in to continue", "log in to continue", "sign in to view", "log in to view",
                "you must be logged in", "please log in", "please sign in", "join to view", "authwall")
_PAYWALL_WORDS = ("subscribe to continue", "subscribe to read", "subscription required", "subscribers only",
                  "to continue reading, subscribe", "already a subscriber")


@dataclass(slots=True)
class AccessDiagnosis:
    url: str
    kind: str
    status: int | None = None
    route: str = "direct"
    vendor: str = ""                      # whose check it was, when the answer says (Cloudflare, DataDome, ...)
    publisher_said: str = ""              # the publisher's own short message, cleaned
    rule: str = ""                        # the robots.txt rule that decided, as written
    retry_at: str | None = None           # UTC ISO time a retry is allowed, for pauses the publisher asked for
    next_steps: list[str] = field(default_factory=list)   # tokens: wait, publisher_api, publisher_feed, other_sources
    owner_action: str = ""                # what only the owner can do, in words

    @property
    def host(self) -> str:
        return (urlsplit(self.url).hostname or "").lower()

    @property
    def title(self) -> str:
        return KINDS.get(self.kind, KINDS["other"])[0]

    @property
    def retryable(self) -> bool:
        return KINDS.get(self.kind, KINDS["other"])[1]

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value.update(host=self.host, title=self.title, retryable=self.retryable, sentence=self.sentence())
        return value

    def sentence(self) -> str:
        """What happened and why, in one or two plain sentences."""
        host, status = self.host or "The site", f" (HTTP {self.status})" if self.status else ""
        said = f' It said: "{self.publisher_said}"' if self.publisher_said else ""
        via_tor = self.route == "tor"
        when = ""
        if self.retry_at:
            try:
                moment = datetime.fromisoformat(self.retry_at)
                when = f" HAYAT can try again after {moment.astimezone().strftime('%H:%M')}."
            except ValueError:
                pass
        text = {
            "robots_disallowed": f"{host}'s robots.txt asks automated readers not to fetch this"
                                 + (f" ({self.rule})" if self.rule else "") + ", so HAYAT didn't.",
            "robots_unreachable": f"{host}'s robots.txt could not be read ({self.rule or 'no answer'}). The robots "
                                  "standard (RFC 9309) says to treat the site as closed until it can be read, so HAYAT "
                                  "didn't fetch the page; it checks again in a couple of minutes.",
            "sign_in_required": f"{host} shows this only after signing in{status}.",
            "credentials_rejected": f"{host} refused the sign-in HAYAT used{status}; it has expired or was revoked.",
            "identify_required": f"{host} refuses automated readers that don't identify themselves with contact "
                                 f"details{status}.",
            "bot_check": f"{host} answered with {self.vendor + chr(39) + 's' if self.vendor else 'an'} automated-traffic "
                         f"check{status}. HAYAT doesn't solve or get around these checks.",
            "network_refused": f"{host} refuses requests from this network address{status}"
                               + (", which is common for Tor exit addresses" if via_tor else "")
                               + ". HAYAT doesn't switch addresses or routes to get around that.",
            "region_blocked": f"{host} doesn't offer this in the region the request came from{status}. HAYAT doesn't "
                              "use other routes to appear elsewhere.",
            "forbidden": f"{host} refused the request{status} without saying why.",
            "rate_limited": f"{host} asked HAYAT to slow down{status}.",
            "waiting": f"{host} asked automated readers to pause earlier, and the pause is still running, so nothing "
                       "was sent.",
            "crawl_delay": f"{host} asks automated readers to leave long gaps between requests, and the next allowed "
                           "moment was later than this search could wait.",
            "paywall": f"{host} shows this only to subscribers{status}; HAYAT read only what is public.",
            "legal_block": f"{host} withholds this for legal reasons{status}.",
            "not_found": f"{host} says this page doesn't exist{status}.",
            "gone": f"{host} says this page was removed{status}.",
            "server_error": f"{host} had a server error{status}; a later try may work.",
            "timeout": f"{host} didn't answer in time" + (" through Tor" if via_tor else "") + ".",
            "dns": f"The address {host} could not be looked up.",
            "tls": f"{host}'s secure connection could not be verified; HAYAT doesn't read it unverified.",
            "refused": f"The connection to {host} was refused" + (" (is Tor running?)" if via_tor else "") + ".",
            "network": f"The connection to {host} failed" + (" through Tor" if via_tor else "") + ".",
            "wrong_type": f"{host} answered with something that isn't a readable document.",
            "too_large": f"{host}'s answer was larger than this search's size limit.",
            "route_changed": "The privacy route changed during the read; a new search uses the new route.",
            "tor_required": "This read must go through Tor, and Tor wasn't in use, so nothing was sent.",
            "owner_skipped": f"Your access policy tells HAYAT to skip {host}.",
        }.get(self.kind, f"{host} could not be read{status}.")
        return text + said + when


class RefusalPage(PermissionError):
    """A 200 answer that was really a refusal (challenge, sign-in wall): never accepted as a source."""

    def __init__(self, diagnosis: AccessDiagnosis) -> None:
        super().__init__(diagnosis.sentence())
        self.diagnosis = diagnosis


def _clean(text: str, limit: int = 200) -> str:
    """A publisher's message fit to quote: tags, scripts and styles removed, whitespace collapsed, cut short."""
    text = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = " ".join(html.unescape(text).split())
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0] + "…"


def _title(body: str) -> str:
    match = re.search(r"(?is)<title[^>]*>(.*?)</title>", body)
    return _clean(match.group(1), 120) if match else ""


def publisher_message(body: str, content_type: str = "") -> str:
    """The short thing a refusal page actually says, if it says something a person wrote (not a script shell)."""
    if not body.strip():
        return ""
    if "html" not in content_type and not body.lstrip().startswith("<"):
        return _clean(body)
    text = _clean(body, 400)
    title = _title(body)
    if len(text) < 12 or text.lower() in {"403 forbidden", "forbidden", "access denied"}:
        return title if title.lower() not in {"403", "403 forbidden", "forbidden"} else ""
    return _clean(text)


def _vendor(headers: dict[str, str], body: str) -> str:
    for name, header_test, body_test in _VENDORS:
        if header_test(headers) or body_test(body):
            return name
    return ""


def _retry_at(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    return (datetime.now(UTC) + timedelta(seconds=max(0.0, seconds))).isoformat(timespec="seconds")


def classify_answer(url: str, status: int, headers: dict[str, str], body: str, *, route: str = "direct",
                    with_credentials: bool = False) -> AccessDiagnosis:
    """An HTTP answer HAYAT could not use (an error status, or a 200 that is really a refusal page)."""
    from app.research.fetcher import retry_after_seconds

    headers = {key.lower(): str(value) for key, value in (headers or {}).items()}
    lowered = body[:30_000].lower()
    vendor = _vendor(headers, lowered)
    said = publisher_message(body[:30_000], headers.get("content-type", ""))
    code = status if status >= 400 else None
    diagnosis = AccessDiagnosis(url, "other", code, route, vendor=vendor, publisher_said=said)
    wait = retry_after_seconds(headers.get("retry-after"))
    if headers.get("x-ratelimit-remaining") == "0" and headers.get("x-ratelimit-reset", "").isdigit():
        wait = max(wait or 0.0, float(headers["x-ratelimit-reset"]) - datetime.now(UTC).timestamp())
    if status == 429 or (status == 403 and headers.get("x-ratelimit-remaining") == "0"):
        diagnosis.kind, diagnosis.retry_at = "rate_limited", _retry_at(wait if wait is not None else 30)
    elif status == 401:
        diagnosis.kind = "credentials_rejected" if with_credentials else "sign_in_required"
        scheme = headers.get("www-authenticate", "").split(" ", 1)[0]
        if scheme and not said:
            diagnosis.publisher_said = f"WWW-Authenticate: {scheme}"
    elif status == 402:
        diagnosis.kind = "paywall"
    elif status == 451:
        diagnosis.kind = "region_blocked" if any(word in lowered for word in _REGION_WORDS) else "legal_block"
    elif status == 404:
        diagnosis.kind = "not_found"
    elif status == 410:
        diagnosis.kind = "gone"
    elif any(word in lowered for word in _IDENTIFY_WORDS):
        diagnosis.kind = "identify_required"
    elif any(word in lowered for word in _NETWORK_WORDS):
        diagnosis.kind = "network_refused"
    elif any(word in lowered for word in _REGION_WORDS):
        diagnosis.kind = "region_blocked"
    elif vendor or any(word in lowered for word in _CHALLENGE_WORDS):
        diagnosis.kind = "bot_check"
    elif status == 503 and wait is not None:
        diagnosis.kind, diagnosis.retry_at = "rate_limited", _retry_at(wait)
    elif status >= 500:
        diagnosis.kind = "server_error"
    elif any(word in lowered for word in _LOGIN_WORDS) and ("password" in lowered or status in {401, 403}):
        diagnosis.kind = "sign_in_required"
    elif status == 403:
        diagnosis.kind = "forbidden"
    if diagnosis.kind == "bot_check" and len(said) > 160:
        diagnosis.publisher_said = ""      # a challenge page's text is boilerplate, not a message
    return _with_next_steps(diagnosis)


def page_refusal(resource: Any, route: str = "direct") -> AccessDiagnosis | None:
    """A 200 answer that is really a refusal page (a challenge, a sign-in wall, a contact-details demand), or None.

    Read before a page is accepted as evidence: a Cloudflare "Just a moment..." page saved as a source taught nothing
    and, worse, looked like a page HAYAT had read."""
    content_type = str((getattr(resource, "headers", {}) or {}).get("content-type", "")).lower()
    if "html" not in content_type and "text/plain" not in content_type:
        return None
    body = bytes(getattr(resource, "content", b"") or b"")[:60_000].decode("utf-8", "replace")
    lowered = body.lower()
    text = _clean(body, 100_000)
    title = _title(body).lower()
    short = len(text) < 2_500
    url = str(getattr(resource, "final_url", "") or getattr(resource, "requested_url", ""))
    headers = {key.lower(): str(value) for key, value in (getattr(resource, "headers", {}) or {}).items()}
    challenge =(headers.get("cf-mitigated") == "challenge"
                 or (short and (any(word in lowered for word in _CHALLENGE_WORDS)
                                or title in {"just a moment...", "attention required! | cloudflare",
                                             "access denied", "request blocked", "robot check", "security check"}
                                or _vendor(headers, lowered) in {"Cloudflare", "DataDome", "PerimeterX", "Imperva",
                                                                  "AWS WAF", "Google"})))
    if challenge or (short and any(word in lowered for word in _IDENTIFY_WORDS + _NETWORK_WORDS)):
        return classify_answer(url, 200, headers, body, route=route)
    login_form = 'type="password"' in lowered or "type='password'" in lowered or "type=password" in lowered
    if short and login_form and any(word in lowered for word in _LOGIN_WORDS + ("sign in", "log in")):
        return _with_next_steps(AccessDiagnosis(url, "sign_in_required", None, route, publisher_said=_title(body)))
    return None


def paywalled(resource: Any) -> bool:
    """The publisher marks this page as partly for subscribers (schema.org isAccessibleForFree: false)."""
    body = bytes(getattr(resource, "content", b"") or b"")[:400_000].decode("utf-8", "replace").lower()
    return bool(re.search(r'"isaccessibleforfree"\s*:\s*"?false', body)) or (
        any(word in body for word in _PAYWALL_WORDS) and "paywall" in body)


def no_archive(resource: Any) -> bool:
    """The publisher asks that copies not be kept (X-Robots-Tag or a robots meta tag with noarchive or none)."""
    headers = {key.lower(): str(value).lower() for key, value in (getattr(resource, "headers", {}) or {}).items()}
    if re.search(r"\b(noarchive|none)\b", headers.get("x-robots-tag", "")):
        return True
    body = bytes(getattr(resource, "content", b"") or b"")[:100_000].decode("utf-8", "replace").lower()
    for tag in re.findall(r"<meta\b[^>]*>", body):
        if re.search(r"name\s*=\s*[\"']?(robots|ai-research|hayat)", tag) and re.search(r"\b(noarchive|none)\b", tag):
            return True
    return False


def diagnose(exc: BaseException, url: str, *, route: str = "direct", with_credentials: bool = False) -> AccessDiagnosis:
    """Any retrieval failure as an AccessDiagnosis."""
    from app.research.fetcher import AccessRefused, PublisherCooldown, RobotsDisallowed

    found = getattr(exc, "diagnosis", None)
    if isinstance(found, AccessDiagnosis):
        return found
    route = getattr(exc, "route", route) or route
    if isinstance(exc, RobotsDisallowed):
        return _with_next_steps(AccessDiagnosis(
            exc.url or url, "robots_unreachable" if exc.unreachable else "robots_disallowed", None, route,
            rule=exc.rule, retry_at=_retry_at(120) if exc.unreachable else None))
    if isinstance(exc, PermissionError) and "robots.txt" in str(exc).lower():
        return _with_next_steps(AccessDiagnosis(url, "robots_disallowed", None, route))
    if isinstance(exc, PublisherCooldown):
        kind = "crawl_delay" if "between requests" in exc.reason else "waiting"
        return _with_next_steps(AccessDiagnosis(url, kind, None, route, retry_at=_retry_at(exc.seconds)))
    if isinstance(exc, httpx.HTTPStatusError):
        response = exc.response
        target = str(getattr(exc.request, "url", "") or url) if getattr(exc, "request", None) is not None else url
        return classify_answer(target or url, response.status_code, dict(response.headers),
                               getattr(exc, "snippet", "") if isinstance(exc, AccessRefused) else "",
                               route=route, with_credentials=with_credentials)
    if isinstance(exc, httpx.TimeoutException):
        return _with_next_steps(AccessDiagnosis(url, "timeout", None, route))
    if isinstance(exc, httpx.RequestError):
        text = str(exc).lower()
        kind = ("tls" if "certificate" in text else "dns" if ("getaddrinfo" in text or "name resolution" in text
                                                              or "dns_failure" in text or "11001" in text)
                else "refused" if ("10061" in text or "refused" in text) else "network")
        return _with_next_steps(AccessDiagnosis(url, kind, None, route))
    text = str(exc)
    lowered = text.lower()
    if isinstance(exc, ValueError) and "content type" in lowered:
        return _with_next_steps(AccessDiagnosis(url, "wrong_type", None, route))
    if isinstance(exc, ValueError) and "byte limit" in lowered:
        return _with_next_steps(AccessDiagnosis(url, "too_large", None, route))
    if isinstance(exc, PermissionError) and "route changed" in lowered:
        return _with_next_steps(AccessDiagnosis(url, "route_changed", None, route))
    if isinstance(exc, PermissionError) and ("requires tor" in lowered or "tor socks route" in lowered):
        return _with_next_steps(AccessDiagnosis(url, "tor_required", None, route))
    if isinstance(exc, PermissionError) and "access policy" in lowered:
        return _with_next_steps(AccessDiagnosis(url, "owner_skipped", None, route))
    return _with_next_steps(AccessDiagnosis(url, "other", None, route, publisher_said=_clean(text, 160)))


#: What a failure is called after the source's name: "mempool.space does not allow automated reading".
_AFTER_ITS_NAME = {
    "robots_disallowed": "does not allow automated reading", "robots_unreachable": "could not show its rules for automated reading", "timeout": "took too long to answer",
    "dns": "could not be found on the network", "refused": "refused the connection", "network": "could not be reached", "tls": "has no connection that can be trusted now",
    "server_error": "has a fault of its own now", "rate_limited": "asked for fewer requests", "waiting": "asked for a pause", "crawl_delay": "asks for long pauses",
    "tor_required": "is read through Tor only, which is not connected"}


def after_its_name(exc: BaseException) -> str:
    """Why a source gave nothing, in the few plain words that stand after its name."""
    return _AFTER_ITS_NAME.get(diagnose(exc, "").kind, "refused the request" if isinstance(exc, (httpx.HTTPStatusError, PermissionError)) else "gave no usable answer")


def _with_next_steps(diagnosis: AccessDiagnosis) -> AccessDiagnosis:
    """What HAYAT may do next, in order, and what only the owner can change. Never a way around the refusal."""
    kind = diagnosis.kind
    steps: list[str] = []
    if kind in {"rate_limited", "waiting", "crawl_delay", "server_error", "timeout", "robots_unreachable"}:
        steps.append("wait")
    if kind not in {"robots_disallowed", "not_found", "gone", "owner_skipped", "tor_required", "route_changed"}:
        steps += ["publisher_api", "publisher_feed"]
    elif kind == "robots_disallowed":
        # A page's crawl rule is not an API's authorization policy. A documented
        # API can carry the same public item and is checked on its own URL.
        steps.append("publisher_api")
    steps.append("other_sources")
    diagnosis.next_steps = steps
    if kind == "identify_required" and not diagnosis.owner_action:
        diagnosis.owner_action = ("If you want HAYAT to identify itself to publishers that require it, set a research "
                                  "contact (a web page or address you choose). It goes in every research request's "
                                  "User-Agent, even through Tor.")
    elif kind == "credentials_rejected" and not diagnosis.owner_action:
        diagnosis.owner_action = "Sign in to that account again in Accounts & sign-in."
    return diagnosis
