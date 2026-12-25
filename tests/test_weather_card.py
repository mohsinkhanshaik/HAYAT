"""The forecast drawn as a picture in the chat (app/intelligence/weather_card.py)."""
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from app import charts
from app.intelligence import weather_card
from app.intelligence.weather_answer import local_hours, report_lines
from tests.test_everyday_talk_2026_12_21 import MONDAY, _answers, _series


@pytest.mark.parametrize("column, sky", [
    ({"cloud_pct": 5}, "clear"), ({"cloud_pct": 40}, "partly cloudy"), ({"cloud_pct": 90}, "cloudy"), ({"cloud_pct": 90, "rain_mm": .1}, "cloudy"),
    ({"cloud_pct": 90, "rain_mm": .4}, "drizzle"), ({"cloud_pct": 10, "rain_mm": 3}, "rain"), ({"cloud_pct": 90, "rain_mm": 3, "snow": True}, "snow"),
    ({"cloud_pct": 90, "rain_mm": 3, "thunder": True}, "thunder"), ({}, "")])
def test_the_sign_of_the_sky_is_the_forecasts(column, sky):
    assert weather_card.sky_of(column) == sky


def test_hours_stand_as_far_apart_as_the_forecasts_steps():
    rows = local_hours(_series(MONDAY, 9, rain=lambda at: .5 if at.hour in (13, 14) else 0, temperature=lambda at: float(at.hour)), 0.0)
    tomorrow = weather_card.of_hours(rows, datetime(2026, 12, 22, 6), datetime(2026, 12, 23))
    assert [(one["label"], one["at_c"], one["rain_mm"]) for one in tomorrow] == [("06:00", 6, 0), ("09:00", 9, 0), ("12:00", 12, 1.0), ("15:00", 15, 0), ("18:00", 18, 0), ("21:00", 21, 0)]
    friday = weather_card.of_hours(rows, datetime(2026, 12, 25, 6), datetime(2026, 12, 26))                    # six hours apart from the third day on
    assert [one["label"] for one in friday] == ["09:00", "15:00", "21:00"] and [one["night"] for one in tomorrow] == [False, False, False, False, False, False]
    weekend = weather_card.of_hours(rows, datetime(2026, 12, 26, 8), datetime(2026, 12, 28))
    assert {one["under"] for one in weekend} == {"Sat", "Sun"} and len(weekend) <= 8


@pytest.mark.parametrize("when, about, drawn", [
    ("now", "general", True), ("today", "general", True), ("tomorrow", "general", True), ("this week", "general", True), ("this weekend", "rain", True), ("next week", "general", True),
    ("tomorrow", "umbrella", False), ("now", "temperature", False), ("tonight", "general", False), ("friday", "wear", False)])
def test_a_picture_stands_under_a_forecast_and_not_under_a_yes_or_no(when, about, drawn):
    value = _answers(_series(MONDAY, 9)).forecast("Porto", when, about)
    assert bool(value.get("picture")) is drawn, value["answer"]
    if drawn:
        picture = Path(value["picture"])
        assert picture.parent == Path(charts.ROOT) and Image.open(picture).size == (charts.WIDTH * 2, weather_card.HEIGHT * 2)
        assert report_lines(value)[-1] == value["picture"]


def test_the_days_and_their_figures_are_those_of_the_answer(monkeypatch):
    drawn = {}
    monkeypatch.setattr(weather_card, "draw", lambda title, columns, **more: drawn.update(title=title, columns=columns, **more) or Path("x.png"))
    answers = _answers(_series(MONDAY, 9, rain=lambda at: 2.0 if at.day == 23 and at.hour < 6 else 0, temperature=lambda at: at.day + at.hour / 100), "Denver, Colorado, United States", "US")
    value = answers.forecast("Denver", "this week")
    assert drawn["title"] == "Denver, the next 7 days" and drawn["fahrenheit"] and "MET Norway" in drawn["source"]
    assert [one["label"] for one in drawn["columns"]] == ["Today", "Tomorrow", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    assert [(one["low_c"], one["high_c"], one["rain_mm"]) for one in drawn["columns"]] == [(one["low_c"], one["high_c"], one["rain_mm"]) for one in value["days"][:7]]
    assert drawn["columns"][2]["rain_mm"] == 12.0
    answers.forecast("Denver", "tomorrow")
    assert drawn["title"] == "Denver, Tuesday 22 December" and "The hours are those of the place." in drawn["source"]
    answers.forecast("Denver", "today")
    assert drawn["title"] == "Denver, today, Monday 21 December" and drawn["columns"][0]["label"] == "09:00"
    answers.forecast("Denver", "next week")
    assert drawn["title"].startswith("Denver, these ")


def test_without_a_picture_the_words_stand_alone(monkeypatch):
    def fails(*_args, **_more):
        raise OSError("the disk is full")
    monkeypatch.setattr(weather_card, "draw", fails)
    value = _answers(_series(MONDAY, 9)).forecast("Porto", "this week")
    assert "picture" not in value and len(value["answer"]) == 7
    with pytest.raises(charts.NotDrawn):
        monkeypatch.undo()
        weather_card.draw("x", [{"label": "Today", "low_c": 1, "high_c": 2}])


def test_cold_days_and_a_level_line_can_be_drawn():
    days = [{"date": f"2026-12-{day}", "day": "on Monday", "low_c": -20.0, "high_c": -20.0, "rain_mm": 0.0, "cloud_pct": None} for day in (28, 29)]
    assert weather_card.draw("Cold", weather_card.of_days(days), source="x").is_file()
    start = datetime(2026, 12, 28)
    assert weather_card.draw("Level", [{"label": f"{hour}", "at_c": 0.0, "rain_mm": 25.0, "cloud_pct": 80, "snow": hour == 6, "thunder": hour == 9, "night": True} for hour in (3, 6, 9)]).is_file()
    assert weather_card.of_hours([], start, start + timedelta(days=1)) == []
