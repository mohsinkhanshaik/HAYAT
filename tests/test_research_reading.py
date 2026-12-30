"""How a research reads its pages: a new one starts as soon as one has come, and a slow server is not waited for (23 December 2026)."""
from __future__ import annotations

import threading
import time

import pytest

from app.models.streaming import GenerationCancelled, answer_stream
from app.research.knowledge import KnowledgeStore
from app.research.manager import ResearchManager
from app.research.models import ResearchBudget, ResearchMetrics, SearchResult
from tests.test_quick_fact import Reader

QUESTION = "How do heat pumps work in very cold weather?"
OWN = ("alder birch cedar", "drill engine flange", "garlic honey ice", "jacket kettle lamp", "marble needle orchid", "pillar quartz raven")


def _hits(count):
    return [SearchResult(f"Heat pumps {number}", f"https://site{number}.example.org/heat", "heat pumps", f"site{number}.example.org", rank=number) for number in range(count)]


class Slow(Reader):
    """Pages of which some come only when the test lets them; ``begun`` and ``ended`` keep the order."""

    def __init__(self, hits, held=()):
        # Each page says something of its own: pages that bring nothing new end the reading.
        super().__init__({item.url: (item.title, f"A heat pump of kind {OWN[item.rank]} keeps {90 + item.rank}% of its heat at {item.rank} degrees below zero.") for item in hits})
        self.held, self.free, self.begun, self.ended = set(held), threading.Event(), [], []

    def fetch(self, url, max_bytes=4 * 1024 * 1024, accept=None, **options):
        self.begun.append(url)
        if url in self.held:
            assert self.free.wait(20)
        page = super().fetch(url, max_bytes, accept, **options)
        self.ended.append(url)
        return page


@pytest.fixture
def reading(tmp_path):
    made = []

    def build(hits, held=(), workers=2):
        manager = ResearchManager({"database": str(tmp_path / "knowledge.db"), "user_agent": "test", "respect_robots_txt": False}, model=None,
                                  knowledge=KnowledgeStore(tmp_path / "k.db"))
        manager.fetcher.close()
        manager.fetcher = Slow(hits, held)
        budget = ResearchBudget(searches=2, pages=len(hits), max_seconds=30, max_bytes=2_000_000, max_workers=workers)
        made.append(manager)
        return manager, budget, ResearchMetrics(), []

    yield build
    for manager in made:
        manager.fetcher.free.set()
        manager.close()


def test_the_next_page_starts_as_soon_as_one_has_come(reading):
    hits = _hits(6)
    manager, budget, metrics, errors = reading(hits, held=[hits[0].url])

    def let_go_when_the_others_are_there():                                          # not after a fixed time: on a busy computer the others took longer than that
        until = time.perf_counter() + 20
        while len(manager.fetcher.ended) < 5 and time.perf_counter() < until:
            time.sleep(.01)
        manager.fetcher.free.set()

    threading.Thread(target=let_go_when_the_others_are_there, daemon=True).start()
    documents = manager._retrieve_bounded(hits, QUESTION, budget, time.perf_counter(), metrics, errors)
    # In groups of two the third page waited for the first: now all the others are read beside it.
    assert manager.fetcher.ended[-1] == hits[0].url and len(documents) == 6 and errors == []
    assert metrics.pages_attempted == metrics.pages_retrieved == 6


def test_a_slow_server_is_not_waited_for_when_the_others_are_enough(reading):
    hits = _hits(6)
    manager, budget, metrics, errors = reading(hits, held=[hits[1].url])
    manager.SLOW_PAGE_SECONDS = .3
    began = time.perf_counter()
    documents = manager._retrieve_bounded(hits, QUESTION, budget, began, metrics, errors)
    assert time.perf_counter() - began < 3 and len(documents) == 5 and metrics.pages_attempted == 6
    assert len(errors) == 1 and errors[0].startswith(hits[1].url) and "not waited for" in errors[0]


def test_refused_pages_do_not_make_it_wait_when_five_of_fifteen_are_there(reading):
    hits = _hits(6)
    manager, budget, metrics, errors = reading(hits, held=[hits[5].url], workers=3)
    budget.pages, budget.min_sources, manager.SLOW_PAGE_SECONDS = 15, 2, .3
    more = [SearchResult("Refused", f"https://refused{number}.example.org/", "", f"refused{number}.example.org", rank=20 + number) for number in range(9)]
    manager.fetcher.pages |= {item.url: ("Refused", OSError("refused")) for item in more}
    began = time.perf_counter()
    documents = manager._retrieve_bounded(more[:5] + hits + more[5:], QUESTION, budget, began, metrics, errors)
    assert time.perf_counter() - began < 5 and len(documents) == 5 and any("not waited for" in error for error in errors)


def test_a_slow_page_is_waited_for_when_there_is_too_little_else(reading):
    hits = _hits(3)
    manager, budget, metrics, errors = reading(hits, held=[hits[0].url, hits[1].url])
    manager.SLOW_PAGE_SECONDS = .05
    threading.Timer(.6, manager.fetcher.free.set).start()
    assert len(manager._retrieve_bounded(hits, QUESTION, budget, time.perf_counter(), metrics, errors)) == 3 and errors == []


def test_stop_does_not_wait_for_the_pages_on_their_way(reading):
    hits = _hits(4)
    manager, budget, metrics, errors = reading(hits, held=[item.url for item in hits])
    stop = threading.Event()
    threading.Timer(.2, stop.set).start()
    began = time.perf_counter()
    with answer_stream(lambda _text: None, stop), pytest.raises(GenerationCancelled):
        manager._retrieve_bounded(hits, QUESTION, budget, began, metrics, errors)
    assert time.perf_counter() - began < 3 and len(manager.fetcher.begun) == 2                              # the other two were never asked for
