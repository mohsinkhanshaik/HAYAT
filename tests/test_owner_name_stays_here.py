"""Small talk is looked up nowhere, and the owner's name leaves with a search only when they typed it (app/research/safety.py, app/answers.py)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.answers import asks_how_it_goes, is_small_talk
from app.from_memory import asks_facts, check
from app.research import details, search
from app.research.safety import typed, without_the_owner


@pytest.fixture
def ana(monkeypatch):
    import app.identity as identity

    monkeypatch.setattr(identity, "IDENTITY", SimpleNamespace(owner="Ana Ruiz Moreno", owner_short="Ana"))


@pytest.mark.parametrize("text", ["hey, how is it going?", "how's it going Hayat?", "what's up?", "how are things?", "How have you been?", "hi there, how are you doing today?", "what's new?",
                                  "is everything ok?", "long time no see, how is everything going?", "how is your day going so far?", "you good?", "how\u2019s life treating you?"])
def test_how_it_goes_is_small_talk_and_no_question_of_fact(text):
    assert asks_how_it_goes(text) and is_small_talk(text) and not asks_facts(text)


@pytest.mark.parametrize("text", ["how is it going with the peace talks?", "how is the war going?", "how are things in Sudan?", "what's up with the stock market?", "how is iron made?", "what is new in Python 3.14?",
                                  "how is work measured in physics?", "what is good for a cough?"])
def test_a_question_that_names_something_is_one(text):
    assert not asks_how_it_goes(text)


def test_a_greeting_is_never_compared_with_the_web():
    asked = []
    brain = SimpleNamespace(sure_of=lambda messages, keys: asked.append(1) or {key: .1 for key in keys})
    found = check("Hey Ana! Going well, we just finished the business lessons. How are things with you?", "hey, how is it going?", brain)
    assert not found.doubted and found.compare is None and not asked


def test_the_name_leaves_only_when_it_was_typed(ana):
    assert without_the_owner("how is it going Ana") == "how is it going"
    assert without_the_owner("flat in Lisbon Ana Ruiz Moreno contract") == "flat in Lisbon contract"
    assert without_the_owner("Ana Frank diary") == "Ana Frank diary" and without_the_owner("Moreno cheese origin") == "Moreno cheese origin"      # somebody else's, or a word of its own
    assert without_the_owner("Ana") == "Ana"                                                                                                      # nothing would be left to search
    with typed("search for Ana Ruiz Moreno please"):
        assert without_the_owner("Ana Ruiz Moreno") == "Ana Ruiz Moreno"
    assert without_the_owner("Ana Ruiz Moreno news") == "news"


def test_the_last_gate_before_the_engines_takes_it_out(ana, monkeypatch):
    sent = []
    chain = search.SearchProviderChain.__new__(search.SearchProviderChain)
    chain.providers = []
    monkeypatch.setattr(search.SearchProviderChain, "_search", lambda self, query, *more: sent.append(query) or [])
    chain.search("how is it going Ana")
    assert sent == ["how is it going"]


def test_the_words_of_a_greeting_are_no_words_to_search_with(ana):
    assert details._searches("how is it going", ["Hey Ana! We finished the lessons about kilns."]) == ["how is it going", "how is it going finished lessons kilns"]
