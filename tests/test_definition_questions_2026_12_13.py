"""A definition is the brain's to answer, and research never searches how the answer should look (2026-12-13).

In the real start on 13 December, "In two sentences: what is the difference between weather and climate?" got
"I'm searching for ...", and a correct answer with sources about two minutes later. Two faults, both older than that
day's merge:

* The word "weather" made it a question about a subject that changes faster than any training run
  (``_VOLATILE_SUBJECT`` in app/intent/live_web.py), so the router sent it to a deep research job. What weather and
  climate are does not change; only a value of either does, and asking for a value names the thing in particular
  ("the weather in Paris", "the price of gold", "today").
* The job searched the whole sentence, "In two sentences:" and all, and then "In sentences" and "In Earth-orbiting":
  the second look (app/research/deepening.py) read the sentence's capital "In" as a name to anchor its follow-ups on,
  counted "two sentences" as a part of the question no source had answered, and took the modifier "Earth-orbiting"
  for a term the sources use.

Nothing here touches the network: the research runs search a fake engine and read fake pages, and the brain is a stub.
"""
from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.intent.live_web import needs_live_web
from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.models.base import ModelProvider, ModelResponse
from app.research.deepening import coverage, facets, plan_second_look
from app.research.fetcher import FetchedResource
from app.research.knowledge import KnowledgeStore
from app.research.manager import ResearchManager
from app.research.models import SearchResult
from app.research.query_planner import ResearchQueryPlanner
from app.session import SessionState

QUESTION = "In two sentences: what is the difference between weather and climate?"
ANSWER = ("Weather is the state of the atmosphere over hours or days. Climate is the average of that weather over "
          "thirty years or more.")


# ------------------------------------------------------------------ where the question goes
@pytest.mark.parametrize("text", [
    QUESTION,
    "What is the difference between weather and climate?",
    "Briefly, what's the difference between weather and climate?",
    "What is the difference between weather and climate? Keep it short.",
    "Explain the difference between weather and climate in one paragraph.",
    "How is weather different from climate?",
    "What's the difference between a stock and a bond?",
    "What does market cap mean?",
    "What is an exchange rate?",
])
def test_a_definition_that_names_a_changing_subject_is_answered_not_searched(text):
    assert needs_live_web(text) is None, text
    assert IntentRouter(None).route(text, SessionState()).intent is not IntentKind.RESEARCH, text


@pytest.mark.parametrize("text", [
    "What is the weather in Paris?",
    "What is the weather today?",
    "What's the difference between the weather in London and Paris today?",
    "What is the difference between the price of gold and silver?",
    "What's the difference between Bitcoin's price now and last week?",
    "What's the difference between a stock and a bond, and which one is better right now?",
    "What does the forecast say for tomorrow?",
    "What does Apple's stock price mean for its investors this year?",
    "What is a good stock to buy?",
    "What's the difference between Apple stock and Microsoft stock?",
    "what's the difference between gold price and silver price",
])
def test_a_value_of_a_changing_subject_is_still_looked_up(text):
    assert needs_live_web(text) is not None, text


@pytest.mark.parametrize("text", [
    "Look up the difference between weather and climate",
    "Search the web: in two sentences, what is the difference between weather and climate?",
])
def test_asking_for_a_look_still_gets_one(text):
    need = needs_live_web(text)
    assert need is not None and need.reason == "explicit_web_verb", text


# ------------------------------------------------------------------ how the answer should look
@pytest.mark.parametrize("asked, subject", [
    (QUESTION, "what is the difference between weather and climate?"),
    ("In one sentence, what is photosynthesis?", "what is photosynthesis?"),
    ("Briefly: how do vaccines work?", "how do vaccines work?"),
    ("What is the difference between weather and climate? Answer in two sentences.",
     "What is the difference between weather and climate?"),
    ("What is photosynthesis? Keep it short.", "What is photosynthesis?"),
    ("Explain photosynthesis in one paragraph.", "Explain photosynthesis."),
    ("Explain in two sentences what a black hole is.", "Explain what a black hole is."),
    ("How do tides work, in simple terms?", "How do tides work?"),
    ("Summarise the causes of the First World War in 3 bullet points", "Summarise the causes of the First World War"),
    ("What, in two sentences, is the difference between weather and climate?",
     "What is the difference between weather and climate?"),
])
def test_how_the_answer_should_look_is_not_part_of_what_was_asked(asked, subject):
    from app.answer_format import without_answer_form

    assert without_answer_form(asked) == subject


@pytest.mark.parametrize("text", [
    "What are the first two sentences of the Declaration of Independence?",
    "How many words are in a sentence?",
    "What is a verb in a sentence?",
    "Why do cheetahs run so quickly?",
    "In 1969, who walked on the Moon?",
    "Two sentences.",
])
def test_sentences_and_words_that_are_the_subject_stay(text):
    from app.answer_format import without_answer_form

    assert without_answer_form(text) == text


# ------------------------------------------------------------------ what is searched
SUPPORTED = SimpleNamespace(value="SUPPORTED")
CLAIMS = [SimpleNamespace(status=SUPPORTED, text=text) for text in (
    "Weather is the state of the atmosphere over a short period; climate is the average weather over decades.",
    "Earth-orbiting satellites measure how the climate changes over many years.",
    "Data from Earth-orbiting satellites show the two terms describe different time scales of weather.",
)]


def test_no_planned_search_carries_how_the_answer_should_look():
    budget = SimpleNamespace(searches=7, pages=10, max_seconds=60, min_sources=2)
    for mode in ("NORMAL", "DEEP"):
        planned = [item.text for item in ResearchQueryPlanner().plan(QUESTION.rstrip("?"), mode, budget)]
        assert planned
        for query in planned:
            assert "sentence" not in query.lower() and not query.lower().startswith("in "), (mode, query)
            assert "weather" in query.lower() and "climate" in query.lower(), (mode, query)


def test_the_second_look_sends_no_fragment_of_the_question():
    question = QUESTION.rstrip("?")
    assert "sentences" not in facets(question) and "two" not in facets(question)
    assert coverage(question, CLAIMS)[1] == []  # nothing that was asked is left unanswered
    subject = ResearchQueryPlanner._search_subject(ResearchQueryPlanner._clean(question))
    for mode in ("NORMAL", "DEEP"):
        plan = plan_second_look(question, subject, CLAIMS, [], min_sources=1, independent_sources=3,
                                used_queries=[question], mode=mode)
        for query in plan.queries:
            words = query.lower().split()
            assert words[0] != "in" and "sentences" not in words and "two" not in words, (mode, query)
            assert {"weather", "climate"} & set(words), (mode, query)
    deep = plan_second_look(question, subject, CLAIMS, [], min_sources=1, independent_sources=3,
                            used_queries=[question], mode="DEEP")
    assert deep.learned_terms == ["Earth-orbiting satellites"]  # a term, not the modifier cut from its noun


def test_a_capital_that_only_starts_the_sentence_is_not_a_name_to_search_with():
    claims = [SimpleNamespace(status=SUPPORTED, text="Inflation is a general rise in prices over time.")]
    for question in ("Define inflation and its causes", "In 1990 how did inflation and its causes change"):
        plan = plan_second_look(question, question, claims, [], min_sources=1, independent_sources=3,
                                used_queries=[question], mode="NORMAL")
        assert plan.queries, question
        assert all(not query.startswith(("Define", "In ")) for query in plan.queries), (question, plan.queries)
        assert all("inflation" in query for query in plan.queries), (question, plan.queries)


PAGES = {
    "https://climate.example.gov/basics": (
        "Weather and climate", "Weather is the state of the atmosphere over hours or days. Climate is the average "
        "weather of a place over thirty years or more. Earth-orbiting satellites measure the climate."),
    "https://met.example.org/climate": (
        "Climate and weather explained", "Climate describes the long-term average of weather in a region. Weather "
        "changes from day to day. Earth-orbiting satellites record weather and climate data."),
    "https://school.example.edu/earth": (
        "Earth science notes", "The difference between weather and climate is a measure of time. Weather is what "
        "happens today; climate is the pattern of weather over many years."),
}


class Fetcher:
    def fetch(self, url, max_bytes=4 * 1024 * 1024, accept=None):
        title, text = PAGES[url]
        body = (f"<html><head><title>{title}</title></head><body><main><h1>{title}</h1><p>{text}</p>"
                "</main></body></html>").encode()
        return FetchedResource(url, url, 200, {"content-type": "text/html; charset=utf-8"}, body, len(body),
                               datetime.now(UTC).isoformat(), hashlib.sha256(body).hexdigest())

    def close(self):
        pass


class Web:
    """A search engine that knows only these pages, and finds them only for a query that names the subject."""

    def __init__(self):
        self.queries = []

    def search(self, query, limit=10, recency=None, domains=None):
        self.queries.append(query)
        lower = query.lower()
        if "weather" not in lower and "climate" not in lower:
            return []
        return [SearchResult(title, url, text[:60], url.split("/")[2], rank=rank, provider="fake", quality=0.8)
                for rank, (url, (title, text)) in enumerate(PAGES.items(), 1)][:limit]


def test_a_whole_research_run_searches_the_subject_only(tmp_path):
    web = Web()
    settings = {
        "database": str(tmp_path / "knowledge.db"), "user_agent": "test", "respect_robots_txt": False,
        "max_concurrency": 2, "model_synthesis": False,
        "budgets": {"normal": {"searches": 3, "pages": 6, "max_seconds": 30, "max_bytes": 2_000_000},
                    "deep": {"searches": 7, "pages": 8, "max_seconds": 30, "max_bytes": 2_000_000}},
    }
    research = ResearchManager(settings, model=None, search_provider=web, knowledge=KnowledgeStore(tmp_path / "k.db"))
    research.fetcher.close()
    research.fetcher = Fetcher()
    kept = []
    research.open_question = lambda topic: kept.append(topic) or True
    try:
        result = research.research(QUESTION.rstrip("?"), "deep", remember=False)
    finally:
        research.close()
    assert web.queries and result.sources
    for query in web.queries:
        lower = query.lower()
        assert "sentence" not in lower and not lower.startswith("in "), query
        assert "weather" in lower or "climate" in lower, query
    assert all("sentence" not in topic for topic in kept)  # nor is it left for the learner to search later


# ------------------------------------------------------------------ the whole assistant, with a stub brain
class Brain(ModelProvider):
    name = "stub-brain"

    def __init__(self):
        self.calls = []

    def list_models(self):
        return [self.name]

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None, **kwargs):
        self.calls.append([str(message.content) for message in messages])
        return ModelResponse(ANSWER, self.name, self.name)


class NoResearch:
    """Research that must not be asked: a definition is answered in the turn, from the brain."""

    def __init__(self):
        self.queries = []

    def research(self, query, level="normal", remember=True, **kwargs):
        self.queries.append((query, level))
        raise RuntimeError("a definition was sent to web research")

    def recall_verified(self, text):
        return None

    def close(self):
        pass


def test_the_owner_gets_the_answer_in_the_same_turn_and_nothing_is_searched(monkeypatch):
    from app.runtime import build_runtime

    runtime = build_runtime(use_model=False, start_background_services=False)
    brain, research = Brain(), NoResearch()
    monkeypatch.setattr(runtime, "research", research)
    monkeypatch.setattr(runtime.conversation, "model_selector", lambda capability, modes: brain)
    runtime.research_jobs.inline_seconds = 0.3
    try:
        reply = runtime.assistant.handle(QUESTION).response.display_text
        intent = runtime.session.last_intent
    finally:
        runtime.close()
    assert research.queries == []
    assert intent.intent is IntentKind.QUESTION
    # The brain sees the question as asked, so the answer keeps to two sentences.
    assert brain.calls and any(QUESTION in content for content in brain.calls[0])
    assert "Weather is the state of the atmosphere" in reply and "searching" not in reply.lower()


def test_a_checked_answer_from_earlier_research_still_comes_first(monkeypatch):
    """A definition skips the new search, not the sources HAYAT already checked: those answer before the brain."""
    from app.runtime import build_runtime

    runtime = build_runtime(use_model=False, start_background_services=False)
    brain, research = Brain(), NoResearch()
    checked = SimpleNamespace(answer="Weather is the short-term state of the atmosphere; climate is its long-term "
                                     "average [1].\n\nSources:\n[1] Climate basics — https://climate.example.gov/basics")
    research.recall_verified = lambda text: checked
    monkeypatch.setattr(runtime, "research", research)
    monkeypatch.setattr(runtime.conversation, "model_selector", lambda capability, modes: brain)
    try:
        reply = runtime.assistant.handle(QUESTION).response.display_text
    finally:
        runtime.close()
    assert research.queries == [] and brain.calls == []
    assert "long-term average [1]" in reply and "https://climate.example.gov/basics" in reply


# ------------------------------------------------------------------ why he asks is not what to find
@pytest.mark.parametrize("asked, subject", [
    # Unfamiliar set dev-s8 (2026-12-19): the search went out as "... groomed online, so I can".
    ("What are the warning signs that a child is being groomed online, so I can protect my kids?",
     "warning signs that a child is being groomed online"),
    ("How do vaccines work, so that we can explain it to the class?", "vaccines work"),
    ("Why is the sky blue?", "Why is the sky blue"),
])
def test_why_he_asks_is_not_searched(asked, subject):
    from app.research.query_planner import ResearchQueryPlanner

    assert ResearchQueryPlanner._search_subject(ResearchQueryPlanner._clean(asked)) == subject
