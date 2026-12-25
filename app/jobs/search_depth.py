"""Bounded, cancellable reading of public job sources, several at once.

Pages are yielded before requesting the next one: later failures retain earlier
evidence. Cursors are opaque tokens, never URLs to follow to another host.

A search of a few sources reads them one after another. With more (since 2026-12-21 a search has some twenty feeds
and boards) different providers are read side by side, ``AT_ONCE`` at a time: each is another host, so every host still
gets its own pace, and boards on one provider's shared address are read one after another. All of them share one
allowance of requests and one clock. Each source is promised its part of the allowance before anything is read, and
what a source leaves unused goes to those that need more. A source that is slow today gets ``source_seconds`` and no
more, so that one site that does not answer never holds up what the others found.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable
from urllib.parse import urlencode

from app.jobs.sources import (SOURCES, _get, arbeitnow_rows, cooldown_key, himalayas_addresses, himalayas_rows, jobicy_rows, muse_rows,
                              read_source, relevant)

DEPTHS = {
    "normal": {"pages": 1, "terms": 3, "requests": 48, "seconds": 90, "source_seconds": 25},
    "deep": {"pages": 5, "terms": 6, "requests": 160, "seconds": 180, "source_seconds": 75},
    "maximum": {"pages": 20, "terms": 12, "requests": 360, "seconds": 300, "source_seconds": 150},
}
#: Providers read side by side, and how many sources a search needs before it does so.
AT_ONCE = 6
SIDE_BY_SIDE_FROM = 4
MAX_JOBS = 20000


class SearchStopped(RuntimeError):
    pass


class SourceLimit(RuntimeError):
    pass


def requests_needed(name: str, terms: int, pages: int) -> int:
    """The most requests a source can make at this depth, so its part of the allowance is neither short nor wasted."""
    terms = max(1, terms)
    entry = SOURCES.get(name) or {}
    if ":" in name:  # an employer's board gives its whole list at once
        return 1
    if name in {"himalayas", "jobicy"} or entry.get("pages") and entry.get("by_term"):
        return terms * pages
    if name in {"arbeitnow", "themuse"} or entry.get("pages"):
        return pages
    if entry.get("keyed"):
        from app.jobs.keyed import MAX_TERMS, PAGES
        return min(terms, MAX_TERMS) * min(pages, max(PAGES.values()))
    return {"hnhiring": 1 + min(terms, 3), "jobtech": min(terms, 3), "remoteok": -(-terms // 3), "devitjobs": 2}.get(name, 1)


def shares(names: list[str], needs: dict[str, int], allowance: int) -> dict[str, int]:
    """The allowance divided evenly, except that no source is promised more than it can use."""
    names = list(dict.fromkeys(names))
    if allowance <= len(names):  # not even two for one of them: the sources asked for first get one each
        return {name: int(position < allowance) for position, name in enumerate(names)}
    given, left = {}, allowance
    for position, name in enumerate(sorted(names, key=lambda name: needs[name])):
        # The smallest needs first: what they leave is shared by the rest.
        given[name] = min(needs[name], left // (len(names) - position))
        left -= given[name]
    return given


class SearchBudget:
    """The requests and the time every source of one search shares, safe to use from several threads."""

    def __init__(self, fetcher: Any, settings: dict, check: Callable | None, progress: Callable | None,
                 promised: dict[str, int] | None = None):
        self.fetcher, self.settings = fetcher, settings
        self.check, self.progress = check, progress
        self.started, self.requests, self.jobs = time.monotonic(), 0, 0
        self.promised = dict(promised or {})
        self.spare = max(0, settings["requests"] - sum(self.promised.values()))
        self.stopped = ""
        self._lock = threading.Lock()

    def stop(self, reason: str) -> None:
        """End the whole search: every source stops at its next request, and the first reason is the one told."""
        with self._lock:
            self.stopped = self.stopped or reason
            reason = self.stopped
        raise SearchStopped(reason)

    def checkpoint(self) -> None:
        if self.stopped:
            raise SearchStopped(self.stopped)
        if self.check and not self.check():
            self.stop("stopped by user")
        if time.monotonic() - self.started >= self.settings["seconds"]:
            self.stop("time budget reached")

    def take(self, source: str) -> int:
        """Use one request for a source: from its promised part, else from what other sources left."""
        with self._lock:
            if self.promised.get(source, 0) > 0:
                self.promised[source] -= 1
            elif self.spare > 0:
                self.spare -= 1
            else:
                raise SourceLimit("per-source request budget reached" if self.requests < self.settings["requests"]
                                  else "request budget reached")
            self.requests += 1
            if self.progress:
                self.progress({"source": source, "requests": self.requests, "request_limit": self.settings["requests"]})
            return self.requests

    def give_back(self, source: str) -> None:
        with self._lock:
            self.spare += self.promised.pop(source, 0)

    def collected(self, count: int) -> None:
        with self._lock:
            self.jobs += count
            full = self.jobs >= MAX_JOBS
        if full:
            self.stop(f"{MAX_JOBS:,} collected-job budget reached")

    def reader(self, source: str) -> SourceReader:
        return SourceReader(self, source)


class SourceReader:
    """The fetcher one source reads through: every request it makes is checked and counted first."""

    def __init__(self, budget: SearchBudget, source: str) -> None:
        self.budget, self.source, self.requests = budget, source, 0

    def fetch(self, url: str, *args: Any, **kwargs: Any) -> Any:
        self._count()
        return self.budget.fetcher.fetch(url, *args, **kwargs)

    def keyed_json(self, *args: Any, **kwargs: Any) -> Any:
        self._count()
        return self.budget.fetcher.keyed_json(*args, **kwargs)

    def _count(self) -> None:
        self.budget.checkpoint()
        self.budget.take(self.source)
        self.requests += 1


def source_pages(fetcher: Any, name: str, terms: list[str], pages: int):
    """Yield (jobs, limit reason) for fixed, documented provider endpoints."""
    entry = SOURCES.get(name) or {}
    if entry.get("pages"):  # a documented page number (app/jobs/open_feeds.py)
        for term in (terms or [""]) if entry.get("by_term") else [""]:
            seen: set[str] = set()
            for number in range(1, pages + 1):
                rows, more = entry["pages"](fetcher, term, number)
                fresh = [row for row in rows if row["key"] not in seen]
                seen.update(row["key"] for row in rows)
                repeated = bool(rows) and not fresh
                yield fresh, ("provider repeated a page or cursor" if repeated else
                              "page limit reached" if number == pages and more else "")
                if repeated or not more or not rows:
                    break
        return
    if name not in {"arbeitnow", "himalayas", "jobicy", "themuse"}:
        # Employer boards and snapshot APIs expose their available list in one call.
        for start in range(0, max(1, len(terms)), 3) if name == "remoteok" else (0,):
            yield read_source(fetcher, name, terms[start:start + 3]), "snapshot API; historical coverage unknown"
        return
    if name == "himalayas" and terms:
        for term in terms:
            seen = set()
            addresses = himalayas_addresses(term, pages)
            for number, address in enumerate(addresses, 1):
                data = _get(fetcher, address)
                rows = himalayas_rows(data)
                fresh = [row for row in rows if row["key"] not in seen]
                seen.update(row["key"] for row in rows)
                more = bool(fresh) and int(data.get("totalCount") or 0) > len(seen)
                yield fresh, "the first answers only; its robots.txt closes further pages" if number == len(addresses) and more else ""
                if not more:
                    break
        return
    queries = (terms or [""]) if name == "jobicy" else [""]
    for term in queries:
        seen, cursors = set(), set()
        cursor = None
        for index in range(pages):
            if name == "arbeitnow":
                data = _get(fetcher, "https://www.arbeitnow.com/api/job-board-api?" + urlencode({"page": index + 1}))
                rows = arbeitnow_rows(data)
                end = not (data.get("links") or {}).get("next")
            elif name == "himalayas":
                data = _get(fetcher, "https://himalayas.app/jobs/api?" + urlencode({"limit": 20, **({"cursor": cursor} if cursor else {})}))
                rows = himalayas_rows(data)
                end = not data.get("nextCursor")
            elif name == "jobicy":
                params = {"count": 100}
                if term:
                    params["tag"] = term
                if cursor:
                    params["cursor"] = cursor
                data = _get(fetcher, "https://jobicy.com/api/jobs?" + urlencode(params))
                if data.get("success") is False:
                    raise ValueError(str(data.get("error") or "Jobicy rejected the request")[:160])
                rows = jobicy_rows(data)
                end = not data.get("nextCursor")
            else:
                data = _get(fetcher, f"https://www.themuse.com/api/public/jobs?page={index}&descending=true")
                rows = muse_rows(data)
                end = not rows or index + 1 >= int(data.get("page_count") or pages)
            keys = {row["key"] for row in rows}
            repeated = bool(keys) and keys <= seen
            fresh = [row for row in rows if row["key"] not in seen]
            seen.update(keys)
            next_cursor = data.get("nextCursor")
            invalid_cursor = bool(next_cursor and (not isinstance(next_cursor, str) or len(next_cursor) > 4096))
            if invalid_cursor:
                yield fresh, "invalid continuation token"
                raise ValueError("Provider returned an invalid continuation token")
            repeated_cursor = bool(next_cursor and next_cursor in cursors)
            if next_cursor:
                cursors.add(next_cursor)
            reason = ("provider repeated a page or cursor" if repeated or repeated_cursor else
                      "page limit reached" if index + 1 == pages and not end else "")
            yield fresh, reason
            if end or repeated or repeated_cursor or not rows:
                break
            cursor = next_cursor


def _read(budget: SearchBudget, name: str, terms: list[str]) -> tuple[dict[str, Any] | None, dict[str, dict[str, Any]]]:
    """One source's report and relevant jobs; no report when it was not read at all."""
    from app.research.request_budget import RequestBudget, RequestLimit, active

    reader = budget.reader(name)
    allowed = budget.settings["source_seconds"]
    clock = None if active.get() else active.set(RequestBudget(allowed, budget.settings["requests"] * 4, lambda: True))
    item: dict[str, Any] = {"source": name, "read": 0, "kept": 0, "pages": 0, "requests": 0, "limited": False}
    jobs: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()
    try:
        budget.checkpoint()
        for rows, reason in source_pages(reader, name, terms[:budget.settings["terms"]], budget.settings["pages"]):
            item["pages"] += 1
            if reason:
                item.update(limited=True, stop_reason=reason)
            before = len(jobs)
            for row in rows:
                if row["key"] in seen:
                    continue
                seen.add(row["key"])
                item["read"] += 1
                if row["title"] and row["url"] and relevant(row, terms):
                    jobs[row["key"]] = row
                    item["kept"] += 1
            budget.collected(len(jobs) - before)
    except (SearchStopped, SourceLimit) as exc:
        if not reader.requests:
            return None, {}  # this source was not read: it stays among the unvisited ones
        item.update(limited=True, stop_reason=str(exc))
    except RequestLimit:
        item.update(error=f"TimeoutError: no full answer within {allowed} seconds", limited=True, access_status="unavailable")
    except Exception as exc:  # each provider's earlier pages remain usable
        from app.jobs.access import failure_details
        item.update(error=f"{type(exc).__name__}: {str(exc)[:160]}", limited=True, **failure_details(exc))
    finally:
        budget.give_back(name)
        if clock is not None:
            active.reset(clock)
    item["requests"] = reader.requests
    return item, jobs


def _read_in_turn(budget: SearchBudget, names: list[str], terms: list[str]) -> list[tuple[str, Any, Any]]:
    """Sources read one after another; a refusal with a retry time puts the rest of that provider off."""
    cooling: dict[str, dict[str, Any]] = {}
    out: list[tuple[str, Any, Any]] = []
    for name in names:
        paused = cooling.get(cooldown_key(name))
        if paused:
            budget.give_back(name)
            out.append((name, None, {"source": name, **paused}))
            continue
        item, jobs = _read(budget, name, terms)
        out.append((name, item, jobs))
        if item and item.get("retry_at"):
            cooling[cooldown_key(name)] = {"retry_at": item["retry_at"], "reason": item["access_status"]}
    return out


def collect_deep(fetcher: Any, sources: list[str], terms: list[str], depth: str,
                 check: Callable | None = None, progress: Callable | None = None) -> dict[str, Any]:
    sources = list(dict.fromkeys(sources))
    settings = dict(DEPTHS[depth])
    needs = {name: requests_needed(name, min(len(terms), settings["terms"]), settings["pages"]) for name in sources}
    if depth == "normal":  # one page of each source: the sources themselves bound it
        settings["requests"] = max(settings["requests"], sum(needs.values()))
    budget = SearchBudget(fetcher, settings, check, progress, shares(sources, needs, settings["requests"]))
    if len(sources) < SIDE_BY_SIDE_FROM:
        read = _read_in_turn(budget, sources, terms)
    else:
        from app.concurrency import CALLER, Pool

        providers: dict[str, list[str]] = {}
        for name in sources:
            providers.setdefault(cooldown_key(name), []).append(name)
        with Pool(AT_ONCE, context=CALLER, thread_name_prefix="job-source") as pool:
            waiting = [pool.submit(_read_in_turn, budget, names, terms) for names in providers.values()]
            read = [found for future in waiting for found in future.result()]
    results = {name: (item, jobs) for name, item, jobs in read}
    found: dict[str, dict[str, Any]] = {}
    report, deferred = [], []
    for name in sources:  # in the order asked for, whichever answered first: of two copies the earlier source's is kept
        item, jobs = results[name]
        if item is None:
            if jobs:
                deferred.append(jobs)
            continue
        report.append(item)
        for key, row in jobs.items():
            found.setdefault(key, row)
    read_names = {item["source"] for item in report}
    unvisited = [name for name in sources if name not in read_names]
    stop_reason = budget.stopped or ("request budget reached" if set(unvisited) - {item["source"] for item in deferred}
                                     else "configured sources checked")
    return {"jobs": list(found.values()), "sources": report, "deferred_sources": deferred,
            "coverage": {"depth": depth, "requests": budget.requests, "request_limit": settings["requests"],
                         "pages_per_query": settings["pages"], "terms_searched": terms[:settings["terms"]],
                         "terms_omitted": terms[settings["terms"]:], "stop_reason": stop_reason,
                         "seconds": round(time.monotonic() - budget.started, 1),
                         "unvisited_sources": unvisited, "exhaustive": False}}
