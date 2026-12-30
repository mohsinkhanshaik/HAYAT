"""The days a reply names are held against the calendar (app/reply_days.py)."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.reply_days import named_days, put_right, wrong_days
from tests.test_code_examples import _chat

TODAY = date(2026, 12, 28)                                                                                 # a Monday
SAID = "So my daughter's swim meet is on Wednesday at 4:30 pm, and the piano recital is Monday at 11:30 am. I'm trying to plan the week around both."


def test_a_day_a_week_too_late_and_a_day_that_is_none_are_found():
    reply = "Both are next week: the swim meet is Wednesday, January 6th at 4:30 PM, and the piano recital is Monday, January 12th at 11:30 AM."
    wrong = wrong_days(reply, SAID, TODAY)
    assert [item.told(TODAY) for item in wrong] == ["\u201cWednesday, January 6th\u201d is wrong: Wednesday is 30 December 2026 (in 2 days)",
                                                    "\u201cMonday, January 12th\u201d is wrong: Monday is 4 January 2027 (in 7 days)"]
    assert put_right(reply, wrong) == "Both are next week: the swim meet is Wednesday, December 30th at 4:30 PM, and the piano recital is Monday, January 4th at 11:30 AM."


@pytest.mark.parametrize("reply, request_", [
    ("Wednesday is December 30th (in 2 days) for the meet, and Monday is January 4th.", SAID), ("Your exam on 3 March 2027 is a Wednesday.", "my exam is on 3 March 2027"),
    ("The amendment was ratified on Thursday, July 9, 1868.", "when was it?"), ("Next Wednesday is Wednesday, 6 January.", "what about next Wednesday?"), ("In two weeks, on Monday 11 January.", "the Monday in two weeks"),
    ("It was Wednesday, 23 December.", "I was there last Wednesday"), ("Monday, 4 January: legs. Monday, 11 January: back. Monday, 18 January: legs.", "I train on Monday. Give me three weeks."),
    ("But taking the question's own assumption, that 28 January 2025 was a Friday, ten days later is a Monday.", "If 28 January 2025 was a Friday, what is ten days later?"),
    ("28 January 2025 is not a Friday.", "what day was it?"), ("He was born on Friday, March 14, 1879, in Ulm.", "when was Einstein born?"),
    ("The 1969 landing was on Sunday, July 20.", "when was the moon landing?"), ("Remembrance Day is Thursday, November 11.", "when is it next year?"),
    ("Mon 4 Jan, Tue 5 Jan, Wed 6 Jan, Thu 7 Jan, Fri 8 Jan", "make a plan for the days after New Year"), ("On Sunday, March 14, 2027 the clocks go forward.", "when do the clocks change?"), ("Friday, 28 January 2025, as you say.", "It was Friday, 28 January 2025"),
    ("The first one is Monday, 11 January.", "I train every Monday, when do I start after the holidays?"), ("It opens at 9:00 on Friday. May 5 people come?", "when does it open on Friday?"), ("Come on Wed at 4.", "Wednesday?"), ("Saturday, 2 January 2027", "saturday")])
def test_right_days_are_left_alone(reply, request_):
    assert wrong_days(reply, request_, TODAY) == []


def test_where_the_date_is_his_the_day_beside_it_is_wrong():
    wrong = wrong_days("Your exam on 3 March 2027 is a Thursday.", "my exam is on 3 March 2027", TODAY)
    assert put_right("Your exam on 3 March 2027 is a Thursday.", wrong) == "Your exam on 3 March 2027 is a Wednesday."
    wrong = wrong_days("It opens Tue 5 Jan 2027 and Wed 7 Jan 2027.", "when does it open?", TODAY)
    assert put_right("It opens Tue 5 Jan 2027 and Wed 7 Jan 2027.", wrong) == "It opens Tue 5 Jan 2027 and 7 Jan 2027." and wrong[0].told(TODAY).endswith("that date is a Thursday")
    wrong = wrong_days("Einstein was born on Tuesday, 14 March 1879.", "when was Einstein born?", TODAY)
    assert put_right("Einstein was born on Tuesday, 14 March 1879.", wrong) == "Einstein was born on Friday, 14 March 1879."
    assert wrong_days("on Monday, 30 February", "when?", TODAY)[0].told(TODAY).endswith("there is no such date")


def test_days_are_read_in_the_usual_ways():
    for text in ("Wednesday, January 6th", "Wed 6 Jan 2027", "Wednesday the 6th of January", "January 6 (Wednesday)", "6 January 2027 is a Wednesday", "Wednesday (6 January)"):
        found = named_days(text)
        assert len(found) == 1 and (found[0].weekday, found[0].month, found[0].number) == (2, 1, 6), text
    assert named_days("Wednesday at 6, January is cold") == [] and named_days("I may 5 times go on Monday") == []


def test_the_reply_is_written_again_with_the_right_day(tmp_path):
    today = date.today()
    coming = today + timedelta(days=(2 - today.weekday()) % 7 or 7)
    late, right = coming + timedelta(days=7), f"Wednesday, {coming:%B} {coming.day}"
    chat, model, memory = _chat(tmp_path, f"That's Wednesday, {late:%B} {late.day}, so you have more than a week.", f"That's {right}.")
    assert chat.reply("The swim meet is on Wednesday at 4:30 pm.") == f"That's {right}."
    assert f"Wednesday is {coming.day} {coming:%B %Y}" in model.calls[1][-1].content
    assert memory.conversation_history("examples")[-1]["metadata"]["days"]["corrected"] is True
    chat, model, _ = _chat(tmp_path / "again", f"That's Wednesday, {late:%B} {late.day}.") if (tmp_path / "again").mkdir() is None else None
    assert chat.reply("The swim meet is on Wednesday at 4:30 pm.") == f"That's {right}." and len(model.calls) == 2       # said wrongly twice: put right here


def test_in_a_long_plan_only_the_day_is_put_right(tmp_path):
    today = date.today()
    monday = today + timedelta(days=(0 - today.weekday()) % 7 or 7)
    wrong = monday + timedelta(days=1)                                                     # a Tuesday, called a Monday
    plan = f"Monday, {wrong:%B} {wrong.day}, {wrong.year}: start with the hall.\n" + " ".join(f"Then comes room {name}: move the furniture, cover the floor and give it two coats." for name in "ABCDEFGHIJKLMNOPQRSTUV")
    chat, model, _ = _chat(tmp_path, plan)
    said = chat.reply("Plan the painting of my flat for me.")
    assert said.startswith(f"{wrong:%B} {wrong.day}, {wrong.year}: start with the hall.") and len(model.calls) == 1


# ------------------------------------------------------------------- read in answers that had been graded right (29 December 2026, a Tuesday)
TUESDAY = date(2026, 12, 29)
PLANS = "So my sister's debate is on Tuesday at 6:45 pm, and the swim meet is Monday at 11:30 am. I'm trying to plan the week around both."


def test_a_day_that_is_over_is_not_the_day_of_something_to_come():
    from app.reply_days import all_wrong, put_right

    reply = "Both events are this week: the swim meet is tomorrow (Monday, Dec 28) at 11:30 am, and the debate is Wednesday (Dec 30) at 6:45 pm."
    found = all_wrong(reply, PLANS, [PLANS], TUESDAY)
    assert put_right(reply, found, TUESDAY) == "Both events are this week: the swim meet is Monday, Jan 4 at 11:30 am, and the debate is Tuesday at 6:45 pm."
    told = " ".join(item.told(TUESDAY) for item in found)
    assert "they said Tuesday" in told and "Monday is 4 January 2027 (in 6 days)" in told and "tomorrow is Wednesday, 30 December" in told
    assert all_wrong("The swim meet was on Monday, Dec 28.", "I met her at the swim meet on Monday. Which date was that?", [], TUESDAY) == []      # it has happened
    assert all_wrong("Tuesday (Dec 29) it is: today.", "The debate is on Tuesday.", ["The debate is on Tuesday."], TUESDAY) == []


def test_the_day_somebody_gave_for_a_thing_stays_theirs_until_they_change_it():
    from app.reply_days import changed

    asked = [PLANS, "unrelated, but quick: what's 17 times 86?", "wait, what time was the debate again?"]
    assert [item.what for item in changed("The debate is Wednesday (Dec 30) at 6:45 pm.", asked)] == ["debate"]
    assert changed("The debate is Tuesday at 6:45 pm, the swim meet on Monday.", asked) == []
    assert changed("The debate is on Thursday.", [PLANS, "correction: the debate is on Thursday"]) == []
    assert changed("The debate is on Thursday.", [PLANS, "no wait, it's Thursday"]) == []                                                          # which of them moved is not said
    listed = "- Monday (Jan 4) at 11:30 am — swim meet\n- Tuesday (Jan 5) at 6:45 pm — debate"
    assert changed(listed, [PLANS]) == [] and changed("- Friday at 6:45 PM — debate\n- Tuesday at 3:45 PM — recital", ["the recital is Tuesday and the debate is Friday"]) == []


@pytest.mark.parametrize("reply, words", [("See you tomorrow (30 December).", []), ("That was yesterday, 28 December.", []), ("It ends today, 30 December.", ["today"]), ("It was on 27 December (yesterday).", ["yesterday"]),
                                          ("The sale runs from today until 4 January.", [])])
def test_today_and_tomorrow_beside_a_date_have_to_be_that_day(reply, words):
    from app.reply_days import misplaced

    assert [item.word for item in misplaced(reply, TUESDAY)] == words
