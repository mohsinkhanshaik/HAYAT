"""A reply never ends in a promise that nothing keeps (app/empty_promise.py)."""
from __future__ import annotations

import pytest

from app import empty_promise
from app.empty_promise import promised, without
from tests.test_exact_working import Brain, conversation

FOUND = ("Let me check the expenses file to answer that.\n\nLooking at your `expenses.xlsx` from earlier, it has 210 rows. Let me pull out the monthly totals for 2026.\n\n"
         "I need to actually run a query on that spreadsheet to get you the real numbers. Give me one moment.")


@pytest.mark.parametrize("text", [
    FOUND, "Let me check that for you.", "Sure! I'll look that up right now.", "One moment please...", "Good question. Hold on while I open the file.", "I will get back to you with the figures.",
    "The file has 40 rows. Let me count them for you.", "Give me a second. Be right there!", "I’ll run the numbers now.", "Okay, let me take a closer look.", "Bear with me while I read it.",
    "That depends on the year. I'm going to check the latest figures.", "Just a moment.", "Let me go check.",
])
def test_a_promise_at_the_end_is_seen(text):
    assert promised(text)


@pytest.mark.parametrize("text", [
    "The total is €9,001.08.", "Let me check the units first. A mile is 1.609 km, so it is 8.05 km.", "Let me calculate: 5 × 3 = 15.", "I'll look at it once you've pasted the text.", "Send me the file and I'll analyse it.",
    "Let me know if you want more detail.", "Want me to check that?", "I'll look forward to it!", "Hold on to your receipts.", "I'll run through the steps: first the flour, then the eggs.", "Stand by your friends.",
    "One moment can change a life.", "He said: “Give me a moment.”", "If you like, I'll check the weather too.", "```\nlet me check\n```", "You can check it in Settings.", "", "Let me look into your eyes, he said, and she smiled. They married in May.",
])
def test_other_endings_are_left_alone(text):
    assert not promised(text), promised(text)


def test_words_written_for_someone_else_may_promise():
    draft = "Hi Sam,\n\nThanks for the figures. I'll check them and get back to you."
    assert promised(draft) and not promised(draft, "write a short reply to Sam") and not promised("Give me one moment.", "let's role-play: you are a waiter")


def test_what_is_left_without_it():
    assert without("The file has 40 rows and four columns. Let me count them for you.") == "The file has 40 rows and four columns."
    assert without(FOUND).endswith("Looking at your `expenses.xlsx` from earlier, it has 210 rows.")
    assert without("Let me check. One moment!") == "" and without("It is Paris, the capital of France.") == "It is Paris, the capital of France."


def test_the_brain_is_asked_once_more(tmp_path):
    brain = Brain("", "Let me look that up. Give me one moment.", "Otters hold hands so that they don't drift apart while they sleep.")
    service, _memory = conversation(tmp_path, brain, compute=False)
    assert "drift apart" in service.reply("why do otters hold hands?", ["NORMAL"])
    assert any(empty_promise.AGAIN == str(message.content) for call in brain.calls for message in call)


def test_two_promises_leave_a_plain_word(tmp_path):
    brain = Brain("", "Let me look that up. Give me one moment.", "Let me check that for you.")
    service, _memory = conversation(tmp_path, brain, compute=False)
    assert service.reply("why do otters hold hands?", ["NORMAL"]) == empty_promise.NOTHING_DONE
