"""An amount keeps the period it was given for (app/given_period.py)."""
from __future__ import annotations

import pytest

from app.given_period import in_its_period
from tests.test_core_brain import assistant as assistant  # noqa: F401 (the fixture)
from tests.test_core_brain import runtime as runtime  # noqa: F401

PLANS = "I'm choosing between two phone plans: Kestrel is $64.50 a month for 50 GB, and Brisk is $24.60 for 10 GB."


@pytest.mark.parametrize("said, reply, right", [
    (PLANS, "Kestrel costs $39.90 more per year than Brisk.", "Kestrel costs $39.90 more per month than Brisk."),
    (PLANS, "You save **$39.90 a year** with Brisk.", "You save **$39.90 a month** with Brisk."),
    ("rent is 900 euros a month and food about 300 euros a month", "Together that is 1,200 euros a week.", "Together that is 1,200 euros a month."),
    ("The gym is £8/week.", "At £8/month it is a bargain.", "At £8/week it is a bargain."),
])
def test_the_period_the_amounts_were_given_for_stands(said, reply, right):
    assert in_its_period(reply, [said]) == right


@pytest.mark.parametrize("said, reply", [
    (PLANS, "Kestrel costs $39.90 more a month, which is $478.80 a year."),                                     # worked out for a year, and right
    ("Netflix is $10 a month, the yearly plan $120.", "At $10 a month you pay $120 a year either way."),        # 120 a year follows from 10 a month
    ("I pay $30 a month for the phone and $90 a year for the cloud.", "The cloud costs $90 a year."),            # two periods were named
    ("How much does the average American spend on coffee?", "About $1,100 a year."),                             # nothing given
    ("I earn $3,000 a month.", "A tenth of that is $300 a month; the median is about $5,000 a month."),
    ("The pass is $60 a month.", "I bought mine for $60 a year ago."),                                          # a year ago is no period
    ("Kestrel is $64.50 a month.", "```\nprint('$64.50 a year')\n```"),
])
def test_what_is_right_or_not_certain_is_left_alone(said, reply):
    assert in_its_period(reply, [said]) == reply


def test_a_figure_read_elsewhere_for_that_period_counts():
    said, reply = ["Kestrel is $64.50 a month."], "The repair cover is $64.50 a year."
    assert in_its_period(reply, said, seen="Repair cover: $64.50 per year") == reply and in_its_period(reply, said) != reply


def test_a_whole_turn_tells_the_difference_for_the_right_period(assistant):
    a = assistant("Kestrel costs $39.90 more per year than Brisk. If you stay under 10 GB, take Brisk.")
    assert a.say(PLANS).startswith("Kestrel costs $39.90 more per month than Brisk.")
