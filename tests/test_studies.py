"""Questions about studies are answered from the studies' own summaries (app/research/studies.py).

"Which studies show that taking notes by hand is better than typing?" was answered from memory on 23 December 2026: a study under a title it
doesn't have, findings nobody could check, and the best-known study of all left out as doubtful.
"""
from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest

from app.research import studies as s
from app.research.models import ResearchMetrics

TODAY = date(2026, 12, 23)


# ---------------------------------------------------------------------------------------------- which questions


@pytest.mark.parametrize("text", [
    "Which studies show that taking notes by hand is better than typing?", "what does the research say about intermittent fasting?", "is there any evidence that vitamin D prevents colds?",
    "are there studies on whether music helps you concentrate?", "find papers about graph neural networks", "what studies have been done on the four-day work week?", "show me research on sleep and memory",
    "any scientific evidence for acupuncture?", "name some studies about social media and depression", "is it scientifically proven that breakfast is important?", "cite three papers on transformer models",
    "does creatine work according to science?", "summarise the latest research on alzheimer's", "has anyone studied the effect of caffeine on sleep?", "is the keto diet backed by science?",
    "what's the evidence that coffee is good for you?", "do studies show that video games cause violence?", "is there evidence that vaccines cause autism?", "does the research support learning styles?",
])
def test_a_question_about_studies_is_one(text):
    assert s.asks_for_studies(text)


@pytest.mark.parametrize("text", [
    "how do I write a research paper?", "what did the Stanford prison experiment show?", "I'm studying for an exam, any tips?", "find the papers in my Documents folder", "what paper size is A4?",
    "do some research on the history of Rome", "do market research on electric bikes", "research the best laptops under 1000 dollars", "what did the study find?", "what does this paper say?",
    "what evidence do police need to arrest someone?", "is there any evidence that King Arthur existed?", "who studied at Harvard?", "show me my research on sleep", "case studies about successful startups",
    "where can I find past papers for GCSE maths?", "proofread my paper on sleep", "how many studies has she published?", "are there clinical trials recruiting for migraine near me?",
    "do I need court papers for a divorce?", "what does the evidence say?", "does coffee raise blood pressure?", "is there proof that god exists?",
])
def test_other_papers_and_other_evidence_are_left_alone(text):
    assert not s.asks_for_studies(text)


# ---------------------------------------------------------------------------------------------------- the works


def _row(title, *authors, year=2020, summary="", kind="article", cited=10, doi="", journal="Journal of Tests", withdrawn=False):
    words = {}
    for place, word in enumerate(summary.split()):
        words.setdefault(word, []).append(place)
    return {"id": f"https://openalex.org/W{abs(hash(title)) % 10**6}", "doi": doi or f"https://doi.org/10.1000/{len(title)}{year}", "display_name": title, "publication_year": year, "cited_by_count": cited,
            "abstract_inverted_index": words or None, "type": kind, "authorships": [{"author": {"display_name": name}} for name in authors],
            "primary_location": {"source": {"display_name": journal}}, "is_retracted": withdrawn}


HAND = ("Many students now type their notes. We compared notes taken by hand with notes typed on a laptop in three lectures with 146 students. Participants had one week to prepare for the test. "
        "Students who took longhand notes did better on questions about ideas, and both groups did equally well on facts. We conclude that writing by hand helps learners to understand a lecture.")
AGAIN = ("An earlier report said that laptop notes harm learning. We ran the same study again with 142 students and changed nothing else. Laptop users wrote more words. "
         "Students who typed did not perform worse on the test than students who wrote by hand. The results do not support the idea that longhand improves learning right after a lecture.")
OLD = ("This paper reported that typing notes doubles what students remember after one week, measured with a memory test in one hundred and ten students of a single college, and it was later called into question.")
ROWS = [_row("Longhand and laptop notes in lectures", "Pam A. Mueller", "Daniel M. Oppenheimer", year=2014, summary=HAND, cited=1400, journal="Psychological Science"),
        _row("Typed notes: a direct replication", "Heather L. Urry", "Chelsea S. Crittle", "Victoria A. Floerke", year=2021, summary=AGAIN, cited=46),
        _row("Typing doubles memory", "Jan van der Meer", year=2005, summary=OLD, withdrawn=True),
        _row("Corrigendum: Longhand and laptop notes in lectures", "Pam A. Mueller", summary=HAND), _row("No summary here", "Ann Lee"),
        _row("Figure data", "Ann Lee", summary=HAND, kind="dataset")]


def test_only_works_that_can_be_told_about_are_taken():
    works = s.works_in({"results": ROWS})
    assert [work.called for work in works] == ["Mueller and Oppenheimer (2014)", "Urry and others (2021)", "van der Meer (2005)"]
    assert works[0].summary == HAND and works[0].place == "Psychological Science" and works[2].withdrawn and s.works_in({"error": "x"}) == [] == s.works_in(None)


@pytest.mark.parametrize("name,surname", [("Audrey L. H. van der Meer", "van der Meer"), ("Linlin Luo", "Luo"), ("Leanne de Castro", "de Castro"), ("Martin Luther King Jr.", "King"), ("Aristotle", "Aristotle"), ("", "")])
def test_the_name_a_study_goes_by(name, surname):
    assert s.surname(name) == surname


def test_what_a_study_weighs():
    def sort(title, kind="article"):
        return s.Work(title, ["Ann Lee"], 2020, "u", "x", kind).sort

    assert sort("Notes and learning: a systematic review and meta-analysis") == "a meta-analysis" and sort("Notes and learning", "review") == "a review of other studies"
    assert sort("Notes", "preprint").startswith("a preprint") and sort("Notes and learning") == "one study"


def test_the_searches_are_taken_in_turn_and_every_work_once():
    first = s.works_in({"results": [ROWS[0], ROWS[1]]})
    preprint = _row("Longhand and Laptop Notes in Lectures.", "Pam A. Mueller", year=2013, summary=HAND, kind="preprint", cited=3)
    second = s.works_in({"results": [_row("Notes in school", "Ann Lee", summary=AGAIN), preprint]})
    assert [work.title for work in s.together([first, second])] == ["Longhand and laptop notes in lectures", "Notes in school", "Typed notes: a direct replication"]


def test_the_results_of_a_summary_are_read_not_its_introduction():
    told = s.telling(HAND, 45)
    assert "Students who took longhand notes did better" in told and told.endswith("understand a lecture.") and "one week to prepare" not in told
    assert len(s.telling("word " * 500, 100).split()) <= 101


# -------------------------------------------------------------------------------------------------- from start to end


class Brain:
    """Answers the three calls in their order: the searches, the choice, the text."""

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def generate(self, messages, **options):
        self.asked.append((messages, options))
        reply = self.replies.pop(0)
        return SimpleNamespace(content=reply if isinstance(reply, str) else json.dumps(reply), truncated=False, usage={}, raw={})


PHRASES = "longhand laptop notes learning\ntyped notes test performance\nThe Pen Is Mightier Than the Keyboard"
TEXT = ("The studies disagree. Mueller and Oppenheimer (2014) compared notes by hand with typed ones, and students who wrote by hand did better on questions about ideas [1]. "
        "Urry and others (2021) ran the same study again, and students who typed did not perform worse [2].")


def _catalogue(asked, rows=ROWS):
    def get(url):
        asked.append(url)
        return {"results": rows}
    return get


def test_the_answer_names_the_studies_and_what_they_found():
    asked, brain = [], Brain(PHRASES, {"works": [1, 2, 3]}, TEXT)
    metrics = ResearchMetrics()
    read = s.look(brain, "Which studies show that taking notes by hand is better than typing?", _catalogue(asked), metrics, today=TODAY)
    assert read.text == TEXT and [work.called for work in read.works][:2] == ["Mueller and Oppenheimer (2014)", "Urry and others (2021)"] and not read.problems
    assert len(asked) == 3 and "search=longhand%20laptop%20notes%20learning" in asked[0] and "publication_year" not in asked[0].split("&select")[0] and metrics.searches == 3
    evidence = brain.asked[2][0][-1].content
    assert "[1] Mueller and Oppenheimer (2014), one study, cited 1400 times: " in evidence and "doubles what students remember" not in evidence and "WITHDRAWN" in evidence


def test_the_latest_research_is_searched_among_the_last_years():
    asked = []
    s.look(Brain(PHRASES, {"works": [1, 2]}, TEXT), "what is the latest research on taking notes by hand?", _catalogue(asked), today=TODAY)
    assert all("filter=publication_year:2024-2026" in url for url in asked)


def test_as_many_as_were_asked_for():
    brain = Brain(PHRASES, {"works": [2, 1, 3]}, TEXT.replace("[1]", "[9]").replace("[2]", "[1]").replace("[9]", "[2]"))
    read = s.look(brain, "cite two papers on taking notes by hand", _catalogue([]), today=TODAY)
    assert len(read.works) == 2 and "up to 2" in brain.asked[1][0][-1].content


def test_a_name_that_stands_in_no_summary_does_not_get_through():
    wrong = TEXT.replace("Urry and others (2021)", "Smith and Jones (2019)")
    right = s.look(Brain(PHRASES, {"works": [1, 2]}, wrong, "1. " + TEXT.split("[1]. ")[1]), "which studies show that notes by hand are better?", _catalogue([]), today=TODAY)
    assert "Smith" not in right.text and "Urry and others (2021)" in right.text and any("Smith" in problem for problem in right.corrected)
    evidence = " ".join(work.called for work in right.works)
    assert not s.strangers(TEXT, evidence) and s.strangers("Smith and others (2021) found less.", evidence) and s.strangers("Van der Berg (2014) agreed.", evidence)
    assert not s.strangers("In 2014, Mueller and Oppenheimer (2014) said so. The Lancet (2010) did not.", evidence + " The Lancet")


@pytest.mark.parametrize("replies,rows,why", [
    (("",), ROWS, "wrote no search"), ((PHRASES,), [], "nothing on it"), ((PHRASES, {"works": []}), ROWS, "speaks to the question"), ((PHRASES, {"works": [3]}), ROWS, "speaks to the question"),
])
def test_when_the_catalogue_has_no_answer_the_web_takes_over(replies, rows, why):
    with pytest.raises(s.NoStudies, match=why):
        s.look(Brain(*replies), "which studies show that notes by hand are better?", _catalogue([], rows), today=TODAY)


def test_a_catalogue_that_refuses_is_said_in_the_trace_not_raised():
    def refuses(url):
        raise PermissionError("api.openalex.org asked automated readers to wait")

    with pytest.raises(s.NoStudies, match="asked automated readers to wait"):
        s.look(Brain(PHRASES), "which studies show that notes by hand are better?", refuses, today=TODAY)
