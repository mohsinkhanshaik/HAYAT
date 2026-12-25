"""Everyday talk that was sent to the wrong place: short follow-ups, "still" questions, price levels and the weather.

Found by timing twelve ordinary messages (2026-12-21): two of them went to a 20-second web search for a word in their
topic's title, "is bitcoin still above 100k?" was answered from memory, and "and in Germany?" was read as
"Google still sell the Germany tablet?".
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from app import markets
from app.followup_question import is_place, kind_of, swapped
from app.intelligence.weather_answer import WeatherAnswers, between, dates_for, local_hours, report_lines
from app.intelligence.world_requests import world_request
from app.intent.live_web import asks_if_still_so, needs_live_web
from app.intent.models import IntentKind
from app.topics import ConversationTopics, leans_on_topic


# ----------------------------------------------------------------------------------- follow-ups that change one part
@pytest.mark.parametrize("question, message, reading", [
    ("how much can a translator earn?", "and in Germany?", "how much can a translator earn in Germany?"),
    ("how much can a translator earn in Germany?", "what about Tokyo?", "how much can a translator earn in Tokyo?"),
    ("does Google still sell the Pixel tablet?", "and in Germany?", "does Google still sell the Pixel tablet in Germany?"),
    ("what's the weather in Porto right now?", "and in Lisbon?", "what's the weather in Lisbon right now?"),
    ("what's the weather in Porto right now?", "and tomorrow?", "what's the weather in Porto tomorrow?"),
    ("what's the weather in porto right now?", "and braga?", "what's the weather in braga right now?"),
    ("what is the bitcoin price right now?", "and ethereum?", "what is the ethereum price right now?"),
    ("What is the GDP growth forecast for India in 2026?", "and for 2028?", "What is the GDP growth forecast for India in 2028?"),
    ("what's the capital of Australia?", "and New Zealand?", "what's the capital of New Zealand?"),
    ("what's the population of the Netherlands?", "and Spain?", "what's the population of Spain?"),
    ("who is the president of France?", "and the UK?", "who is the president of the UK?"),
    ("is the library open on Saturday?", "and on Sunday?", "is the library open on Sunday?"),
    ("is the library open on Saturday?", "what about tomorrow?", "is the library open tomorrow?"),
    ("how long does a dog live?", "and a cat?", "how long does a cat live?"),
    ("what's the average height of men?", "and women?", "what's the average height of women?"),
    ("what is 15% of 80?", "and 120?", "what is 15% of 120?"),
    ("how many minutes are in 3 hours?", "and 5?", "how many minutes are in 5 hours?"),
    ("how do I make chai?", "and for two people?", "how do I make chai for two people?"),
    ("how do I make chai?", "with milk?", "how do I make chai with milk?"),
    ("is the iPhone 17 waterproof?", "and the Pixel 10?", "is the Pixel 10 waterproof?"),
    ("how do you say good morning in Japanese?", "and in Korean?", "how do you say good morning in Korean?"),
])
def test_a_follow_up_becomes_the_last_question_with_one_part_changed(question, message, reading):
    assert swapped(question, message) == reading


@pytest.mark.parametrize("question, message", [
    ("is the Pixel 10 good?", "what about the battery?"),           # a part of it, not another phone
    ("how is life in Germany?", "what about jobs?"),                # work is no country
    ("what's the difference between a stock and a bond?", "and which one would you put a holiday fund in?"),
    ("how does a heat pump work?", "and why?"),
    ("how does a heat pump work?", "and is it loud?"),
    ("how does a heat pump work?", "what about it?"),
    ("how does a heat pump work?", "and in short?"),
    ("how does a heat pump work?", "thanks"),
    ("", "and in Germany?"),
])
def test_anything_else_is_left_to_the_brain(question, message):
    assert swapped(question, message) == ""


def test_parts_are_told_apart_by_kind():
    assert [kind_of(word) for word in ("tomorrow", "2028", "Germany", "ethereum", "Imani", "women", "15%")] == [
        "time", "time", "place", "market", "name", "", "number"]
    assert is_place("tokyo") and is_place("the Netherlands") and not is_place("jobs")


def _talk(tmp_path, messages):
    topics = ConversationTopics(tmp_path / "topics.db")
    decision = None
    for message in messages:
        decision = topics.decide("s", message)
        topics.observe(decision, "ok") if hasattr(topics, "observe") else None
    return decision


def test_each_follow_up_builds_on_the_question_before_it(tmp_path):
    decision = _talk(tmp_path, ["how much can a translator earn?", "and in Germany?", "what about Tokyo?"])
    assert decision.swapped and decision.anchored == "how much can a translator earn in Tokyo?"
    assert decision.question == "how much can a translator earn in Germany?"


def test_a_bare_part_leans_on_the_topic_but_a_way_of_speaking_does_not():
    assert leans_on_topic("in Germany?") and leans_on_topic("with oat milk?")
    assert not leans_on_topic("in short?") and not leans_on_topic("for real?")


# ----------------------------------------------------------------------------------------- what needs a look
@pytest.mark.parametrize("text", [
    "is Tim Cook still the CEO of Apple?", "is Queen Elizabeth still alive?", "does Google still sell the Pixel tablet?",
    "is blockbuster still in business?", "does windows 10 still get updates?", "is there still a war in Ukraine?",
    "is the UK still part of the EU?", "is TikTok still banned in India?",
])
def test_whether_something_public_is_still_so_is_looked_up(text):
    assert asks_if_still_so(text) and needs_live_web(text).reason == "still_so"


@pytest.mark.parametrize("text", [
    "is it still worth it when it is minus 10 outside?", "is my grandmother still coming on Friday?", "is Priya still married?",
    "are you still there?", "is coffee still good after 3 days?", "do people still use fax machines?", "is the gym still open?",
    "is the meeting still on for Tuesday?", "are we still friends?", "is your memory still empty?",
])
def test_what_only_the_owner_or_the_brain_can_say_is_not_searched(text):
    assert not asks_if_still_so(text) and needs_live_web(text) is None


def test_current_rates_are_looked_up_but_not_the_owners_own():
    assert needs_live_web("what are the current savings account rates?").reason == "current_office_or_metric"
    assert needs_live_web("what is current yield?") is None


def test_worth_it_is_a_market_question_only_about_work():
    from app.intent.router import IntentRouter

    router = IntentRouter()
    assert router.route("is it still worth it when it is minus 10 outside?").intent is not IntentKind.RESEARCH
    assert router.route("is selling planners on etsy worth it?").intent is IntentKind.RESEARCH


# ------------------------------------------------------------------------------------------------ price levels
@pytest.mark.parametrize("text, symbol, level, side", [
    ("is bitcoin still above 100k?", "BTC", 100000, "above"),
    ("is bitcoin above $95,000", "BTC", 95000, "above"),
    ("did ethereum drop below 2000 dollars?", "ETH", 2000, "below"),
    ("has bitcoin gone over 1 million yet?", "BTC", 1000000, "above"),
])
def test_a_price_level_is_checked_against_the_live_price(text, symbol, level, side):
    found = markets.market_request(text)
    assert found["tool"] == "market_quote"
    assert (found["arguments"]["symbol"], found["arguments"]["level"], found["arguments"]["side"]) == (symbol, level, side)


def test_a_share_is_read_as_one_and_it_is_no_ticker():
    assert markets.market_request("is Apple stock still above 200 dollars?")["arguments"]["asset"] == "stock"
    assert markets.market_request("is it over 100 degrees?") is None


def test_the_level_is_answered_first():
    row = {"price": 45535.2, "quote": "USD", "asked_level": {"level": 100000.0, "side": "above", "holds": False}}
    assert markets.level_line(row, "Bitcoin") == "No: Bitcoin is below $100,000.00, at $45,535.20 (54.5% under it)."
    row["asked_level"] = {"level": 40000.0, "side": "above", "holds": True}
    assert markets.level_line(row, "Bitcoin").startswith("Yes: Bitcoin is above $40,000.00")
    assert markets.level_line({"price": 1.0}, "X") == ""


# ------------------------------------------------------------------------------------------------- the weather
@pytest.mark.parametrize("text, place, when, about", [
    ("is it still raining in Porto?", "Porto", "now", "rain"),
    ("will it rain in Porto tomorrow?", "Porto", "tomorrow", "rain"),
    ("will it snow in Oslo on Friday?", "Oslo", "friday", "snow"),
    ("do I need an umbrella today?", "me", "today", "umbrella"),
    ("should I wear a coat tonight?", "me", "tonight", "coat"),
    ("what should I wear tomorrow in Denver?", "Denver", "tomorrow", "wear"),
    ("how cold is it in Windhoek", "Windhoek", "now", "temperature"),
    ("how hot is it?", "here", "now", "temperature"),
    ("what's the weather like next week in Rome?", "Rome", "next week", "general"),
    ("is it going to be sunny on saturday in Lisbon?", "Lisbon", "saturday", "sun"),
])
def test_a_weather_question_says_where_when_and_what(text, place, when, about):
    assert world_request(text) == {"tool": "weather_forecast", "arguments": {"place": place, "when": when, "about": about}}


@pytest.mark.parametrize("text", ["is it warm in summer in Rome", "what should I wear to a wedding?", "is it hot in my car"])
def test_climate_and_clothes_are_not_the_forecast(text):
    assert world_request(text) is None


def _series(start: datetime, days: int, rain=lambda at: 0.0, temperature=lambda at: 10.0, cloud=lambda at: 10.0, symbol=lambda at: "fair_day"):
    """MET Norway's shape: hourly steps for two days, then every six hours."""
    series, at = [], start
    while at < start + timedelta(days=days):
        hourly = at < start + timedelta(days=2)
        period = {"details": {"precipitation_amount": rain(at)}, "summary": {"symbol_code": symbol(at)}}
        series.append({"time": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "data": {
            "instant": {"details": {"air_temperature": temperature(at), "wind_speed": 3.0, "cloud_area_fraction": cloud(at)}},
            ("next_1_hours" if hourly else "next_6_hours"): period}})
        at += timedelta(hours=1 if hourly else 6)
    return series


def _answers(series, name="Porto, Porto District, Portugal", country="PT", longitude=0.0):
    from app.intelligence.live import daily_outlook

    class Live:
        def weather(self, lat, lon, hours=False):
            now = series[0]["data"]
            details = now["instant"]["details"]
            return {"hours": local_hours(series, lon), "temperature_c": details["air_temperature"], "wind_speed_ms": 3.0,
                    "cloud_pct": details["cloud_area_fraction"],
                    "precipitation_next_hour_mm": now["next_1_hours"]["details"]["precipitation_amount"],
                    "summary": now["next_1_hours"]["summary"]["symbol_code"], "outlook": daily_outlook(series, lon), "source": "MET Norway"}

    where = {"name": name, "latitude": 41.0, "longitude": longitude, "country_code": country}
    return WeatherAnswers(lambda place: where, Live())


MONDAY = datetime(2026, 12, 21, 9)


def test_the_question_is_answered_in_the_first_line():
    tuesday = date(2026, 12, 22)
    answers = _answers(_series(MONDAY, 9, rain=lambda at: 0.5 if at.date() == tuesday and at.hour in range(10, 16) else 0.0))
    today, tomorrow = answers.forecast("Porto", "today", "umbrella"), answers.forecast("Porto", "tomorrow", "umbrella")
    assert today["answer"] == ["No umbrella needed: no rain is forecast for Porto today."]
    assert tomorrow["answer"][0].startswith("Yes, take one: about 3 mm of rain over 6 hours is forecast for Porto tomorrow")
    assert answers.forecast("Porto", "tomorrow", "rain")["answer"][0].startswith("Yes: about 3 mm of rain over 6 hours")
    assert answers.forecast("Porto", "now", "rain")["answer"] == [
        "No: no rain is forecast for Porto this hour. None is forecast for the rest of today either."]


def test_a_weekend_and_a_named_day_are_reached_and_a_later_one_is_said_to_be_too_far():
    answers = _answers(_series(MONDAY, 9))
    weekend = answers.forecast("Porto", "this weekend")
    assert [line.split(":")[0] for line in weekend["answer"]] == ["Porto on Saturday", "Porto on Sunday"]
    assert "Porto on Friday" in answers.forecast("Porto", "friday")["answer"][0]
    later = answers.forecast("Porto", "next week")
    assert "it says nothing about later days" in later["note"] and later["answer"]


def test_snow_and_cold_are_named_and_a_us_place_is_given_in_fahrenheit():
    answers = _answers(_series(MONDAY, 3, rain=lambda at: 0.4, temperature=lambda at: -4.0, symbol=lambda at: "lightsnow"),
                       "Denver, Colorado, United States", "US")
    snow = answers.forecast("Denver", "tomorrow", "snow")["answer"][0]
    assert snow.startswith("Yes: about 9.6 mm of snow or sleet over 24 hours")
    wear = answers.forecast("Denver", "tomorrow", "wear")["answer"][0]
    assert wear.startswith("A warm coat: Denver is 25°F (−4°C) tomorrow.") and "against the snow or sleet" in wear


def test_the_place_is_named_once_and_a_forecast_is_called_one():
    value = _answers(_series(MONDAY, 5), "Tokyo, Tokyo, Japan", "JP").forecast("Tokyo", "now")
    lines = report_lines(value)
    assert lines[-2] == "For Tokyo, Japan." and lines[-1].endswith(".png") and sum(line.startswith("Today") for line in lines) == 1
    assert "not a measurement" in value["basis"]


def test_dates_are_counted_from_the_places_own_day():
    monday = date(2026, 12, 21)
    assert dates_for("this weekend", monday) == [date(2026, 12, 26), date(2026, 12, 27)]
    assert dates_for("this weekend", date(2026, 12, 27)) == [date(2026, 12, 27)]
    assert dates_for("next week", monday)[0] == date(2026, 12, 28)
    assert dates_for("monday", monday) == [monday] and dates_for("next monday", monday) == [date(2026, 12, 28)]
    assert dates_for("now", monday) == []


def test_a_stretch_the_forecast_does_not_reach_is_none():
    rows = local_hours(_series(MONDAY, 2), 0.0)
    assert between(rows, datetime(2027, 1, 5), datetime(2027, 1, 6)) is None


# ------------------------------------------------------------------------------ where a follow-up goes (the assistant)
class _Router:
    """The real router, with a record of what it was asked."""

    def __init__(self):
        from app.intent.router import IntentRouter

        self.real, self.asked = IntentRouter(), []

    def route(self, text, session=None):
        self.asked.append(text)
        return self.real.route(text, session)


def _reader(tmp_path, messages):
    from app.assistant import AssistantService
    from app.session import SessionState

    coordinator = object.__new__(AssistantService)
    router = _Router()
    coordinator.runtime = SimpleNamespace(intent_router=router, session=SessionState(session_id="s"))
    decision = _talk(tmp_path, messages)
    own = router.route(messages[-1], coordinator.runtime.session)
    return own, coordinator._read_in_topic(own, decision), decision


@pytest.mark.parametrize("messages", [
    ["what's the difference between a stock and a bond?", "and which one would you put a holiday fund in?"],
    ["what's the difference between a stock and a bond?", "will it rain in Porto tomorrow?"],
])
def test_a_word_of_the_topics_title_does_not_send_a_message_to_the_web(tmp_path, messages):
    _own, read, _decision = _reader(tmp_path, messages)
    assert read is None


def test_the_same_question_about_another_place_is_looked_up_again(tmp_path):
    _own, read, decision = _reader(tmp_path, ["how much can a translator earn?", "and in Germany?"])
    assert read.intent is IntentKind.RESEARCH and read.entities["query"] == "how much can a translator earn in Germany"
    assert read.classification_source == "topic_follow_up" and decision.swapped


@pytest.mark.parametrize("messages, modality", [
    (["what's the weather in Porto right now?", "and in Lisbon?"], "public_intelligence"),
    (["what is the bitcoin price right now?", "and ethereum?"], "markets"),
])
def test_a_look_up_tool_is_asked_again_for_the_changed_part(tmp_path, messages, modality):
    _own, read, _decision = _reader(tmp_path, messages)
    assert read.intent is IntentKind.ACTION and read.entities["modality"] == modality


@pytest.mark.parametrize("question, message, reading", [
    ("what's a good way to learn Rust in a month?", "and for python?", "what's a good way to learn python in a month?"),
    ("how do I read a file in Python?", "what about C#?", "how do I read a file in C#?"),
    ("is Python faster than Java?", "and rust?", "is Python faster than rust?"),
    ("how do I remove rust from a bike chain?", "and for python?", "how do I remove rust from a bike chain for python?"),
    ("How much can a translator earn?", "and for a nurse?", "How much can a nurse earn?"),
    ("what's the best laptop?", "for a student?", "what's the best laptop for a student?"),
])
def test_a_programming_language_or_a_person_takes_the_place_of_the_other(question, message, reading):
    from app.followup_question import swapped

    assert swapped(question, message) == reading
