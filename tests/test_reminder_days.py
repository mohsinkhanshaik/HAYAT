"""Reminders and alarms on days that are named: dates, feasts, days of the week, and the ones that come back (app/said_day.py, app/repeats.py)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app import reminders, repeats, said_day
from app.reminders import Reminders

NOW = datetime(2026, 12, 22, 14, 30, tzinfo=timezone(timedelta(hours=-8)))     # a Tuesday


def when(text: str, **more) -> str:
    request = reminders.parse(text, NOW, **more)
    assert request is not None, text
    return f"{request.at:%Y-%m-%d %H:%M}" if request.at else f"? {request.question}"


# --------------------------------------------------------------- one day
@pytest.mark.parametrize("text,expected,words", [
    ("remind me on March 3rd at 5pm to pay the tax", "2027-03-03 17:00", "pay the tax"),          # was set for that same afternoon
    ("remind me about the dentist on 14 January 2027 at 9:30", "2027-01-14 09:30", "the dentist"),    # was set for that night
    ("remind me on 31 December at 11:59 pm to make a wish", "2026-12-31 23:59", "make a wish"),
    ("remind me on 3 March to pay the tax", "2027-03-03 09:00", "pay the tax"),
    ("remind me to pay rent on the 1st", "2027-01-01 09:00", "pay rent"),
    ("remind me on the 15th at noon to send the invoice", "2027-01-15 12:00", "send the invoice"),
    ("remind me on 14/01/2027 at 9:30 to see the dentist", "2027-01-14 09:30", "see the dentist"),
    ("remind me on 2027-02-01 to call", "2027-02-01 09:00", "call"),
    ("remind me Jan 5 at 3pm to call", "2027-01-05 15:00", "call"),
    ("remind me on 29 February to jump", "2028-02-29 09:00", "jump"),
    ("remind me on Easter to call mum", "2027-03-28 09:00", "call mum"),
    ("remind me the day before Diwali to buy sweets", "2027-10-28 09:00", "buy sweets"),
    ("remind me two days before Easter to buy fish", "2027-03-26 09:00", "buy fish"),
    ("remind me the night before Christmas to wrap the presents", "2026-12-24 20:00", "wrap the presents"),
    ("remind me on New Year's Eve to call grandma", "2026-12-31 20:00", "call grandma"),
    ("remind me on the first Monday of March to check the budget", "2027-03-01 09:00", "check the budget"),
    ("remind me at the end of the month to pay the rent", "2026-12-31 09:00", "pay the rent"),
    ("remind me on Friday to call Ana", "2026-12-25 09:00", "call Ana"), ("remind me to call Ana on Friday", "2026-12-25 09:00", "call Ana"),
    ("remind me on Friday evening to call Ana", "2026-12-25 18:00", "call Ana"), ("remind me at 5 on Friday to call Ana", "2026-12-25 17:00", "call Ana"),
    ("remind me next Monday to call the bank", "2026-12-28 09:00", "call the bank"), ("remind me next week to call the bank", "2026-12-28 09:00", "call the bank"),
    ("remind me at the weekend to clean the car", "2026-12-26 09:00", "clean the car"),
    ("remind me in 3 days to water the plants", "2026-12-25 14:30", "water the plants"), ("remind me in two weeks to renew my passport", "2027-01-05 14:30", "renew my passport"),
    ("remind me in a month to renew the pass", "2027-01-22 14:30", "renew the pass"), ("remind me a week from now to check the oven", "2026-12-29 14:30", "check the oven"),
    ("remind me tonight to take out the bins", "2026-12-22 20:00", "take out the bins"), ("remind me this evening to call the bank", "2026-12-22 18:00", "call the bank"),
    ("remind me in the morning to call the bank", "2026-12-23 09:00", "call the bank"), ("remind me the day after tomorrow at 7 to run", "2026-12-24 07:00", "run"),
    ("remind me on 31 December at midnight to make a wish", "2027-01-01 00:00", "make a wish"), ("remind me at noon to eat", "2026-12-23 12:00", "eat"),
    ("set a reminder for 3 March to pay the tax", "2027-03-03 09:00", "pay the tax"), ("create a reminder: call Ana on Friday", "2026-12-25 09:00", "call Ana"),
    ("don't let me forget to call Ana on Friday", "2026-12-25 09:00", "call Ana"),
])
def test_a_reminder_goes_off_on_the_day_that_is_named(text, expected, words):
    assert when(text) == expected and reminders.parse(text, NOW).words == words


@pytest.mark.parametrize("text,expected,words", [
    ("remind me at 5pm to book the flight for 3 March", "2026-12-22 17:00", "book the flight for 3 March"),
    ("remind me on Thursday to prepare for Friday", "2026-12-24 09:00", "prepare for Friday"),
    ("remind me tomorrow to email Bob about the meeting on Friday", "2026-12-23 09:00", "email Bob about the meeting on Friday"),
])
def test_a_day_inside_the_words_is_not_the_reminders_day(text, expected, words):
    assert when(text) == expected and reminders.parse(text, NOW).words == words


@pytest.mark.parametrize("text,starts", [
    ("remind me to finish the report by Friday", "? When should I remind you to finish the report by Friday?"),
    ("remind me that my passport expires on 3 March 2028", "? When should I remind you that my passport expires on 3 March 2028?"),
    ("remind me on 03/04 to pay the tax", "? Do you mean 3 April 2027 or 4 March 2027?"),
    ("remind me to buy presents a week before Christmas", "? 18 December 2026 at 9:00 AM has already passed."),
    ("remind me on 3 March 2020 to pay", "? 3 March 2020 at 9:00 AM has already passed."),
    ("remind me on my birthday to rest", "? I don't know which day or hour “on my birthday” is."),
    ("remind me when the cake is done", "? I can't tell by myself when the cake is done."),
    ("remind me every month to pay the rent", "? On which day of the month?"), ("remind me every week to back up", "? On which day of the week?"),
    ("remind me every full moon to howl", "? I didn't understand “every full moon”."),
    ("remind me twice a day to take my pills", "? One reminder comes at one hour"),
    ("set an alarm every weekday", "? What time should the alarm go off?"),
])
def test_it_asks_instead_of_guessing(text, starts):
    assert when(text).startswith(starts)


# --------------------------------------------------------------- the answer to its question
@pytest.mark.parametrize("asked,answer,expected,repeat", [
    ("remind me to call Ana", "on Friday", "2026-12-25 09:00", ""), ("remind me to call Ana", "5", "2026-12-22 17:00", ""),
    ("remind me to call Ana", "ok, make it Friday at 5 then", "2026-12-25 17:00", ""), ("remind me to call Ana", "every Friday at 5", "2026-12-25 17:00", "every Friday"),
    ("remind me every month to pay the rent", "on the 1st at 10", "2027-01-01 10:00", "every month"), ("remind me every month to pay the rent", "the last day", "2026-12-31 09:00", "every month"),
    ("remind me every week at 5pm to back up", "Mondays", "2026-12-28 17:00", "every Monday"),
    ("remind me on 03/04 at 5pm to pay the tax", "April", "2027-04-03 17:00", ""), ("remind me on 03/04 at 5pm to pay the tax", "the first", "2027-04-03 17:00", ""),
    ("remind me on my birthday to rest", "it is on 3 March", "2027-03-03 09:00", ""), ("remind me every year to send flowers", "on 3 March at 8", "2027-03-03 08:00", "every year"),
    ("set an alarm", "7:30", "2026-12-22 19:30", ""), ("set an alarm every weekday", "at 6:30", "2026-12-23 06:30", "every weekday"),
])
def test_an_answer_keeps_what_was_already_said(asked, answer, expected, repeat):
    question = reminders.parse(asked, NOW)
    assert question.action == "clarify" and question.question
    pending = {"kind": question.kind, "words": question.words, "repeat": question.repeat, "clock": question.clock, "either": question.either}
    found = reminders.parse(answer, NOW, pending=pending)
    assert (f"{found.at:%Y-%m-%d %H:%M}", reminders.say_repeat(found.repeat), found.words) == (expected, repeat, question.words)
    for other in ("what is the weather?", "I have 3 cats", "what happens every month?", "never mind"):
        assert reminders.parse(other, NOW, pending=pending) is None, other


def test_half_an_answer_is_asked_on():
    question = reminders.parse("remind me every month to pay the rent", NOW)
    pending = {"kind": question.kind, "words": question.words, "repeat": question.repeat, "clock": question.clock, "either": question.either}
    again = reminders.parse("at 5pm", NOW, pending=pending)
    assert again.action == "clarify" and again.question.startswith("On which day of the month?") and (again.words, again.clock) == ("pay the rent", "17:00")


def test_the_length_of_a_timer_can_come_after_the_question():
    question = reminders.parse("start a timer", NOW)
    pending = {"kind": question.kind, "words": question.words, "repeat": question.repeat, "clock": question.clock, "either": question.either}
    assert question.kind == "timer" and [reminders.parse(answer, NOW, pending=pending).seconds for answer in ("10 minutes", "for 5 min please", "an hour")] == [600, 300, 3600]
    assert reminders.parse("what is 5 minutes in seconds?", NOW, pending=pending) is None


# --------------------------------------------------------------- the ones that come back
@pytest.mark.parametrize("text,expected,said", [
    ("remind me every morning at 7 to stretch", "2026-12-23 07:00", "every day"),                    # was seven in the evening
    ("remind me every weekday at 8 to leave", "2026-12-23 08:00", "every weekday"), ("remind me every evening at 8 to read", "2026-12-22 20:00", "every day"),
    ("remind me every Friday to back up", "2026-12-25 09:00", "every Friday"), ("remind me on Mondays and Thursdays at 6 to train", "2026-12-24 18:00", "every Monday and Thursday"),
    ("remind me every Monday, Wednesday and Friday at 7am to run", "2026-12-23 07:00", "every Monday, Wednesday and Friday"),
    ("remind me every day except Sunday at 7 to run", "2026-12-23 07:00", "every Monday, Tuesday, Wednesday, Thursday, Friday and Saturday"),
    ("remind me every other day to water the plants", "2026-12-23 09:00", "every 2 days"), ("remind me every 2 weeks to clean the filter", "2027-01-05 09:00", "every 2 weeks"),
    ("remind me every second Tuesday to put the bins out", "2026-12-29 09:00", "every 2 weeks"), ("remind me every second Tuesday of the month to put the bins out", "2027-01-12 09:00", "on the second Tuesday of every month"),
    ("remind me every last Friday of the month to send the invoice", "2026-12-25 09:00", "on the last Friday of every month"),
    ("remind me on the first Monday of every month at 10 to check the budget", "2027-01-04 10:00", "on the first Monday of every month"),
    ("remind me on the 15th of every month to send the invoice", "2027-01-15 09:00", "every month"), ("remind me on the last day of every month to pay the rent", "2026-12-31 09:00", "every month"),
    ("remind me every 3 months to change the filter", "2027-03-22 09:00", "every 3 months"), ("remind me every year on 3 March to send flowers", "2027-03-03 09:00", "every year"),
    ("remind me every Christmas to call mum", "2026-12-25 09:00", "every Christmas"), ("remind me every Easter at 10 to call mum", "2027-03-28 10:00", "every Easter"),
    ("remind me every 90 minutes to stand up", "2026-12-22 16:00", "every 1 hour 30 minutes"), ("remind me every day starting Monday at 8 to stretch", "2026-12-28 08:00", "every day"),
    ("set an alarm for 7 every weekday", "2026-12-23 07:00", "every weekday"), ("wake me up at 7 on weekdays", "2026-12-23 07:00", "every weekday"),
])
def test_a_repeat_begins_on_the_right_day(text, expected, said):
    request = reminders.parse(text, NOW)
    assert (f"{request.at:%Y-%m-%d %H:%M}", reminders.say_repeat(request.repeat)) == (expected, said)


@pytest.mark.parametrize("text,first,more", [
    ("remind me to take my pills every day at 9 and 21", "22 21:00", ["23 09:00"]), ("remind me every day at 8am, 2pm and 8pm to take my pills", "22 20:00", ["23 08:00", "23 14:00"]),
    ("remind me on Friday at 9 and Monday at 10 to call", "25 09:00", ["28 10:00"]), ("set an alarm for 7 and 7:30", "22 19:00", ["22 19:30"]),
])
def test_several_hours_are_several_reminders(text, first, more):
    request = reminders.parse(text, NOW)
    assert f"{request.at:%d %H:%M}" == first and [f"{moment:%d %H:%M}" for moment in request.more] == more


@pytest.mark.parametrize("text", ["remind me every other day at 9 to water the plants", "remind me every weekday at 8 to leave", "remind me on Mondays and Thursdays at 6 to train", "remind me every last Friday of the month to send the invoice",
                                  "remind me on the 15th of every month to send the invoice", "remind me every 3 months to change the filter", "remind me every Christmas to call mum", "remind me every 90 minutes to stand up", "remind me every day to drink water"])
def test_a_rule_survives_the_tools_words(text):
    rule = reminders.parse(text, NOW).repeat
    again = repeats.from_text(repeats.to_text(rule))
    assert repeats.say(again) == repeats.say(rule) and len(repeats.to_text(rule)) <= 40


def test_the_next_times_of_a_rule():
    def times(text: str, count: int) -> list[str]:
        request = reminders.parse(text, NOW)
        wall, found = request.at.replace(tzinfo=None), []
        for _ in range(count):
            wall = repeats.following(request.repeat, wall, wall)
            found.append(f"{wall:%Y-%m-%d}")
        return found

    assert times("remind me on Mondays and Thursdays at 6 to train", 3) == ["2026-12-28", "2026-12-31", "2027-01-04"]
    assert times("remind me every weekday at 8 to leave", 3) == ["2026-12-24", "2026-12-25", "2026-12-28"]
    assert times("remind me on the last day of every month to pay the rent", 3) == ["2027-01-31", "2027-02-28", "2027-03-31"]
    assert times("remind me every last Friday of the month to send the invoice", 3) == ["2027-01-29", "2027-02-26", "2027-03-26"]
    assert times("remind me every second Tuesday to put the bins out", 2) == ["2027-01-12", "2027-01-26"]
    assert times("remind me every Easter at 10 to call mum", 2) == ["2028-04-16", "2029-04-01"]
    assert times("remind me every year on 29 February to jump", 1) == ["2029-02-28"]


# --------------------------------------------------------------- the clocks change
def test_nine_in_the_morning_is_nine_after_the_clocks_have_changed():
    """A reminder set in December for July kept December's distance from Greenwich, and came an hour late."""
    for month in (1, 4, 7, 10):
        request = reminders.parse(f"remind me on 2027-{month:02d}-15 at 9 to pay", datetime(2026, 12, 22, 14, 30).astimezone())
        assert request.at.astimezone().replace(tzinfo=None) == datetime(2027, month, 15, 9) and request.at == datetime(2027, month, 15, 9).astimezone()


def test_a_repeating_reminder_comes_again_at_the_same_hour_through_the_year(tmp_path):
    clock = [datetime(2026, 12, 22, 14, 30).astimezone()]
    said: list[str] = []
    kept = Reminders(tmp_path / "reminders.db", deliver=lambda row, text: said.append(text), clock=lambda: clock[0].astimezone(timezone.utc), chime=lambda: None, wait_in_background=False)
    request = reminders.parse("remind me on the 1st of every month at 9 to pay the rent", clock[0])
    kept.add("reminder", request.at, words=request.words, repeat=request.repeat)
    days = []
    for _ in range(12):
        due = datetime.fromisoformat(kept.pending()[0]["due_at"]).astimezone()
        days.append(due.replace(tzinfo=None))
        clock[0] = due + timedelta(seconds=5)
        assert len(kept.fire_due()) == 1
    assert days == [datetime(2027, month, 1, 9) for month in range(1, 13)]
    assert len(said) == 12 and all("pay the rent" in text and "every month" in text and "you asked at" not in text for text in said)


# --------------------------------------------------------------- days in any sentence
@pytest.mark.parametrize("text,expected", [
    ("see you on 3 March and on the 5th of April", ["2027-03-03", "2027-04-05"]), ("the week before Easter", ["2027-03-21"]), ("between Friday and the day after tomorrow", ["2026-12-25", "2026-12-24"]),
    ("on the last Friday of the month", ["2026-12-25"]), ("at the end of next month", ["2027-01-31"]), ("nothing here", []), ("I have 3 cats and 14 dogs", []),
])
def test_the_days_a_sentence_names(text, expected):
    assert [found.day.isoformat() for found in said_day.days_in(text, NOW)] == expected


def test_a_date_that_can_be_read_two_ways_is_doubted():
    found = said_day.days_in("on 03/04", NOW)[0]
    assert found.doubt == "Do you mean 3 April 2027 or 4 March 2027?" and [day.isoformat() for day in found.either] == ["2027-04-03", "2027-03-04"]
    assert not said_day.days_in("on 14/01/2027", NOW)[0].doubt
