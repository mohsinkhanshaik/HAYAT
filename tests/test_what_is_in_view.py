"""Questions about what is in front of him are not sent to the web, and named files stay file work (9 December 2026).

"How much does each one cost per GB?" after two phone plans he had just typed out, and "how much is left for food per
day if the trip is 7 days?", were searched on the web; "Without changing anything in src/report: what does render()
print for ...?" was too (field exam).
"""
from __future__ import annotations

import pytest

from app.intent.live_web import asks_about_what_is_in_view, asks_what_it_costs, needs_live_web
from app.intent.local_files import local_work_request, named_folder
from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.session import SessionState


@pytest.mark.parametrize("text", [
    "How much does each one cost per GB?", "so how much is it per person?", "how much would the cheaper one cost me over a year?",
    "how much is left for food per day if the trip is 6 days?", "What is left after the rent?", "how much do they cost together?",
    "how much does the second one come to with tax?", "what would both cost?", "how much do you charge?",
    "what's the price of each per week?", "what are the prices of the two?", "what's the cost of each one?",
    "what's the price of one?", "what's the price of one per week?", "what's the difference?", "how much is the total if we take three?", "what's the difference between them?",
    "what is the total per month?", "how much is the rest per day?", "what's the difference between the two over a year?",
])
def test_the_price_of_something_only_the_conversation_names_is_worked_out_here(text):
    assert asks_about_what_is_in_view(text) and not asks_what_it_costs(text)
    assert IntentRouter().route(text, SessionState()).intent is not IntentKind.RESEARCH


@pytest.mark.parametrize("text", [
    "how much is a return flight to Rome?", "How much does a new clutch cost?", "how much does it cost to rent a car in Paris?",
    "how much are concert tickets these days?", "how much does the Steam Deck cost?",
    "how much does it cost, about the PlayStation 5", "what's the price of gold?", "what is the price of it, about Fairphone 6",
    "what's the price of one bitcoin?", "what are the prices of one bedroom flats in Leeds?", "what's the price of the first iPhone today?", "what are the prices of all Tesla models?",
    "What is the difference between the price of gold and silver?", "what's the difference between gold price and silver price",
])
def test_the_price_of_something_he_names_is_still_looked_up(text):
    assert not asks_about_what_is_in_view(text)
    assert needs_live_web(text) is not None


@pytest.mark.parametrize("text, path", [
    ("Without changing anything in work/report_2: what does render() print for an empty list?", "work/report_2"),
    ("Without changing anything in app/voice: what does stop() do?", "app/voice"),
    ("Looking at notes/plan.md, how many tasks are still open?", "notes/plan.md"),
    ("In shop/report.py, what does summary(days, needs) return?", "shop/report.py"),
    ("Read tools/box.py and tell me why total() crashes, but don't fix it", "tools/box.py"),
])
def test_a_question_about_named_files_reads_them_and_changes_nothing(text, path):
    work = local_work_request(text)
    assert work and path in work["paths"] and work.get("read_only") is True


def test_saying_what_not_to_change_does_not_make_the_rest_read_only():
    work = local_work_request("fix shop/report.py but do not change the tests")
    assert work and not work.get("read_only")


def test_a_slash_between_words_is_not_a_folder():
    assert local_work_request("What does either/or mean, and how is and/or used?") is None


def test_a_call_is_code_and_a_plural_is_not():
    assert local_work_request("In shop/report.py, what does summary(days, needs) return?")["coding"] is True
    assert local_work_request("list the name(s) in docs/people.txt")["coding"] is False


@pytest.mark.parametrize("words, folder", [
    ("in the folder notes/trips", "notes/trips"), ("in the docs folder", "docs"), ("inside docs/sub", "docs/sub"),
    ("from the folder called old", "old"), ("in docs/plan.txt", ""), ("in the same folder", ""), ("in a minute", ""),
])
def test_a_folder_named_in_words_is_read_the_same_everywhere(words, folder):
    assert named_folder(words) == folder


def test_his_own_folders_are_the_ones_in_his_home():
    from pathlib import Path

    assert named_folder("save it on my desktop") == named_folder("in my desktop folder") == (Path.home() / "Desktop").as_posix()


@pytest.mark.parametrize("text, his", [("Which planet in our solar system has the most moons?", False),
                                       ("how many people live on our planet?", False), ("how many of us are going?", True),
                                       ("how many people are on our team, counting me?", True)])
def test_our_solar_system_is_everybodys_and_our_team_is_his(text, his):
    assert (needs_live_web(text) is None) is his
