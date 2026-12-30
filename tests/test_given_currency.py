"""A currency nobody named is left out of a reply (app/given_currency.py)."""
from __future__ import annotations

import pytest

from app.given_currency import as_given, made_up

PAPERS = ("From January 2026: 5 cleaning visits a month at 220 each. From March 2026 a visit costs 245. "
          "We come 7 times a month from July 2026, and a monthly charge of 70 for materials is added.")
REPLY = "July 2026: $1,785. That's 7 visits at $245 each ($1,715) plus a $70 materials charge.\n- February: 5 visits × $220 = $1,100"


def test_a_sign_the_papers_do_not_have_goes():
    printed = "RESULT: 1785\nJuly 1715 + 70\nFebruary 1100"
    assert as_given(REPLY, PAPERS + printed) == ("July 2026: 1,785. That's 7 visits at 245 each (1,715) plus a 70 materials charge.\n- February: 5 visits × 220 = 1,100")
    assert as_given("Das macht 1.785 € im Juli, 245 € je Besuch und 70 € für Material.", "245 je Besuch, 70 Material, 1.785 zusammen") == \
        "Das macht 1.785 im Juli, 245 je Besuch und 70 für Material."
    assert as_given("That is US$245 a visit.", PAPERS) == "That is 245 a visit."
    assert as_given("After rent you have $1,300 of your $2,500.", "My rent is 1200 and I earn 2500.") == "After rent you have 1,300 of your 2,500."
    assert as_given("3 × $45 = $135", "We need 3 tiles at 45 each") == "3 × 45 = 135"
    assert as_given("$11.24 (olives) + $11.98 (lemons) + $5.29 (bread) = $28.51", "11.24 for olives, 11.98 for lemons and 5.29 for bread") == "11.24 (olives) + 11.98 (lemons) + 5.29 (bread) = 28.51"


def test_letters_and_words_for_a_currency_go_as_well():
    """R441.00, the rand, in the reply about invoices that name no currency (practice, 29 December 2026)."""
    papers = "invoice,client,amount\n1294,Moorland Cafe,588.00\n1297,Harbour Print,489.50\n2026-10-15,Moorland Cafe,part payment 1294,147.00\nleft 441.0 altogether 930.5"
    assert as_given("- **Invoice 1294**: R441.00 still missing\n- **Invoice 1297**: R489.50 still missing\n\n**Altogether: R930.50**", papers) == \
        "- **Invoice 1294**: 441.00 still missing\n- **Invoice 1297**: 489.50 still missing\n\n**Altogether: 930.50**"
    assert as_given("**R 1 198.50** outstanding, they paid R 536.25 of R 1 072.50", "1198.50 and 536.25 of 1072.50") == "**1 198.50** outstanding, they paid 536.25 of 1 072.50"
    for said in ("EUR 441.00", "441.00 euros", "Rs. 441.00", "CHF 441.00", "441.00 USD", "kr 441.00", "441.00 dollars"):
        assert as_given(f"Still missing: {said}.", papers) == "Still missing: 441.00.", said
    for kept, given in (("R441.00 is missing", papers + " in rand"), ("CHF 441.00", papers + " our shop in Zurich"), ("Room R441 is free", "Is room R441 free?"), ("Try 588 instead", papers), ("441 rs of it", papers)):
        assert as_given(kept, given) == kept, kept


@pytest.mark.parametrize("reply, given", [
    ("That's $245 a visit.", PAPERS + " All prices in dollars."), ("That's £245 a visit.", "£245 a visit"), ("It costs about $449.", "My budget is 500. Which phone should I buy?"),
    ("Around $300 to $350 is normal, so $350 is at the top end.", "Is 350 a fair price for a used iPhone 13?"), ("Your $5,000 would be about $8,200 today.", "I invested 5000 in 2020"),
    ("€250,000 is about average for Lisbon.", "A flat costs 250000 in Lisbon"), ("After rent you have $1,300 of your $2,500.", "My rent is 1200 and I earn 2500. I'm in Texas."),
    ("With $500 you can get the Pixel 9a ($449), the Galaxy A56 ($474) or a used iPhone ($399).", "My budget is 500. Which phone should I buy?"),
    ("₹2,400 in all.", "2400 Rs. 300 a day, rupees"), ("245 a visit.", PAPERS), ("No figures at all.", PAPERS), ("```\nprint('$245')\n```", PAPERS), ("That's $2,450.", "")])
def test_everything_else_keeps_its_sign(reply, given):
    assert as_given(reply, given) == reply


def test_only_the_sign_in_question_is_named():
    assert made_up("$245 or €70", PAPERS + " A tin costs 17 euros.") == {"$"}


def test_a_sign_in_the_brains_own_program_names_no_currency():
    """The rules say "an hour is paid with 16.40", the program printed "£114.80", and the reply was in pounds (29 December 2026)."""
    rules = "An hour is paid with 16.40. For every hour between 22:00 and 6:00 there are 30 % on top. On Sundays there are 50 % on top."
    printed = "2027-08-31: 7.00h paid -> £114.80\n2027-09-02: 7.50h paid -> £127.92\nTotal for week: £455.92"
    reply = "£455.92 for the week.\n\n- Tuesday: 7.00 paid hours × £16.40 = £114.80\n- Thursday: 1.00 late hour × £21.32, in all £127.92\n- Sunday at £24.60 an hour"
    assert as_given(reply, rules, printed) == reply.replace("£", "")
    assert as_given(reply, rules + " All in pounds.", printed) == reply and as_given("It costs about $449.", "My budget is 500. Which phone should I buy?", "500 - 449 = 51") == "It costs about 449."
    assert as_given("It costs about $449.", "My budget is 500. Which phone should I buy?") == "It costs about $449."
