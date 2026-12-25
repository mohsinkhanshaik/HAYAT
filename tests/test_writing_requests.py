"""A piece of writing is written in the chat, by the brain, and is judged as one thing (app/intent/writing.py)."""
from __future__ import annotations

import pytest

from app.answers import required_topics
from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.intent.writing import piece_wanted, short_piece
from app.session import SessionState

# "Write me a four line poem about rain in the city" was planned as a computer task, and the planner made an invoice
# quote for a client called "Poem: Rain in the City" (live, 2026-12-09).
PIECES = [
    ("write me a four line poem about the sea at night", "poem"), ("write me a bedtime story about a hedgehog", "story"),
    ("write a two sentence apology to my neighbour", "apology"), ("create a workout plan for beginners", "workout plan"),
    ("write me a birthday message for my cousin", "message"), ("write a rhyming couplet about socks", "couplet"),
    ("make a joke about printers", "joke"), ("create a quiz about rivers", "quiz"), ("write an ode to toast", "ode"),
    ("come up with three names for a grey parrot", "names"), ("think of a gift for my aunt", "gift"),
    ("make up a game for kids in the car", "game"), ("draft a thank you note for my neighbour", "thank-you note"),
    ("write me a 6 week running plan", "running plan"), ("can you write a couple of jokes about mondays", "jokes"),
    ("hey hayat, could you please compose a lullaby for my niece", "lullaby"),
    ("write a movie script about a lost dog", "movie script"), ("give me a one-line caption for a sunset photo", "caption"),
    ("create five questions about photosynthesis", "questions"), ("write a press release for our charity run", "press release"),
    ("make a timeline of the french revolution", "timeline"), ("write a sick note for my teacher", "sick note"),
    ("Write two lines about moss", "lines"),
    # A comma between describing words does not end the phrase. "A short, menacing monologue" stopped at "a short", and
    # the planner made an invoice quote for a client called "Fantasy Novel - Villain Monologue" (dev-s5, 2026-12-19).
    ("Write a short, menacing monologue for the villain of my fantasy novel.", "monologue"),
    ("write a funny, warm, short poem about my cat", "poem"), ("create a quick, simple workout plan for beginners", "workout plan"),
    # Singular pieces (the sealed half, 2026-12-19: the planner wrote a file, then did nothing).
    ("Write a dark, tense paragraph describing a bank heist for my thriller novel.", "paragraph"),
    ("write an essay about tides", "essay"), ("write a summary of the french revolution", "summary"),
]


@pytest.mark.parametrize("text, piece", PIECES)
def test_a_piece_of_writing_is_written_in_the_chat(text, piece):
    assert piece_wanted(text) == piece
    intent = IntentRouter().route(text, SessionState())
    assert intent.intent is IntentKind.QUESTION and intent.classification_source == "creative_writing"


@pytest.mark.parametrize("text", [
    "create a quiz app", "write a python script that tells jokes", "create a folder called poems",
    "make a story video about a fox", "write a message to John on whatsapp", "make a plan", "create a task to call the bank",
    "write a note: buy milk", "make a chart of my spending", "create a website for my bakery",
    "give me the names of the files in docs", "tell me the title of this page", "make a backup of docs",
    "create a reminder for 5pm", "write a test for parser.py", "make a presentation about solar power",
    "create an invoice for Sam", "make it shorter", "create a calendar event for the story reading",
    "generate an image of a fox", "write hello to a.txt", "make a call to the dentist", "create a new project called Poems",
    "draw up a contract for my client", "create a database of stories", "make the window bigger", "make a screenshot",
    "write a line of python code", "write a caption for this photo", "create a summary of the meeting in notes.md", "what is a poem?", "",
    "write the code, then run it", "make a backup, then zip it",
])
def test_what_is_not_a_piece_of_writing_keeps_its_route(text):
    assert piece_wanted(text) == ""


@pytest.mark.parametrize("text", ["write a four line poem about tea and save it to tea.txt",
                                  "write me a birthday message for Ana and email it to her",
                                  "create a quote for Acme for 3 hours of work", "make a quote for a client for 250 dollars",
                                  "write a short, sad story, then save it to a file"])
def test_a_piece_with_a_destination_and_a_price_quote_stay_tasks(text):
    assert IntentRouter().route(text, SessionState()).classification_source != "creative_writing"


def test_a_short_piece_is_as_long_as_such_a_thing_is():
    assert short_piece("write a rhyming couplet about socks") and short_piece("give me a caption for a beach photo")
    assert not short_piece("write me a bedtime story about a hedgehog") and not short_piece("create a workout plan for beginners")


@pytest.mark.parametrize("text", [
    "write a birthday message for my cousin, funny but kind",
    "write a short speech for my sister's wedding, warm, not cheesy, and with one joke",
    "create a workout plan for beginners, three days a week, no equipment",
    "make me a packing list for a weekend in Oslo, light and practical",
    "write a product description for a wool blanket, cosy tone, two sentences",
    "Give me a shopping list for pancakes for four people, just the items with amounts.",
])
def test_how_it_should_be_is_not_a_second_thing_to_cover(text):
    # A good message says nothing about being "funny but kind": it was sent back for it and ended "I could not
    # properly cover: ..." (live, 2026-12-09).
    assert required_topics(text) == []


@pytest.mark.parametrize("text, piece", [
    ("Create a 4-week workout program for beginners", "workout program"), ("write a training program for my dog", "training program"), ("create a loyalty program for my cafe", "loyalty program"),
    ("make a training program that fits my schedule", "training program"), ("write a script for a youtube video about cats", "a script"), ("write a phone script for my sales calls", "phone script"),
    ("write a title for my YouTube video", "title"), ("write a program for my wedding ceremony", "a program"), ("write a training program in python", ""), ("write a script to rename my photos", ""),
    ("write code that sorts a list, with tests", ""), ("open youtube and write a comment", ""),
])
def test_a_program_or_a_script_in_words(text, piece):
    """A workout program was sent to the coding path and ended in an error, a video's script to the browser (live, 2026-12-24)."""
    assert piece_wanted(text) == piece


def test_a_second_request_is_still_one_to_cover():
    assert len(required_topics("write a thank you note to Ana and mention the flowers")) == 2
    assert len(required_topics("write me a 4 week running plan and explain why rest days matter")) == 2
    assert len(required_topics("give me a short explanation of taxation and tax evasion and tax returns")) == 3
