"""Clock times in several places (app/places_time.py, app/solver_kit.py): seen as such, worked out by a program, and held against the reply."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.exact_working import Worked, disagrees, kind_of, run_program, work_out
from app.models.base import Message
from app.places_time import asks, how, left_out, minutes_in, places_in

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=timezone(timedelta(hours=-8)))
CALL = ("I'm in Berlin and want to talk with Maren in Lisbon and Lena in Singapore on Tuesday, 6 April 2027. I'm at work from 8:00 to 18:00, Maren from 8:00 to 18:00 and Lena from 9:00 to 17:00, "
        "each in their own time. From when to when, in my time, are all three of us at work?")


@pytest.mark.parametrize("said", [
    CALL, "What time is it in Tokyo when it's 3 pm in Berlin?", "The webinar is at 2 pm New York time. What time is that for me in Berlin?", "what time is it in tokyo when it's 3pm in berlin",
    "The flight leaves Berlin at 10:15 and lands in New York at 13:05 local time. How long is the flight?", "I'm in Berlin, Ana is in Lisbon and Raj in Mumbai. We all work from 9 to 5. When can we have a call together?",
    "Can I call my brother in Sydney at 9:00 London time or is it too late there?", "when should i call my mum in india so that it's 8 pm there? i'm in canada",
    "I'm in Atlantis and Ana is in Eldorado, we both work 9 to 5 in our own time. When can we talk?", "What time is it in Eldorado when it's 3 pm in Atlantis?", "If it's 15:00 in Lisbon, what time is it in Eldorado?",
])
def test_a_question_about_several_clocks_is_seen(said):
    assert asks(said, NOW) and kind_of(said) == "zones", said


@pytest.mark.parametrize("said", [
    "What time is it in Tokyo right now?", "I'm in Berlin from 9:00 and in Paris at 15:00. When should I leave?", "Ana and Florence come at 10:00. When should I start cooking for them?",
    "My flight leaves at 9:15 and the drive to the airport takes 40 minutes. When should I leave?", "I'm talking to Jordan at 3 pm. When should I prepare?", "Remind me at 5 pm to call Ana in Lisbon",
    "How long is the flight from Berlin to New York?", "In May I work from 9 to 5, what time do I get home if the ride takes 40 minutes?", "Tell me about life in Lisbon and in Tokyo",
])
def test_everything_else_stays_what_it_was(said):
    assert not asks(said, NOW) and kind_of(said) != "zones", said


def test_one_place_counts_against_the_clock_here():
    clocks = {"here": NOW, "there": NOW.astimezone(timezone.utc)}
    assert asks("The match starts at 20:00 CET. What time is that here?", clocks["here"]) or datetime.now().astimezone().utcoffset() == timedelta(hours=1)      # nothing to convert on a computer in Berlin
    assert not asks("The match in Lisbon starts at 20:00. When should I be there?", clocks["there"])


def test_the_places_come_with_their_zones_and_the_day():
    assert places_in(CALL) == [("Berlin", "Europe/Berlin"), ("Lisbon", "Europe/Lisbon"), ("Singapore", "Asia/Singapore")]
    assert places_in("I'm in São Paulo from Monday, she's in Mumbai") == [("São Paulo", "America/Sao_Paulo"), ("Mumbai", "Asia/Kolkata")]
    said = how(CALL, NOW)
    assert "Lisbon is 'Europe/Lisbon'" in said and "Today is Tuesday, 2026-12-29" in said and "hours_in_common" in said
    assert "Lisbon is 'Europe/Lisbon'" in how("And if Lena can stay until 18:00?", NOW, earlier=CALL)
    assert "for Atlantis write the zone yourself" in how("I'm in Atlantis and she is in Lisbon", NOW)


def test_the_program_gives_the_common_hours_and_the_reply_is_held_against_them():
    """Nine in Singapore was called two in Berlin, and 15:00 to 17:00 the common time: Lena was asleep by then (practice, 29 December 2026)."""
    program = ("```python\nfrom hayat_tools import hours_in_common\nprint('RESULT:', hours_in_common('2027-04-06', ('Europe/Berlin', '8:00', '18:00'), ('Europe/Lisbon', '8:00', '18:00'), "
               "('Asia/Singapore', '9:00', '17:00')))\n```")
    asked = []
    worked = work_out(CALL, "zones", [Message("user", CALL)], lambda convo, _warmth: asked.append(convo[-1].content) or program)
    assert worked.result == "09:00 to 11:00" and "Asia/Singapore: 9:00 to 17:00 there is 03:00 to 11:00 in Europe/Berlin" in worked.printed
    assert "Singapore is 'Asia/Singapore'" in asked[0]
    assert disagrees(worked, "All three of you overlap for 2 hours, from 15:00 to 17:00 your time.")
    for right in ("From 9:00 to 11:00 your time.", "You're all at work from 9 to 11 am in Berlin.", "Between 9 am and 11 am (3 to 5 pm in Singapore)."):
        assert not disagrees(worked, right), right


def test_ready_functions_for_clocks():
    said = run_program("""
from hayat_tools import hours_in_common, time_there, time_between
print(time_there('2026-03-17 15:00', 'Europe/Madrid', 'Asia/Tokyo'), '|', time_there('2026-03-17 8 pm', 'Madrid', 'Tokyo'), '|', time_there('2026-07-01 12:00', 'here', 'here'))
print(time_between('2026-03-17 10:15', 'Europe/Madrid', '2026-03-17 13:05', 'America/New_York'))
print(hours_in_common('2027-04-06', ('Pacific/Auckland', 8, 12), ('America/Los_Angeles', '9:00', '17:00')))
print(hours_in_common('2027-04-06', ('Europe/Berlin', '9:00', '17:00'), ('Pacific/Auckland', '9:00', '17:00')))
print(hours_in_common('2027-04-06', ('Europe/Berlin', '22:00', '6:00'), ('America/New_York', '16:00', '19:30')))
""").splitlines()
    assert said[0] == "23:00 | 04:00 on Wednesday, 18 March | 12:00" and said[1] == "7 hours 50 minutes"
    assert said[2] == "America/Los_Angeles: 9:00 to 17:00 there on Monday is 04:00 to 12:00 in Pacific/Auckland" and said[3] == "08:00 to 12:00"          # their Monday is our Tuesday
    assert said[5] == "no common time" and said[7] == "22:00 to 01:30"
    assert "no time zone 'Atlantis'" in run_program("from hayat_tools import time_there\nprint(time_there('2026-03-17 15:00', 'Atlantis', 'Asia/Tokyo'))")
    assert "is it a day later?" in run_program("from hayat_tools import time_between\nprint(time_between('2026-03-17 22:15', 'Europe/Madrid', '2026-03-17 6:05', 'Asia/Dubai'))")


def test_clock_times_in_a_reply():
    assert minutes_in("from 9:30 to 11 am") >= {570, 660} and minutes_in("noon") == {720} and minutes_in("at 12:15 am") == {15} and minutes_in("15:00") == {900}
    assert minutes_in("3-5 pm") >= {900, 1020} and not minutes_in("it costs 1,200 euros or 15%")
    assert left_out("23:00 on Wednesday", "It's 11 pm there.") is False and left_out("23:00", "It's 10 pm there.") is True and left_out("8 hours 50 minutes", "10 hours") is None
    assert not disagrees(Worked("dates", "", "RESULT: 09:15", "09:15"), "Leave at 9:15 am.") and disagrees(Worked("dates", "", "RESULT: 09:15", "09:15"), "Leave at 10:15.")
