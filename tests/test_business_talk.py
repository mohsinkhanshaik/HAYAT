"""A talk about one's own business, as people have it: "they", "the rest", "undo both", a plan in one sentence, "what if I charge 500?".

Every sentence here was said to HAYAT on 2026-12-23 and went to the brain, to a web search or into nothing at first. None of them needs the brain
now: the figures are counted by code from the books of the test."""
from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app import own_books, plan_in_words, rate_sums
from app.business_simulation import report_lines, simulate, simulation_request
from app.dual_brain import without_label
from app.execution_truth import Execution, claims, enforce
from app.own_books import noted, question, routed
from app.session import SessionState
from app.topics import about_the_owner, search_words
from tests.test_own_books import full as full
from tests.test_own_books import ledger as ledger

TODAY = date.today()


@pytest.fixture
def say(tmp_path, monkeypatch):
    """The whole assistant without its brain, on empty books of its own."""
    from app import charts
    from app.runtime import build_runtime

    monkeypatch.setattr(charts, "ROOT", tmp_path / "charts")
    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    books = runtime.business
    books.path, books.output, books.products = tmp_path / "business.db", tmp_path / "out", None

    def said(text):
        return runtime.assistant.handle(text).response.display_text

    said.books, said.runtime = books, runtime
    yield said
    runtime.close()


def play(say, lines):
    """Every line in turn, with what its answer has to hold."""
    for text, *parts in lines:
        answer = say(text)
        for part in parts:
            assert part in answer, f"{text!r}: {part!r} is not in {answer!r}"


# ------------------------------------------------------------------------------------------------ the talk about the books
def test_a_studio_from_its_first_client_to_the_money(say):
    play(say, [
        ("We're a photo studio called Brightline, based at 4 Quay Street, Bristol", "Shall I put Brightline, 4 Quay Street, Bristol on your quotes and invoices?"),
        ("yes", "Saved for your quotes and invoices"),
        ("We have a new client, The Old Forge, sam@oldforge.example", "Shall I add The Old Forge to your clients (sam@oldforge.example)?"),
        ("yes please", "Added the client The Old Forge"),
        ("bought a light stand for 89 pounds yesterday", "£89 for light stand, yesterday. Shall I note that in your books, under “equipment”?"),
        ("paid 24.99 pounds for a Lightroom subscription today", "Shall I note both in your books"),
        ("what have I spent so far this month?", "You told me of £89 for light stand, yesterday and £24.99 for Lightroom subscription, today, which I haven't noted. Shall I note both?"),
        ("yes", "£89 for light stand", "£24.99 for Lightroom subscription", "or “undo both”"),
        ("and how much on software?", "£24.99 on software"),
        ("and on travel?", "Nothing for “travel” is noted"),
        ("undo both", "again: £89 for light stand", "again: £24.99 for Lightroom subscription"),
        ("Worked 3 hours and 30 minutes for The Old Forge this morning, editing", "Noted: 3.5 hours for The Old Forge, editing, today"),
        ("Charge The Old Forge 35 pounds an hour", "sam@oldforge.example, £35 an hour"),
        ("Bill The Old Forge for the logged hours", "for The Old Forge: **£122.50**"),
        ("what do they owe me?", "The Old Forge owes you £122.50"),
        ("They paid 100 pounds", "£22.50 is still open"),
        ("Thanks!",),
        ("They paid the rest", "£22.50 received from The Old Forge", "paid in full"),
        ("They paid 200 pounds", "The Old Forge has no open invoice in your books. Shall I note £200 from The Old Forge, today, as other income?"),
        ("yes", "£200 received from The Old Forge"),
        ("how am I doing this month?", "You received £322.50", "You worked 3.5 hours", "all of it billed."),
    ])
    assert say.books.expenses("all")["expenses"] == []


def test_a_bill_is_taken_back_and_more_money_than_billed_is_asked_about(say):
    play(say, [
        ("Add a client: Mill & Sons, 40 pounds an hour", "Added the client Mill & Sons: £40 an hour."),
        ("Add a client: The Old Forge, 35 pounds an hour", "Added the client The Old Forge: £35 an hour."),
        ("Worked 2 hours for Mill & Sons yesterday on the shop page", "worth £80. Say “undo that” if it doesn't belong there."),
        ("undo that", "Taken out of your books again: 2 hours of shop page."),
        ("Log 2 hours for Mill & Sons on the shop page", "worth £80"),
        ("Bill them for the logged hours", "for Mill & Sons: **£80**"),
        ("undo that", f"Invoice INV-{TODAY.year}-0001 is void. Its number stays used"),
        ("Bill them for the logged hours", f"INV-{TODAY.year}-0002 for Mill & Sons: **£80**"),
        ("They paid 100 pounds", "£100 is £20 more. Shall I note the invoice as paid and the £20 as other income?"),
        ("yes", "It is paid in full.", "£20 received from Mill & Sons"),
        ("how many hours this month?", "You worked"),
        ("and for The Old Forge?", "No hours for The Old Forge are noted"),
        ("and for Blue Door?", "Blue Door"),
        ("what came in this month?", "You received £100"),
        ("quote them 300 for a flyer", f"Quote Q-{TODAY.year}-0001 for The Old Forge: **£300**"),
        ("undo that", "is only an offer: no figure in your books counts it. Just don't send it."),
    ])


def test_somebody_the_books_do_not_know_yet(say):
    play(say, [
        ("Client Fenwick Bakery paid me 250 pounds", "£250 from Fenwick Bakery, today. Shall I note that in your books, under “income”?"),
        ("yes", "£250 received from Fenwick Bakery"),
        ("what came in this month?", "You received £250"),
        ("I worked 2 hours for Fenwick Bakery", "“Fenwick Bakery” isn't among your clients yet. Shall I add it and note 2 hours for Fenwick Bakery, today?"),
        ("yes", "Added the client Fenwick Bakery.", "Noted: 2 hours for Fenwick Bakery"),
        ("My rate for Copper Kettle is 40 pounds", "“Copper Kettle” isn't among your clients yet. Shall I add it at £40 an hour?"),
        ("yes", "Added the client Copper Kettle: £40 an hour."),
    ])


def test_income_and_expenses_by_month(full):
    first = TODAY.replace(day=1)
    full.record_expense("30", "office", "paper", (first - timedelta(days=3)).isoformat())
    asked = question("Show my income and expenses by month as a chart")
    assert asked == {"question": "Show my income and expenses by month as a chart", "chart": True}
    text = own_books.OwnBooks(full, lambda: None).ask(**asked)["text"]
    assert f"{TODAY:%B %Y}" in text and "received" in text and "spent" in text


@pytest.mark.parametrize(("text", "tool", "asks"), [
    ("Bought a tripod for 45 pounds", "expense_record", True), ("spent 12.50 on parking", "expense_record", True), ("Sam Porter paid us 80 pounds for a logo", "wallet_record_income", True),
    ("Customer Dana paid me 20 pounds", "wallet_record_income", True), ("Note that Copper Kettle paid me 80 pounds", "wallet_record_income", False),
])
def test_told_without_an_i_or_by_a_name(text, tool, asks):
    found = noted(text, going_on=True)
    assert found and found["tool"] == tool and bool(found["ask"]) is asks


@pytest.mark.parametrize("text", ["Sam paid me 20 dollars", "The bank paid me 3 pounds of interest", "My rate for Monday is 40", "Ana paid me a visit", "He paid me 20 pounds for a logo", "My sister paid us 30 pounds"])
def test_what_may_be_private_is_not_offered(text):
    assert noted(text) is None


@pytest.mark.parametrize("text", ["Which is better for me: two big clients or ten small ones?", "Will I earn enough this year?", "What are the odds that my business makes money?", "How is my heart rate doing?",
                                  "what came out this month?", "How much would I earn at 45 an hour?"])
def test_thinking_aloud_is_no_question_about_the_books(text):
    assert question(text) is None


def test_the_talk_goes_on_only_right_after_a_message_about_the_books(full):
    session = SessionState()
    session.last_user_input = "What does Harbour Cafe owe me?"
    session.books_talk = {"client": "Harbour Cafe", "open": [], "question": "", "asked": session.last_user_input}
    assert routed("They paid 70 pounds", session, full)["steps"][0][1]["client"] == "Harbour Cafe"
    session.last_user_input = "How tall is the Eiffel Tower?"
    assert routed("They paid 70 pounds", session, full) is None


# ------------------------------------------------------------------------------------------------ a plan in one sentence
@pytest.mark.parametrize(("text", "numbers", "currency"), [
    ("My plan: price 450, 20 leads a month, 10 percent buy, 80 hours a month, 6 hours per sale", {"price": "450", "monthly_leads": "20", "conversion_percent": "10", "capacity_hours": "80", "hours_per_sale": "6"}, ""),
    ("price 150, leads 40, conversion 10, delivery hours 80, hours per sale 5", {"price": "150", "monthly_leads": "40", "conversion_percent": "10", "capacity_hours": "80", "hours_per_sale": "5"}, ""),
    ("I want to sell websites for 1,900 euros, I get about 15 leads a month and 2 in 10 buy. Each takes 12 hours and I have 100 hours a month", {"price": "1900", "monthly_leads": "15", "conversion_percent": "20", "hours_per_sale": "12", "capacity_hours": "100"}, "EUR"),
    ("I charge £60 per lesson, 30 inquiries a month, every third one books, 1 hour per lesson, 60 hours a month, fixed costs 200 a month", {"price": "60", "monthly_leads": "30", "conversion_percent": "33.3333", "hours_per_sale": "1", "capacity_hours": "60", "fixed_cost": "200"}, "GBP"),
    ("cakes for 35 dollars each, ingredients cost 9 dollars per cake, 50 people ask a month, half of them buy", {"price": "35", "direct_cost": "9", "monthly_leads": "50", "conversion_percent": "50"}, "USD"),
    ("price 80, 25 enquiries a week, 20% of them convert, 2 hours each, 25 hours a week, ads 5 per customer, rent 300 a month", {"price": "80", "monthly_leads": "108", "conversion_percent": "20", "hours_per_sale": "2", "capacity_hours": "108.3", "acquisition_cost": "5", "fixed_cost": "300"}, ""),
])
def test_the_numbers_of_a_plan_are_read(text, numbers, currency):
    assert plan_in_words.read(text) == (numbers, currency, [])


@pytest.mark.parametrize(("text", "numbers", "currency"), [
    ("I want to open a small bakery: 3 euros per loaf, 90 loaves a day, 26 days a month, flour and energy 0.80 per loaf, rent 1200, wages 2100, ovens 18000. Play it 4000 times",
     {"price": "3", "monthly_sales": "2340", "direct_cost": "0.8", "fixed_cost": "3300", "start_cost": "18000"}, "EUR"),
    ("I'm thinking of opening a coffee cart. I'd sell about 80 cups a day at $3.50, beans and milk cost 0.90 per cup, the pitch is 600 a month and the cart costs 7500. Is it worth it?",
     {"price": "3.5", "monthly_sales": "2080", "direct_cost": "0.9", "fixed_cost": "600", "start_cost": "7500"}, "USD"),
    ("Food truck: burgers 9 dollars, ingredients 3.20 each, 60 burgers a day, 5 days a week, permits 400 a month, truck 45000, my time 160 hours a month at 20 an hour. What are the odds?",
     {"price": "9", "monthly_sales": "1300", "direct_cost": "3.2", "fixed_cost": "400", "start_cost": "45000", "capacity_hours": "160", "hourly_value": "20"}, "USD"),
    ("Would a nail studio work? 35 euros per customer, 8 customers a day, 22 days a month, materials 4 per customer, rent 900, 2 employees at 1800 each",
     {"price": "35", "monthly_sales": "176", "direct_cost": "4", "fixed_cost": "4500"}, "EUR"),
    ("I want to start a bagel shop: bagels at £2.20, 150 a day, closed on Sundays, 0.55 each to make, rent 1400 a month, 2 employees at 1600, equipment 12000",
     {"price": "2.2", "monthly_sales": "3900", "direct_cost": "0.55", "fixed_cost": "4600", "start_cost": "12000"}, "GBP"),
    ("is this realistic: 12 haircuts a day at 30 euros, 22 days a month, rent 1000, products 2 per haircut, chair and mirrors 4000 once",
     {"price": "30", "monthly_sales": "264", "direct_cost": "2", "fixed_cost": "1000", "start_cost": "4000"}, "EUR"),
    ("My plan: sell 40 mugs a month at 24 euros, clay 4 each, studio rent 200 a month, 2 hours per mug, my time is worth 15 an hour, 100 hours a month",
     {"price": "24", "monthly_sales": "40", "direct_cost": "4", "fixed_cost": "200", "hours_per_sale": "2", "hourly_value": "15", "capacity_hours": "100"}, "EUR"),
])
def test_a_shop_counts_what_it_sells(text, numbers, currency):
    assert plan_in_words.read(text) == (numbers, currency, []) and plan_in_words.asked(text)["steps"][0][0] == "business_model_simulate"


@pytest.mark.parametrize("text", ["We sell 90 loaves a day at 3 euros, rent is 1200. How can I get more customers?", "I bake 3 loaves a day, 2 cups of flour per loaf and 1 spoon of salt", "Rent is 1200, wages are 2100",
                                  "I want to open a bakery: 3 euros per loaf, 90 loaves a day, rent 1200. What should I name it?", "I sleep 6 hours a night, 7 days a week, and drink 3 coffees a day"])
def test_talk_of_a_shop_is_no_plan_to_play(text):
    assert plan_in_words.asked(text) is None


def test_a_shop_from_the_idea_to_the_kept_plan(say):
    play(say, [
        ("I want to open a small bakery: 3 euros per loaf, 90 loaves a day, 26 days a month, flour and energy 0.80 per loaf, rent 1200, wages 2100, ovens 18000. Play it 4000 times",
         "I went through your plan 4,000 times", "**A month covers the costs in the plan:** practically always", "**The 18,000 EUR spent at the start:** back after about 10 months in the middle case", "how many are sold", "A few market days"),
        ("what if the rent is 900?", "With €3,000 fixed costs a month instead of €3,300, the middle month brings"),               # the wages stay
        ("and if I only sell 60 a day?", "With 1,560 sold a month instead of 2,340", "€3,000 fixed costs a month", "I counted 26 open days in a month"),
        ("save it", "Saved as your business plan: price €3, 1,560 sold a month", "1,560 are sold in an average month: €4,680 comes in, and €432 is left after the costs in the plan", "The €18,000 of the start are back after about 42 months"),
        ("how likely is it that my business makes money?", "I went through your plan 4,000 times"),
        ("How much would I make a month if I sell 90 loaves a day at 3 euros, each costs 0.80 to make, and rent and wages are 3300 a month?", "Your figures: price €3, 2,340 sold a month", "€1,848 is left after the costs in the plan"),
    ])
    assert float(say.books.business_model()["assumptions"]["monthly_sales"]) == 1560                                                # the question changed nothing


PLAN = {"assumptions": {"price": "450", "monthly_leads": "20", "conversion_percent": "10", "capacity_hours": "80", "hours_per_sale": "6", "currency": "GBP"}}


@pytest.mark.parametrize(("text", "tool", "changed"), [
    ("save it as my business model", "business_model_save", {}), ("yes, save that", "business_model_save", {}), ("What if I charge 500?", "business_model_simulate", {"price": "500"}),
    ("and with 30 leads a month?", "business_model_simulate", {"monthly_leads": "30"}), ("what if I raise the price by 10 percent?", "business_model_simulate", {"price": "495"}),
    ("twice as many leads?", "business_model_simulate", {"monthly_leads": "40"}), ("what if only 5 percent buy", "business_model_simulate", {"conversion_percent": "5"}),
    ("what if I halve the time per sale", "business_model_simulate", {"hours_per_sale": "3"}), ("change the price in my plan to 480", "business_model_save", {"price": "480"}),
    ("and if my fixed costs are 300 a month?", "business_model_simulate", {"fixed_cost": "300"}), ("is it realistic?", "business_model_simulate", {}),
])
def test_what_is_said_after_a_plan(text, tool, changed):
    steps = plan_in_words.asked(text, PLAN)["steps"]
    assert [step for step, _ in steps] == [tool] and steps[0][1]["assumptions"] == {**PLAN["assumptions"], **changed}


@pytest.mark.parametrize("text", ["what if it rains", "thanks", "how many hours is that?", "what if I hire someone?", "What if I have 20 leads?" + " and so on" * 12])
def test_other_things_said_after_a_plan(text):
    assert plan_in_words.asked(text, PLAN) is None


@pytest.mark.parametrize("text", ["I have 20 leads a month", "Write a business plan for a bakery with 3 employees", "10 percent of 450 is?", "Save a note: price 450, 20 leads, 10 percent buy", "My plan for the weekend: 2 hours of gym, 3 films and 1 dinner",
                                  "My price is 450, I get 20 leads a month and 10 percent buy. How can I get more sales?", "Show me the plan", "delete my plan", "What if I charge 500?"])
def test_these_are_no_plans(text):
    assert plan_in_words.asked(text, None, lambda: PLAN["assumptions"]) is None


def test_a_what_if_without_a_plan_before_is_never_saved():
    assert plan_in_words.asked("What if I charge 500 pounds in my plan?") == {"steps": [("business_model_simulate", {"assumptions": {"price": "500", "currency": "GBP"}, "instead_of": {}})]}


def test_a_figure_that_is_not_understood_is_named(say):
    said = say("Our plan is: 3 shoots for free, then price 220 per shoot, 12 requests a month, 40% book, 5 hours per shoot, 70 hours a month")
    assert said.startswith("I went through your plan 4,000 times") and said.endswith("I didn't understand “3 shoots for free”, so it isn't in there.")
    assert "These numbers aren't saved: say “save it as my business model” to keep them." in said


def test_a_plan_from_the_first_sentence_to_the_last(say):
    play(say, [
        ("My plan: price 450, 20 leads a month, 10 percent buy, 80 hours a month, 6 hours per sale. Save it as my business model", "Saved as your business plan: price $450, 20 leads a month", "about 2 of 20 leads buy in an average month: $900 comes in. No costs are in it yet"),
        ("How likely is it that my business makes money?", "No costs are in the plan, so no month in it can lose money.", "**The middle month:** 900 USD;"),
        ("and if my fixed costs are 300 a month and my time is worth 20 an hour?", "With $300 fixed costs a month in it and $20 for an hour of your own time in it, the middle month brings", "The rest stays: price $450"),
        ("what if I charge 500?", "With a price of $500 instead of $450, the middle month brings $", " more: $", "your own time included"),
        ("save it", "Saved as your business plan: price $500", "when your own hours are paid too"),
        ("change the price in my business plan to 480", "Saved as your business plan: price $480"),
        ("What does my plan look like?", "Your business plan: price $480, 20 leads a month"),
        ("is it realistic?", "I went through your plan 4,000 times"),
        ("delete my business plan", "Your business plan is empty again. It was: price $480, 20 leads a month"),
    ])
    assert float(say.books.business_model()["assumptions"]["price"]) == 0


def test_the_odds_are_worded_by_what_is_in_the_plan():
    numbers = {"currency": "USD", "price": 60, "monthly_leads": 30, "conversion_percent": 33, "capacity_hours": 60, "hours_per_sale": 1}
    bare, rent, all_in = ("\n".join(report_lines(simulate({**numbers, **more}))) for more in ({}, {"fixed_cost": 200}, {"fixed_cost": 200, "hourly_value": 25}))
    assert "No costs are in the plan" in bare and "practically always" not in bare and "after your time" not in bare
    assert "A month covers the costs in the plan" in rent and "Your own hours aren't among them" in rent and "after your time" not in rent
    assert "your own time included" in all_in and "after your time" in all_in


@pytest.mark.parametrize("text", ["How likely is it that my business makes money?", "is my business plan realistic?", "what are my chances with this plan?", "how likely am I to make money with this plan?"])
def test_the_odds_are_asked_in_many_ways(text):
    assert simulation_request(text)


# ------------------------------------------------------------------------------------------------ rate, hours, money
@pytest.mark.parametrize(("text", "parts"), [
    ("Is 45 pounds an hour enough if I want 2500 a month?", ("At £45 an hour, £2,500 a month takes 55.6 hours", "about 12.8 a week", "enough if you can bill that much", "15 bring £2,925")),
    ("How much do I have to charge per hour to earn 3000 euros a month with 20 hours a week?", ("€34.62 an hour",)), ("If I charge 60 euros an hour and work 25 hours a week, what do I earn a month?", ("€1,500 a week, €6,500 a month and €78,000 a year",)),
    ("Is 300 a day enough for 4000 a month?", ("13.3 days", "about 3.1 a week")), ("is 9 dollars an hour enough to make 5000 a month?", ("555.6 hours", "more than a full week of 40 hours")),
    ("at $80 an hour, how much is 6 hours a day?", ("$2,400 a week", "five days a week")), ("My rate is 45 an hour. How many hours is 500 a week?", ("11.1 hours you can bill each week",)),
    ("how long does it take to earn 2500 at 45 an hour?", ("55.6 hours you can bill", "6.9 days of 8 hours")), ("What is 45 dollars an hour in a year?", ("$93,600 a year", "I took a full week of 40 hours")), ("What's 60000 a year per hour?", ("28.85 an hour",)),
])
def test_a_rate_a_sum_and_the_hours(text, parts):
    said = rate_sums.asked(text)["say"]
    assert all(part in said for part in parts), said


@pytest.mark.parametrize("text", ["I charge 45 an hour and want 2500 a month", "Is 45 an hour enough for 2500 a month after tax?", "Is 45 pounds an hour good for a designer?", "how much is 45 an hour with 4 weeks off a year?", "is 45 an hour or 300 a day better?",
                                  "calculate my hourly rate for 2000 dollars a month at 20 hours a week", "How long does it take to walk 5 km at 5 km an hour?", "How many hours a week do people work in Germany?"])
def test_more_than_that_sum_goes_to_the_brain(text):
    assert rate_sums.asked(text) is None


def test_the_sum_goes_on(say):
    play(say, [
        ("Is 45 pounds an hour enough if I want 2500 a month?", "55.6 hours"),
        ("What if I raise my prices by 10 percent?", "At £49.50 an hour, £2,500 a month takes 50.5 hours", "(it was 55.6 hours)"),       # a web search threw this answer away
        ("with 15 hours a week?", "£742.50 a week", "£717.50 a month more than the £2,500 a month you want"),
        ("and at 50?", "15 hours a week at £50 an hour bring £750 a week"),
        ("and with 20 hours?", "20 hours a week at £50 an hour bring £1,000 a week"),
        ("what if I lower my rate to 40?", "20 hours a week at £40 an hour bring £800 a week"),
    ])
    assert rate_sums.asked("and at 50?") is None


# ------------------------------------------------------------------------------------------------ what a reply may say
@pytest.mark.parametrize(("request_", "reply"), [
    ("I worked 3 and a half hours for The Old Forge today", "Logged — 3h 30m for The Old Forge. That's 7h 30m logged this week."), ("I spent 48 pounds on ink", "Got it. Noted: £48 for ink."),
    ("I spent 48 pounds on ink", "Done — I'll track that as an expense."), ("I spent 48 pounds on ink", "I've added £48 to your expenses under supplies."), ("They paid 200 pounds", "Recorded: £200 from Fenwick, thank you."),
    ("how many hours did I work this week?", "So far logged this week: 7h 30m for Fenwick."),
])
def test_books_that_are_only_said_to_be_kept(request_, reply):
    said, verdicts = enforce(reply, request=request_)
    assert "noted in your books" in said and "7h 30m" not in said and "£48" not in said and any(one.claim.kind == "books" for one in verdicts)
    record = [Execution("expense_record", True, True, "finance_records", "{}")]
    assert "nothing was noted" not in enforce(reply, request=request_, turn=record)[0]


@pytest.mark.parametrize(("request_", "reply"), [
    ("yes", "Rosa's Bakery paid INV-2026-0001 ($270). That clears your books — nobody owes you anything now. 🎉 Your profit this month is $240: $270 income minus $30 expenses."),
    ("yes", "Done! I've marked INV-2026-0001 as paid."), ("ok", "INV-2026-0001 is now marked as paid."), ("they paid", "Great, your books are all up to date."), ("yes please", "I've added Rosa's Bakery as a client."),
])
def test_a_payment_that_was_never_noted(request_, reply):
    """The brain's words after a plain yes on 2026-12-24, with no payment in the books."""
    shown, verdicts = enforce(reply, request=request_)
    assert "in your books" in shown and all(one.status == "unbacked" for one in verdicts) and verdicts
    assert not any(part in shown for part in ("$240", "$270", "0001", "up to date", "Rosa"))
    read = [Execution("books_question", True, False, "finance_records", "Rosa's Bakery owes you $270")]
    noted_ = [Execution("invoice_record_payment", True, True, "finance_records", "{}"), Execution("client_add", True, True, "finance_records", "{}")]
    assert enforce(reply, request=request_, history=read)[0] == shown                 # the books read a minute ago said that the bill is open
    assert enforce(reply, request=request_, turn=noted_)[0] == reply == enforce(reply, request=request_, history=noted_)[0]


@pytest.mark.parametrize(("request_", "reply"), [
    ("yes", "Your invoice INV-2026-0001 is still unpaid."), ("yes", "INV-2026-0001 isn't paid yet."), ("ok", "Once INV-2026-0001 is paid, tell me and I note it."),
    ("How do I mark an invoice as paid?", "Open Business, choose the invoice and press Paid: INV-2026-0001 is then marked as paid."), ("I feel I owe the world", "Nobody owes you anything, and that is freeing."),
    ("My income was 500 and my costs 200. What's left?", "Your profit is $300."), ("yes", "I've added a paragraph about your clients."),
])
def test_nothing_is_said_to_be_paid_here(request_, reply):
    assert enforce(reply, request=request_)[0] == reply


def test_a_yes_that_could_not_be_carried_out(say, monkeypatch):
    """"I couldn't yes: ..." and "Done: Answer with client add" (live, 2026-12-24)."""
    say("Create an invoice for Rosa's Bakery: 6 hours at 45 dollars")
    monkeypatch.setattr(type(say.books), "_create_document", lambda *_args, **_kwargs: (_ for _ in ()).throw(PermissionError("the folder is read-only")))
    answer = say("yes")
    assert answer.startswith("I couldn't do that: ") and "Answer with" not in answer and "the client Rosa's Bakery" in answer, answer


@pytest.mark.parametrize(("request_", "reply"), [
    ("I spent 48 pounds on ink", "Noted! Ink is expensive these days."), ("I have logged 7 hours this week in my sheet, is that much?", "You've logged 7 hours this week, which is light for full-time work."),
    ("What is an expense ledger?", "An expense ledger is where costs are recorded, for example $50 for paper logged under supplies."), ("How do I note expenses?", "Write each one down: a £12 lunch is logged as food."),
    ("Is 45 pounds an hour enough?", "It depends. At £45 an hour, 20 billable hours a week bring £3,900 a month."), ("I ran 5 miles in 45 minutes", "Noted: 45 minutes is a solid pace."),
    ("How likely is it that my business makes money?", "I went through your plan 4,000 times, each time with different luck."), ("How did the plan do?", "I played your plan 4,000 times."),
])
def test_these_replies_claim_nothing(request_, reply):
    assert enforce(reply, request=request_)[0] == reply


def test_playing_a_song_is_still_a_claim():
    assert [one.kind for one in claims("I played the album for you.", "put on some music")] == ["media"]


@pytest.mark.parametrize(("text", "left"), [
    ("### Corrected Answer\n\nAt £49.50 it takes 51 hours.", "At £49.50 it takes 51 hours."), ("**Revised response:**\nYes.", "Yes."), ("Here's the corrected answer:\n\nNo.", "No."),
    ("Final answer: 42", "Final answer: 42"), ("Updated version of the plan: first, call them.", "Updated version of the plan: first, call them."), ("Corrected answers are listed below.", "Corrected answers are listed below."),
])
def test_a_second_pass_leaves_no_heading_behind(text, left):
    assert without_label(text) == left


def test_what_the_owner_tells_is_no_search_term(say, monkeypatch):
    assert about_the_owner("I worked 2 hours for Fenwick Bakery") and about_the_owner("Client Fenwick Bakery paid me 250 pounds") and not about_the_owner("GDP growth forecast for India")
    assert search_words("What went out this month?", "I worked 2 hours for Fenwick Bakery") == ""
    assert search_words("What are their opening hours?", "I worked 2 hours for Fenwick Bakery") == "What are their opening hours Fenwick Bakery"
    runtime = say.runtime
    told = "I was at the dentist with Ana this morning"
    runtime.assistant.handle(told)
    decision = SimpleNamespace(anchored=f"any news this week, about the {told}", original="any news this week?", topic_subject=told, title=told, question=told, query=f"latest {told} news", swapped=False)
    intent = runtime.intent_router.route("any news this week?", runtime.session)
    read = runtime.assistant._read_in_topic(intent, decision)
    assert read is None or "dentist" not in f"{read.goal} {read.entities.get('query')}"


# ------------------------------------------------------------------------------------------------ a usual rate, cash before the invoice
def test_the_usual_rate_is_every_new_clients_rate(say):
    play(say, [
        ("I do gardening for private people, my rate is 30 pounds an hour", "Shall I keep £30 an hour as your usual rate? New clients get it unless you tell me another."),
        ("yes", "Saved for your quotes and invoices:", "usual rate £30 an hour"),
        ("picked up a new client today, Mrs Okafor, okafor@garden.example", "Shall I add Mrs Okafor to your clients (okafor@garden.example)?"),
        ("yes please", "Added the client Mrs Okafor: okafor@garden.example, £30 an hour."),
        ("Add a client: Blue Door, 45 pounds an hour", "Added the client Blue Door: £45 an hour."),
        ("how many hours would I need for 2000 a month at my rate?", "At £30 an hour, £2,000 a month takes 66.7 hours"),
        ("My rate is 30 pounds an hour", "£30 an hour is your usual rate already."),
        ("My rate is now 35 pounds an hour", "Shall I keep £35 an hour as your usual rate?"),
        ("yes", "usual rate £35 an hour"),
    ])
    assert {row["name"]: row["rate_cents"] for row in say.books.clients()["clients"]} == {"Mrs Okafor": 3000, "Blue Door": 4500}


def test_cash_before_there_is_an_invoice(say):
    play(say, [
        ("Add a client: Mrs Okafor, 30 pounds an hour", "Added the client Mrs Okafor"),
        ("I worked 2.5 hours for Mrs Okafor on Mrs Okafor's hedges today", "Noted: 2.5 hours for Mrs Okafor, hedges, today, worth £75."),
        ("What's left for Mrs Okafor to pay?", "No invoice is in your books yet", "2.5 hours for Mrs Okafor, worth £75, are waiting to be billed."),
        ("Mrs Okafor paid me 40 pounds", "Shall I write that invoice and note the £40 on it?"),
        ("yes to both", "for Mrs Okafor: **£75**", "Noted: £40 received from Mrs Okafor on invoice INV-", "£35 is still open."),
        ("How much does Mrs Okafor still have to pay?", "Mrs Okafor owes you £35"),
        ("Mrs Okafor paid me 50 pounds", "so £50 is £15 more. Shall I note the invoice as paid and the £15 as other income?"),
        ("yes", "It is paid in full.", "£15 received from Mrs Okafor"),
        ("I worked 1 hour for Mrs Okafor on the lawn today", "Noted: 1 hour for Mrs Okafor, lawn, today, worth £30."),
        ("Who owes me money?", "your one invoice is paid. 1 hour for Mrs Okafor, worth £30, is waiting to be billed."),
    ])


@pytest.mark.parametrize(("text", "yes"), [("yes to both", True), ("yes both", True), ("ok, all of them", True), ("sure, everything", True), ("yes, only the hours", False), ("no to both", False), ("yes to the first", False)])
def test_a_yes_to_several_things(text, yes):
    from app.save_reply import said_yes
    assert said_yes(text) is yes


@pytest.mark.parametrize("text", ["my rate is 450 a day", "I charge Harbour Cafe 45 an hour", "the rate is 3 percent", "my heart rate is 60", "Is my rate of 45 an hour too low?", "If my rate is 45 an hour, what do I earn?"])
def test_what_is_no_usual_rate(text):
    from app.own_books import noted
    entry = noted(text, None, ("Harbour Cafe",))
    assert entry is None or "hourly_rate" not in entry["arguments"] or entry["tool"] == "client_add"


@pytest.mark.parametrize("text", ["picked up a client from the airport today", "I have a client meeting today", "picked up a new client", "my customer is always right"])
def test_what_adds_no_client(text):
    from app.own_books import noted
    assert noted(text, None, ()) is None


def test_what_did_i_make_may_be_a_cake():
    from app.own_books import question
    assert question("What did I make yesterday?") is None and question("How much did I make yesterday?") is not None


@pytest.mark.parametrize(("request_", "reply"), [
    ("she gave me 40 in cash already", "Done — I'll log the Mrs Okafor job (2.5 hrs @ £30 = £75), fuel expense (£11.20), and that she's paid you £40 so far, leaving £35 outstanding."),
    ("put the rest on a bill please", "£35 still owed by Mrs Okafor — I'll add that as an outstanding balance on her account."),
])
def test_a_promise_to_note_something_is_no_note(request_, reply):
    from app.execution_truth import claims
    assert [one.kind for one in claims(reply, request_)] == ["books"]


@pytest.mark.parametrize(("request_", "reply"), [("How do bank accounts work?", "I'll note that accounts differ."), ("What's a good rate?", "It depends, and I'll add that the balance of your account matters.")])
def test_an_explanation_with_such_words_stays(request_, reply):
    from app.execution_truth import claims
    assert claims(reply, request_) == []


# ------------------------------------------------------------------------------------------------ what a dog walker's talk showed (2026-12-24)
def test_the_currency_that_was_named_once(say):
    """"12 euros a walk" and then dollars all the way: the first currency they name for their own work is the one meant."""
    say("I walk dogs for a living, 12 euros a walk")
    play(say, [
        ("New customer: Lena Vogt, her dog is called Bruno", "Added the client Lena Vogt"),
        ("Lena Vogt paid me 24 today", "Shall I note €24 from Lena Vogt, today, as other income?"),
        ("yes", "€24 received from Lena Vogt"),
        ("I spent 18.90 on a new leash", "€18.90 for new leash, today"),
        ("yes", "€18.90 for new leash"),
    ])


def test_a_question_about_money_names_no_currency(ledger):
    session = SessionState()
    for said in ("How much is 100 dollars for me in rupees?", "The hotel costs 90 dollars", "My budget is 100 dollars or 90 euros"):
        routed(said, session, ledger)
    assert ledger.said_currency == "" and ledger._default_currency() == "USD"
    routed("I tutor maths for 25 euros a lesson", session, ledger)
    assert ledger._default_currency() == "EUR"


def test_three_and_more_things_stand_on_lines_of_their_own(say):
    say("Add a client: Harbour Cafe, 40 pounds an hour")
    play(say, [("I spent 12 pounds on glue", "£12 for glue, today"), ("I spent 30 pounds on brushes", "Shall I note both in your books: £12 for glue, today (“materials”) and £30 for brushes, today (“materials”)?"),
               ("I spent 9 pounds on parking", "£9 for parking, today. Shall I note all 3 in your books?", "- £12 for glue, today (“materials”)", "- £30 for brushes, today (“materials”)", "- £9 for parking, today (“travel”)"),
               ("yes", "£12 for glue", "£30 for brushes", "£9 for parking")])


def test_a_purchase_is_corrected_by_its_name(say):
    say("I spent 18.90 pounds on a new leash for my business"); say("yes")
    say("I spent 6.50 pounds on treats for my business"); say("yes")
    play(say, [("what did I spend on treats?", "£6.50"), ("oh and the treats were actually 7.50", "£7.50 for treats"), ("How much did I spend this month?", "£26.40")])
    assert sorted(row["amount"] for row in say.books.expenses("all")["expenses"]) == ["18.90 GBP", "7.50 GBP"]


def test_an_unanswered_question_outlives_a_quote(say):
    """The business's name was told first, and a quote and its acceptance came between: it was forgotten by then (2026-12-24)."""
    play(say, [
        ("We're a photo studio called Brightline, based at 4 Quay Street, Bristol", "Shall I put Brightline, 4 Quay Street, Bristol on your quotes and invoices?"),
        ("New client: The Old Forge, sam@oldforge.example", "Added the client The Old Forge"),
        ("Quote The Old Forge 450 pounds for a menu photo shoot", "**£450**"),
        ("They accepted the quote", "Shall I turn quote Q-"),
        ("yes", "Invoice INV-"),
        ("bought a light stand for 89 pounds yesterday", "Shall I note both in your books: Brightline, 4 Quay Street, Bristol on your quotes and invoices and £89 for light stand, yesterday (“equipment”)?"),
        ("yes", "name Brightline", "£89 for light stand"),
    ])
    assert say.books.profile()["business_name"] == "Brightline"
