"""Figures of an answer that stand in none of its results (app/figures.py)."""
from __future__ import annotations

import pytest

from app.figures import unfounded

SOURCES = ["From June 2026 a visit costs 335.", "7 visits a month, 80 for materials", "2425\n6265\n", "share 0.3871, mean 1234.5678"]


def test_a_figure_that_was_copied_wrongly_is_found():
    """The program printed 2425 and the reply said 2,495 (exam, 28 December 2026)."""
    assert unfounded("You charge 2,495 in August 2026 (7 visits × 335 + 80 materials), and the total is 6,520.", SOURCES) == ["2,495", "6,520"]
    assert unfounded("You charge **£2,425** in August 2026 and £6,265 in total.", SOURCES) == []


@pytest.mark.parametrize("reply", [
    "The share is 38.7 % and the mean 1,234.57, about 1,235.",                       # rounded, or written as a percentage
    "It comes to 7 × 335 + 80 = 2,425, so 3,840 before that: 6,265 − 2,425.",        # follows from two other figures
    "That is roughly 2,500 a month, in 2026, from 10:30 on.",                        # about, a year, a time
    "There are 12 of them, in 3 folders.",                                           # small counts
    "```python\nprint(98765)\n```\nThat prints the total, 6265.",                    # code is no claim
    "Three visits at 335 make 1,005: 3 × 335 = 1,005.",                              # the sum stands there, and is checked by app/sums.py
])
def test_what_follows_from_the_results_is_left_alone(reply):
    assert unfounded(reply, SOURCES) == []


def test_without_any_figure_in_the_results_nothing_is_compared():
    assert unfounded("It has 1,250 rooms.", ["The hotel is large."]) == []


def test_amounts_given_in_thousands_may_be_told_in_full():
    """"315" in a table whose note says "all amounts are in thousands" is 315,000: asked about it, the brain had to say OK once more (practice, 28 December 2026)."""
    table, note = "category,amount\nsoftware,315\nrent,215\n", "costs.csv was moved. All amounts are in thousands: 5 means 5000."
    assert unfounded("Software cost most, 315,000; rent was 215,000.", [table, note]) == []
    assert unfounded("Software cost most, 351,000.", [table, note]) == ["351,000"]
    assert unfounded("Software cost most, 315,000.", [table]) == ["315,000"]


def test_the_price_of_something_else_in_a_pasted_text(tmp_path):
    """The same look as for files that were read (tests/test_hands.py): the machine's price is no price of a filter."""
    from tests.test_code_examples import _chat

    asked = ("Here is what I have on our air cleaner. What does a new filter cost?\n\nDelivery note\nTarvel air cleaner, 1 piece, 389.00.\nDelivered on 4 November 2026.\n"
             "The guarantee is 7 years from the day of delivery.\nThe filter has to be changed every 5 months.")
    right = "The papers don't say what a filter costs. The 389.00 is the price of the air cleaner."
    chat, model, _memory = _chat(tmp_path, "A new filter costs 389.00.", right)
    assert chat.reply(asked) == right
    assert "That line says nothing of a new filter" in model.calls[1][-1].content and "Tarvel air cleaner, 1 piece, 389.00." in model.calls[1][-1].content


def test_the_price_of_something_else_in_a_file_that_was_only_read():
    """The short way that reads one file and answers from it looks as well."""
    from types import SimpleNamespace

    from app.assistant import AssistantService

    asked = []

    class Brain:
        def generate(self, messages, **_more):
            asked.append(messages)
            return SimpleNamespace(content="A new filter costs 389.00." if len(asked) == 1 else "delivery.txt gives no price for a filter.")

    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(model=Brain())
    goal = "What does a new filter cost? It should be in work/delivery.txt"
    history = [{"tool": "read_file", "arguments": {"path": "work/delivery.txt"}, "verification": {"passed": True},
                "result": {"success": True, "output": {"path": "work/delivery.txt", "content": "Tarvel air cleaner, 1 piece, 389.00.\nDelivered on 4 November 2026.\n"}}}]
    assert service._answer_from_observations(SimpleNamespace(goal=goal, entities={"local_work": True}), SimpleNamespace(history=history)) == "delivery.txt gives no price for a filter."
    assert len(asked) == 2 and "which says nothing of a new filter" in asked[1][0]["content"]
