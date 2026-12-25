"""Invoices, quotes and payment reminders from one plain sentence (app/own_documents.py)."""
from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app import own_books, own_documents
from app.intent.router import IntentRouter
from app.own_books import routed
from app.own_documents import items, reminder
from app.session import SessionState
from app.table_questions import request as table_request
from app.tools.business import BooksError
from tests.test_own_books import full as full
from tests.test_own_books import ledger as ledger

TODAY = date.today()
AHEAD = lambda days: (TODAY + timedelta(days=days)).isoformat()


@pytest.mark.parametrize(("text", "expected"), [
    ("6 hours at 45 pounds for logo design", [("6", "Logo design", "45", "GBP")]), ("6 hours of logo design at 45 pounds an hour", [("6", "Logo design", "45", "GBP")]),
    ("consulting at 90 euros an hour for 4 hours", [("4", "Consulting", "90", "EUR")]), ("2.5 hours at 45", [("2.5", "Work", "45", "")]), ("6 hours for 270 pounds", [("1", "Work (6 hours)", "270", "GBP")]),
    ("a website for 1200 pounds", [("1", "Website", "1200", "GBP")]), ("£1,200 for a website and £80 for hosting", [("1", "Website", "1200", "GBP"), ("1", "Hosting", "80", "GBP")]),
    ("logo design 300 pounds, business cards 80 pounds and a banner for 25 pounds", [("1", "Logo design", "300", "GBP"), ("1", "Business cards", "80", "GBP"), ("1", "Banner", "25", "GBP")]),
    ("2 banners at 25 pounds each", [("2", "Banners", "25", "GBP")]), ("two banners for 50 pounds", [("1", "2 banners", "50", "GBP")]), ("6 hours at 45 pounds for logo and menu design", [("6", "Logo and menu design", "45", "GBP")]),
    ("logo design 150, two revisions 40 each", [("1", "Logo design", "150", ""), ("2", "Revisions", "40", "")]), ("a 5 page website for 900 euros", [("1", "5 page website", "900", "EUR")]), ("iPhone 15 repair for 90 dollars", [("1", "iPhone 15 repair", "90", "USD")]),
])
def test_what_is_billed(text, expected):
    assert [(row["quantity"], row["description"], row["unit_price"], row["currency"]) for row in items(text) or []] == expected


@pytest.mark.parametrize("text", ["the work we discussed", "room 12", "a website for 1200 pounds, 50% deposit", "a website if they want it for 900 pounds", "", "6 hours", "the usual"])
def test_what_is_not_understood_is_left_to_the_brain(text):
    assert items(text) is None


def test_an_invoice_and_a_quote_from_one_sentence(full):
    ask = lambda text: routed(text, SessionState(), full)
    invoice = {"client": "Harbour Cafe", "items": [{"description": "Logo design", "quantity": "6", "unit_price": "45"}], "currency": "GBP"}
    for text in ("Create an invoice for Harbour Cafe for 6 hours at 45 pounds for logo design", "please make me an invoice for harbour cafe: 6 hours of logo design at 45 pounds", "Invoice Harbour Cafe for 6 hours at £45 for logo design",
                 "hey hayat, can you write an invoice to Harbour Cafe for 6 hours at 45 pounds an hour for the logo design?", "bill Harbour for 6 hours of logo design at 45 pounds per hour"):
        assert ask(text)["steps"] == [("invoice_create", invoice)], text
    quote = {"client": "Harbour Cafe", "items": [{"description": "Website", "quantity": "1", "unit_price": "1200"}], "currency": "GBP"}
    for text in ("Make a quote for Harbour Cafe for a website for 1200 pounds", "quote Harbour Cafe 1200 pounds for a website", "make an offer of 1200 pounds for Harbour Cafe for a website", "I need an estimate for Harbour Cafe for a website for £1,200"):
        assert ask(text)["steps"] == [("quote_create", quote)], text
    assert ask("make a quote for Harbour Cafe for a website for 1200 pounds plus 20% VAT, valid for 2 weeks")["steps"] == [("quote_create", {**quote, "valid_days": 14, "tax_percent": "20"})]
    assert ask("Create a quote for Harbour Cafe: logo design 150, two revisions 40 each, 5% tax")["steps"][0][1]["tax_percent"] == "5"
    assert ask("invoice Harbour Cafe for 6 hours of logo design, due in 30 days")["steps"] == [("invoice_create", {**invoice, "items": [{"description": "Logo design", "quantity": "6", "unit_price": "45.00"}], "due_days": 30})]          # the rate in the books


@pytest.mark.parametrize("text", [
    "give me a quote for Monday motivation", "Give me a quote about love", "make an offer for the house for 300000 pounds", "send Harbour Cafe an invoice", "what is an invoice?", "Harbour Cafe wants a quote for a website for 1200 pounds and I don't know what to say",
    "create an invoice for Harbour Cafe for the work we discussed", "make a quote for Harbour Cafe for a website for 1200 pounds with a 50% deposit", "remind me to pay Harbour Cafe", "remind me about the invoice tomorrow at 9", "write a reminder to buy milk"])
def test_other_sentences_go_to_the_brain(full, text):
    assert own_documents.asked(text, full.client_names(), full) is None


def test_what_is_missing_is_asked_and_the_answer_completes_it(ledger):
    ledger.add_client("Harbour Cafe")
    session = SessionState()
    first = routed("create an invoice for Harbour Cafe", session, ledger)
    assert first["say"].startswith("What shall the invoice for Harbour Cafe say?") and first["offer"]["wants"] == "items"
    session.pending_offer = first["offer"]
    second = routed("6 hours of logo design", session, ledger)
    assert second["say"].startswith("At what rate? Harbour Cafe has no hourly rate in your books.")
    session.pending_offer = second["offer"]
    assert routed("45 pounds an hour", session, ledger)["steps"] == [("invoice_create", {"client": "Harbour Cafe", "items": [{"description": "Logo design", "quantity": "6", "unit_price": "45"}], "currency": "GBP"})]
    session.pending_offer = first["offer"]
    assert routed("what's the weather in Leeds?", session, ledger) is None


def test_an_unknown_client_is_added_on_a_yes(full):
    asked = routed("Create an invoice for Blue Door for 3 hours at 40 dollars for photo editing", SessionState(), full)
    assert asked["say"] == "“Blue Door” isn't among your clients yet. Shall I add it and write the invoice: photo editing (3 × $40)?"
    assert [tool for tool, _more in asked["offer"]["steps"]] == ["client_add", "invoice_create"] and asked["offer"]["steps"][0][1] == {"name": "Blue Door", "currency": "USD"}


def test_the_logged_hours_are_billed(full):
    assert routed("create an invoice for Harbour Cafe for the logged hours", SessionState(), full)["steps"] == [("invoice_create", {"client": "Harbour Cafe", "include_unbilled_time": True})]
    assert routed("Create an invoice for Harbour Cafe with my unbilled time, due in 21 days", SessionState(), full)["steps"] == [("invoice_create", {"client": "Harbour Cafe", "include_unbilled_time": True, "due_days": 21})]
    full.create_invoice("Harbour Cafe", include_unbilled_time=True)
    assert routed("bill Harbour Cafe for my unbilled hours", SessionState(), full)["say"].startswith("No hours for Harbour Cafe are waiting to be billed.")


def test_a_quote_becomes_an_invoice(full):
    number = full.create_quote("Harbour Cafe", [{"description": "Website", "quantity": 1, "unit_price": 1200}])["number"]
    step = ("invoice_create", {"client": "Harbour Cafe", "from_quote": number, "currency": "GBP"})
    for text in (f"turn quote {number} into an invoice", "turn the quote for Harbour Cafe into an invoice", f"create an invoice from quote {number}", f"Create an invoice for Harbour Cafe from quote {number}", "create an invoice for Harbour Cafe from the quote"):
        assert routed(text, SessionState(), full)["steps"] == [step], text
    offered = routed("Harbour Cafe accepted the quote", SessionState(), full)
    assert offered["say"] == f"Good news. Shall I turn quote {number} (£1,200) into an invoice for Harbour Cafe?" and offered["offer"]["steps"] == [step]
    full.create_invoice("Harbour Cafe", from_quote=number)
    assert routed("turn the quote for Harbour Cafe into an invoice", SessionState(), full)["say"] == f"Quote {number} for Harbour Cafe was turned into an invoice already."
    assert routed("Mill & Sons accepted the quote", SessionState(), full)["say"] == "No quote for Mill & Sons is in your books."


def test_a_reminder_is_written_from_the_books(full):
    steps = lambda text: routed(text, SessionState(), full)["steps"]
    for text in ("Write a polite payment reminder to Harbour Cafe", "draft a polite reminder for Harbour Cafe", "write a polite payment reminder to harbour cafe about the unpaid invoice"):
        assert steps(text) == [("invoice_reminder", {"client": "Harbour Cafe", "tone": "polite"})], text
    assert steps("remind Harbour Cafe to pay") == steps("chase Harbour Cafe for the payment") == [("invoice_reminder", {"client": "Harbour Cafe"})]
    number = f"INV-{TODAY.year}-0001"
    assert steps(f"Draft a polite payment reminder for invoice {number}") == [("invoice_reminder", {"number": number, "tone": "polite"})]          # the button in Business
    assert routed("write a payment reminder", SessionState(), full)["say"] == "For whom? Harbour Cafe and Mill & Sons have open invoices. Say for example “write a payment reminder to Harbour Cafe”."
    full.add_client("Harbour Cafe", notes="contact Dana Reed", currency="GBP")
    early = reminder(full, client="Harbour Cafe")
    assert early["letter"].startswith("Dear Dana Reed,\n\nThis is a friendly reminder that invoice " + number + " for £270 is due on ") and early["days_late"] == -14 and early["to"] == "dana@harbour.example"
    late = reminder(full, client="harbour cafe", today=TODAY + timedelta(days=20))
    assert "14 days ago" not in late["letter"] and ", 6 days ago, and I have not seen the payment yet." in late["letter"] and late["letter"].endswith("Kind regards,\nNorthlight Design")
    firm = reminder(full, number=number, tone="final", today=TODAY + timedelta(days=60))
    assert firm["subject"] == f"Final reminder: invoice {number}, £270" and "it is still unpaid" in firm["letter"] and "hope you are well" not in firm["letter"]


def test_several_open_invoices_stand_in_one_letter(full):
    letter = reminder(full, client="Mill & Sons", today=TODAY + timedelta(days=15))
    assert letter["open"] == "£580" and letter["subject"] == "Reminder: 2 open invoices, £580" and letter["letter"].count("\n- INV-") == 2 and "£500, due on " in letter["letter"]
    lines = own_documents.made_lines("invoice_reminder", letter)
    assert lines.startswith("**Subject:** Reminder: 2 open invoices, £580") and lines.endswith("£580 is open on these invoices, 1 day late. Nothing has been sent. Your books have no e-mail address for Mill & Sons.")


def test_nobody_is_reminded_of_a_paid_invoice(full):
    full.record_payment(client="Harbour Cafe")
    with pytest.raises(BooksError, match="is paid, so there is nothing to remind Harbour Cafe of"):
        reminder(full, client="Harbour Cafe")
    with pytest.raises(BooksError, match="No invoice for Nobody"):
        reminder(full, client="Nobody")
    full.record_payment(client="Mill & Sons", number=f"INV-{TODAY.year}-0002")
    full.record_payment(client="Mill & Sons", number=f"INV-{TODAY.year}-0003")
    assert routed("write a payment reminder", SessionState(), full)["say"] == "Nobody owes you money: no invoice is open."


# ---------------------------------------------------------------------------------------------- the currency of the books
def test_amounts_stand_in_the_currency_of_their_invoices(ledger):
    """An invoice of 270 pounds stood in the list of clients as $270 (2026-12-23)."""
    ledger.add_client("Harbour Cafe")
    ledger.create_invoice("Harbour Cafe", [{"description": "Logo", "quantity": 6, "unit_price": 45}], currency="GBP")
    assert ledger.clients()["clients"][0]["invoiced"] == "270.00 GBP" and ledger.clients()["clients"][0]["currency"] == "GBP"
    assert "| Harbour Cafe | – | £270 | £270 |" in own_books.OwnBooks(ledger, lambda: None).ask("Show my clients")["text"]
    assert ledger.record_expense("12", "office", "stamps")["amount"] == "12.00 GBP"                             # nothing chosen: the currency of the books
    ledger.add_client("Acme", hourly_rate="40", currency="USD")
    ledger.create_invoice("Acme", [{"description": "Logo", "quantity": 1, "unit_price": 100}], currency="GBP")
    ledger.create_invoice("Acme", [{"description": "Work", "quantity": 1, "unit_price": 80}])
    assert {row["name"]: row["invoiced"] for row in ledger.clients()["clients"]}["Acme"] == "100.00 GBP + 80.00 USD"
    text = own_books.OwnBooks(ledger, lambda: None).ask("Show my clients")["text"]
    assert text.startswith("You have 2 clients.") and text.count("| Acme |") == 2


# ---------------------------------------------------------------------------------------------- after an answer from the books
@pytest.mark.parametrize("text", ["Make a quote for Harbour Cafe for a website for 1200 pounds", "Write a polite payment reminder to Harbour Cafe", "Is 45 pounds an hour enough if I want 2500 a month?", "What if I raise my prices by 10 percent?",
                                  "What happens if Harbour Cafe leaves?", "Create an invoice for Harbour Cafe for 3 hours"])
def test_what_is_no_question_about_rows_is_none_after_one(text):
    session = SimpleNamespace(last_table={"path": own_books.PATH, "question": "How many hours did I work this week?", "sql": "SELECT 1", "rows": 3, "words": ["harbour", "cafe", "hours", "client", "hour", "prices", "month", "quote"], "asked": "x"})
    assert table_request(text, session) is None


def test_a_table_may_still_be_asked_without_something():
    session = SimpleNamespace(last_table={"path": "D:/x/sales.xlsx", "question": "total sales by city", "sql": "SELECT 1", "rows": 3, "words": ["sales", "city", "dubai"], "asked": "x"})
    assert table_request("what if we leave out Dubai?", session)["question"] == "what if we leave out Dubai?"
    assert table_request("and what are the sales if you only count Dubai?", session) is not None


# ---------------------------------------------------------------------------------------------- entries that wait for a yes
def test_two_purchases_told_in_a_row_are_noted_with_one_yes(full):
    router, session = IntentRouter(None), SessionState()
    router.books = full
    first = router.route("I spent 38.50 pounds on printer ink at Staples yesterday", session)
    session.pending_offer = first.entities["offer_request"]
    second = router.route("I paid 120 pounds for Adobe yesterday", session)
    assert second.response == "£120 for Adobe, yesterday. Shall I note both in your books: £38.50 for printer ink (Staples), yesterday (“office”) and £120 for Adobe, yesterday (“software”)?"
    session.pending_offer = second.entities["offer_request"]
    assert [arguments["amount"] for _tool, arguments in router.route("yes", session).entities["plain_steps"]] == ["38.50", "120"]
    asked = router.route("How much have I spent this month?", session)
    assert asked.entities["plain_steps"][0][0] == "books_question"
    assert asked.entities["offer_request"]["asks"] == "You told me of £38.50 for printer ink (Staples), yesterday and £120 for Adobe, yesterday, which I haven't noted. Shall I note both?"
    session.pending_offer = {"kind": "document", "asked": "Create an invoice for Harbour Cafe", "wants": "items"}
    assert router.route("never mind", session).response == "All right, I haven't written it."


def test_the_whole_chat(tmp_path, monkeypatch):
    """The sentences of 2026-12-23, without the brain."""
    from app import charts
    from app.runtime import build_runtime

    monkeypatch.setattr(charts, "ROOT", tmp_path / "charts")
    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        books = runtime.business
        books.path, books.output, books.products = tmp_path / "business.db", tmp_path / "out", None
        say = lambda text: runtime.assistant.handle(text).response.display_text
        assert say("Add a client: Harbour Cafe, contact Dana Reed, dana@harbour.example").startswith("Added the client Harbour Cafe")
        made = say("Create an invoice for Harbour Cafe for 6 hours at 45 pounds for logo design")
        assert f"Invoice INV-{TODAY.year}-0001 for Harbour Cafe: **£270**, due " in made and "| Logo design | 6 | £45 | £270 |" in made and "Saved: " in made
        assert say("I spent 38.50 pounds on printer ink at Staples yesterday").endswith("under “office”?")
        assert "Shall I note both in your books" in say("I paid 120 pounds for Adobe yesterday")
        said = say("How much have I spent this year?")
        assert said.startswith("No expense is noted in your books yet.") and said.endswith("which I haven't noted. Shall I note both?")
        both = say("yes")
        assert both.count("Noted in your books: £") == 2 and len(books.expenses("all")["expenses"]) == 2
        assert say("Write a polite payment reminder to Harbour Cafe").startswith("**Subject:** Reminder: invoice INV-")
        assert say("Harbour Cafe has paid the invoice").startswith("Noted: £270 received")
        assert say("Write a polite payment reminder to Harbour Cafe") == f"Invoice INV-{TODAY.year}-0001 is paid, so there is nothing to remind Harbour Cafe of."
        assert "| Website | 1 | £1,200 | £1,200 |" in say("Make a quote for Harbour Cafe for a website for 1200 pounds")
        assert say("Harbour Cafe accepted the quote").startswith("Good news. Shall I turn quote Q-")
        assert f"Invoice INV-{TODAY.year}-0002 for Harbour Cafe: **£1,200**" in say("yes please")
        assert "Shall I add it and write the invoice" in say("Create an invoice for Blue Door for 3 hours at 40 pounds for photo editing")
        added = say("yes")
        assert added.startswith("Added the client Blue Door.\nInvoice INV-") and "**£120**" in added
    finally:
        runtime.close()
