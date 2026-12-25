"""A repeating reminder that ends: "every 30 minutes until 5pm", "every day for the next two weeks" (23 December 2026).

"Until 5pm" used to stay in the reminder's words, and it never stopped.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app import reminders, repeats
from app.reminders import Reminders

NOW = datetime(2026, 12, 23, 14, 10, tzinfo=timezone(timedelta(hours=-8)))     # a Wednesday


@pytest.mark.parametrize("text, first, said, words", [
    ("remind me every 30 minutes to drink water until 5pm", "12-23 14:40", "every 30 minutes until 5:00 PM", "drink water"),
    ("remind me every 30 minutes until 5pm to drink water", "12-23 14:40", "every 30 minutes until 5:00 PM", "drink water"),
    ("remind me every half an hour till 6 to move", "12-23 14:40", "every 30 minutes until 6:00 PM", "move"),
    ("remind me every hour until midnight to save my work", "12-23 15:10", "every hour until midnight", "save my work"),
    ("remind me every hour until the end of the day to save my work", "12-23 15:10", "every hour until the end of today", "save my work"),
    ("remind me every hour until Friday at 5pm to check the queue", "12-23 15:10", "every hour until 5:00 PM on Friday 25 December", "check the queue"),
    ("remind me every hour from 9 to 5 to stretch", "12-23 15:00", "every hour until 5:00 PM", "stretch"),
    ("remind me every hour between 10am and 1pm to stretch", "12-24 10:00", "every hour until 1:00 PM tomorrow", "stretch"),
    ("remind me every 20 minutes for the next 2 hours to stand up", "12-23 14:30", "every 20 minutes until 4:10 PM", "stand up"),
    ("remind me every 10 minutes to breathe, 3 times", "12-23 14:20", "every 10 minutes until 2:40 PM", "breathe"),
    ("remind me every day at 8 until Friday to take the bins out", "12-24 08:00", "every day until Friday 25 December", "take the bins out"),
    ("remind me every day at 8pm to take my antibiotics for 7 days", "12-23 20:00", "every day until Tuesday 29 December", "take my antibiotics"),
    ("remind me every day for the next two weeks at 8pm to take my antibiotics", "12-23 20:00", "every day until Tuesday 5 January 2027", "take my antibiotics"),
    ("remind me every other day until the end of January to water the plants", "12-24 09:00", "every 2 days until Sunday 31 January 2027", "water the plants"),
    ("remind me every week on Friday at 4 to send the report until March", "12-25 16:00", "every Friday until Sunday 28 February 2027", "send the report"),
    ("remind me every morning until Christmas to open the calendar", "12-24 09:00", "every day until Friday 25 December", "open the calendar"),
    ("remind me every weekday at 9 until 15 January to log my hours", "12-24 09:00", "every weekday until Friday 15 January 2027", "log my hours"),
    ("set an alarm for 7 every weekday until 8 January", "12-24 07:00", "every weekday until Friday 8 January 2027", ""),
])
def test_it_ends_when_it_was_told_to(text, first, said, words):
    request = reminders.parse(text, NOW)
    assert (f"{request.at:%m-%d %H:%M}", repeats.say(request.repeat, NOW), request.words) == (first, said, words)


@pytest.mark.parametrize("text, said, words", [
    ("remind me every day at 7pm to study until 9pm", "every day", "study until 9pm"),
    ("remind me every hour to check the oven until it's done", "every hour", "check the oven until it's done"),
    ("remind me every Monday to book the room for 2 hours", "every Monday", "book the room for 2 hours"),
    ("remind me every hour until I say stop to drink", "every hour", "drink"),
    ("remind me every day until further notice to take my vitamins", "every day", "take my vitamins"),
    ("remind me on the last day of every month to pay the rent", "every month", "pay the rent"),
])
def test_an_end_that_belongs_to_the_words_or_is_none(text, said, words):
    request = reminders.parse(text, NOW)
    assert (repeats.say(request.repeat, NOW), request.words) == (said, words) and "until" not in request.repeat


def test_it_asks_when_the_end_has_passed():
    asked = reminders.parse("remind me every 15 minutes until 2pm to rest", NOW)
    assert asked.action == "clarify" and asked.question.startswith("2:00 PM has already passed today.") and asked.words == "rest"
    answered = reminders.parse("until 4pm", NOW, pending={"kind": "reminder", "words": asked.words, "repeat": asked.repeat})
    assert repeats.say(answered.repeat, NOW) == "every 15 minutes until 4:00 PM" and answered.words == "rest"
    late = reminders.parse("remind me every month on the 1st until the end of the year to pay the rent", NOW)
    assert late.action == "clarify" and "after the end you gave" in late.question


@pytest.mark.parametrize("rule", [{"every": "interval", "seconds": 1800, "until": "2026-12-23T17:00:00-08:00"}, {"every": "week", "weekday": 0, "until": "2027-02-28"},
                                  {"every": "month", "day": 1}])
def test_an_end_survives_the_tools_words(rule):
    assert repeats.from_text(repeats.to_text(rule)) == rule and len(repeats.to_text(rule)) <= 90


@pytest.mark.parametrize("text", ["day;until=soon", "day;end=2027-01-01", ";until=2027-01-01"])
def test_an_end_that_is_none_is_refused(text):
    with pytest.raises(ValueError, match="until="):
        repeats.from_text(text)


def _fires(tmp_path, text, step, hours):
    """What a reminder says from the moment it is asked for, looked at every ``step``."""
    clock, said = [NOW], []
    store = Reminders(tmp_path / "reminders.db", deliver=lambda _row, words: said.append((f"{clock[0]:%d %H:%M}", words)), clock=lambda: clock[0].astimezone(timezone.utc), chime=lambda: None,
                      wait_in_background=False)
    request = reminders.parse(text, NOW)
    store.add("reminder", request.at, words=request.words, repeat=request.repeat)
    while clock[0] < NOW + timedelta(hours=hours):
        clock[0] += step
        store.fire_due()
    return said, store.pending()


def test_the_last_one_says_so_and_none_comes_after_it(tmp_path):
    said, waiting = _fires(tmp_path, "remind me every 30 minutes until 4pm to drink water", timedelta(minutes=5), 6)
    assert [at for at, _words in said] == ["23 14:40", "23 15:10", "23 15:40"] and waiting == []
    assert [words.endswith("This was the last one.") for _at, words in said] == [False, False, True]


def test_a_daily_one_comes_on_its_last_day(tmp_path):
    said, waiting = _fires(tmp_path, "remind me every day at 3pm for 3 days to stretch", timedelta(minutes=30), 24 * 5)
    assert [at[:2] for at, _words in said] == ["23", "24", "25"] and waiting == []
