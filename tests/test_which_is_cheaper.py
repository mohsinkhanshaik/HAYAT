"""A reply never praises the dearer of two costs for what it saves (app/which_is_cheaper.py)."""
from __future__ import annotations

import pytest

from app.which_is_cheaper import right_way_round


@pytest.mark.parametrize("said, right", [
    ("Over a year, the 50 GB plan costs $774 while the 10 GB plan costs $295.20 — so the bigger plan saves you about $478.80 annually if you actually use all that data.\n\nBut look at your use first.",
     "Over a year, the 50 GB plan costs $774 while the 10 GB plan costs $295.20 — so the 10 GB plan is $478.80 cheaper.\n\nBut look at your use first."),
    ("The day pass costs 30 and the single tickets cost 24. You'd save 6 credits with the day pass.", "The day pass costs 30 and the single tickets cost 24. The single tickets are 6 credits cheaper."),
    ("The first plan costs $774 and the second plan costs $295.20, so the first one saves you $478.80.", "The first plan costs $774 and the second plan costs $295.20, so the second plan is $478.80 cheaper."),
])
def test_the_dearer_one_does_not_save(said, right):
    """Live on 29 December 2026, and once in the practice: both costs and the difference right, the advice the wrong way round."""
    assert right_way_round(said) == right


@pytest.mark.parametrize("said", [
    "Kestrel costs $97 a month and Brisk costs $9.70. So Brisk saves you $87.30 a month.", "The single rides cost 12. The day pass costs 11, so the day pass is 1 cheaper.",
    "Lumo costs $1.55 per GB. Kestrel costs $0.40 per GB. Kestrel is cheaper by $1.15 per GB.", "The old boiler costs 900 a year and the new one costs 640. The old boiler doesn't save you 260.",
    "The big box costs 12 and the small box costs 5. The big box saves you trips.", "Rent costs 900, food costs 300 and the car costs 200. Rent saves you 600.", "Want me to save that to plan_81?",
    "```\nprint('the 50 GB plan costs 774, the 10 GB plan costs 295.20, the 50 GB plan saves 478.80')\n```"])
def test_what_is_right_or_cannot_be_told_stays(said):
    assert right_way_round(said) == said
