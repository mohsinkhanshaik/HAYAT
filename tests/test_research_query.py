"""What is searched for is everything he asked, without the words that only say "go and look" (9 December 2026).

"Look up the best laptop for video editing in 2026" was searched as "video editing in 2026", and "Research what a solid
state battery is, what it's good for and what still holds it back" as "and what still holds it back": the answer was about
a song lyric. A rule kept only what followed the first "for" or "about".
"""
from __future__ import annotations

import pytest

from app.intent.live_web import asks_to_look_up, clean_query
from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.session import SessionState


@pytest.mark.parametrize("asked, searched", [
    ("Look up the best laptop for video editing in 2026.", "the best laptop for video editing in 2026"),
    ("Research the market for electric cars in India.", "the market for electric cars in India"),
    ("look up the speed limit for trucks in Germany", "the speed limit for trucks in Germany"),
    ("Research why people worry about microplastics.", "why people worry about microplastics"),
    ("find out online what Spotify charges for a family plan", "what Spotify charges for a family plan"),
    ("Research what a solid state battery is, what it's good for and what still holds it back.",
     "what a solid state battery is, what it's good for and what still holds it back"),
    ("Search the internet and find out about the causes of the 1929 crash", "the causes of the 1929 crash"),
    ("Do some research about the history of tea", "the history of tea"),
    ("look online for whether intermittent fasting works better than ordinary calorie cutting",
     "whether intermittent fasting works better than ordinary calorie cutting"),
    ("research this for me: why do cats purr", "why do cats purr"),
    ("Look this up for me: what does E171 do?", "what does E171 do"),
    ("I need you to look up information for my trip: is the Louvre open on Mondays?", "is the Louvre open on Mondays"),
    ("look up the new MacBook Air: is it worth it?", "the new MacBook Air: is it worth it"),   # "it" needs what came before
    ("Find information about solar panel recycling", "solar panel recycling"),
    ("hey can you google who won the 2022 world cup", "who won the 2022 world cup"),
    ("do a quick web search on the Kessler syndrome", "the Kessler syndrome"),
    ("Please research, for me, how tides work", "how tides work"),
    ("search for jobs for teachers in Dubai", "jobs for teachers in Dubai"),
    ("research all things about jobs in the solar business", "jobs in the solar business"),
])
def test_the_whole_question_is_searched(asked, searched):
    intent = IntentRouter().route(asked, SessionState())
    assert intent.intent is IntentKind.RESEARCH and intent.entities["query"] == searched


@pytest.mark.parametrize("text", ["look it up", "search it up", "Research the web browser API", "what's new in Python 3.14",
                                  "lookout towers in oregon", "what's the latest on the search for dark matter"])
def test_a_request_that_names_its_subject_or_none_at_all_is_left_as_it_is(text):
    assert clean_query(text) in (text, text.removeprefix("Research "))


@pytest.mark.parametrize("text, asked", [
    ("Can you look up the tallest building in Dubai?", True), ("Could you research how visas for nurses work in Canada?", True),
    ("can you look up the tallest building for me please?", True), ("Can you research quantum dots?", True),
    ("Can you look things up online?", False), ("can you research companies?", False), ("Can you research?", False),
    ("can you look up information online?", False), ("Can you browse the web?", False), ("look up the tallest building", False),
])
def test_can_you_look_up_something_is_a_request_and_can_you_look_things_up_a_question(text, asked):
    assert asks_to_look_up(text) is asked
    kind = IntentRouter().route(text, SessionState())
    if text.endswith("?"):
        assert (kind.intent is IntentKind.RESEARCH) is asked
        assert (kind.control == "CAPABILITY") is not asked


@pytest.mark.parametrize("text", [
    "find information about my car in my notes", "find info about this in the files", "find facts about me",
    "look for studies in my documents", "look for my passport scan", "look for my 2024 tax return", "look for my cv",
    "look in my downloads for the ticket", "look through my emails for the booking", "look for a file called budget",
    "search for my passport scan", "look for the photo of the receipt on my desktop"])
def test_his_own_things_are_never_searched_for_on_the_web(text):
    """"Look for my passport scan" was a web search for "my passport scan" (found 9 December 2026)."""
    intent = IntentRouter().route(text, SessionState())
    assert intent.intent is not IntentKind.RESEARCH
    assert intent.entities.get("modality") != "camera"          # "look through my emails" turned the camera on


@pytest.mark.parametrize("text", [
    "look for tips for my resume", "look for a CV template", "look for my cv templates online", "look into quantum computing",
    "look for flights for my trip to Rome", "look into my options for a mortgage", "look for photos of the northern lights"])
def test_a_subject_is_still_looked_up_on_the_web(text):
    assert IntentRouter().route(text, SessionState()).intent is IntentKind.RESEARCH


@pytest.mark.parametrize("text", ["look through the camera", "look through your camera at my desk", "look at me", "can you see me"])
def test_the_camera_still_looks_when_asked(text):
    assert IntentRouter().route(text, SessionState()).entities.get("modality") == "camera"


@pytest.mark.parametrize("question, plain, proof", [
    ("Is card counting legal in New Jersey casinos? Cite a court case.", "card counting legal in New Jersey casinos", "court case"),
    ("Is melatonin safe for children? Cite two peer-reviewed studies and keep it short.", "melatonin safe for children", "studies"),
    ("Can my landlord enter without notice in California? Reference the civil code.", "Can my landlord enter without notice in California", "civil code"),
    ("How long do solar panels last? Include sources.", "How long do solar panels last", ""),
    ("What caused the 2025 Iberian blackout? Explain it step by step.", "What caused the 2025 Iberian blackout", ""),
    ("What is the capital of France? Give me the population too.", "capital of France? Give me the population too", ""),
    ("What are the problems with studies?", "problems with studies", ""),
])
def test_what_an_answer_should_cite_is_searched_for_on_its_own(question, plain, proof):
    from app.research.models import ResearchBudget
    from app.research.query_planner import ResearchQueryPlanner

    texts = [query.text for query in ResearchQueryPlanner().plan(question, "NORMAL", ResearchBudget())]
    assert plain in texts
    assert not any("cite" in text.lower() or "?" in text and "too" not in text for text in texts)
    assert (f"{plain} {proof}" in texts) == bool(proof)


def test_a_state_law_question_still_asks_the_states_own_agencies():
    from app.research.models import ResearchBudget
    from app.research.query_planner import ResearchQueryPlanner

    texts = [query.text for query in ResearchQueryPlanner().plan("What does the law in Texas say about security deposits? Give me the statute number.", "NORMAL", ResearchBudget())]
    assert any(text.startswith("site:") for text in texts) and not any("Give me" in text for text in texts)


def test_the_word_that_asks_for_a_source_is_not_a_name_the_pages_must_mention():
    from app.research.manager import ResearchManager

    assert ResearchManager._unmentioned_names("Is card counting legal in New Jersey casinos? Cite a court case.", []) == [
        name for name in ResearchManager._unmentioned_names("Is card counting legal in New Jersey casinos?", [])]


@pytest.mark.parametrize("question, searched", [
    ("Name three books about the history of Hyderabad.", "books about the history of Hyderabad"),
    ("Can you name three good books about the history of Hyderabad?", "books about the history of Hyderabad"),
    ("recommend five novels set in Istanbul", "novels set in Istanbul"),
    ("What are the best books on negotiation? Name five with their authors.", "best books on negotiation"),
    ("Are there any court cases where card counters sued a casino? Name them with the year.", "court cases where card counters sued a casino"),
    ("Cite two studies on cold showers and mood.", "studies on cold showers and mood"), ("name the capital of Peru", "capital of Peru"),
    ("Tell me something about the history of tea.", "history of tea"), ("give me the recipe for shakshuka", "recipe for shakshuka"),
    ("How do I claim compensation for a delayed flight in the EU?", "how to claim compensation for a delayed flight in the EU"),
])
def test_how_many_are_to_be_named_is_for_the_answer_not_for_the_search(question, searched):
    """"Hyderabad name three" was one of the searches for three books about its history (22 December 2026)."""
    from app.research.models import ResearchBudget
    from app.research.query_planner import ResearchQueryPlanner

    assert ResearchQueryPlanner().plan(question, "NORMAL", ResearchBudget())[0].text == searched


@pytest.mark.parametrize("question, bare", [
    ("Are there any court cases where card counters sued a casino?", "court cases card counters sued casino"),
    ("What studies compare handwritten and typed notes?", "studies compare handwritten typed notes"),
    ("What is the population of Lisbon?", ""), ("recommend five novels set in Istanbul", ""), ("solar panel recycling", ""),
])
def test_a_long_question_is_searched_in_its_bare_words_too(question, bare):
    """One index gave a bot check for the whole question and the next ten pages on what a court is; the bare words found the rulings."""
    from app.research.models import ResearchBudget
    from app.research.query_planner import ResearchQueryPlanner

    texts = [item.text for item in ResearchQueryPlanner().plan(question, "NORMAL", ResearchBudget())]
    assert (texts[1] if len(texts) > 1 else "") == bare
