"""The brain writes search phrases of its own beside the ones made from the question (app/research/search_words.py, 23 December 2026)."""
from __future__ import annotations

import threading
import time
from datetime import date
from types import SimpleNamespace

import pytest

from app.research.knowledge import KnowledgeStore
from app.research.manager import ResearchManager
from app.research.search_words import read, search_words
from tests.test_quick_fact import Reader, Web

TODAY = date(2026, 12, 23)
QUESTION = "What court cases decided whether casinos can throw out card counters?"
RULING = ("Uston v. Resorts", "In Uston v. Resorts the New Jersey Supreme Court decided in 1982 that casinos cannot throw out card counters.\n"
          "The casinos in New Jersey have to let card counters play since that court decision.")
PAGES = {"https://cases.example.org/uston": RULING}


@pytest.mark.parametrize("reply, searches", [
    ("card counting casino ban court cases\nUston v Resorts casino ruling", ["card counting casino ban court cases", "Uston v Resorts casino ruling"]),
    ('1. "card counting casino ban"\n2. casino exclusion case law.', ["card counting casino ban", "casino exclusion case law"]),
    ("- one search here\n\n- one search here", ["one search here"]),
    ("one search here\ntwo search here\nthree search here", ["one search here", "two search here"]),                      # no more than asked for
    ("Uston v. Resorts casino ruling?", ["Uston v. Resorts casino ruling"]),
    ("heat pump efficiency below freezing\nair source heat pump vs gas boiler cold climate performance", ["heat pump efficiency below freezing"]),  # one is too long
    ("Here are the searches:\ncard counting casino ban", ["card counting casino ban"]),
    ("The leading case is Uston v. Resorts, which the New Jersey Supreme Court decided in 1982 [1].", []),                 # an answer, not a search
    ('{"searches": ["card counting"]}', []), ("casino", []), ("", []), ("see https://example.org for it", []),
])
def test_only_searches_are_read_from_what_the_brain_writes(reply, searches):
    assert read(reply, 2) == searches


def test_a_brain_that_fails_or_a_question_of_two_words_gives_none():
    def fails(*_args, **_options):
        raise RuntimeError("the model server is gone")

    assert search_words(SimpleNamespace(generate=fails), QUESTION, TODAY) == []
    assert search_words(None, QUESTION, TODAY) == [] and search_words(SimpleNamespace(generate=fails), "Lisbon population", TODAY) == []


class Writer:
    """A brain that writes the searches when asked for them, and nothing else."""

    def __init__(self, reply="card counting casino ban\nUston v Resorts ruling", wait=0.0):
        self.reply, self.wait, self.asked, self.threads = reply, wait, [], []

    def generate(self, messages, **options):
        if "You write web searches" not in messages[0].content:
            return SimpleNamespace(content="", truncated=False, usage={}, tool_calls=[], raw={})
        self.asked.append((messages, options))
        self.threads.append(threading.current_thread().name)
        time.sleep(self.wait)
        return SimpleNamespace(content=self.reply, truncated=False, usage={}, tool_calls=[], raw={})


@pytest.fixture
def research(tmp_path):
    made = []

    def build(brain, rules, **settings):
        given = {"database": str(tmp_path / "knowledge.db"), "user_agent": "test", "respect_robots_txt": False, "max_concurrency": 2, "model_synthesis": False,
                 "budgets": {"normal": {"searches": 5, "pages": 4, "max_seconds": 30, "max_bytes": 2_000_000}}, "own_search_words": True, "second_look": False, **settings}
        manager = ResearchManager(given, model=brain, search_provider=Web(rules), knowledge=KnowledgeStore(tmp_path / f"k{len(made)}.db"))
        manager.fetcher.close()
        manager.fetcher = Reader(PAGES)
        made.append(manager)
        return manager

    yield build
    for manager in made:
        manager.close()


def test_the_brains_words_find_what_the_question_did_not(research):
    brain = Writer()
    manager = research(brain, [(("uston",), "https://cases.example.org/uston", "Uston v. Resorts")])
    result = manager.research(QUESTION, "normal", remember=False)
    asked = [QUESTION.rstrip("?"), "card counting casino ban", "Uston v Resorts ruling"]
    assert manager.search.queries[0] == asked[0] and set(manager.search.queries[1:3]) == set(asked[1:])        # those two go out together
    assert "1982" in result.answer and [item["query"] for item in result.trace["search_rounds"]][:3] == asked
    assert QUESTION in brain.asked[0][0][1].content and "23 December" not in brain.asked[0][0][1].content
    assert brain.threads[0].startswith("search-words")                                        # written while the first search ran


class Together(Web):
    """The first search answers alone; the next two only when both are there."""

    def __init__(self, rules):
        super().__init__(rules)
        self.two = threading.Barrier(2, timeout=5)

    def search(self, query, limit=10, recency=None, domains=None):
        if self.queries:
            self.two.wait()
        return super().search(query, limit, recency, domains)


def test_the_brains_two_searches_go_out_together(research):
    manager = research(Writer(), [], budgets={"normal": {"searches": 3, "pages": 4, "max_seconds": 30, "max_bytes": 2_000_000}})
    manager.search = Together([(("card", "ban"), "https://cases.example.org/uston", "Uston v. Resorts"), (("uston",), "https://cases.example.org/uston", "Uston v. Resorts")])
    assert "1982" in manager.research(QUESTION, "normal", remember=False).answer and len(manager.search.queries) == 3


def test_the_bare_words_are_for_when_the_brain_writes_none(research):
    manager = research(Writer("I would look at the case law of New Jersey first, because it is the only state that decided this."), [])
    manager.research(QUESTION, "normal", remember=False)
    assert manager.search.queries[:2] == [QUESTION.rstrip("?"), "court cases decided whether casinos throw out card counters"]


def test_switched_off_the_brain_is_not_asked(research):
    brain = Writer()
    manager = research(brain, [], own_search_words=False)
    manager.research(QUESTION, "normal", remember=False)
    assert brain.asked == [] and "card counting casino ban" not in manager.search.queries


def test_the_owners_settings_switch_it_on():
    from pathlib import Path

    import yaml

    settings = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "settings.yaml").read_text(encoding="utf-8"))
    assert settings["research"]["own_search_words"] is True
