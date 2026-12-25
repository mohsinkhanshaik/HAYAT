"""The small rules behind right and quick answers to questions of fact (22 December 2026).

Each one was found in a live answer: a height taken from a terrain model's cell, "Kodeš" and "Kodes" read as two people, "this year"
answered about the subject before it, an advertisement read as a source."""
from __future__ import annotations

from datetime import date

import pytest

from app.answers import required_topics, tight_bold
from app.intelligence.explore import explore_request
from app.intelligence.live import wikidata_summit
from app.intelligence.terrain import Terrain
from app.intent.live_web import needs_live_web
from app.pointing_words import without_false_pointers
from app.research import explain
from app.research.freshness import dated_query
from app.research.quick_fact import lines_about, single_fact
from app.research.search import DuckDuckGoHtmlSearch
from app.research.senses import in_a_name
from app.research.sentences import split_sentences
from app.research.text import folded, tokens
from app.topics import leans_on_topic, names_one_thing
from tests.test_search_resilience import _reply
from tests.test_wave3_layers import FakeExplore, heights_document

TODAY = date(2026, 12, 22)


# ------------------------------------------------------------------------------------------------------ how a reply looks


@pytest.mark.parametrize(("said", "shown"), [
    ("The highest is ** Triglav **.", "The highest is **Triglav**."),
    ("** Triglav ** is higher than ** Snežka **.", "**Triglav** is higher than **Snežka**."),
    ("**Fine** as it is, 2 ** 3 = 8.", "**Fine** as it is, 2 ** 3 = 8."),
    ("Write `a ** b ** c` here.", "Write `a ** b ** c` here."),
    ("```\nx = 2 ** y ** 3\n```", "```\nx = 2 ** y ** 3\n```"),
])
def test_loose_bold_marks_are_tightened_and_code_is_not(said, shown):
    assert tight_bold(said) == shown


def test_the_half_that_says_who_is_meant_is_not_a_second_subject():
    assert required_topics("Tell me about Jan Kodeš, the tennis player.") == []
    assert required_topics("Tell me about Paris, the city, and about the weather there") == ["Paris", "about the weather there"]


# ---------------------------------------------------------------------------------------------- what a question is asking for


@pytest.mark.parametrize("question", [
    "who scored the winning goal in the 1978 FA Cup final?", "who beat Brazil in the 2014 semi-final?", "which team won the FA Cup in 1966?",
    "which country won Eurovision 1974?", "what film won best picture in 1950?",
])
def test_results_are_looked_up_not_remembered(question):
    assert needs_live_web(question).reason == "volatile_subject"


@pytest.mark.parametrize("question", [
    "When and where is the next world expo?", "Where will the next world expo be held?", "when is the next general election in the UK?", "What's the next Marvel film?",
    "who is next in line to the British throne?", "Where was the last world expo?", "which city hosted the last olympics?", "when did England last win the World Cup?",
    "when was the last time Arsenal won the league?", "What is the speed limit on motorways in France?", "What's the drink driving limit in Scotland?",
    "What is the legal drinking age in Japan?", "What is the longest tunnel in the world?", "What is the tallest building in the world?",
    "who is the richest person in the world?", "what's the most expensive car ever made?", "Which city is the most populous city in Africa?",
])
def test_what_comes_next_and_what_the_law_allows_is_looked_up(question):
    """The next expo was given as the one of 2025, and France's motorways the limit they have in rain (22 December 2026)."""
    assert needs_live_web(question) and single_fact(question)


@pytest.mark.parametrize("question", [
    "who wrote Middlemarch?", "who was the last tsar of Russia?", "What was the last battle of the American Civil War?", "when did the last dodo die?",
    "what is the next largest planet after Jupiter?", "what's the next prime after 13?", "what should I do next?", "where is the next stop?",
    "What happens next in the story?", "what is the speed of light?", "when did you last eat?", "when and where was Mozart born?",
    "What is the highest mountain in the world?", "what is the longest river in Africa?", "What is the largest planet?", "what was the longest bridge of the Roman world?",
])
def test_what_does_not_change_is_not_looked_up(question):
    assert needs_live_web(question) is None


def test_best_in_a_prize_is_a_fact_and_best_of_all_is_a_judgement():
    assert single_fact("Who won the Oscar for best actress at the 10th Academy Awards?", "") and single_fact("Who beat Brazil in the 2014 World Cup semi-final?", "")
    assert not single_fact("Who is the best actress of all time?", "") and not single_fact("What is the best phone?", "")


@pytest.mark.parametrize("text", ["who won Wimbledon this year?", "who won the Formula One championship in 1959?", "what does one bitcoin cost?"])
def test_words_that_only_look_like_pointers_are_left_out(text):
    left = without_false_pointers(text).split()
    assert "this" not in left and not {"One", "one"} & set(left) and leans_on_topic(text) == ""


@pytest.mark.parametrize("text", ["is this right?", "which one is better?", "does this one work"])
def test_real_pointers_stay(text):
    assert without_false_pointers(text) == text


@pytest.mark.parametrize(("question", "subject"), [
    ("what is the latest iPhone?", "iphone"), ("who is Beyoncé?", "beyoncé"), ("how old is the current Pope?", "pope"), ("when is Easter 2027?", "easter"),
    ("what's the current price?", ""), ("whats wrong?", ""), ("who won last year?", ""), ("what's missing?", ""),
])
def test_a_question_that_names_one_whole_thing_stands_on_its_own(question, subject):
    assert names_one_thing(question) == subject
    if subject:
        assert leans_on_topic(question) == ""


@pytest.mark.parametrize(("question", "word", "named"), [
    ("What is the Bank of England base rate?", "bank", True), ("How old is Taylor Swift?", "swift", True), ("Is the Apple Watch waterproof?", "watch", True),
    ("How do I open a bank account?", "bank", False), ("which bank of the river", "bank", False), ("Should I watch it?", "watch", False),
])
def test_a_word_inside_a_name_has_one_meaning(question, word, named):
    assert in_a_name(question, word) is named


@pytest.mark.parametrize(("query", "dated"), [
    ("who won the election last year", "who won the election 2025"), ("who won Wimbledon this year", "who won Wimbledon 2026"),
    ("what happened last month", "what happened November 2026"), ("price next year", "price 2027"), ("weather last night", "weather December 21, 2026"),
    ("the last season of Strictly", None), ("population of Leeds", None),
])
def test_a_search_names_the_real_date(query, dated):
    assert dated_query(query, TODAY) == dated


# --------------------------------------------------------------------------------------------------------- reading the pages


def test_a_name_is_the_same_with_and_without_its_accents():
    assert folded("Kodeš") == folded("Kodes") and folded("Łódź") == "lodz" and folded("Sighișoara") == "sighisoara"
    assert tokens("Jan Kodeš in Łódź") == ["jan", "kodes", "lodz"]


def _faults(said: str, evidence: str, question: str = "Who won Wimbledon in 1973?") -> list[str]:
    return [problem for _, problem in explain._faults(said, question, [explain.Statement(evidence, (1,))], 1)]


def test_an_answer_may_write_a_name_with_the_accents_its_page_left_out():
    assert _faults("Jan Kodeš won Wimbledon in 1973 [1].", "Jan Kodes won the Wimbledon men's singles title in 1973.") == []
    assert _faults("Alex Metreveli won Wimbledon in 1973 [1].", "Jan Kodes won the Wimbledon men's singles title in 1973.")


def test_the_row_of_the_year_asked_about_is_among_the_lines():
    table = "\n".join(["Winners by year", "Year | Winner | Country", *(f"{year} | Rider {year} | France" for year in range(1960, 1980)), "1980 | Joop Zoetemelk | Netherlands"])
    lines, holds, _ = lines_about(table, "Tour de France winners", "Who won the Tour de France in 1980?", TODAY)
    assert "1980 | Joop Zoetemelk | Netherlands" in lines and holds


def test_et_al_does_not_end_a_sentence():
    assert split_sentences("Ji et al. (2023) surveyed it. Hartwell et al. found more. Done.") == ["Ji et al. (2023) surveyed it.", "Hartwell et al. found more.", "Done."]


def test_paid_places_are_not_search_results(monkeypatch):
    page = ('<div id="links"><div class="result result--ad"><a class="result__a" href="https://shop.example/buy">Buy now</a></div>'
            '<div class="result"><a class="result__a" href="https://duckduckgo.com/y.js?ad_domain=shop.example">Cheap tickets</a></div>'
            '<div class="result"><a class="result__a" href="https://news.example/story">The story</a><a class="result__snippet">What happened.</a></div></div>')
    monkeypatch.setattr("app.research.search._search_get", lambda *args, **options: _reply(page.encode()))
    assert [hit.url for hit in DuckDuckGoHtmlSearch().search("the story")] == ["https://news.example/story"]


# ------------------------------------------------------------------------------------------------------- how high a mountain is


@pytest.mark.parametrize(("question", "place"), [
    ("How high is Mount Rainier in metres?", "Mount Rainier"), ("How high above sea level is Denver in feet?", "Denver"),
    ("What is the elevation of Kathmandu in feet?", "Kathmandu"),
])
def test_the_unit_asked_for_is_not_part_of_the_place(question, place):
    assert explore_request(question) == {"tool": "place_elevation", "arguments": {"place": place}}


def _item(label: str, description: str, spot: tuple[float, float] | None, height: str | None, articles: int, unit: str = "Q11573") -> dict:
    claims = {}
    if spot:
        claims["P625"] = [{"rank": "normal", "mainsnak": {"datavalue": {"value": {"latitude": spot[0], "longitude": spot[1]}}}}]
    if height:
        claims["P2044"] = [{"rank": "deprecated", "mainsnak": {"datavalue": {"value": {"amount": "+1", "unit": "http://www.wikidata.org/entity/Q11573"}}}},
                           {"rank": "normal", "mainsnak": {"datavalue": {"value": {"amount": height, "unit": f"http://www.wikidata.org/entity/{unit}"}}}}]
    return {"labels": {"en": {"value": label}}, "descriptions": {"en": {"value": description}}, "claims": claims, "sitelinks": {f"wiki{n}": {} for n in range(articles)}}


def _wikidata(items: dict[str, dict]):
    def get_json(url: str):
        return {"search": [{"id": key} for key in items]} if "wbsearchentities" in url else {"entities": items}
    return get_json


def test_the_mountain_of_that_name_with_the_most_articles_is_meant():
    items = {"Q1": _item("Pikes Peak", "hill in Vermont", (44.0, -73.0), "+400", 1), "Q2": _item("Pikes Peak", "mountain in Colorado", (38.84, -105.04), "+14115", 40, "Q3710"),
             "Q3": _item("Pikes Peak", "town in Indiana", (39.0, -86.0), "+250", 90)}
    found = wikidata_summit(_wikidata(items), "Pikes Peak")
    assert found["height_m"] == pytest.approx(4302.3, abs=.2) and found["description"] == "mountain in Colorado" and "Q2" in found["source"]
    assert wikidata_summit(_wikidata(items), "Pikes Peak", near=(44.0, -73.0))["height_m"] == 400          # the one that place names
    assert wikidata_summit(_wikidata({"Q9": _item("Monte Carlo", "quarter of Monaco", (43.7, 7.4), "+30", 90)}), "Monte Carlo") is None
    assert wikidata_summit(_wikidata({}), "Nowhere Peak") is None


def test_a_mountain_is_given_its_surveyed_height_and_a_town_the_ground_s():
    asked: list[tuple] = []

    def summits(name, near):
        asked.append((name, near))
        return {"name": "Mount Rainier", "height_m": 4389.0, "latitude": 46.85, "longitude": -121.76, "source": "Wikidata Q194057 (CC0)", "description": "volcano"}

    terrain = Terrain(FakeExplore(heights_document([4371.0])))
    terrain.summits = summits
    peak = terrain.elevation("Mount Rainier")
    assert peak["surveyed_m"] == 4389.0 and peak["surveyed_ft"] == 14400 and peak["elevation_m"] == 4371.0 and "Wikidata" in peak["source"]
    terrain = Terrain(FakeExplore(heights_document([1609.4])))
    terrain.summits = summits
    assert "surveyed_m" not in terrain.elevation("Denver") and asked == [("Mount Rainier", None)]


def test_without_a_surveyed_height_the_terrain_model_answers():
    def gone(name, near):
        raise OSError("no connection")

    terrain = Terrain(FakeExplore(heights_document([1609.4])))
    terrain.summits = gone
    assert terrain._peak("Mount Rainier") is None
