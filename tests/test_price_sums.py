"""So many pieces at a price (app/price_sums.py). "How much do I earn a day with 8 walks at 12 euros each?" was answered with "Your books are empty so
far", and the month of 8 dogs a day by the brain with four weeks in it (2026-12-24)."""
from __future__ import annotations

import pytest

from app import price_sums
from app.intent.router import IntentRouter
from app.session import SessionState


@pytest.mark.parametrize(("text", "parts"), [
    ("how much do I earn a day with 8 walks at 12 euros each?", ("8 walks a day at €12 each bring €96 a day.", "With 5 days a week that is €480 a week, €2,080 a month and €24,960 a year.", "before tax and your costs")),
    ("If I walk 8 dogs a day at 12 euros a walk, 5 days a week, what do I make in a month?", ("8 dogs a day at €12 a walk bring €96 a day.", "that is **€2,080 a month**, which is €480 a week")),
    ("I do 8 walks at 12 euros, 5 days a week. What do I make?", ("8 walks a day at €12 each bring €96 a day.", "€2,080 a month")),
    ("eight walks at 12 euros each, what do I earn?", ("8 walks at €12 each bring €96. That is before tax and your costs.",)),
    ("What do I make with 3 clients at 300 euros a month?", ("3 clients at €300 a month each bring €900 a month. That is €10,800 a year.",)),
    ("I charge 35 euros per session and do 14 sessions a week. How much is that a month?", ("14 sessions a week at €35 a session bring €490 a week.", "**€2,123 a month**")),
    ("My price is £18 and I sell 40 a month. What do I make in a year?", ("40 a month at £18 each bring £720 a month. That is **£8,640 a year**.",)),
    ("I sell mugs for £18 and each costs me £6 to make. How much do I keep if I sell 40?", ("40 mugs at £18 each bring £720. They cost £240, £6 each, so you keep £480: £12 on each one.", "your other costs")),
    ("I buy them for £6 and sell them for £18. What do I make on 25 a week?", ("bring £450", "so you keep £300", "That leaves £1,300 a month")),
    ("I bake 30 loaves a day at $6 each and each costs $2 to make, 6 days a week. What do I keep in a month?", ("so you keep $120 a day", "With 6 days a week that leaves **$3,120 a month**")),
    ("I sell mugs for £5 and each costs £6 to make. What do I make on 10?", ("so you lose £10",)),
    ("3 cakes at 25 dollars and 10 cupcakes at 3 dollars, how much do I make?", ("3 cakes at $25 each and 10 cupcakes at $3 each bring $105.",)),
    ("I buy 3 books at 12 euros each. How much is that?", ("3 books at €12 each come to €36.",)), ("How much should I invoice Sam for 8 walks at 12 euros each?", ("8 walks at €12 each come to €96.",)),
    ("1 painting at 400 euros, what do I make?", ("1 painting at €400 brings €400.",)), ("how much do 8 coffees at 3 euros each cost?", ("8 coffees at €3 each come to €24.",)),
])
def test_so_many_at_a_price(text, parts):
    said = price_sums.asked(text)["say"]
    assert all(part in said for part in parts), said
    assert "tax" not in said or not any(word in text for word in ("books", "invoice", "coffees"))


@pytest.mark.parametrize(("text", "said"), [
    ("How many mugs do I have to sell at £18 to make £500?", "28 mugs: at £18 each they bring £504 (27 bring £486)."),
    ("how many walks at 12 euros do I need to make 1000 a month?", "84 walks a month: at €12 each they bring €1,008 (83 bring €996). That is about 19.4 a week, or 3.9 a day with 5 days a week."),
    ("I sell candles for $15 and they cost me $5 each. How many do I have to sell to earn $1000 a month?", "100 candles a month: each brings $15 and costs $5, so 100 of them leave $1,000. That is about 23 a week"),
    ("I sell candles for $5 and they cost me $5 each. How many do I have to sell to earn $1000?", "No number of them gets you there: each brings $5 and costs $5."),
])
def test_how_many_it_takes(text, said):
    assert price_sums.asked(text)["say"].startswith(said)


@pytest.mark.parametrize("text", [
    "How much do I make if I sell 40 mugs at £18 with 20% VAT?", "What do I make if I sell 40 mugs at £18 each and my stall costs me £200 a month?", "I sell 40 mugs at £18 each, a stall costs £60, what's my profit?",
    "If I sell 40 mugs for £400, what do I make?", "I have 3 walks at 5, what do I have left today?", "What do I make with 3 walks at £2k each?", "How much is 5 pounds of apples at 3 dollars a pound?",
    "I have 100 euros and buy 3 books at 12 euros each plus 10% tax, how much do I have left?", "What should I make for 8 people at 5 euros each?", "What can I make for dinner for 4 people for 5 euros each?", "What if I charge 500?",
    "Invoice Sam for 8 walks at 12 euros each", "My plan: price 450, 20 leads a month, 10 percent buy, 80 hours a month", "Is 45 pounds an hour enough if I want 2500 a month?", "How much is 45 dollars an hour in a year?",
    "What is 5 at 3?", "what did I make in March?", "How much do I get for 40 euros in dollars?",
])
def test_everything_else_is_left_alone(text):
    assert price_sums.asked(text) is None


def test_the_sum_goes_on():
    last = None
    for text, *parts in (("how much do I earn a day with 8 walks at 12 euros each?", "€96 a day"), ("and at 15 euros?", "8 walks a day at €15 each bring €120 a day"), ("with 10 walks?", "10 walks a day at €15 each bring €150 a day"),
                         ("and in a month?", "**€3,250 a month**", "Tell me if it is another number of days"), ("what about 4 days a week?", "With 4 days a week that is **€2,600 a month**"),
                         ("what if I raise my price by 10 percent?", "at €16.50 each", "**€2,860 a month**"), ("what if each costs me 5?", "so you keep €115 a day")):
        found = price_sums.asked(text, last)
        assert found and all(part in found["say"] for part in parts), (text, found)
        last = found["sum"]
    assert price_sums.asked("and in dollars?", last) is None and price_sums.asked("and tomorrow?", last) is None and price_sums.asked("and at 15 euros?") is None


def test_in_the_chat_before_the_books():
    router, state = IntentRouter(None), SessionState()
    first = router.route("how much do I earn a day with 8 walks at 12 euros each?", state)
    assert first.response.startswith("8 walks a day at €12 each bring €96 a day.") and first.classification_source == "plain_request"
    state.last_user_input = "how much do I earn a day with 8 walks at 12 euros each?"
    state.last_rate_sum = {**first.entities["keeps"]["last_rate_sum"], "asked": state.last_user_input}
    assert router.route("and with 10?", state).response.startswith("10 walks a day at €12 each bring €120 a day.")
    assert "£45 an hour" in router.route("Is 45 pounds an hour enough if I want 2500 a month?", state).response                       # the other sums are as they were


@pytest.mark.parametrize("text", ["What do 50 GB at $64.50 a month and 10 GB at $24.60 a month cost over a year?", "What do 200 kWh at 40 euros a month cost over a year?", "What would 100 Mbps at 35 pounds a month cost in a year?"])
def test_a_plan_with_so_much_of_something_is_no_number_of_pieces(text):
    """Fifty gigabytes for $64.50 a month became fifty times $64.50: $41,652 a year (found 2026-12-29)."""
    assert not price_sums.asked(text)


def test_three_gigs_of_a_band_are_three():
    assert price_sums.asked("What do 3 gigs at 200 euros each bring?")
