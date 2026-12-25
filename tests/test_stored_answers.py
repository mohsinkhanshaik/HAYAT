"""A question whose answer is already kept is told by the brain, and searched for after all when what is kept doesn't answer it.

Asked a second time, "what does the Widget standard say about sorting?" was answered with "Answer (recently verified local knowledge):", the
stored statements one below the other and "Reason: reused 3 provenance-backed stored claim(s)": right or not, whether it answered or not.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.research.explain import says_nothing
from app.research.knowledge import KnowledgeStore
from app.research.manager import ResearchManager
from tests.test_research_quality import result_for, source

QUESTION = "What order do object properties have in the Widget format?"
TEXT = ("The Widget format sorts object properties by their Unicode code points. The Widget format keeps arrays and their element order as they are. "
        "The Widget format sorts nested object properties recursively.")
TOLD = "The Widget format sorts object properties by their Unicode code points [1]. Nested object properties are sorted recursively [1]."


class Brain:
    base_url = "http://127.0.0.1:11435"

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def generate(self, messages, **_options):
        self.asked.append(messages)
        return SimpleNamespace(content=self.answers.pop(0) if self.answers else "", truncated=False, usage={}, tool_calls=[])


class Search:
    last_coverage: list[str] = []

    def __init__(self):
        self.queries = []

    def search(self, query, **_options):
        self.queries.append(query)
        return []


@pytest.fixture
def kept(tmp_path):
    made = []

    def build(brain, text=TEXT):
        store = KnowledgeStore(tmp_path / f"k{len(made)}.db")
        store.initialize()
        store.store_result(result_for("Widget format rules", source("https://standards.example.test/widget", text, quality=.95), "widget-run"), "NORMAL")
        with store.connect() as db:
            db.execute("UPDATE claims SET confidence=.9")
        manager = ResearchManager({"database": str(tmp_path / f"k{len(made)}.db"), "respect_robots_txt": False}, model=brain, search_provider=Search(), knowledge=store)
        made.append(manager)
        return manager

    yield build
    for manager in made:
        manager.close()


def test_what_is_kept_is_told_as_an_answer_with_its_day_and_sources(kept):
    manager = kept(Brain(TOLD))
    result = manager.research(QUESTION, remember=False)
    assert result.stop_reason == "fresh_local_knowledge" and manager.search.queries == []
    assert result.answer.startswith(TOLD) and "This is from pages I read on" in result.answer and "Ask me to look again" in result.answer
    assert "standards.example.test/widget" in result.answer and "provenance" not in result.answer and "\n- " not in result.answer
    assert "Today is " in manager.model.asked[0][0].content and "Unicode code points" in manager.model.asked[0][1].content


def test_what_is_kept_but_does_not_answer_sends_the_question_to_the_web(kept):
    manager = kept(Brain("The sources I read do not say which order they have."))
    result = manager.research(QUESTION, remember=False)
    assert manager.search.queries and result.stop_reason != "fresh_local_knowledge"


def test_without_the_web_a_plain_list_says_what_is_known(kept):
    manager = kept(Brain("The sources I read do not say which order they have."))
    result = manager.research(QUESTION, "local_knowledge_only", remember=False)
    assert result.answer.startswith("What I know about this from pages I read on") and "- The Widget format sorts object properties" in result.answer
    assert manager.search.queries == []


@pytest.mark.parametrize("brain", [None, Brain("The Widget format was invented by Maria Holland in 1987 [1].", "It was invented by Maria Holland in 1987 [1].")])
def test_without_a_brain_or_with_an_invented_answer_the_statements_themselves_are_shown(kept, brain):
    result = kept(brain).research(QUESTION, remember=False)
    assert result.stop_reason == "fresh_local_knowledge" and result.answer.startswith("What I know about this from pages I read on")
    assert "Holland" not in result.answer and "did not search again" in result.answer


@pytest.mark.parametrize("text,nothing", [
    ("The sources I read do not say how old it is. They tell of its colour.", True), ("The evidence does not establish which year is meant.", True),
    ("There is no information about the price.", True), ("It costs £7.99 a month. The pages don't say when that changed.", False),
    ("The price is not available in the UK [1].", True), ("Spain won [2].", False), ("", False),
])
def test_an_answer_that_begins_by_saying_it_is_not_there(text, nothing):
    assert says_nothing(text) is nothing
