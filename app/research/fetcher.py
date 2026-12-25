from __future__ import annotations

import hashlib
import json
import logging
import math
import random
import threading
import time
import urllib.robotparser  # noqa: F401 -- kept importable for subclasses that still build their own parsers
from collections.abc import Callable
from email.utils import parsedate_to_datetime
from http.cookiejar import CookieJar, DefaultCookiePolicy
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

import httpx

from app.research.robots import MAX_BYTES as ROBOTS_MAX_BYTES, RobotsRules
from app.research.safety import validate_public_url

#: How long a robots.txt verdict is kept (RFC 9309 2.4: no longer than 24 hours), and a failed read: retried soon.
ROBOTS_TTL_SECONDS = 24 * 3600
ROBOTS_RETRY_SECONDS = 120
#: A publisher's Retry-After up to this long is waited out once inside the request; longer ones become a cooldown.
SHORT_WAIT_SECONDS = 8.0
#: A 429 that names no time: leave the host alone this long.
DEFAULT_429_SECONDS = 30.0
#: How much of an error page is kept to explain the refusal in the publisher's own words.
SNIPPET_BYTES = 8 * 1024


def retry_after_seconds(value: str | None, now: datetime | None = None) -> float | None:
    """Retry-After as seconds from now: a number of seconds or an HTTP date (RFC 9110 10.2.3); None if absent."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        seconds = float(text) if text.replace(".", "", 1).isdigit() else (
            parsedate_to_datetime(text).astimezone(UTC) - (now or datetime.now(UTC))).total_seconds()
    except (TypeError, ValueError, OverflowError, IndexError):
        return None
    return max(0.0, min(seconds, 10 * 365 * 86400)) if math.isfinite(seconds) else None


class AccessRefused(httpx.HTTPStatusError):
    """The publisher answered with an error status. Carries the start of what it said and the route it was said to,
    so the refusal is explained (app/research/access.py) rather than reported as a bare status code."""

    def __init__(self, message: str, *, request: httpx.Request, response: httpx.Response, snippet: str = "",
                 route: str = "direct") -> None:
        super().__init__(message, request=request, response=response)
        self.snippet = snippet
        self.route = route


class RobotsDisallowed(PermissionError):
    """robots.txt closes this address to HAYAT's agent, or could not be read (RFC 9309: then assume it is closed)."""

    def __init__(self, url: str, rule: str = "", *, unreachable: bool = False) -> None:
        super().__init__(f"robots.txt could not be read, so retrieval is treated as disallowed: {url}" if unreachable
                         else f"robots.txt disallows retrieval: {url}")
        self.url, self.rule, self.unreachable = url, rule, unreachable


class PublisherCooldown(httpx.HTTPStatusError):
    """No request was sent: the publisher asked HAYAT to wait (a Retry-After still running, or a Crawl-delay longer
    than this request may take). Shaped like the 429 it stands for, so every caller that respects 429 respects it."""

    def __init__(self, url: str, seconds: float, *, reason: str, status: int = 429) -> None:
        request = httpx.Request("GET", url)
        response = httpx.Response(status, headers={"retry-after": str(max(1, math.ceil(seconds)))}, request=request)
        super().__init__(f"{urlsplit(url).hostname} asked automated readers to wait; {seconds:.0f} s left "
                         f"({reason}). No request was sent.", request=request, response=response)
        self.seconds, self.reason = seconds, reason


class _NoTrackingCookies(DefaultCookiePolicy):
    """Public Tor reads do not establish ambient cross-request cookie identity."""
    def set_ok(self, cookie, request):
        return False

    def return_ok(self, cookie, request):
        return False


@dataclass(slots=True)
class FetchedResource:
    requested_url: str
    final_url: str
    status_code: int
    headers: dict[str, str]
    content: bytes
    elapsed_ms: int
    retrieved_at: str
    sha256: str


class PublicFetcher:
    """Small public-only HTTP client with SSRF, robots, size and rate limits."""

    #: The shortest ceiling for one whole download, however small the per-read timeout.
    MIN_DOWNLOAD_SECONDS = 60.0

    def __init__(self, user_agent: str, timeout: float = 20, delay: float = 0.35, respect_robots: bool = True,
                 direct: Callable[[], bool] | None = None) -> None:
        self.user_agent = user_agent
        self.timeout = timeout
        self.delay = max(0.0, delay)
        self.respect_robots = respect_robots
        #: When set and true, this fetcher connects directly even while HAYAT's Tor route is on. Only the public-camera
        #: fetcher has one, bound to the owner's choice (app/privacy_masks.cameras_direct).
        self._direct = direct
        self._http: httpx.Client | None = None
        self._route_version = -1
        self._last_request: dict[str, float] = {}
        #: Subclasses with their own robots handling (onion navigation) keep their parsers here.
        self._robots: dict[str, object] = {}
        #: origin -> (expires, rules): RFC 9309 rules, read once per origin at a time (one gate per origin).
        self._robots_rules: dict[tuple, tuple[float, RobotsRules]] = {}
        self._robots_gates: dict[tuple, threading.Lock] = {}
        #: (route, host) -> (until, why): a publisher asked for a pause; nothing is sent there until it ends.
        self._cooldowns: dict[tuple[str, str], tuple[float, str]] = {}
        self._lock = threading.Lock()
        self._client_lock = threading.Lock()
        self._request_route = threading.local()

    def _route(self) -> tuple[str | None, int]:
        """The route this fetcher uses now: HAYAT's, unless the owner let this one (public cameras) go direct.

        A direct route gets its own version number, so switching the choice rebuilds the connection and a request
        that straddles the switch is refused like any other route change."""
        from app.privacy_masks import ROUTE

        proxy, version = ROUTE.snapshot()
        if proxy is not None and self._direct is not None and self._direct():
            return None, -version - 1
        return proxy, version

    def _checked_route_snapshot(self) -> tuple[str | None, int]:
        current = self._route()
        expected = getattr(self._request_route, "snapshot", current)
        if current != expected:
            raise PermissionError("Privacy route changed during retrieval; start a new request.")
        return expected

    def _check_route(self) -> str | None:
        return self._checked_route_snapshot()[0]

    def validate_url(self, url: str) -> str:
        proxy = self._check_route()
        if proxy is None:
            return validate_public_url(url)
        parts = urlsplit(proxy)
        if parts.scheme not in {"socks5", "socks5h"} or parts.hostname not in {"127.0.0.1", "::1", "localhost"}:
            raise PermissionError("Public masked retrieval requires a local Tor SOCKS route.")
        return validate_public_url(url, via_tor=True)

    @property
    def client(self) -> httpx.Client:
        """The connection, rebuilt when HAYAT's Tor mask is switched on or off (app/privacy_masks.py).

        Everything this fetcher reads is public (private addresses are refused), so the whole client goes
        through the mask when it is on; local services never use this class.
        """
        from app.privacy_masks import ROUTE

        if self._checked_route_snapshot()[0] is not None and self._route_version is not None:
            ROUTE.ensure_ready()  # outside the lock: a cold Tor start takes a while
        with self._client_lock:  # its own lock: self._lock is held around rate limits and robots
            proxy, version = self._checked_route_snapshot()
            if self._http is not None and self._route_version is None:
                return self._http  # a client handed in (tests, a mock transport) is used as given
            if self._http is None or self._route_version != version:
                from app.http_trust import verify_for
                from app.research.tor_transport import tor_transport
                # The old connection is left to finish whatever another thread is still downloading on it.
                self._http = httpx.Client(
                    timeout=httpx.Timeout(self.timeout),
                    follow_redirects=False,
                    transport=tor_transport(proxy, self.timeout) if proxy else None,
                    trust_env=False,
                    verify=verify_for("https://"),
                    cookies=CookieJar(policy=_NoTrackingCookies()) if proxy else None,
                    headers={"User-Agent": self.user_agent, "Accept": "text/html,application/xhtml+xml,application/json,application/pdf,text/plain;q=0.9,*/*;q=0.2"},
                )
                self._route_version = version
            if self._route() != (proxy, version):
                raise PermissionError("Privacy route changed while creating the connection; start a new request.")
            return self._http

    @client.setter
    def client(self, value: httpx.Client) -> None:
        with self._client_lock:
            self._http, self._route_version = value, None

    def close(self) -> None:
        if self._http is not None:
            self._http.close()

    def set_user_agent(self, value: str) -> None:
        """A new identity (the owner added or removed a research contact): the next request uses it."""
        with self._client_lock:
            self.user_agent = value
            if self._http is not None and self._route_version is not None:
                self._http.close()
                self._http = None

    @property
    def route_kind(self) -> str:
        """"tor" or "direct": the route this thread's request uses now."""
        return "tor" if self._route()[0] is not None else "direct"

    def _rate_limit(self, host: str, spacing: float | None = None, wait_limit: float | None = None,
                    url: str = "") -> None:
        """Space requests to one host. A wait the publisher asked for (Crawl-delay, a policy delay) that is longer than
        this request may take is not slept through: the request is refused before anything is sent."""
        spacing = self.delay if spacing is None else spacing
        with self._lock:
            now = time.monotonic()
            scheduled = max(now, self._last_request.get(host, 0.0) + spacing)
            if (spacing > self.delay and wait_limit is not None and scheduled - now > max(1.0, wait_limit)):
                raise PublisherCooldown(url or f"https://{host}/", scheduled - now,
                                        reason=f"it asks automated readers to wait {spacing:g} s between requests")
            self._last_request[host] = scheduled
        if scheduled > now:
            time.sleep(scheduled - now)

    def robots_rules(self, url: str) -> RobotsRules:
        """This origin's robots.txt, read once and kept a day (a failed read is retried after two minutes)."""
        url = self.validate_url(url)  # this method is also called directly by access diagnostics
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        key = self._robots_key(url)
        with self._lock:
            entry = self._robots_rules.get(key)
            if entry is not None and entry[0] > time.monotonic():
                return entry[1]
            gate = self._robots_gates.setdefault(key, threading.Lock())
        with gate:                       # one read per origin, however many threads ask at once
            with self._lock:
                entry = self._robots_rules.get(key)
                if entry is not None and entry[0] > time.monotonic():
                    return entry[1]
            rules = self._read_robots(origin)
            lifetime = ROBOTS_RETRY_SECONDS if rules.state == "unreachable" else ROBOTS_TTL_SECONDS
            with self._lock:
                self._robots_rules[key] = (time.monotonic() + lifetime, rules)
        return rules

    def _robots_key(self, url: str) -> tuple:
        parts = urlsplit(url)
        return (self._checked_route_snapshot(), f"{parts.scheme}://{parts.netloc}")

    def _read_robots(self, origin: str) -> RobotsRules:
        """RFC 9309 2.3.1: 2xx parsed; redirects followed (five at most); 4xx means no rules; a server error or no
        answer means everything is disallowed until it can be read. A dropped connection is tried once more."""
        from app.research.request_budget import request_timeout

        address = urljoin(origin, "/robots.txt")
        for hop in range(6):
            response = None
            for attempt in range(2):
                try:
                    timeout = request_timeout(self.timeout, kind="robots_http")
                    with self.client.stream("GET", address, timeout=timeout, follow_redirects=False) as answer:
                        body = b""
                        if 200 <= answer.status_code < 300:
                            for chunk in answer.iter_bytes():
                                body += chunk
                                if len(body) >= ROBOTS_MAX_BYTES:
                                    break
                        response = (answer.status_code, answer.headers.get("location"), body)
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadError, httpx.RemoteProtocolError) as exc:
                    if attempt == 1:
                        return RobotsRules.unreachable(type(exc).__name__)
                    time.sleep(.5)
                except httpx.HTTPError as exc:
                    return RobotsRules.unreachable(type(exc).__name__)
            status, location, body = response
            if status in {301, 302, 303, 307, 308}:
                if not location or hop == 5:
                    return RobotsRules.unavailable("too many redirects")
                address = self.validate_url(urljoin(address, location))
                continue
            if 200 <= status < 300:
                return RobotsRules.parse(body)
            if 400 <= status < 500:
                return RobotsRules.unavailable(f"HTTP {status}")
            return RobotsRules.unreachable(f"HTTP {status}")
        return RobotsRules.unavailable("too many redirects")

    def _allowed_by_robots(self, url: str) -> bool:
        if not self.respect_robots or self._robots_waived():
            return True
        return self.robots_rules(url).verdict(self.user_agent, url)[0]

    @staticmethod
    def _robots_waived() -> bool:
        """The owner chose not to apply robots.txt to research they ask for (app/research/access_routes.robots_waived)."""
        try:
            from app.research.access_routes import robots_waived
            return robots_waived()
        except Exception:   # an unreadable choice means robots.txt is obeyed
            from app.logging import log_swallowed
            log_swallowed(logging.getLogger(__name__), "reading the owner's robots.txt choice")
            return False

    def _robots_refusal(self, url: str) -> RobotsDisallowed:
        """The refusal with the rule that decided it, when this class read the file (subclasses may not have)."""
        key = self._robots_key(url)
        with self._lock:
            entry = self._robots_rules.get(key)
        if entry is None:
            return RobotsDisallowed(url)
        rules = entry[1]
        if rules.state == "unreachable":
            return RobotsDisallowed(url, rules.detail, unreachable=True)
        return RobotsDisallowed(url, rules.verdict(self.user_agent, url)[1])

    def _host_delay(self, url: str, host: str) -> float:
        """The spacing this host asks for: HAYAT's own, a publisher's documented rate, or its robots.txt Crawl-delay."""
        spacing = self.delay
        try:
            from app.research.access_routes import host_delay
            spacing = max(spacing, host_delay(host))
        except Exception:   # a broken policy file never stops a read
            from app.logging import log_swallowed
            log_swallowed(logging.getLogger(__name__), "reading a host's access policy")
        if self.respect_robots:
            key = self._robots_key(url)
            with self._lock:
                entry = self._robots_rules.get(key)
            crawl_delay = entry[1].crawl_delay(self.user_agent) if entry is not None else None
            if crawl_delay:
                spacing = max(spacing, crawl_delay)
        return spacing

    def cooldown(self, host: str) -> tuple[float, str] | None:
        """(seconds left, why) while a publisher's requested pause for this host is running on this route."""
        with self._lock:
            entry = self._cooldowns.get((self.route_kind, host))
        if entry is None:
            return None
        left = entry[0] - time.monotonic()
        return (left, entry[1]) if left > 0 else None

    def _set_cooldown(self, host: str, seconds: float, why: str) -> None:
        with self._lock:
            key = (self.route_kind, host)
            until = time.monotonic() + seconds
            if until > self._cooldowns.get(key, (0.0, ""))[0]:
                self._cooldowns[key] = (until, why)

    def _clear_cooldown(self, host: str) -> None:
        with self._lock:
            self._cooldowns.pop((self.route_kind, host), None)

    def _refuse(self, response: httpx.Response, url: str) -> None:
        """Raise the error answer as AccessRefused, keeping the start of the publisher's message. A rate limit leaves
        the host alone for as long as the publisher asked (Retry-After, or GitHub-style rate-limit reset headers)."""
        snippet = b""
        try:
            for chunk in response.iter_bytes():
                snippet += chunk
                if len(snippet) >= SNIPPET_BYTES:
                    break
        except httpx.HTTPError:
            pass
        status = response.status_code
        host = urlsplit(url).hostname or ""
        wait = retry_after_seconds(response.headers.get("retry-after"))
        if response.headers.get("x-ratelimit-remaining") == "0" and status in {403, 429}:
            try:
                wait = max(wait or 0.0, float(response.headers.get("x-ratelimit-reset", "")) - time.time())
            except ValueError:
                pass
        if status == 429 or (status == 503 and wait is not None) or (
                status == 403 and response.headers.get("x-ratelimit-remaining") == "0"):
            self._set_cooldown(host, wait if wait is not None else DEFAULT_429_SECONDS,
                               f"HTTP {status}" + (" with Retry-After" if response.headers.get("retry-after") else ""))
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise AccessRefused(str(exc), request=exc.request, response=response,
                                snippet=snippet[:SNIPPET_BYTES].decode("utf-8", "replace"), route=self.route_kind) from None

    def fetch(self, url: str, max_bytes: int = 4 * 1024 * 1024, accept: set[str] | None = None, request_headers: dict[str, str] | None = None,
              timeout: float | None = None, *, require_tor: bool = False) -> FetchedResource:
        """Recover transient GET failures within the original request time budget; every request joins the transfer log."""
        from app.models.streaming import check_cancelled
        from app.transfers import transfers

        check_cancelled()
        if not getattr(self, "request_allowed", lambda: True)():
            raise PermissionError("External research requests are disabled.")
        started = time.perf_counter()
        previous = getattr(self._request_route, "snapshot", None)
        self._request_route.snapshot = self._route()
        try:
            if require_tor and self._request_route.snapshot[0] is None:
                raise PermissionError("This retrieval requires Tor; direct access is refused.")
            resource = self._fetch_with_retries(url, max_bytes, accept, request_headers, timeout)
        except Exception as exc:
            transfers().web(url, purpose=self.purpose, size=0, ms=int((time.perf_counter() - started) * 1000), status="failed",
                            error=type(exc).__name__)
            raise
        finally:
            if previous is None:
                del self._request_route.snapshot
            else:
                self._request_route.snapshot = previous
        transfers().web(resource.final_url or url, purpose=self.purpose, size=len(resource.content or b""), ms=resource.elapsed_ms)
        return resource

    def forwards_to(self, url: str, timeout: float | None = None) -> str:
        """Where a link forwards to, read from its redirect header alone; "" when it does not forward (2026-12-22).

        For shortened links: the target is not contacted, nothing of it is checked here and no page is downloaded. The link's
        own address, robots.txt, the publisher's pauses, the rate limit and the route are treated as in ``fetch``."""
        from app.models.streaming import check_cancelled
        from app.research.request_budget import request_timeout
        from app.transfers import transfers

        check_cancelled()
        if not getattr(self, "request_allowed", lambda: True)():
            raise PermissionError("External research requests are disabled.")
        started = time.perf_counter()
        previous = getattr(self._request_route, "snapshot", None)
        self._request_route.snapshot = self._route()
        try:
            current = self.validate_url(url)
            if not self._allowed_by_robots(current):
                raise self._robots_refusal(current)
            host = urlsplit(current).hostname or ""
            paused = self.cooldown(host)
            if paused is not None:
                raise PublisherCooldown(current, paused[0], reason=f"it answered {paused[1]} earlier")
            limit = request_timeout(timeout if timeout is not None else self.timeout)
            self._rate_limit(host, self._host_delay(current, host), limit, current)
            with self.client.stream("GET", current, timeout=request_timeout(limit, kind="page_http"), follow_redirects=False) as response:
                if response.status_code >= 400:
                    self._refuse(response, current)
                location = response.headers.get("location") if response.status_code in {301, 302, 303, 307, 308} else ""
        except Exception as exc:
            transfers().web(url, purpose=self.purpose, size=0, ms=int((time.perf_counter() - started) * 1000), status="failed",
                            error=type(exc).__name__)
            raise
        finally:
            if previous is None:
                del self._request_route.snapshot
            else:
                self._request_route.snapshot = previous
        transfers().web(url, purpose=self.purpose, size=0, ms=int((time.perf_counter() - started) * 1000))
        return urljoin(current, location) if location else ""

    def keyed_json(self, method: str, url: str, *, secrets: tuple[str, ...] = (), json_body: Any = None,
                   request_headers: dict[str, str] | None = None, max_bytes: int = 4 * 1024 * 1024,
                   timeout: float | None = None) -> Any:
        """A JSON API the owner holds a free key for (2026-12-19), read as ``_keyed`` reads."""
        return self._keyed(method, url, json.loads, secrets=secrets, json_body=json_body, request_headers=request_headers, max_bytes=max_bytes, timeout=timeout)

    def keyed_text(self, method: str, url: str, *, secrets: tuple[str, ...] = (), request_headers: dict[str, str] | None = None,
                   max_bytes: int = 4 * 1024 * 1024, timeout: float | None = None) -> str:
        """The same for a service that answers in plain text (app/leak_check.py)."""
        return self._keyed(method, url, lambda content: content.decode("utf-8", "replace"), secrets=secrets, request_headers=request_headers, max_bytes=max_bytes, timeout=timeout)

    def _keyed(self, method: str, url: str, read: Callable[[bytes], Any], *, secrets: tuple[str, ...] = (), json_body: Any = None,
               request_headers: dict[str, str] | None = None, max_bytes: int = 4 * 1024 * 1024, timeout: float | None = None) -> Any:
        """GET or POST with the checks ``fetch`` makes (the address, robots.txt, publisher cooldowns and rate limits, the route)
        and none of its redirects.

        Some APIs take the key in the web address (Jooble's path, Adzuna's query), which kept them out of HAYAT: the
        transfer log records every address. Here every value in ``secrets`` is replaced in the logged address and in
        any error raised (the error keeps its type, status and headers, so cooldowns still work)."""
        from app.models.streaming import check_cancelled
        from app.transfers import transfers

        method = method.upper()
        if method not in {"GET", "POST"}:
            raise ValueError("Keyed API calls are GET or POST.")
        hidden = tuple(sorted({value for value in secrets if value and len(value) >= 4}, key=len, reverse=True))

        def scrub(value: Any) -> str:
            text = str(value)
            for secret in hidden:
                text = text.replace(secret, "…").replace(quote(secret, safe=""), "…")
            return text

        check_cancelled()
        if not getattr(self, "request_allowed", lambda: True)():
            raise PermissionError("External research requests are disabled.")
        started = time.perf_counter()
        previous = getattr(self._request_route, "snapshot", None)
        self._request_route.snapshot = self._route()
        content = b""
        try:
            from app.research.request_budget import request_timeout

            current = self.validate_url(url)
            if not self._allowed_by_robots(current):
                raise self._robots_refusal(current)
            host = urlsplit(current).hostname or ""
            paused = self.cooldown(host)
            if paused is not None:
                raise PublisherCooldown(current, paused[0], reason=f"it answered {paused[1]} earlier")
            limit = request_timeout(timeout if timeout is not None else self.timeout)
            self._rate_limit(host, self._host_delay(current, host), limit, current)
            with self.client.stream(method, current, headers=request_headers, json=json_body,
                                    timeout=request_timeout(limit, kind="page_http")) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    raise httpx.TooManyRedirects("A keyed API answered with a redirect; it is not followed.")
                if response.status_code >= 400:
                    self._refuse(response, current)
                response.raise_for_status()
                if int(response.headers.get("content-length", "0") or 0) > max_bytes:
                    raise ValueError(f"Response exceeds {max_bytes} byte limit.")
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"Response exceeds {max_bytes} byte limit.")
                    chunks.append(chunk)
                content = b"".join(chunks)
            value = read(content)
        except Exception as exc:
            transfers().web(scrub(url), purpose=self.purpose, size=0, ms=int((time.perf_counter() - started) * 1000),
                            status="failed", error=type(exc).__name__)
            exc.args = tuple(scrub(item) if isinstance(item, str) else item for item in exc.args)
            for name in ("url", "final_url", "requested_url"):
                if isinstance(getattr(exc, name, None), str):
                    try:
                        setattr(exc, name, scrub(getattr(exc, name)))
                    except AttributeError:
                        pass
            exc.__cause__ = exc.__context__ = None  # a chained httpx error would print the full address
            exc.__suppress_context__ = True
            raise exc
        finally:
            if previous is None:
                del self._request_route.snapshot
            else:
                self._request_route.snapshot = previous
        transfers().web(scrub(url), purpose=self.purpose, size=len(content), ms=int((time.perf_counter() - started) * 1000))
        return value

    @property
    def purpose(self) -> str:
        """"HAYAT-Markets/1.0" → "Markets": what this fetcher is for, shown in the Downloads window."""
        label = self.user_agent.split("/", 1)[0]
        return label[6:] if label.startswith("HAYAT-") else label

    def _fetch_with_retries(self, url: str, max_bytes: int, accept: set[str] | None, request_headers: dict[str, str] | None,
                            timeout: float | None) -> FetchedResource:
        from app.research.request_budget import request_timeout

        started = time.perf_counter()
        deadline = started + request_timeout(timeout if timeout is not None else self.timeout)
        for attempt in range(3):
            remaining = max(.001, deadline - time.perf_counter())
            pause = .5 * (attempt + 1) + random.uniform(0, .25)     # backoff with jitter
            try:
                resource = self._fetch_once(url, max_bytes, accept, request_headers, remaining)
                resource.elapsed_ms = int((time.perf_counter() - started) * 1000)
                return resource
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout,
                    httpx.ReadError, httpx.RemoteProtocolError):
                if attempt == 2 or deadline - time.perf_counter() <= .5 * (attempt + 1):
                    raise
            except PublisherCooldown:
                raise                    # nothing was sent; the publisher's pause is still running
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                wait = retry_after_seconds(exc.response.headers.get("retry-after"))
                # A short pause the publisher asked for is waited out once, inside this request's time.
                if (status in {429, 503} and wait is not None and wait <= SHORT_WAIT_SECONDS and attempt < 2
                        and deadline - time.perf_counter() > wait + .5):
                    self._clear_cooldown(urlsplit(str(exc.request.url)).hostname or "")
                    time.sleep(wait)
                    continue
                # Otherwise respect publisher cooldowns (429/Retry-After) and do not retry
                # access denials or invalid responses.
                if (status not in {502, 503, 504}
                        or 'retry-after' in exc.response.headers or attempt == 2
                        or deadline - time.perf_counter() <= .5 * (attempt + 1)):
                    raise
            time.sleep(pause)
        raise RuntimeError('Public retrieval exhausted its attempts')

    def _fetch_once(self, url: str, max_bytes: int, accept: set[str] | None,
                    request_headers: dict[str, str] | None, timeout: float) -> FetchedResource:
        """`timeout` shortens one request, e.g. a liveness check that must not stall a reply."""
        from app.research.request_budget import active, request_timeout

        current = self.validate_url(url)
        requested = current
        started = time.perf_counter()
        # httpx's timeouts are per read: a server trickling a few bytes at a time could hold a request for ever (a feed
        # refresh stalled 17 minutes on 2026-10-07, holding up every refresh behind it). The whole download gets a
        # ceiling too: several read timeouts, never under a minute.
        ceiling = started + (timeout if active.get() else max(self.MIN_DOWNLOAD_SECONDS, 6 * timeout))
        redirects = 0
        while True:
            remaining = request_timeout(max(.001, timeout - (time.perf_counter() - started)))
            if not self._allowed_by_robots(current):
                raise self._robots_refusal(current)
            host = urlsplit(current).hostname or ""
            paused = self.cooldown(host)
            if paused is not None:
                raise PublisherCooldown(current, paused[0], reason=f"it answered {paused[1]} earlier")
            self._rate_limit(host, self._host_delay(current, host), remaining, current)
            remaining = request_timeout(max(.001, timeout - (time.perf_counter() - started)), kind="page_http")
            with self.client.stream("GET", current, headers=request_headers,
                                    timeout=remaining) as response:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location or redirects >= 5:
                        raise httpx.TooManyRedirects("Redirect limit reached")
                    redirected = self.validate_url(urljoin(current, location))
                    old_origin, new_origin = urlsplit(current), urlsplit(redirected)
                    if (old_origin.scheme, old_origin.hostname, old_origin.port) != (new_origin.scheme, new_origin.hostname, new_origin.port):
                        # Caller-supplied credentials and custom identifying
                        # headers belong to the original origin, not a redirect.
                        request_headers = None
                    current = redirected
                    redirects += 1
                    continue
                if response.status_code == 304:
                    return FetchedResource(requested, str(response.url), 304, {key.lower(): value for key, value in response.headers.items()}, b"", int((time.perf_counter() - started) * 1000), datetime.now(UTC).isoformat(), "")
                if response.status_code >= 400:
                    self._refuse(response, current)
                response.raise_for_status()
                content_type = response.headers.get("content-type", "application/octet-stream").split(";", 1)[0].lower()
                def accepted(pattern: str) -> bool:
                    if pattern.endswith("/*"):
                        return content_type.startswith(pattern[:-1])
                    if "*+" in pattern:
                        prefix, suffix = pattern.split("*", 1)
                        return content_type.startswith(prefix) and content_type.endswith(suffix)
                    return content_type == pattern
                if accept and not any(accepted(item) for item in accept):
                    raise ValueError(f"Unsupported content type: {content_type}")
                declared = int(response.headers.get("content-length", "0") or 0)
                if declared > max_bytes:
                    raise ValueError(f"Response exceeds {max_bytes} byte limit.")
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    request_timeout(remaining)
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError(f"Response exceeds {max_bytes} byte limit.")
                    if time.perf_counter() > ceiling:
                        raise httpx.ReadTimeout(f"Download did not finish within {ceiling - started:.0f} s; stopped.")
                    chunks.append(chunk)
                content = b"".join(chunks)
                headers = {key.lower(): value for key, value in response.headers.items()}
                final = str(response.url)
                status = response.status_code
                break
        return FetchedResource(
            requested, final, status, headers, content,
            int((time.perf_counter() - started) * 1000), datetime.now(UTC).isoformat(), hashlib.sha256(content).hexdigest(),
        )

    def get_json(self, url: str, max_bytes: int = 2 * 1024 * 1024) -> dict | list:
        resource = self.fetch(url, max_bytes, {"application/json", "application/*+json", "text/json"})
        return json.loads(resource.content)
