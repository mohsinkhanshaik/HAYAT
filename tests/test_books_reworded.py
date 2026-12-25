"""The business in the owner's own words: the brain picks one of HAYAT's sentences, code checks it (app/books_reworded.py, app/books_advice.py).

The sentences are from a talk that went wrong on 2026-12-24: hours, payments and purchases were chatted about and noted nowhere, and "Am I making
money at the moment?" was searched for on the web. The brain is played by a table here; what it really answers was tried live."""
from __future__ import annotations

import json
import time
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app import books_advice, books_reworded, plan_in_words
from app.books_reworded import honest, open_to, wanted
from app.intent.models import IntentKind, RequestIntent
from app.languages import detect
from app.own_books import _goes_on, noted, question, usual
from app.session import SessionState
from tests.test_business_talk import play
from tests.test_business_talk import say as say
from tests.test_own_books import full as full
from tests.test_own_books import ledger as ledger

TODAY = date.today()
YESTERDAY = (TODAY - timedelta(days=1)).isoformat()
KNOWN = "Clients in the books: Casa Verde.\nThe talk is about Casa Verde (contact Rui Santos).\nBefore that the owner said “I did 4 hours on their tiles today”."


class Brain:
    """Answers with the sentences the real brain gave for these messages."""

    def __init__(self, table):
        self.table, self.asked = table, []

    def generate(self, messages, **_how):
        message = messages[-1].content.rsplit("Message: “", 1)[-1].rstrip("”")
        self.asked.append(message)
        return SimpleNamespace(content=json.dumps({"sentences": self.table.get(message, [])}))


# ------------------------------------------------------------------------------------------------ what code lets through
@pytest.mark.parametrize(("text", "picked", "kept"), [
    ("and another 2.5 hours yesterday", ["I worked 2.5 hours for Casa Verde on tiles yesterday"], ["I worked 2.5 hours for Casa Verde on tiles yesterday"]),
    ("Rui sent 50 more this morning", ["I received 50 pounds from Casa Verde for tiles today"], ["I received 50 from Casa Verde for tiles today"]),
    ("the kiln repair set me back 140 euros", ["I spent 140 euros on the kiln repair"], ["I spent 140 euros on the kiln repair"]),
    ("What did Casa Verde bring in?", ["How much did I earn from Casa Verde this year?"], ["How much did I earn from Casa Verde?"]),
    ("They transferred 100 euros yesterday", ["Casa Verde paid me 100 euros"], ["Casa Verde paid me 100 euros yesterday"]),
    ("I spent 12 pounds on paper and 30 on ink", ["I spent 12 pounds on paper", "I spent 30 on ink"], ["I spent 12 pounds on paper", "I spent 30 pounds on ink"]),
    ("I was at Casa Verde from 9 to 12:30", ["I worked 3.5 hours for Casa Verde on work"], ["I worked 3.5 hours for Casa Verde"]),
    ("2 bags of plaster at 9 euros each", ["I spent 18 on 2 bags of plaster"], ["I spent 18 euros on 2 bags of plaster"]),
    ("clay cost me 62,40 euros last Friday", ["I spent 62.40 euros on clay last Friday"], ["I spent 62.40 euros on clay last Friday"]),
    ("could you nudge them about the money?", ["Write a payment reminder to Casa Verde"], ["Write a payment reminder to Casa Verde"]),
    ("they paid me 24 in cash today", ["Casa Verde paid me 24", "Undo that"], ["Casa Verde paid me 24 today"]),
    ("they paid me 24 in cash today", ["Casa Verde paid me 24", "Write a payment reminder to Casa Verde"], ["Casa Verde paid me 24 today"]),
    ("an hour and a half at theirs this morning", ["I worked 1.5 hours for Casa Verde on this morning"], ["I worked 1.5 hours for Casa Verde this morning"]),
    ("send them a bill for three walks at 12 euros", ["Create an invoice for Casa Verde for 3 walks at 12 euros each"], ["Create an invoice for Casa Verde for 3 walks at 12 euros each"]),
    ("send them a bill for three walks at 12 euros", ["Create an invoice for Casa Verde for walks 36 euros"], ["Create an invoice for Casa Verde for walks 36 euros"]),
    ("no wait, take that one out again", ["Undo that"], ["Undo that"]),
])
def test_only_what_was_said_stays_in_the_sentence(text, picked, kept):
    assert honest(picked, text, KNOWN) == kept


@pytest.mark.parametrize(("text", "picked"), [
    ("bump the mug price up and see", ["What if I charge 500?"]), ("bump the mug price to 28 and see", ["Casa Verde pays 28 an hour"]), ("I spent 12 pounds on paper and 30 pounds on ink", ["I spent 12 pounds on paper"]),
    ("they paid 20 euros", ["Bob paid me 20 euros"]), ("will they pay 100 euros?", ["Casa Verde paid me 100 euros"]), ("took them 90 minutes", ["I worked 1.5 hours for Casa Verde on <work>"]), ("walked their dog three times this week", ["I worked 3 hours for Casa Verde on walking their dog this week"]), ("I did 4 hours yesterday", ["I worked 4 hours for Casa Verde last Monday"]),
])
def test_an_invented_figure_name_or_day_is_never_taken(text, picked):
    assert honest(picked, text, KNOWN) == []


@pytest.mark.parametrize(("text", "going_on", "worth"), [
    ("clay cost me 62.40 euros last Friday", True, True), ("give them a nudge about the money", True, True), ("scratch that last one", True, True), ("they came by again", True, True), ("Mill & Sons sent 80 pounds this morning", False, True),
    ("I sold 3 mugs for 72 euros at the market", False, True), ("What's the weather in Porto?", True, False), ("Thanks, that's great!", True, False), ("How tall is the Eiffel Tower?", True, False), ("My rent went up to 900 euros", False, False),
    ("They finished the work", False, False), ("Is 3000 euros a good price for a used car?", False, False), ("it took 90 minutes less than planned", True, False), ("Casa Verde me pagó 100 euros ayer por la tarde", True, False),
])
def test_when_two_seconds_of_the_brain_are_worth_it(full, text, going_on, worth):
    session = SessionState()
    if going_on:
        session.books_talk = {"client": "Harbour Cafe", "open": [], "question": "", "asked": "x", "at": time.time()}
    assert wanted(text, session, full.client_names) is worth


def test_a_message_that_something_else_has_taken_is_left_alone():
    assert open_to(RequestIntent(IntentKind.CONVERSATION, .5, "x", classification_source="safe_fallback"))
    assert not open_to(RequestIntent(IntentKind.CONVERSATION, 1.0, "x", response="Yes."))
    assert not open_to(RequestIntent(IntentKind.ACTION, 1.0, "x", entities={"plain_steps": [("reminder_create", {})]}))
    assert not open_to(RequestIntent(IntentKind.ACTION, 1.0, "x", entities={"modality": "page_data"}))


# ------------------------------------------------------------------------------------------------ the talk
def test_a_workshop_in_its_own_words(say):
    brain = say.runtime.model = Brain({
        "I did 4 hours on their tiles today": ["I worked 4 hours for Casa Verde on tiles today"], "and another 2.5 hours yesterday": ["I worked 2.5 hours for Casa Verde on tiles yesterday"],
        "Invoice them for that": ["Create an invoice for Casa Verde for the logged hours"], "They transferred 100 euros yesterday": ["Casa Verde paid me 100 euros", "yesterday"], "How much are they still short?": ["How much does Casa Verde owe me?", "Who owes me money?"],
        "Rui sent 50 more this morning": ["Rui Santos paid me €50"], "I spent 12 euros on glue and 30 on brushes": ["I spent 12 euros on glue", "I spent 30 euros on brushes"], "From now on they pay 32 an hour": ["Casa Verde pays 32 an hour"],
        "offer them the shelves for 340 and the paint job for 120": ["Make a quote for Casa Verde for shelves 340 and paint job 120"], "Should I offer them a discount?": [], "3 hours at Blue Door and 45 euros for paint": ["I worked 3 hours for Blue Door", "I spent 45 euros on paint"],
    })
    play(say, [
        ("Our new customer is Casa Verde, contact Rui Santos, rui@casaverde.example, 28 euros an hour", "Added the client Casa Verde: rui@casaverde.example, €28 an hour, contact Rui Santos."),
        ("I did 4 hours on their tiles today", "4 hours for Casa Verde, tiles, today. Shall I note that in your books?"),
        ("and another 2.5 hours yesterday", "4 hours for Casa Verde, tiles, today and 2.5 hours for Casa Verde, tiles, yesterday. Shall I note both in your books?"),
        ("Invoice them for that", "which I haven't noted. Shall I note both and write the invoice?"),
        ("yes", "Noted: 4 hours for Casa Verde", "Noted: 2.5 hours for Casa Verde", "for Casa Verde: **€182**"),
        ("They transferred 100 euros yesterday", "Casa Verde paid €100 yesterday. Shall I note that in your books?"),
        ("yes", "€100 received from Casa Verde", "€82 is still open"),
        ("How much are they still short?", "Casa Verde owes you €82"),
        ("Rui sent 50 more this morning", "Casa Verde paid €50 today. Shall I note that in your books?"),
        ("yes", "€32 is still open"),
        ("I spent 12 euros on glue and 30 on brushes", "€12 for glue, today", "€30 for brushes, today", "Shall I note both in your books?"),
        ("no", "I haven't noted"),
        ("From now on they pay 32 an hour", "Casa Verde at 32 an hour. Shall I note that in your books?"),
        ("yes", "€32 an hour"),
        ("offer them the shelves for 340 and the paint job for 120", "Shall I make a quote for Casa Verde for shelves 340 and paint job 120?"),
        ("yes", f"Quote Q-{TODAY.year}-0001 for Casa Verde: **€460**"),
        ("3 hours at Blue Door and 45 euros for paint", "3 hours for Blue Door, today (Blue Door is new)", "€45 for paint, today", "Shall I note both in your books?"),
        ("yes", "Added the client Blue Door", "Noted: 3 hours for Blue Door", "€45 for paint"),
    ])
    assert say.books.expenses("all")["expenses"][0]["description"] == "paint" and len(say.books.expenses("all")["expenses"]) == 1
    asked = len(brain.asked)
    say("What's the weather like on Mars?")
    assert len(brain.asked) == asked                                      # nothing to do with the books: not a second is spent on it


def test_without_the_brain_or_when_it_fails_the_message_goes_on_as_before(full):
    session, intent = SessionState(), RequestIntent(IntentKind.CONVERSATION, .5, "x", classification_source="safe_fallback")
    session.books_talk = {"client": "Harbour Cafe", "open": [], "question": "", "asked": "x", "at": time.time()}

    class Broken:
        def generate(self, *_a, **_k):
            raise RuntimeError("the model server is gone")

    route = lambda said: pytest.fail(f"routed {said}")
    for model in (None, Broken(), Brain({})):
        assert books_reworded.understood("They sent 80 pounds", intent, session, full, model, route) is None


def test_a_second_sum_makes_two_entries_of_one_sentence():
    assert noted("I spent 12 pounds on paper and 30 pounds on ink") is None and noted("I worked 2 hours for Casa Verde and 3 hours for Blue Door", clients=("Casa Verde",)) is None
    assert noted("I spent 12 pounds on paper and ink")["words"] == "£12 for paper and ink, today" and noted("I spent 25 pounds on a 5 m cable")["arguments"]["description"] == "5 m cable"


def test_a_new_sentence_is_not_the_question_before_it():
    before = {"question": "How much did I earn from Harbour Cafe this year?"}
    assert _goes_on("Harbour Cafe transferred 100 euros yesterday", before, TODAY, ("Harbour Cafe", "Mill & Sons")) == ""
    assert _goes_on("and Mill & Sons?", before, TODAY, ("Harbour Cafe", "Mill & Sons")) == "how much did I earn from Mill & Sons this year"


@pytest.mark.parametrize(("text", "kind"), [("Am I making money at the moment?", "earned"), ("What did Harbour Cafe bring in so far?", "earned"), ("How much has Mill & Sons paid us this year?", "earned"), ("Who owes me money right now?", "owed")])
def test_more_ways_to_ask_about_the_books(text, kind):
    clients = ("Harbour Cafe", "Mill & Sons")
    assert question(text, clients, True) and usual(text.replace("at the moment", "this month").replace("right now", "this month").rstrip("?"), TODAY)[0] == kind
    assert question("What did Apple earn last year?", clients, True) is None


def test_english_with_euros_in_it_is_no_spanish():
    assert detect("clay cost me 62.40 euros last Friday").code == "en" and detect("a taxi cost me 14 dollars").code == "en"
    assert detect("la casa es bonita y me gusta mucho").code == "es" and detect("Das Papier hat gestern 12 Euro gekostet").code == "de"


# ------------------------------------------------------------------------------------------------ a plan for one's own thing, and advice
@pytest.mark.parametrize(("text", "numbers"), [
    ("I'd like to sell mugs at 24 euros each, clay and glaze cost 5 euros per mug, 90 people visit the stall a month, one in six buys, 1 hour per mug and I have 60 hours a month. Would that work?",
     {"price": "24", "direct_cost": "5", "monthly_leads": "90", "conversion_percent": "16.6667", "hours_per_sale": "1", "capacity_hours": "60"}),
    ("My plan: shelves at 120 pounds, 3 hours per shelf, wood costs 30 pounds per shelf, 25 enquiries a month, 20% buy, 80 hours a month",
     {"price": "120", "direct_cost": "30", "monthly_leads": "25", "conversion_percent": "20", "hours_per_sale": "3", "capacity_hours": "80"}),
])
def test_a_plan_for_mugs_or_shelves(text, numbers):
    assert plan_in_words.read(text)[0] == numbers and plan_in_words.read(text)[2] == []
    changed = plan_in_words.asked("And if I asked for 28?", {"assumptions": numbers})["steps"][0]
    assert changed[0] == "business_model_simulate" and changed[1]["assumptions"]["price"] == "28"


def test_advice_stands_on_the_figures_of_the_books(full):
    session = SessionState()
    session.last_user_input = "price 24"
    session.last_plan = {"assumptions": {"price": "24", "direct_cost": "5", "monthly_leads": "90", "conversion_percent": "16.6667", "hours_per_sale": "1", "capacity_hours": "60", "currency": "EUR"}, "asked": "price 24", "at": time.time()}
    note = books_advice.facts_note("Which is smarter for me, more mugs or more tile jobs?", session, full)
    for part in ("Harbour Cafe (£45 an hour)", "Mill & Sons (£60 an hour)", "£700 received", "£158.50 spent", "2.5 hours worked", "Billed and not paid yet: £850", "One sale leaves €19 after €5 of its own costs, for 1 hour of work: €19 an hour", "15 sales, which leave €285"):
        assert part in note, note
    assert books_advice.facts_note("Should I raise my prices?", SessionState(), full).startswith("The owner's own business")


@pytest.mark.parametrize("text", ["How tall is the Eiffel Tower?", "What should I cook for my dad?", "Tell me a joke", "Which laptop is best?"])
def test_other_questions_get_none_of_it(full, text):
    assert books_advice.facts_note(text, SessionState(), full) == ""


def test_empty_books_have_nothing_to_advise_with(ledger):
    assert books_advice.facts_note("Should I raise my prices?", SessionState(), ledger) == ""


# ------------------------------------------------------------------------------------------------ someone who tells and never answers
def test_a_gardener_who_goes_on_telling(say):
    """Four things told, four questions asked, and then "yes to both": nothing of it may get lost (2026-12-24)."""
    say.runtime.model = Brain({
        "pruned her hedges for two and a half hours this morning": ["I worked 2.5 hours for Mrs Okafor on pruned Mrs Okafor hedges this morning"], "the hedge trimmer fuel was 11.20": ["I spent 11.20 on hedge trimmer fuel"],
        "she gave me 40 in cash already": ["Mrs Okafor paid me 40"], "what's left for her to pay?": ["How much does Mrs Okafor owe me?"], "put the rest on a bill please": ["Create an invoice for Mrs Okafor for the logged hours"],
    })
    play(say, [
        ("I do gardening for private people, my rate is 30 pounds an hour", "Shall I keep £30 an hour as your usual rate?"),
        ("picked up a new client today, Mrs Okafor, okafor@garden.example", "Shall I note both in your books: £30 an hour as your usual rate and the new client Mrs Okafor (okafor@garden.example)?"),
        ("pruned her hedges for two and a half hours this morning", "2.5 hours for Mrs Okafor, pruned hedges, today", "Shall I note all 3 in your books?", "- £30 an hour as your usual rate", "- The new client Mrs Okafor (okafor@garden.example)", "- 2.5 hours for Mrs Okafor"),
        ("the hedge trimmer fuel was 11.20", "£11.20 for hedge trimmer fuel, today (“materials”)", "Shall I note all 4 in your books"),
        ("yes to both", "usual rate £30 an hour", "Added the client Mrs Okafor: okafor@garden.example, £30 an hour.", "Noted: 2.5 hours for Mrs Okafor, pruned hedges, today, worth £75.", "£11.20 for hedge trimmer fuel"),
        ("she gave me 40 in cash already", "Mrs Okafor has no invoice yet, and 2.5 hours of yours, worth £75, are waiting to be billed. Shall I write that invoice and note the £40 on it?"),
        ("what's left for her to pay?", "2.5 hours for Mrs Okafor, worth £75, are waiting to be billed.", "You told me of £40 from Mrs Okafor on a new invoice for the hours, which I haven't noted."),
        ("put the rest on a bill please", "Shall I write the invoice to Mrs Okafor for the logged hours and note the £40 on it?"),
        ("go ahead", "Invoice INV-", "for Mrs Okafor: **£75**", "£40 received from Mrs Okafor", "£35 is still open"),
        ("how much did I make today?", "You received £40 today", "a profit of £28.80 before tax"),
    ])


def test_hours_and_money_of_a_client_who_is_only_told_of(say):
    """The client, the hours and the money are all still questions: one yes brings them into the books in the right order."""
    play(say, [
        ("My rate is 30 pounds an hour", "Shall I keep £30 an hour"),
        ("Got a new customer: Ben Hartley", "Shall I note both in your books"),
        ("I worked 3 hours for Ben Hartley on the roof today", "Shall I note all 3 in your books"),
        ("Ben Hartley paid me 50 pounds", "Ben Hartley has no invoice yet, and 3 hours of yours, worth £90, are waiting to be billed. Shall I note all 4 in your books"),
        ("yes", "Added the client Ben Hartley: £30 an hour.", "3 hours for Ben Hartley, roof, today, worth £90", "for Ben Hartley: **£90**", "£50 received from Ben Hartley", "£40 is still open"),
    ])
    assert [row["name"] for row in say.books.clients()["clients"]] == ["Ben Hartley"]
