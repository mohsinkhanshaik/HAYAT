"""A date the owner states is counted on the calendar, not estimated (backlog item 15, 2026-11-29).

Told "My exam is on 3 March 2027." on 29 November 2026, the brain answered "That's about four months away"; it was 94
days. A count he asks for was already exact (app/dates.recalled_date_note); a distance he did not ask for is now too.
"""
from __future__ import annotations

from datetime import date

import pytest

from app.dates import stated_date_note
from tests.test_memory_recall_2026_11_29 import _prompt

TODAY = date(2026, 11, 29)


@pytest.mark.parametrize("told, counted", [
    ("My exam is on 3 March 2027.", "Wednesday, 3 March 2027 is 94 days from today (Sunday, 29 November 2026), which "
                                    "is 3 months and 3 days. If you mention how far away it is"),
    ("I was born on 3 March 1990.", "13,420 days before today (Sunday, 29 November 2026), which is 36 years, 8 months "
                                    "and 26 days. If you mention how long ago it was"),
    ("My flight is on 6 December 2026.", "is 7 days from today (Sunday, 29 November 2026), which is 1 week."),
    ("Esra's birthday is on 14 August.", "Saturday, 14 August 2027 is 258 days from today"),       # the next one
    ("We moved here on 29 February 2024.", "1,004 days before today (Sunday, 29 November 2026), which is 2 years and "
                                           "9 months."),
    ("The deadline is today, 29 November 2026.", "Sunday, 29 November 2026 is today."),
])
def test_a_stated_date_is_counted_from_today(told, counted):
    assert counted in stated_date_note(told, TODAY)


@pytest.mark.parametrize("text", [
    "My exam is on 3 March 2027 and the results come on 1 April 2027.",     # two dates: which one is unclear
    "When is my exam?", "How many days until 3 March 2027?",                # questions are answered elsewhere
    "I like apples.", "",
])
def test_other_messages_get_no_count(text):
    assert stated_date_note(text, TODAY) is None


def test_the_count_reaches_the_brain(tmp_path):
    notes = _prompt(tmp_path, [], "My exam is on 3 March 2099.")
    assert any(note.startswith("Counted on the calendar: Tuesday, 3 March 2099 is") and "days from today" in note
               for note in notes)
