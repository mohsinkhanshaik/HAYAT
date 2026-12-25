"""The owner's own books in everyday words (app/own_books.py): questions counted by code, entries noted as they are said."""
from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app import own_books
from app.intent.router import IntentRouter
from app.models.base import ModelResponse
from app.own_books import OwnBooks, books, noted, question, routed
from app.safety.permissions import PermissionManager
from app.session import SessionState
from app.tables import NoTable
from app.tools.business import BooksError, BusinessLedger
from app.tools.products import ProductStore

TODAY = date.today()
AGO = lambda days: (TODAY - timedelta(days=days)).isoformat()


@pytest.fixture
def ledger(tmp_path):
    permissions = PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path)
    return BusinessLedger(tmp_path / "business.db", tmp_path / "out", permissions, products=ProductStore(tmp_path / "products.db", tmp_path / "bundles", permissions))


@pytest.fixture
def full(ledger):
    """Two clients, three invoices, four expenses, hours: every figure below is worked out by hand from these."""
    ledger.set_profile(business_name="Northlight Design", default_currency="GBP")
    ledger.add_client("Harbour Cafe", email="dana@harbour.example", hourly_rate="45", currency="GBP")
    ledger.add_client("Mill & Sons", hourly_rate="60", currency="GBP")
    ledger.create_invoice("Harbour Cafe", [{"description": "Logo", "quantity": 6, "unit_price": 45}])                 # 270
    ledger.create_invoice("Mill & Sons", [{"description": "Website", "quantity": 1, "unit_price": 1200}])             # 1,200
    ledger.create_invoice("Mill & Sons", [{"description": "Hosting", "quantity": 1, "unit_price": 80}])               # 80
    ledger.record_payment("INV-%d-0002" % TODAY.year, "700", AGO(0))
    ledger.record_expense("38.50", "office", "printer ink (Staples)", AGO(0))
    ledger.record_expense("120", "software", "Adobe", AGO(0))
    ledger.record_expense("19.99", "software", "Canva", AGO(400))
    ledger.record_expense("64", "travel", "train to Leeds", AGO(400))
    ledger.log_time("Harbour Cafe", "2.5", "menu design", AGO(0))
    ledger.log_time("Mill & Sons", "4", "contact form", AGO(400))
    return ledger


def ask(ledger, text, model=None, **more):
    return OwnBooks(ledger, lambda: model).ask(text, **more)["text"]


class Brain:
    """Answers with the queries it is given, and keeps what it was asked."""

    def __init__(self, *plans):
        self.plans, self.asked = list(plans), []

    def generate(self, messages, *_args, **_kwargs):
        self.asked.append(messages[-1].content)
        return ModelResponse(content=json.dumps(self.plans.pop(0)), provider="test", model="test")


# ---------------------------------------------------------------------------------------------- what belongs to the books
@pytest.mark.parametrize("text", [
    "Which invoices are still unpaid?", "Who owes me money?", "who still owes me", "Do I have any overdue invoices?", "How much have I spent this month?", "What did I spend on software this year?", "How much did I earn this year?",
    "What's my profit this month?", "Show my clients", "Which client brings me the most money?", "Who is my best client?", "How many hours did I work this week?", "how much have i made since june", "what are my biggest expenses",
    "Did I make a profit last month?", "hey hayat, can you tell me how much I earned in March?", "Which month did I earn the most?", "Compare my income this year with last year", "draw a chart of my expenses by month", "my expenses by category",
    "How much did I spend on travel and software in 2025?", "what's my average invoice?", "how many unpaid invoices are there", "How much am I owed?", "what was my turnover last quarter?",
])
def test_these_are_questions_about_the_owners_books(text):
    assert question(text) is not None


@pytest.mark.parametrize("text", [
    "How can I earn more money?", "How do I invoice a client in Germany?", "What is an invoice?", "What should I charge my clients?", "Why do my clients pay late?", "How much does Netflix earn?", "How much do plumbers earn in Leeds?",
    "Write an invoice reminder for my client", "How much tax do I pay on my income?", "What if I raise my prices by 10 percent?", "How many hours did I sleep?", "How much time did I spend on my phone?", "How much time did I spend on my garden?",
    "Total spending by month in expenses.xlsx", "how much money is in my wallet?", "Can I afford a 300 dollar laptop?", "What are my unpaid bills?", "who owes the most money in the world?", "how much have I spent on you?",
    "How much did I spend on bitcoin?", "give me tips to cut my expenses", "how many customers does Spotify have?", "What is the average income in India?", "how much will I earn if I work 20 hours?", "What did Tesla earn last year?",
    "tell me a joke", "what's the weather?", "how long have I worked at Google?", "what is my portfolio's profit?", "",
])
def test_these_are_not(text):
    assert question(text) is None


def test_a_clients_name_makes_it_one():
    known = ("Harbour Cafe", "Mill & Sons")
    assert question("When did Harbour Cafe pay last?", known) and question("Has harbour paid?", known) and question("how much time did I spend on Harbour Cafe?", known)
    assert question("When did Harbour Cafe pay last?") is None and question("Who is the owner of Harbour Cafe?", known) is None


# ---------------------------------------------------------------------------------------------- counted by code
def test_who_owes_money_is_counted_from_every_invoice(full):
    said = ask(full, "Who owes me money?")
    assert said.startswith("2 clients owe you £850 together, on 3 invoices. None is overdue.")
    assert f"| INV-{TODAY.year}-0002 | Mill & Sons |" in said and "£500 |" in said and "£270 |" in said and "£80 |" in said
    assert ask(full, "how much does mill & sons owe me?").startswith("Mill & Sons owes you £580, on 2 invoices.")
    assert ask(full, "has Harbour Cafe paid the invoice?").startswith(f"Harbour Cafe owes you £270: invoice INV-{TODAY.year}-0001, due ")
    assert ask(full, "are there any overdue invoices?") == "No invoice is overdue. 3 are open and not due yet."
    assert ask(full, "has Dockside Ltd paid their invoice?") == "No invoice for “Dockside Ltd” is in your books."


def test_an_overdue_invoice_says_since_when(full):
    with full._db() as db:
        db.execute("UPDATE documents SET due=? WHERE number=?", (AGO(3), f"INV-{TODAY.year}-0001"))
    said = ask(full, "which invoices are overdue?")
    assert said.startswith(f"Harbour Cafe owes you £270: invoice INV-{TODAY.year}-0001, 3 days overdue, it was due ")


def test_what_was_spent(full):
    assert ask(full, "What did I spend today?").startswith("You spent £158.50 today, on 2 expenses.")
    assert ask(full, "What did I spend on software today?") == "You spent £120 on software today. That was Adobe, " + own_books.shown(AGO(0)) + "."
    everything = ask(full, "What did I spend on software in total?")
    assert everything.startswith("You spent £139.99 on software.") and "Canva" in everything and "Adobe" in everything
    assert ask(full, "how much did I spend on ink today").startswith("You spent £38.50 on ink today.")
    nothing = ask(full, "How much did I spend on flowers today?")
    assert nothing.startswith("Nothing for “flowers” is noted today. All your expenses today come to £158.50:") and "| office | £38.50 |" in nothing
    assert ask(full, "what are my biggest expenses?").startswith("Most of your money goes to software. You spent £242.49 since ")


def test_what_was_earned_and_what_is_left(full):
    assert ask(full, "How much did I earn today?").startswith("You received £700 today, in 1 payment. Your expenses were £158.50, which leaves a profit of £541.50 before tax.")
    assert ask(full, "What's my profit today?").startswith("Your profit today is £541.50 before tax: £700 received, £158.50 spent.")
    assert ask(full, "how much did I earn from harbour cafe today?") == "No money from harbour cafe is noted today."
    assert ask(full, "how much did I get paid by mill today?") == "You received £700 from Mill & Sons today, in 1 payment."
    full.record_expense("900", "equipment", "camera", AGO(0))
    assert ask(full, "What's my profit today?").startswith("Your loss today is £358.50 before tax: £700 received, £1,058.50 spent.")


def test_income_counts_payments_other_income_and_product_sales(full):
    full.record_income("150", "Upwork", "icon set", AGO(0), "GBP")
    said = ask(full, "How much did I earn today?")
    assert said.startswith("You received £850 today, in 2 payments.") and "| Mill & Sons | £700 |" in said and "| Upwork | £150 |" in said


def test_the_hours_worked(full):
    assert ask(full, "How many hours did I work today?") == f"You worked 2.5 hours today. At your rates that is £112.50, none of it on an invoice yet. Harbour Cafe: menu design, {own_books.shown(AGO(0))}."
    assert ask(full, "how many hours have I worked for mill & sons in total?").startswith("You worked 4 hours for Mill & Sons since ")
    full.create_invoice("Mill & Sons", include_unbilled_time=True)
    assert "£112.50 of it is not on an invoice yet" in ask(full, "how many hours have I worked?")


def test_the_clients_and_the_best_one(full):
    said = ask(full, "Show my clients")
    assert said.startswith("You have 2 clients.") and "| Mill & Sons | £60 | £1,280 | £580 |" in said and "| Harbour Cafe | £45 | £270 | £270 |" in said
    assert ask(full, "Which client brings me the most money?") == "Mill & Sons brought you the most: £700."
    full.record_payment(client="Harbour Cafe")
    assert ask(full, "Who's my best client?").startswith("Mill & Sons brought you the most: £700, 72.2% of what your clients paid.")


@pytest.mark.parametrize("text", ["Who owes me money?", "How much have I spent this month?", "How much did I earn this year?", "How many hours did I work this week?", "Show my clients", "Who is my best client?", "Which month did I earn the most?"])
def test_empty_books_say_so_and_how_to_begin(ledger, text):
    said = ask(ledger, text)
    assert re_any(said, "in your books", "are empty") and "“" in said and "£" not in said


def re_any(said, *parts):
    return any(part in said for part in parts)


def test_two_currencies_are_never_added_up(full):
    full.record_expense("50", "software", "Figma", AGO(0), "USD")
    said = ask(full, "How much did I spend today?")
    assert said.startswith("You spent £158.50 and $50 today, on 3 expenses.") and "| $50 |" in said and "£208.50" not in said
    assert "£158.50 and $50" in ask(full, "How much did I earn today?")


def test_a_void_invoice_is_owed_by_nobody(full):
    full.void_invoice(f"INV-{TODAY.year}-0003", "sent twice")
    assert ask(full, "who owes me money?").startswith("2 clients owe you £770 together, on 2 invoices.")


def test_the_same_question_with_another_period_needs_no_brain(full):
    before = {"question": "What did I spend on software today?", "sql": "SELECT 1"}
    assert ask(full, "and in total?", before=before).startswith("You spent £139.99 on software.")
    assert ask(full, f"and in {TODAY.year - 5}?", before=before) == f"No expense is noted in {TODAY.year - 5}, so nothing for software either."


# ---------------------------------------------------------------------------------------------- any other question
def test_other_questions_are_worked_out_on_the_books_as_tables(full):
    brain = Brain({"sql": "SELECT category, sum(amount) AS spent FROM expenses GROUP BY category ORDER BY spent DESC", "say": "Most went to {category}: {spent}.", "units": [{"column": "spent", "unit": "£"}]})
    said = ask(full, "what do I spend the most on, by category?", brain)
    assert said.startswith("Most went to software: £139.99.") and "Worked out from 4 expenses in your books." in said
    asked = brain.asked[0]
    assert f"Today is {TODAY:%A}, {TODAY.isoformat()}." in asked and "Table invoices" in asked and "still_owed" in asked and "These are the books of the one who asks" in asked
    assert "leads" in asked.split("Nothing is noted yet of:")[1].splitlines()[0]


def test_what_the_books_do_not_hold_is_said(full):
    said = ask(full, "how many of my clients are married?", Brain({"sql": "", "say": "", "units": []}))
    assert said.startswith("Your books don't hold what is needed for that. They hold invoices, payments received, expenses,")


def test_without_the_brain_the_usual_questions_still_work(full):
    with pytest.raises(NoTable, match="brain isn't running"):
        ask(full, "which month did I earn the most?")
    assert "£850" in ask(full, "who owes me money?")


def test_a_query_can_only_read(full):
    brain = Brain(*[{"sql": "DELETE FROM expenses", "say": "Done.", "units": []}] * 3)
    with pytest.raises(NoTable, match="a calculation on your books"):
        ask(full, "which of my expenses are the newest per category?", brain)
    assert len(books(full).tables[2].rows) == len(full.expenses("all")["expenses"]) == 4


# ---------------------------------------------------------------------------------------------- entries as they are said
@pytest.mark.parametrize(("text", "arguments"), [
    ("Note an expense of 38.50 for printer ink", {"amount": "38.50", "category": "office", "description": "printer ink", "spent_on": AGO(0)}),
    ("add a 1,250 dollar expense for a laptop", None),
    ("Record an expense: train to Leeds 64 pounds yesterday", {"amount": "64", "category": "travel", "description": "train to Leeds", "spent_on": AGO(1), "currency": "GBP"}),
    ("log $12.99 for Canva as an expense", {"amount": "12.99", "category": "software", "description": "Canva", "spent_on": AGO(0), "currency": "USD"}),
    ("Add an expense of €40 for stamps, category postage", {"amount": "40", "category": "postage", "description": "stamps", "spent_on": AGO(0), "currency": "EUR"}),
])
def test_an_expense_that_is_to_be_noted(text, arguments):
    found = noted(text)
    if arguments is None:
        assert found is None or found["tool"] == "expense_record"
        return
    assert found is not None and (found["tool"], found["arguments"], found["ask"]) == ("expense_record", arguments, False)


@pytest.mark.parametrize("text", ["I spent 38.50 pounds on printer ink at Staples yesterday", "I paid 120 pounds for Adobe", "we just bought a new monitor for $300", "I've spent 25 euros on lunch with a client", "I bought a desk for 90 pounds at Ikea"])
def test_a_purchase_that_is_told_is_offered_first(text):
    found = noted(text)
    assert found is not None and found["tool"] == "expense_record" and found["ask"] is True
    asked = routed(text)
    assert asked is not None and asked["say"].endswith("”?") and "Shall I note that in your books" in asked["say"] and asked["offer"]["steps"] == [("expense_record", found["arguments"])]


@pytest.mark.parametrize("text", [
    "I spent 40 pounds on dinner yesterday", "I paid 900 for a sofa", "I spent 3 hours on homework", "I spent 20 dollars on a movie that was awful", "I paid for dinner", "if I spent 500 on ads, would it pay off?", "I spent two weeks in Spain",
    "should I spend 100 on ads?", "I will spend 50 on ink tomorrow", "remind me that I spent 40 on ink", "add 5000 to my wallet from HDFC savings", "I paid 1,000,000 for my house and it was worth it", "add milk to my shopping list", "note that I like tea",
    "I bought 10 AAPL shares at 180 on Schwab", "log out", "save this for later",
])
def test_private_money_and_other_sentences_are_left_alone(text):
    assert noted(text) is None


@pytest.mark.parametrize(("text", "hours", "client", "work", "day"), [
    ("Log 2.5 hours for Harbour Cafe today on the menu design", "2.5", "Harbour Cafe", "menu design", 0), ("log 90 minutes for harbour cafe yesterday on the logo", "1.5", "Harbour Cafe", "logo", 1),
    ("Add 2 hours and 15 minutes for Harbour Cafe: fixing the menu", "2.25", "Harbour Cafe", "fixing the menu", 0), ("I worked an hour and a half on the logo for Harbour Cafe", "1.5", "Harbour Cafe", "logo", 0),
    ("track 3h for Mill & Sons working on the shop page", "3", "Mill & Sons", "shop page", 0),
])
def test_hours_worked(text, hours, client, work, day):
    found = noted(text, clients=("Harbour Cafe", "Mill & Sons"))
    assert found is not None and found["tool"] == "time_log"
    assert found["arguments"] == {"client": client, "hours": hours, "description": work, "work_date": AGO(day)}


@pytest.mark.parametrize(("text", "arguments"), [
    ("Harbour Cafe has paid the invoice", {"client": "Harbour Cafe"}), ("harbour cafe paid", {"client": "Harbour Cafe"}), ("Harbour Cafe paid me 100 pounds", {"client": "Harbour Cafe", "amount": "100"}),
    ("invoice INV-2026-0001 is paid", {"number": "INV-2026-0001"}), ("mark INV-2026-0001 as paid", {"number": "INV-2026-0001"}), ("Harbour Cafe settled their invoice INV-2026-0001 with 50 pounds", {"number": "INV-2026-0001", "amount": "50"}),
    ("I got 270 pounds from Harbour Cafe for the invoice", {"client": "Harbour Cafe", "amount": "270"}),
])
def test_a_payment(text, arguments):
    found = noted(text, clients=("Harbour Cafe",))
    assert found is not None and (found["tool"], found["arguments"]) == ("invoice_record_payment", {**arguments, "paid_on": AGO(0)})


def test_who_paid_must_be_a_name():
    for text in ("he has paid the invoice", "the client has paid the invoice", "nobody has paid the invoice", "Who has paid the invoice"):
        assert noted(text, clients=("Harbour Cafe",)) is None


def test_income_without_an_invoice():
    found = noted("I got 500 pounds from Upwork for a logo yesterday")
    assert found is not None and found["ask"] and (found["tool"], found["arguments"]) == ("wallet_record_income", {"amount": "500", "source": "Upwork", "description": "logo", "received_on": AGO(1), "currency": "GBP"})
    assert noted("note an income of $80 from Etsy for prints")["ask"] is False
    assert noted("I got 5 emails from Amazon today") is None and noted("I made 3 cakes for Ana") is None


def test_a_client_and_the_business_details():
    found = noted("Add a client: Harbour Cafe, contact Dana Reed, dana@harbour.example, 45 pounds an hour")
    assert found is not None and (found["tool"], found["arguments"]) == ("client_add", {"name": "Harbour Cafe", "email": "dana@harbour.example", "hourly_rate": "45", "currency": "GBP", "notes": "contact Dana Reed"})
    assert noted("add client Harbour Cafe at 40 an hour")["arguments"] == {"name": "Harbour Cafe", "hourly_rate": "40"}
    found = noted("My business is called Northlight Design, the address is 12 Mill Lane, Leeds and the email is hello@northlight.example")
    assert found is not None and (found["tool"], found["arguments"]) == ("business_profile_set", {"business_name": "Northlight Design", "address": "12 Mill Lane, Leeds", "email": "hello@northlight.example"})
    assert noted("we invoice in euros")["arguments"] == {"default_currency": "EUR"}
    for text in ("my business is Great", "my business is going well", "my address is 12 Mill Lane", "my email is x@y.example", "I need a name for my business"):
        assert noted(text) is None, text


# ---------------------------------------------------------------------------------------------- the ledger
def test_hours_logged_before_there_was_a_rate_are_worth_something_afterwards(ledger):
    ledger.add_client("Harbour Cafe", currency="GBP")
    assert "worth 0 until you set one" in ledger.log_time("Harbour Cafe", "2", "menu")["note"]
    ledger.add_client("Harbour Cafe", hourly_rate="45", currency="GBP")
    assert ask(ledger, "how many hours did I work today?").startswith("You worked 2 hours today. At your rates that is £90")
    ledger.add_client("Harbour Cafe", hourly_rate="50", currency="GBP")                                  # a new rate is for new hours
    assert "£90" in ask(ledger, "how many hours did I work today?")


def test_a_payment_finds_the_open_invoice_of_the_client(full):
    paid = full.record_payment(client="harbour")
    assert (paid["number"], paid["status"], paid["client"], paid["paid"]) == (f"INV-{TODAY.year}-0001", "paid", "Harbour Cafe", "270.00 GBP")
    with pytest.raises(BooksError, match="has no open invoice"):
        full.record_payment(client="Harbour Cafe")
    with pytest.raises(BooksError, match="has 2 open invoices: .*0002.*0003.* Which one was paid"):
        full.record_payment(client="Mill & Sons")
    assert full.record_payment(client="Mill & Sons", amount="80")["number"] == f"INV-{TODAY.year}-0003"      # only one has that balance
    with pytest.raises(BooksError, match="Which invoice was paid"):
        full.record_payment()


def test_an_entry_is_taken_back_and_kept_in_the_journal(full):
    expense = full.record_expense("10", "other", "by mistake", AGO(0))
    assert full.undo_entry("expense", expense["id"]) == {"taken_back": True, "entry": "expense", "entry_id": expense["id"], "amount": "10.00 GBP", "what": "for by mistake"}
    assert "by mistake" not in json.dumps(full.expenses("all")) and full._run(lambda db: json.loads(db.execute("SELECT entry FROM taken_back").fetchone()[0]))["description"] == "by mistake"
    with pytest.raises(BooksError, match="isn't in your books any more"):
        full.undo_entry("expense", expense["id"])
    paid = full.record_payment(client="Harbour Cafe")
    full.undo_entry("payment", paid["payment_id"])
    assert full.document(paid["number"])["status"] == "unpaid" and full.document(paid["number"])["balance"] == "270.00 GBP"
    hours = full.log_time("Harbour Cafe", "1", "extra")
    full.create_invoice("Harbour Cafe", include_unbilled_time=True)
    with pytest.raises(BooksError, match="are on invoice"):
        full.undo_entry("hours", hours["entry_id"])


# ---------------------------------------------------------------------------------------------- in the talk
def _session(**last):
    session = SessionState()
    if last:
        session.last_entry, session.last_user_input = {**last, "asked": "just now"}, "just now"
    return session


EXPENSE = {"tool": "expense_record", "arguments": {"amount": "38.50", "category": "office", "description": "ink", "spent_on": AGO(1)}, "entry": "expense", "entry_id": 7}


@pytest.mark.parametrize(("text", "changed"), [
    ("it was 48.50", {"amount": "48.50"}), ("no, 48.50", {"amount": "48.50"}), ("sorry, it was 48 euros", {"amount": "48", "currency": "EUR"}), ("make it 48.50, not 38.50", {"amount": "48.50"}),
    ("it was today", {"spent_on": AGO(0)}), ("change it to travel", {"category": "travel"}),
])
def test_the_last_entry_is_put_right(text, changed):
    found = routed(text, _session(**EXPENSE))
    assert found["steps"] == [("books_undo", {"entry": "expense", "entry_id": 7}), ("expense_record", {**EXPENSE["arguments"], **changed})]


def test_the_last_entry_is_taken_back():
    for text in ("undo that", "no, remove that please", "Take that back", "delete the last entry"):
        assert routed(text, _session(**EXPENSE))["steps"] == [("books_undo", {"entry": "expense", "entry_id": 7})], text
    assert routed("undo that", _session()) is None and routed("it was a nice day", _session(**EXPENSE)) is None and routed("it was fun", _session(**EXPENSE)) is None
    later = _session(**EXPENSE)
    later.last_user_input = "tell me a joke"
    assert routed("undo that", later) is None


def test_hours_are_put_right_as_hours():
    entry = {"tool": "time_log", "arguments": {"client": "Harbour Cafe", "hours": "2.5", "description": "menu", "work_date": AGO(0)}, "entry": "hours", "entry_id": 3}
    assert routed("it was 3 hours", _session(**entry))["steps"][1] == ("time_log", {**entry["arguments"], "hours": "3"})
    assert routed("make it 2", _session(**entry))["steps"][1][1]["hours"] == "2"


def test_an_unknown_client_is_offered_to_be_added(ledger):
    asked = routed("Log 2.5 hours for Harbour Cafe today on the menu design", SessionState(), ledger)
    assert asked["say"] == "“Harbour Cafe” isn't among your clients yet. Shall I add it and note 2.5 hours for Harbour Cafe, menu design, today?"
    assert [tool for tool, _arguments in asked["offer"]["steps"]] == ["client_add", "time_log"]
    assert "isn't among your clients" in routed("Harbour Cafe has paid the invoice", SessionState(), ledger)["say"]
    assert routed("I worked 8 hours for Tesco today", SessionState(), ledger) is None                         # a job, not a client


def test_most_messages_never_open_the_ledger():
    looked = SimpleNamespace(client_names=lambda: pytest.fail("the ledger was opened"))
    for text in ("tell me a joke", "what's the weather in Leeds?", "write a poem about the sea", "how old is the universe?"):
        assert routed(text, SessionState(), looked) is None


def test_the_router_runs_them(full):
    router, session = IntentRouter(None), SessionState()
    router.books = full
    steps = lambda text: router.route(text, session).entities.get("plain_steps")
    assert steps("Who owes me money?") == [("books_question", {"question": "Who owes me money?"})]
    assert steps("Harbour Cafe has paid the invoice") == [("invoice_record_payment", {"client": "Harbour Cafe", "paid_on": AGO(0)})]
    offered = router.route("I spent 38.50 pounds on printer ink at Staples yesterday", session)
    assert offered.response == "£38.50 for printer ink (Staples), yesterday. Shall I note that in your books, under “office”?"
    session.pending_offer = offered.entities["offer_request"]
    assert steps("yes please") == [("expense_record", {"amount": "38.50", "category": "office", "description": "printer ink (Staples)", "spent_on": AGO(1), "currency": "GBP"})]
    assert router.route("no thanks", session).response == "All right, I haven't noted it."
    session.pending_offer = None
    session.last_table = {"path": own_books.PATH, "question": "What did I spend on software this year?", "sql": "SELECT 1", "rows": 9, "words": ["software", "travel", "expenses"], "asked": "x"}
    assert steps("and on travel?") == [("books_question", {"question": "and on travel?", "before": {"question": "What did I spend on software this year?", "sql": "SELECT 1"}})]
    session.last_table = {"path": "D:/x/invoices.xlsx", "question": "q", "sql": "SELECT 1", "rows": 9, "words": ["invoices", "unpaid"], "asked": "x"}
    assert steps("which invoices are unpaid?")[0][0] == "table_question"                                      # the spreadsheet the talk is about


# ---------------------------------------------------------------------------------------------- the whole chat
def test_the_whole_chat(tmp_path, monkeypatch):
    """From an empty ledger to a paid invoice, in the words of the owner, without the brain."""
    from app import charts
    from app.runtime import build_runtime

    monkeypatch.setattr(charts, "ROOT", tmp_path / "charts")
    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        ledger = runtime.business
        ledger.path, ledger.output = tmp_path / "business.db", tmp_path / "out"
        ledger.products = None
        say = lambda text: runtime.assistant.handle(text).response.display_text
        assert say("Who owes me money?").startswith("No invoice is in your books yet")
        assert say("My business is called Northlight Design").startswith("Saved for your quotes and invoices: name Northlight Design.")
        assert say("we invoice in pounds").startswith("Saved for your quotes and invoices: currency GBP.")
        assert say("Add a client: Harbour Cafe, dana@harbour.example, 45 pounds an hour").startswith("Added the client Harbour Cafe: dana@harbour.example, £45 an hour.")
        assert say("I spent 38.50 pounds on printer ink at Staples yesterday").endswith("Shall I note that in your books, under “office”?")
        assert say("yes").startswith("Noted in your books: £38.50 for printer ink (Staples), yesterday, category office.")
        assert say("it was 48.50").startswith("Noted in your books: £48.50 for printer ink (Staples), yesterday")
        assert len(ledger.expenses("all")["expenses"]) == 1
        assert say("Log 2.5 hours for harbour cafe on the menu design").startswith("Noted: 2.5 hours for Harbour Cafe, menu design, today, worth £112.50.")
        ledger.create_invoice("Harbour Cafe", include_unbilled_time=True)
        assert say("Which invoices are still unpaid?").startswith("Harbour Cafe owes you £112.50: invoice INV-")
        assert say("Harbour Cafe has paid the invoice").startswith("Noted: £112.50 received from Harbour Cafe on invoice INV-")
        assert say("Harbour Cafe has paid the invoice").startswith("Harbour Cafe has no open invoice in your books")
        assert say("What's my profit in total?").startswith("Your profit since ") and "£64 before tax: £112.50 received, £48.50 spent." in say("What's my profit in total?")
        assert say("I spent 12 pounds on stamps").endswith("under “postage”?") and say("no thanks") == "All right, I haven't noted it."
        assert say("Note an expense of 12 pounds for stamps").startswith("Noted in your books: £12 for stamps, today, category postage.")
        assert say("undo that") == "Taken out of your books again: £12 for stamps." and len(ledger.expenses("all")["expenses"]) == 1
    finally:
        runtime.close()
