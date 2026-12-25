"""What is said about a reminder that is already set, and hours as people say them (app/reminder_changes.py, app/said_hour.py).

Live on 23 December 2026: "at 9 in the morning", right after a monthly reminder had been set for nine, made the brain invent a daily "Good morning!";
"cancel the water reminder" cancelled two; "remind me tomorrow at 7 in the evening to call Ana" was set for seven in the morning; a reminder the brain had
set was read out as "ID: reminder-6ce0e548 Kind: reminder".
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.reminder_changes import changed, chosen, dropped, moved
from app.reminders import fits, parse, parse_duration, say_repeat, say_time
from app.said_hour import plain_hours
from app.tools.reminders import cancelled_text, report, shown, which_text
from tests.test_reminders import chat as chat

ZONE = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 23, 14, 10, tzinfo=ZONE)                       # a Wednesday, ten past two


def _row(kind="reminder", at=(2026, 12, 25, 17, 0), words="", label="", repeat=None, id="r1", seconds=None):
    return shown({"id": id, "kind": kind, "label": label, "words": words, "due_at": datetime(*at, tzinfo=ZONE).isoformat(), "repeat": repeat, "seconds": seconds}, NOW)


# ------------------------------------------------------------------------------------------------ an hour in words


@pytest.mark.parametrize(("said", "written"), [
    ("at 7 in the evening", "at 7 pm"), ("at 9 in the morning and 9 in the evening", "at 9 am and 9 pm"), ("at 11 at night", "at 11 pm"), ("at 12 at night", "at midnight"),
    ("at 1 in the night", "at 1 am"), ("at half past seven in the evening", "at 7:30 pm"), ("half past 7", "7:30"), ("at a quarter to eight", "at 7:45"),
    ("at quarter to one", "at 12:45"), ("at quarter to 12 at night", "at 11:45 pm"), ("at quarter past 12 at night", "at 12:15 am"), ("at ten past nine", "at 9:10"),
    ("at 5 to 7", "at 6:55"), ("at half seven", "at 7:30"), ("at 7 o'clock", "at 7"), ("at seven o'clock in the evening", "at 7 pm"), ("at seven", "at 7"),
    ("at six thirty", "at 6:30"), ("at 7 30", "at 7:30"), ("at 7:30 in the evening", "at 7:30 pm"), ("at 19:00 in the evening", "at 19:00"), ("at 7 pm in the evening", "at 7 pm"),
    ("until half past eleven at night", "until 11:30 pm"), ("between 9 in the morning and 5 in the afternoon", "between 9 am and 5 pm"), ("by five to call Ana", "by 5 to call Ana"),
])
def test_hours_are_written_as_a_clock_shows_them(said, written):
    assert plain_hours(said) == written


@pytest.mark.parametrize("said", [
    "at one of the shops", "at two different places", "take 2 in the morning and 1 at night", "take 1 at noon and 2 in the evening", "one by one", "at 7 30 minutes", "from 5 to 7",
    "for ten to twelve people", "in half an hour", "in ten minutes to call Ana", "buy 5 to 10 apples", "score is 3 to 2", "the half marathon", "about 7 people", "at 2 in the evening",
])
def test_what_is_no_hour_stays_as_it_was(said):
    assert plain_hours(said) == said


@pytest.mark.parametrize(("said", "when", "words"), [
    ("remind me tomorrow at 7 in the evening to call Ana", (24, 19, 0), "call Ana"), ("remind me to call Ana tomorrow at 7 in the evening", (24, 19, 0), "call Ana"),
    ("remind me at 7 in the evening tomorrow to call Ana", (24, 19, 0), "call Ana"), ("remind me on Friday at 9 in the morning to call Ana", (25, 9, 0), "call Ana"),
    ("remind me tomorrow at 11 at night to lock up", (24, 23, 0), "lock up"), ("remind me tomorrow at 12 at night to lock up", (25, 0, 0), "lock up"),
    ("remind me tomorrow at half past seven to call Ana", (24, 7, 30), "call Ana"), ("remind me at quarter to eight to leave", (23, 19, 45), "leave"),
    ("remind me in a couple of hours to call Ana", (23, 16, 10), "call Ana"), ("remind me in three quarters of an hour to leave", (23, 14, 55), "leave"),
    ("remind me tomorrow at 10 to call Ana in the evening", (24, 10, 0), "call Ana in the evening"),
])
def test_a_reminder_comes_at_the_part_of_the_day_that_was_said(said, when, words):
    asked = parse(said, NOW)
    assert (asked.at.day, asked.at.hour, asked.at.minute) == when and asked.words == words


def test_two_hours_with_their_part_of_the_day_are_two_reminders():
    asked = parse("remind me every day at 9 in the morning and 9 in the evening to take my pills", NOW)
    assert [moment.hour for moment in (asked.at, *asked.more)] == [21, 9] and asked.words == "take my pills" and asked.repeat == {"every": "day"}
    assert parse_duration("a quarter of an hour") == 900 and parse_duration("a couple of hours") == 7200


@pytest.mark.parametrize(("said", "label"), [("set a 10 minute timer for tea", "tea"), ("set a timer for 7 minutes for the eggs", "eggs"), ("timer for 5 minutes please", ""),
                                             ("set a timer for ten minutes", "")])
def test_a_timer_keeps_what_it_is_for(said, label):
    assert parse(said, NOW).label == label


# --------------------------------------------------------------------------------------------- another time for it


@pytest.mark.parametrize(("said", "told"), [
    ("at 9 in the morning", "9:00 AM on Friday 25 December"), ("make it 10", "10:00 PM on Friday 25 December"), ("actually at 6", "6:00 PM on Friday 25 December"),
    ("no, Saturday", "5:00 PM on Saturday 26 December"), ("change it to Monday at 8", "8:00 PM on Monday 28 December"), ("in an hour", "3:10 PM"), ("make it 3 hours", "5:10 PM"),
    ("on the 5th", "5:00 PM on Tuesday 5 January 2027"), ("7am instead please", "7:00 AM on Friday 25 December"), ("10", "10:00 PM on Friday 25 December"),
    ("push it back an hour", "6:00 PM on Friday 25 December"), ("30 minutes earlier", "4:30 PM on Friday 25 December"), ("postpone it by a day", "5:00 PM on Saturday 26 December"),
    ("a week later please", "5:00 PM on Friday 1 January 2027"), ("bring it forward by two hours", "3:00 PM on Friday 25 December"),
])
def test_another_time_for_the_one_that_was_just_set(said, told):
    found = changed(said, _row(words="call the dentist"), NOW)
    assert found.action == "change" and found.ids == ["r1"] and say_time(found.at, NOW) == told


@pytest.mark.parametrize("said", ["thanks", "at the shop", "make it a bar chart", "what about tomorrow?", "is it cold?", "who won in 2010?", "I have 10 apples", "what's 15% of 80?",
                                  "make it shorter", "why?", "and in Leeds?", "good"])
def test_another_subject_changes_nothing(said):
    assert changed(said, _row(words="call the dentist"), NOW) is None


@pytest.mark.parametrize(("said", "told", "again"), [
    ("make it 10", "10:00 AM on Friday 1 January 2027", "every month"), ("on the 5th", "9:00 AM on Tuesday 5 January 2027", "every month"),
    ("make it every week", "9:00 AM on Friday 1 January 2027", "every Friday"), ("make it every day", "9:00 AM on Friday 1 January 2027", "every day"),
])
def test_one_that_comes_back_keeps_coming_back(said, told, again):
    found = changed(said, _row(at=(2027, 1, 1, 9, 0), words="pay the rent", repeat={"every": "month", "day": 1}), NOW)
    assert (say_time(found.at, NOW), say_repeat(found.repeat, NOW)) == (told, again)


def test_what_cannot_be_read_one_way_is_asked():
    monthly = _row(at=(2027, 1, 1, 9, 0), words="pay the rent", repeat={"every": "month", "day": 1})
    for said, asked in (("no, Saturday", "That one comes every month"), ("postpone it by a day", "That one comes every month")):
        found = changed(said, monthly, NOW)
        assert found.action == "clarify" and asked in found.question
    assert changed("move it forward an hour", _row(), NOW).question == "Do you mean 1 hour earlier or 1 hour later?"          # people read "forward" both ways
    assert "in the past" in changed("bring it forward by 3 days", _row(), NOW).question


def test_timers_and_intervals_take_a_new_length():
    timer = _row(kind="timer", at=(2026, 12, 23, 14, 20), label="tea", seconds=600)
    assert changed("make it 15 minutes", timer, NOW).seconds == 900 and changed("add 5 minutes", timer, NOW).at == NOW + timedelta(minutes=15)
    assert changed("make it 10", timer, NOW) is None
    drink = _row(at=(2026, 12, 23, 15, 10), words="drink water", repeat={"every": "interval", "seconds": 3600})
    assert changed("make it 30 minutes", drink, NOW).repeat == {"every": "interval", "seconds": 1800}


@pytest.mark.parametrize(("said", "about", "new"), [
    ("move my dentist reminder to Friday at 3", "dentist", "move it to Friday at 3"), ("change the reminder about Ana to 6 pm", "Ana", "change it to 6 pm"),
    ("postpone my 7 am alarm by half an hour", "7 am", "postpone it by half an hour"), ("change the alarm to 7:30", "", "change it to 7:30"),
    ("push the reminder to call mum back an hour", "call mum", "push it back an hour"), ("add 5 minutes to the tea timer", "tea", "extend it by 5 minutes"),
    ("postpone the dentist reminder by a day", "dentist", "postpone it by a day"),
])
def test_a_change_names_the_one_it_is_about(said, about, new):
    asked = moved(said, NOW)
    assert (asked.action, asked.about, asked.said) == ("change", about, new)


@pytest.mark.parametrize("said", ["change the alarm sound", "move the reminder window to the left", "set a reminder to call Ana", "change my work timer to 5 hours", "make the picture bigger"])
def test_other_changes_are_not_taken(said):
    assert moved(said, NOW) is None


def test_which_of_several():
    rows = [_row(id="a", words="drink water", at=(2026, 12, 23, 15, 0)), _row(id="b", words="water the plants", at=(2026, 12, 24, 9, 0))]
    for said, ids in (("the first one", ["a"]), ("2", ["b"]), ("the plants", ["b"]), ("cancel the last one please", ["b"]), ("both", ["a", "b"]), ("all of them", ["a", "b"]),
                      ("neither", []), ("the 9 am one", ["b"]), ("tomorrow's", ["b"]), ("water", None), ("what's the weather?", None), ("the third one", None)):
        assert chosen(said, rows, NOW) == ids, said
    assert which_text(rows) == ("Which one should I cancel? 2 reminders fit:\n1. drink water (at 3:00 PM)\n2. water the plants (at 9:00 AM tomorrow)\n"
                                "Say its number or name, or “all of them”.")
    assert cancelled_text("reminder", rows) == "Cancelled 2 reminders: drink water (at 3:00 PM) and water the plants (at 9:00 AM tomorrow)."


@pytest.mark.parametrize(("said", "yes"), [("cancel that", True), ("never mind", True), ("no, cancel it please", True), ("I don't need it any more", True), ("undo that", True),
                                           ("cancel my reminders", False), ("cancel my order", False), ("forget what I said about Ana", False)])
def test_cancel_that(said, yes):
    assert dropped(said) is yes


@pytest.mark.parametrize(("name", "yes"), [("7 am", True), ("7", True), ("7 pm", False), ("tomorrow", True), ("Friday", False), ("gym", True), ("the gym alarm", True), ("work", False),
                                           ("7 am gym", True), ("going to the gym", False)])
def test_a_name_an_hour_or_a_day_finds_it(name, yes):
    assert fits(_row(kind="alarm", at=(2026, 12, 24, 7, 0), label="gym"), name, NOW) is yes


# ------------------------------------------------------------------------------------------------------- in the chat


def _say(chat, *texts):
    return [chat.assistant.handle(text).display_response for text in texts]


def test_the_one_just_set_is_changed_and_cancelled(chat):
    first, same, ten, asked, gone, nothing = _say(chat, "remind me to pay the rent on the 1st of every month", "at 9 in the morning", "make it 10", "no, Saturday", "cancel that",
                                                  "what reminders do I have?")
    assert "9:00 AM" in first and same.startswith("It is already set for then: I'll remind you at 9:00 AM")
    assert ten.startswith("Changed: I'll remind you at 10:00 AM") and "every month: pay the rent." in ten and "comes every month" in asked
    assert gone.startswith("Cancelled the reminder for 10:00 AM") and nothing == "You have no reminders set."


def test_the_water_reminder_is_two(chat):
    asked, one, left = _say(chat, "remind me tomorrow at 8 to drink water", "remind me tomorrow at 9 to water the plants", "cancel the water reminder", "the plants",
                            "what reminders do I have?")[2:]
    assert asked.startswith("Which one should I cancel? 2 reminders fit:") and one.startswith("Cancelled the reminder for 9:00 AM tomorrow: water the plants")
    assert left == "Reminder at 8:00 AM tomorrow: drink water."


def test_thanks_in_between_loses_nothing_and_a_question_does(chat):
    said = _say(chat, "remind me in 2 hours to stretch", "thanks", "make it 3 hours")
    assert said[-1].startswith("Changed: I'll remind you at") and "(in 3 hours)" in said[-1]
    assert not _say(chat, "what time is it?", "make it 4 hours")[-1].startswith("Changed")


def test_all_of_them_are_named(chat):
    said = _say(chat, "remind me tomorrow at 8 to drink water", "remind me tomorrow at 9 to call Ana", "cancel my reminders")[-1]
    assert said == "Cancelled 2 reminders: drink water (at 8:00 AM tomorrow) and call Ana (at 9:00 AM tomorrow)."


def test_a_named_one_is_moved(chat):
    said = _say(chat, "remind me on 3 March at 3pm to see the dentist", "what time is it?", "move my dentist reminder to 4 March at 4pm", "change the reminder about Bob to 6pm")
    assert "4:00 PM on Thursday 4 March" in said[2] and said[3] == "I have no reminder about Bob to change."


def test_reminders_the_brain_planned_are_said_in_plain_words():
    def step(tool, output, **arguments):
        return {"tool": tool, "arguments": arguments, "result": {"success": True, "output": output}}

    water = _row(words="drink water", at=(2026, 12, 23, 15, 0))
    told = report([step("reminder_set", water, words="drink water")])
    assert told == "I'll remind you at 3:00 PM (in 50 minutes): drink water."
    assert report([step("reminder_cancel", {"cancelled": [], "which": [water, _row(id="b", words="water the plants")]}, about="water")]).startswith("Which one should I cancel?")
    assert report([step("reminders_list", {"pending": [_row(words="It's 9 AM.")]})]) == "Reminder at 5:00 PM on Friday 25 December: It's 9 AM."
    assert report([step("reminder_set", water), step("web_search", {"results": []})]) == ""
