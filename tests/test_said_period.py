"""Periods and past days as people say them (app/said_period.py)."""
from datetime import date

import pytest

from app.said_period import past_day, said_period

TODAY = date(2026, 12, 23)                                               # a Wednesday


@pytest.mark.parametrize(("text", "start", "end", "label"), [
    ("how much did I spend this month?", "2026-12-01", "2027-01-01", "in December 2026"),
    ("last month", "2026-11-01", "2026-12-01", "in November 2026"),
    ("last week", "2026-12-14", "2026-12-21", "last week"),
    ("this week", "2026-12-21", "2026-12-28", "this week"),
    ("in March", "2026-03-01", "2026-04-01", "in March 2026"),
    ("in March 2025", "2025-03-01", "2025-04-01", "in March 2025"),
    ("since June", "2026-06-01", "9999-12-31", "since June 2026"),
    ("since the start of the year", "2026-01-01", "9999-12-31", "this year"),
    ("in the last 30 days", "2026-11-24", "2026-12-24", "in the last 30 days"),
    ("over the past three months", "2026-09-24", "2026-12-24", "in the last 3 months"),
    ("in Q3", "2026-07-01", "2026-10-01", "in the third quarter of 2026"),
    ("in Q4 2025", "2025-10-01", "2026-01-01", "in the fourth quarter of 2025"),
    ("this quarter", "2026-10-01", "2027-01-01", "in the fourth quarter of 2026"),
    ("last quarter", "2026-07-01", "2026-10-01", "in the third quarter of 2026"),
    ("in the second quarter of 2026", "2026-04-01", "2026-07-01", "in the second quarter of 2026"),
    ("this year so far", "2026-01-01", "2027-01-01", "in 2026"),
    ("last year", "2025-01-01", "2026-01-01", "in 2025"),
    ("in 2024", "2024-01-01", "2025-01-01", "in 2024"),
    ("today", "2026-12-23", "2026-12-24", "today"),
    ("yesterday", "2026-12-22", "2026-12-23", "yesterday"),
])
def test_a_period_is_read_as_it_is_said(text, start, end, label):
    found = said_period(text, TODAY)
    assert found is not None and (found.start, found.end, found.label) == (start, end, label)


def test_a_month_later_in_the_year_is_last_years():
    assert said_period("in November", date(2026, 3, 5)).start == "2025-11-01"
    assert said_period("in March", date(2026, 3, 5)).start == "2026-03-01"


@pytest.mark.parametrize("text", ["what did I spend on software", "may I ask how much I earned", "what did we march for", "who owes me money"])
def test_words_that_are_no_period(text):
    assert said_period(text, TODAY) is None


def test_every_day_there_is():
    everything = said_period("how much have I earned in total?", TODAY)
    assert everything is not None and everything.everything and everything.label == ""


@pytest.mark.parametrize(("text", "day"), [
    ("yesterday", date(2026, 12, 22)), ("the day before yesterday", date(2026, 12, 21)), ("last night", date(2026, 12, 22)), ("this morning", date(2026, 12, 23)),
    ("3 days ago", date(2026, 12, 20)), ("two weeks ago", date(2026, 12, 9)), ("a week ago", date(2026, 12, 16)),
    ("on Monday", date(2026, 12, 21)), ("last Wednesday", date(2026, 12, 16)), ("on Friday", date(2026, 12, 18)),
    ("on 3 December", date(2026, 12, 3)), ("December 28", date(2025, 12, 28)), ("12 March 2025", date(2025, 3, 12)), ("on 2026-12-01", date(2026, 12, 1)),
])
def test_a_day_that_has_been(text, day):
    found = past_day(f"I paid 20 for ink {text}", TODAY)
    assert found is not None and found[0] == day


def test_no_day_is_said():
    assert past_day("I paid 20 for ink", TODAY) is None


@pytest.mark.parametrize(("text", "start", "end", "label"), [
    ("What did I spend between 3 and 14 November?", "2026-11-03", "2026-11-15", "from 3 to 14 November 2026"),
    ("from 1 March to 15 April", "2026-03-01", "2026-04-16", "from 1 March to 15 April 2026"),
    ("from 20 December to 5 January", "2025-12-20", "2026-01-06", "from 20 December 2025 to 5 January 2026"),
    ("from 3 November to the 14th", "2026-11-03", "2026-11-15", "from 3 to 14 November 2026"),
    ("from Monday to Wednesday", "2026-12-21", "2026-12-24", "from 21 to 23 December 2026"),
    ("from 2026-11-01 to 2026-11-30", "2026-11-01", "2026-12-01", "from 1 to 30 November 2026"),
    ("How much did I spend since Monday?", "2026-12-21", "9999-12-31", "since 21 December 2026"),
    ("since 1 March 2025", "2025-03-01", "9999-12-31", "since 1 March 2025"), ("since the 28th", "2026-11-28", "9999-12-31", "since 28 November 2026"),
    ("until 14 November", "0001-01-01", "2026-11-15", "until 14 November 2026"), ("before 14 November", "0001-01-01", "2026-11-14", "before 14 November 2026"),
    ("up to the end of June", "0001-01-01", "2026-07-01", "until 30 June 2026"),
    ("what did I spend on December 3rd?", "2026-12-03", "2026-12-04", "on 3 December 2026"), ("the hours of last weekend", "2026-12-19", "2026-12-21", "last weekend"),
])
def test_a_period_told_by_its_days(text, start, end, label):
    """"Since 1 March 2025" was read as March 2025 alone, and "up to the end of June" as June."""
    found = said_period(text, date(2026, 12, 23))
    assert (found.start, found.end, found.label) == (start, end, label)


@pytest.mark.parametrize("text", ["between 3 and 14 hours", "I work from 9 to 5", "on 31 February", "between two clients", "from Leeds to York", "a meeting on 5 floors"])
def test_what_names_no_day_is_no_period(text):
    assert said_period(text, date(2026, 12, 23)) is None
