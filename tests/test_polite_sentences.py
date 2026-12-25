"""A request inside a polite or roundabout sentence reaches the same tool as the plain request (app/intent/framing.py), and what is no request stays with the brain.

Made-up details throughout. Every case was seen or tried on 2026-12-24: of 306 such sentences 187 missed the tool that the plain request reaches."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.answer_format import exact_local_answer
from app.calendar_facts import hours_between
from app.intent.framing import unframed
from app.intent.live_web import is_local_clock_question
from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.session import SessionState


@pytest.fixture(scope="module")
def router() -> IntentRouter:
    return IntentRouter(None)


def _goes(router: IntentRouter, text: str) -> tuple:
    intent = router.route(text, SessionState(), allow_model=False)
    known = intent.entities or {}
    return intent.intent, known.get("modality") or "", tuple(name for name, _ in known.get("plain_steps") or []), bool(intent.response)


#: (asked directly, inside "tell me ...", as a thing to look at)
ASKED = [("what's the weather in Oslo?", "what the weather is in Oslo", "the weather in Oslo"), ("what time is it in Oslo?", "what time it is in Oslo", "the time in Oslo"),
         ("how much is 100 dollars in euros?", "how much 100 dollars is in euros", "the value of 100 dollars in euros"), ("what's the price of gold?", "what the price of gold is", "the gold price")]
BEFORE = ["can you tell me {1}?", "could you please tell me {1}?", "tell me {1}", "do you know {1}?", "do you happen to know {1}?", "any idea {1}?", "I want to know {1}", "I'd like to know {1}", "I need to know {1}", "I wonder {1}",
          "I was wondering {1}", "I was wondering if you could tell me {1}", "find out {1}", "let me know {1}", "can you check {1}?", "please check {1}", "show me {1}", "tell me {2}", "check {2}", "can you get me {2}?", "I need {2}", "what about {2}?",
          "I'm curious about {2}"]
AROUND = ["{0} please", "{0} thanks", "{0} right now", "{0} thank you so much", "please, {0}", "quick question: {0}", "tell me, {0}", "can I ask you something? {0}", "{0} I'm curious"]


@pytest.mark.parametrize("frame", BEFORE + AROUND)
def test_a_question_keeps_its_tool_inside_a_polite_sentence(router, frame) -> None:
    for asked in ASKED:
        assert _goes(router, frame.format(*asked)) == _goes(router, asked[0]), frame.format(*asked)


@pytest.mark.parametrize("frame", ["{0} please", "please {0}", "can you {0}?", "could you {0} for me?", "would you mind to {0}?", "would you {0} please?", "I want you to {0}", "I need you to {0}", "I'd like you to {0}", "go ahead and {0}",
                                   "just {0}", "{0} for me", "{0} now", "{0} thanks", "let's {0}", "I was wondering if you could {0}"])
def test_something_to_do_is_done_and_not_talked_about(router, frame) -> None:
    for request in ("open calculator", "remind me to call Sam at 5pm", "set a timer for 10 minutes", "take a screenshot"):
        assert _goes(router, frame.format(request)) == _goes(router, request), frame.format(request)


def test_would_you_mind_opening_it(router) -> None:
    assert _goes(router, "would you mind opening calculator?") == _goes(router, "open calculator")
    assert _goes(router, "would you mind setting a timer for 10 minutes?") == _goes(router, "set a timer for 10 minutes")
    assert unframed("would you mind waiting a minute?") == []


@pytest.mark.parametrize("text", ["can you speak Turkish?", "can you set timers?", "can you draw?", "can you check spelling?", "can you turn water into wine?"])
def test_a_question_about_an_ability_stays_one(router, text) -> None:
    assert router.route(text, SessionState(), allow_model=False).control == "CAPABILITY"


@pytest.mark.parametrize("text", [
    "I want to know why the sky is blue", "tell me a story", "do you know how to open the calculator?", "do you know what I mean?", "can you tell me how to set a timer for 10 minutes on my phone?", "tell me how to delete a file in Windows",
    "I wonder if I should call her tomorrow", "I need a break", "I want to see the doctor tomorrow at 5", "I'd like you to be honest with me", "let me know when you are done", "see you at 5pm", "any idea why my cat sneezes?", "give me a hint",
    "show me how to tie a tie", "would you mind if I smoke?", "please be careful with the vase", "just thinking about the weather", "go ahead and laugh", "question: what is the meaning of life?", "it costs 100 dollars, thanks", "the time is now",
    "I have to check my mail", "do you know the way to San Jose?", "do you know the difference between a llama and an alpaca?", "I want my money back", "tell me the time you were happiest", "show me the money", "find the odd one out: apple, pear, carrot",
    "I want an alarm system for my house", "you know what I mean", "do you know how many people live in fear?"])
def test_ordinary_talk_goes_where_it_went(router, text) -> None:
    whole = router._route(text, SessionState(), allow_model=False)
    found = router.route(text, SessionState(), allow_model=False)
    assert (found.intent, found.control, (found.entities or {}).get("modality"), found.response) == (whole.intent, whole.control, (whole.entities or {}).get("modality"), whole.response)


@pytest.mark.parametrize("text, plain", [
    ("can you tell me if my computer is safe?", "is my computer safe?"), ("do you know when the sun sets today?", "when does the sun set today?"), ("do you know what my next reminder is?", "what is my next reminder?"),
    ("can you find me a job as a nurse in Leeds?", "find me a nurse job in Leeds"), ("can you help me find a job?", "find a job"), ("I'm looking for a job as a nurse", "I want a nurse job"), ("search for a job as a cook", "find a cook job"),
    ("can you turn the volume up?", "turn the volume up"), ("can you turn the volume up a bit please?", "turn the volume up a bit"), ("would you mind turning the volume down?", "turn the volume down"), ("can you close all windows please?", "close all windows"),
    ("do you know if it will rain in Oslo tomorrow?", "will it rain in Oslo tomorrow?"), ("can you tell me what's in the news?", "what's in the news?"), ("I'd like to know what I spent on ink last month", "what did I spend on ink last month?")])
def test_everyday_ways_to_ask_for_it(router, text, plain) -> None:
    assert _goes(router, text) == _goes(router, plain) and router.route(text, SessionState(), allow_model=False).control != "CAPABILITY"


def test_a_job_as_something_is_that_job() -> None:
    from app.jobs.tools import job_request

    assert job_request("find me a job as a nurse in Leeds") == {"tool": "job_search", "arguments": {"query": "nurse", "location": "Leeds"}}
    for text in ("my last job as a nurse in Leeds was hard", "I want to work as a painter", "I work as a cook"):
        assert job_request(text) is None, text


@pytest.mark.parametrize("text", ["can you help me?", "please help me", "can you control the computer?", "can you access the camera?", "can you sing please?"])
def test_asking_for_help_is_no_order(router, text) -> None:
    assert router.route(text, SessionState(), allow_model=False).control == "CAPABILITY"


@pytest.mark.parametrize("text", ["can you change it for me?", "could you do that again for me?", "can you explain it again, thanks"])
def test_what_refers_back_is_read_with_the_talk(router, text) -> None:
    assert router._unframed(text, SessionState()) is None


def test_an_alarm_that_is_needed_is_set(router) -> None:
    for text in ("I want an alarm at 7", "I need an alarm for 7", "I'd like a timer for 10 minutes", "I want a reminder at 5 to call Sam"):
        assert (router.route(text, SessionState(), allow_model=False).entities or {}).get("reminder"), text
    assert "How long" in router.route("I need a timer", SessionState(), allow_model=False).response


@pytest.mark.parametrize("text", ["can you remember what I told you yesterday?", "remember what I said about the bakery?", "remember when we talked about the bakery?", "can you remember my sister's name?", "remember who I am", "remember why we moved",
                                  "remember my birthday?", "remember where I put the keys"])
def test_a_question_about_what_is_kept_is_not_kept_itself(router, text) -> None:
    intent = router.route(text, SessionState(), allow_model=False)
    assert intent.intent is IntentKind.MEMORY and intent.entities == {"operation": "recall"}


@pytest.mark.parametrize("text, fact", [
    ("remember my locker code is 5008", "my locker code is 5008"), ("can you remember that I like tea?", "I like tea"), ("could you remember I hate coriander?", "I hate coriander"), ("can you remember to water the plants?", "to water the plants"),
    ("remember what to buy: milk, eggs", "what to buy: milk, eggs"), ("remember where I parked: level 3", "where I parked: level 3"), ("remember when Sam comes I have to pay him", "when Sam comes I have to pay him"),
    ("remember my birthday: 5 May", "my birthday: 5 May"), ("remember my dentist appointment on 5 May", "my dentist appointment on 5 May")])
def test_what_is_to_be_kept_is_kept_without_the_question_mark(router, text, fact) -> None:
    intent = router.route(text, SessionState(), allow_model=False)
    assert intent.intent is IntentKind.MEMORY and intent.entities == {"fact": fact}


@pytest.mark.parametrize("text", ["what is the date of the Battle of Hastings?", "what is the time you were happiest?", "what's the day of the week on 5 May 2027?", "what time is it on the East Coast?", "what time is it where Sam lives?", "what's the day of the wedding?",
                                  "what is the day after tomorrow?"])
def test_another_day_or_place_is_not_the_clock_here(text) -> None:
    assert not is_local_clock_question(text)


@pytest.mark.parametrize("text", ["what time is it", "what's the time?", "what is the time for me?", "what's the date?", "what day is it today?", "what's the day of the week?", "what time is it right now?"])
def test_the_clock_here_still_answers(text) -> None:
    assert is_local_clock_question(text)


@pytest.mark.parametrize("text, said", [
    ("can you tell me what 15% of 340 is?", "51"), ("I'd like to know what 12 squared is", "144"), ("what is 15% of 80, thanks", "12"), ("any idea what 5 miles is in km?", "8.0467 km"), ("can you tell me if 17 is a prime number?", "Yes, 17 is a prime"),
    ("could you please tell me how many r's are in strawberry?", "3 times"), ("what's the day of the week on 5 May 2027?", "Wednesday"), ("what's the time difference between Oslo and Tokyo?", "Tokyo is"),
    ("can you tell me the time difference between Oslo and Tokyo?", "Tokyo is")])
def test_an_exact_answer_is_given_inside_a_polite_sentence_too(text, said) -> None:
    assert said in (exact_local_answer(text) or "")


@pytest.mark.parametrize("text", ["tell me a story about 15 cats", "I want to know if 3 people can carry a piano", "do you know the 7 wonders of the world?", "how many hours is Tokyo from London?", "is my team ahead of yours?", "how far behind is the project?",
                                  "what's the time difference between a cat and a dog?"])
def test_what_only_looks_like_a_sum_is_none(text) -> None:
    assert exact_local_answer(text) is None


NOW = datetime(2026, 12, 24, 15, 35, tzinfo=timezone(timedelta(hours=-8)))


@pytest.mark.parametrize("text, said", [
    ("what's the time difference between Oslo and Tokyo?", "Tokyo is 8 hours ahead of Oslo right now. It's 8:35 AM on Friday in Tokyo and 12:35 AM on Friday in Oslo. From 28 March 2027 it's 7 hours, when the clocks change in Oslo."),
    ("how far ahead is India of the UK?", "India is 5 hours 30 minutes ahead of the UK right now. It's 5:05 AM on Friday in India and 11:35 PM on Thursday in the UK. From 28 March 2027 it's 4 hours 30 minutes, when the clocks change in the UK."),
    ("what's the time difference between New York and London?", "London is 5 hours ahead of New York right now. It's 11:35 PM on Thursday in London and 6:35 PM on Thursday in New York. From 14 March 2027 it's 4 hours, when the clocks change in New York."),
    ("time difference between Paris and Berlin", "Berlin has the same time as Paris right now. It's 12:35 AM on Friday in Berlin and 12:35 AM on Friday in Paris."),
    ("is Lisbon ahead or behind Madrid?", "Lisbon is 1 hour behind Madrid right now."), ("how many hours ahead is Nepal of India?", "Nepal is 15 minutes ahead of India right now."),
    ("time difference between India and the US", "- New York is 10 hours 30 minutes behind India\n- Chicago is 11 hours 30 minutes behind India")])
def test_hours_between_two_places(text, said) -> None:
    assert said in hours_between(text, NOW)


def test_hours_between_unknown_places_are_left_alone() -> None:
    for text in ("time difference between the US and Canada", "time difference between Oslo and Atlantis", "time difference between Oslo and Oslo", "how far is Tokyo from London?"):
        assert hours_between(text, NOW) is None


@pytest.mark.parametrize("now", [
    datetime(2026, 12, 25, 7, 28, tzinfo=timezone.utc),
    datetime(2026, 12, 24, 23, 28, tzinfo=timezone(timedelta(hours=-8))),                    # the same moment, seen from California
    datetime(2026, 12, 25, 0, 5, tzinfo=timezone.utc),
])
def test_the_day_the_clocks_change_is_the_day_in_that_place(now) -> None:
    """On the owner's screen Oslo's clocks changed on "27 March 2027": Sunday the 28th is still the 27th in California (24 December 2026)."""
    assert "From 28 March 2027 it's 7 hours, when the clocks change in Oslo." in hours_between("what's the time difference between Oslo and Tokyo?", now)
    assert "From 4 April 2027" in hours_between("what's the time difference between London and Sydney?", now) or "From 28 March 2027" in hours_between("what's the time difference between London and Sydney?", now)


@pytest.mark.parametrize("text, leans", [
    ("can you tell me what time it is in Oslo?", False), ("do you know what day it is in Tokyo?", False), ("can you tell me what time it is?", False), ("tell me how cold it is in Oslo", False),
    ("what time is it in Oslo?", False), ("can you tell me what it is?", True), ("do you know how much it is?", True),
])
def test_a_question_about_the_clock_does_not_belong_to_the_talk_before(text, leans) -> None:
    """After "ok, what's the weather in Leeds?" the question about Oslo's time was read "..., about the weather in Leeds"."""
    from app.topics import leans_on_topic

    assert bool(leans_on_topic(text)) is leans
