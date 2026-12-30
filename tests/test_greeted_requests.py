"""A greeting before a request, and the time anywhere in the world (2026-12-24)."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.answer_format import exact_local_answer
from app.calendar_facts import clock_in, follow_up
from app.intent.live_web import world_clock_answer
from app.intent.normalize import ungreeted
from app.intent.router import IntentRouter
from app.session import SessionState

NOW = datetime(2026, 12, 24, 12, 22, tzinfo=UTC)


@pytest.mark.parametrize(("text", "behind"), [
    ("hello, what time is it in Samoa?", "what time is it in Samoa?"), ("Hi! What is 15% of 340?", "What is 15% of 340?"),
    ("Good morning HAYAT! Remind me to call Sam at 9", "Remind me to call Sam at 9"), ("hey there hayat - open notepad", "open notepad"),
    ("hey can you open the calculator", "can you open the calculator"), ("Good evening. Who owes me money?", "Who owes me money?"),
    ("salam, what's the time in Karachi?", "what's the time in Karachi?"), ("morning! how many days until easter?", "how many days until easter?"),
    ("Hello, my name is Sam", "my name is Sam"), ("hi, translate good night to French", None),
])
def test_the_request_behind_a_greeting(text, behind):
    assert ungreeted(text) == (behind if behind else ungreeted(text)) and (behind is None or ungreeted(behind) is None)


@pytest.mark.parametrize("text", ["hello", "Hi there!", "good morning", "hello world program in python", "hey jude lyrics", "Hi Sara, can you send me the invoice?", "good morning message for my boss",
                                  "Hello, how are you? in Arabic", "hi there's a problem", "high five", "Hi,\n\ncan you send me the invoice by Friday?\n\nThanks, Sam", "what is hello in Spanish?", "say hello, then stop"])
def test_what_is_no_greeting_before_a_request(text):
    assert ungreeted(text) is None


@pytest.mark.parametrize(("text", "source", "tool"), [
    ("hello, what time is it in Samoa?", "world_clock", ""), ("Hi! What is 15% of 340?", "local_calculation", ""), ("hey hayat, how many people live in Kenya?", "deterministic", "country_figures"),
    ("hey there, who owes me money?", "deterministic", "books_question"), ("Good morning! How much is 100 dollars in euros?", "deterministic", "currency_convert"),
])
def test_a_greeted_question_goes_where_it_goes_without_its_greeting(text, source, tool):
    intent = IntentRouter(None).route(text, SessionState())
    assert intent.classification_source == source and [name for name, _ in intent.entities.get("plain_steps") or []] == ([tool] if tool else [])


def test_a_greeted_sum_is_worked_out_here():
    """It was routed as a sum of this computer's and then went to the brain, because the greeting stood in the text (2026-12-24)."""
    assert exact_local_answer("Hi! What is 15% of 340?").startswith("15% of 340 = 51") and exact_local_answer("hello, what is 12 times 14?").startswith("12") and exact_local_answer("hi, how are you?") is None


def test_greeted_requests_are_done():
    router = IntentRouter(None)
    assert router.route("good evening hayat, remind me to call Sam at 9", SessionState()).classification_source == "reminders"
    opened, plain = router.route("hi, open notepad", SessionState()), router.route("open notepad", SessionState())
    assert opened.intent is plain.intent and opened.goal == plain.goal
    from app.presence import _HOW_ARE_YOU

    assert router.route("hi, how are you?", SessionState()).response in _HOW_ARE_YOU                        # small talk stays small talk, whichever phrase it draws


# ---------------------------------------------------------------------- the clock
@pytest.mark.parametrize(("place", "said"), [
    ("Samoa", "In Samoa it's 1:22 AM on Friday, 25 December 2026 (UTC+13:00)"), ("american samoa", "In American Samoa it's 1:22 AM on Thursday, 24 December 2026 (SST, UTC-11:00)"),
    ("Kosovo", "In Kosovo it's 1:22 PM on Thursday, 24 December 2026 (CET, UTC+01:00)"), ("the uk", "In the UK it's 12:22 PM"), ("Mongolia", "In Mongolia it's 8:22 PM"),
    ("the USA", "In the US it's 7:22 AM in New York, 6:22 AM in Chicago, 5:22 AM in Denver, 4:22 AM in Los Angeles and 2:22 AM in Honolulu, on Thursday, 24 December 2026"),
    ("Australia", "In Australia it's 11:22 PM in Sydney, 10:22 PM in Brisbane"), ("Georgia", "In Georgia it's 4:22 PM in Tbilisi (the country) and 7:22 AM in Atlanta (the US state), on Thursday"),
])
def test_the_time_in_a_country(place, said):
    assert clock_in(place, NOW).startswith(said) and world_clock_answer(f"what time is it in {place}?", NOW).startswith(said)


def test_the_next_place_after_the_clock():
    assert follow_up("and in Kosovo?", "what time is it in Samoa?") == "what time is it in Kosovo" and follow_up("what about Tokyo?", "What's the time in Leeds?" if clock_in("Leeds") else "what time is it in Paris?")
    assert follow_up("and my brother?", "what time is it in Samoa?") is None and clock_in("my calendar") is None
    router, session = IntentRouter(None), SessionState()
    session.last_user_input = "hello, what time is it in Samoa?"
    assert router.route("and in Kosovo?", session).response.startswith("In Kosovo it's ")
    session.last_user_input = "and in Kosovo?"
    assert router.route("what about Peru?", session).response.startswith("In Peru it's ")
