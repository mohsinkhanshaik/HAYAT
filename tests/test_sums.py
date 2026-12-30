"""The sums in a reply are worked out again; only the ones that cannot be read any other way are judged."""
from __future__ import annotations

import pytest

from app.agent.conversation import ConversationService
from app.memory.database import MemoryDatabase
from app.sums import difference_left_out, disagrees_with_itself, false_roundings, false_sums, turned_round
from tests.test_executive_invention import ScriptedModel


@pytest.mark.parametrize("text,says", [
    # Field exam, 2026-12-09: the proof of a wrong product.
    ("7032. Easy way to remember: (90 - 1)(90 - 1) = 8100 - 180 + 1 = 7032", "8100 - 180 + 1 is 7,921, not 7032"),
    ("Projecting this: next quarter is 174 - 0.6 = 173.2.", "174 - 0.6 is 173.4, not 173.2"),
    ("7 × 11 × 12 = 1001", "7 × 11 × 12 is 924, not 1001"),
    ("- 49 + 35 + 35 = 118", "49 + 35 + 35 is 119, not 118"),
    ("**12 × 12 = 154**", "12 × 12 is 144, not 154"),
    ("45 / 3 = 14", "45 / 3 is 15, not 14"),
    (r"That is $88 \times 89 = 7032$.", "88 × 89 is 7,832, not 7032"),
    ("Total: $12 + $15 = $28", "$12 + $15 is 27, not $28"),
])
def test_a_sum_that_does_not_hold_is_found(text, says):
    assert [str(item) for item in false_sums(text)] == [says]


@pytest.mark.parametrize("text", [
    "8 × 3 = 24", "Total: 49 + 35 + 35 = 119", "17 - 4 * 2 = 9", "2^10 = 1024", "3² + 4² = 25", "1/2 + 1/3 = 5/6",
    "(90 - 1)(90 - 1) = 7921", "**7** × **11** × **13** = 1001", "so -3 + 5 = 2", "(−5) × 3 = −15",
    # Rounded, cut, in per cent, or in round numbers.
    "221 ÷ 7 = 31", "221 / 7 = 31.57", "$8.99 × 3 = $27", "99/297 = 33.3%", "99/297 = 33.3", "8.33 + 33.33 = 41.67%",
    "365 × 24 × 3600 = 31.5 million", "365 × 24 × 3600 = 31,500,000",
    # Something out of sight belongs to the sum.
    "x + 3 = 5", "2x + 3 = 11", "√(16) + 3 = 7", "C(9,3) − C(7,3) = 84 − 35 = 49", "x_5 = 2(44 + 16) = 120",
    "1 + 2 + ... + 10 = 55", "5! + 1 = 121", "6 × 5! = 720", "8 kg × 3 = 24 kg", "2½ × 4 = 10", "1 1/2 + 1 = 2.5",
    "Divisible by 11 or 6 = 1705 + 3126 - 284 = 4547", "7 + 5 = 12x", "243\n- 32 - 80 = 131",
    # Labels, lists, ranges, clocks, and the way equals signs are strung together.
    "1. 3 + 4 = 7", "1) 3 + 4 = 7", "(2) 3 + 4 = 7", "- 3 + 4 = 7", "pages 10-12 = 3 pages", "10:30 + 2 = 12:30",
    "5 + 3 = 8 - 2 = 6", "200 + 10% = 220", "10 / 4 = 2 r 2", "2 + 2 == 5", "1.234 + 1 = 1.235",
    # Other rules of arithmetic.
    "(27 + 12) mod 13 = 0", "8 × 45 = 2 (mod 7)", "1 + 1 = 10 in binary", r"$(35+28) \pmod{13} = 11$",
    # Quoted to say it is wrong.
    "Some say 2 + 2 = 5, but that's wrong.", "If you misread it you would get 3 + 4 × 2 = 14.",
    "```python\nassert 2 + 2 == 4\nx = 3 + 4 = 9\n```",
])
def test_whatever_can_be_read_another_way_is_left_alone(text):
    assert false_sums(text) == []


def test_a_false_sum_he_wrote_himself_is_not_the_replys_mistake():
    assert false_sums("You wrote 3 + 4 = 8. That gives 8 tiles.", "I got 3 + 4 = 8, how many tiles?") == []
    assert false_sums("The remainder pattern gives 8 × 45 = 2.", "Work in arithmetic modulo 7.") == []


def _chat(tmp_path, *answers):
    memory = MemoryDatabase(tmp_path / "sums.db")
    memory.initialize()
    return ConversationService(ScriptedModel(*answers), memory, "sums"), memory


def test_a_reply_with_a_wrong_sum_is_worked_out_again(tmp_path):
    chat, memory = _chat(tmp_path, "7032. Think of it as 88 × 89 = 7032.", "7832. Think of it as 88 × 89 = 7832.")
    assert chat.reply("I keep forgetting what 88 times 89 comes to") == "7832. Think of it as 88 × 89 = 7832."
    sent = chat.model.calls[-1][-1].content if hasattr(chat.model.calls, "__iter__") else ""
    assert not sent or "88 × 89 is 7,832, not 7032" in sent
    row = memory.conversation_history("sums")[-1]
    assert row["content"].startswith("7832")


def test_when_the_second_version_is_no_better_he_is_told_what_the_sum_is(tmp_path):
    chat, _ = _chat(tmp_path, "It is 7032, since 88 × 89 = 7032.", "It is 7042, since 88 × 89 = 7042.")
    reply = chat.reply("I keep forgetting what 88 times 89 comes to")
    assert reply.endswith("Checked by calculation: 88 × 89 is 7,832, not 7032.")


def test_a_reply_whose_sums_hold_costs_no_second_call(tmp_path):
    chat, _ = _chat(tmp_path, "It is 7832, since 88 × 89 = 7832.")
    assert chat.reply("I keep forgetting what 88 times 89 comes to") == "It is 7832, since 88 × 89 = 7832."


# --------------------------------------------------------------------------------- "rounded up" that was not

CELLS = "How many Linsarex cells would I need to store 3433 watt-hours?"


@pytest.mark.parametrize("question,reply,says", [
    # Field exam, 2026-12-09: the count came first, the working after it, and they disagreed.
    (CELLS, "38 cells. Each stores 90 Wh, so 3433 ÷ 90 = 38.1, rounded up to the next whole cell.", "39, not 38"),
    (CELLS, "You need 38 cells: 3433 Wh ÷ 90 Wh per cell = 38.1.", "39, not 38"),
    ("How many buses do we need for 130 people?", "2 buses are enough, as 130 / 52 is 2.5.", "3, not 2"),
    ("Split the bill", "That is 100 divided by 7, so 14 rounded up.", "15, not 14"),
])
def test_a_count_of_whole_things_is_rounded_up_when_it_says_so_or_has_to_be(question, reply, says):
    assert [str(item).split(" is ")[-1] for item in false_roundings(reply, question)] == [says]


@pytest.mark.parametrize("question,reply", [
    (CELLS, "About 39 cells (38.1 rounds up). 3433 ÷ 90 = 38.1, so 39."),
    (CELLS, "39 cells: 3433 ÷ 90 = 38.1. With 38 cells you would be 13 Wh short."),
    ("How many relays would I need?", "43 relays: 514 ÷ 12 = 42.83, rounded up. At 21 km² it would be 514 ÷ 21 = 24.5, so 25."),
    ("How many square metres of membrane would I need?", "About 9 square metres: 408 ÷ 45 = 9.07."),
    ("How many square metres would I need?", "9.07 m² (rounded up from 9.066...): 408 ÷ 45 = 9.066, just over 9 square metres."),
    ("What is 408 over 45?", "408 ÷ 45 is 9.07 rounded up to two decimals, so just over 9."),
    ("How many hours do I need?", "Roughly 4 hours: 13 / 3 = 4.3."),
    ("How many pages each day do I need to read?", "300 ÷ 7 = 42.9, so 42 pages a day and a few more on Sunday."),
    ("What is 100 divided by 7?", "100 ÷ 7 = 14.29, about 14."),
    ("How many boxes do I need?", "12 boxes: 144 ÷ 12 = 12."),
    ("When is it due?", "By 12/05, so 2 weeks from now."),
])
def test_other_divisions_are_left_alone(question, reply):
    assert false_roundings(reply, question) == []


def test_a_wrongly_rounded_count_is_worked_out_again(tmp_path):
    chat, memory = _chat(tmp_path, "38 cells: 3433 ÷ 90 = 38.1, rounded up.", "39 cells: 3433 ÷ 90 = 38.1, rounded up.")
    assert chat.reply(CELLS).startswith("39 cells")
    assert memory.conversation_history("sums")[-1]["content"].startswith("39 cells")


# -------------------------------------------------------------------- the answer first, and a working that comes to another

HAND = "36 points. Here's the breakdown:\n\n- Base sum: 8 + 4 + 9 + 8 + 7 = 36\n- Red: +9\n- Blue three times: +9\n\n"


@pytest.mark.parametrize("reply, says", [
    (HAND + "Total: 36 + 9 + 9 = 54.", "54, not 36"),                       # field exam, 2026-12-09, marked right by its total
    ("**36 points.**\n\n- Base 36\n- Bonus 18\n\n**Total: 54 points**", "54, not 36"),
    ("That comes to $1,250.\n\n- Rent 900\n- Food 300\n\nTotal: $1,200", "1,200, not $1,250"),
    ("You need 12 tins.\n\nWalls take 9, the ceiling 4.\nThe total is 13 tins.", "13, not 12"),
])
def test_an_opening_answer_its_own_working_contradicts_is_caught(reply, says):
    assert str(disagrees_with_itself(reply)) == f"the total of the working above is {says}"


@pytest.mark.parametrize("reply", [
    "45 points. Here's how:\n\n- Base sum: 40\n- Red: +9\n\nTotal: 40 + 9 − 4 = 45.",
    "About 38.\nTotal: 38.1", "3 hours 20 minutes.\n\nTotal: 200 minutes", "20%.\n\nTotal: 54 people",
    "2 of the 5 are wrong.\nTotal: 5", "289 isn't prime: it's 17 × 17.\n\n289 + 5 = 294.\nAnswer: 294",
    "1. Fill the 5 L jug.\n2. Pour it into the 3 L jug.\n\nAnswer: 2", "51 × 2 = 102\n51 × 38 = 1938\nAnswer: 1938",
    "54 points.\nThe score is 36 before the bonus.\nThe total is 54.", "36 points.", "",
    "12 eggs, 3 cups of flour.\nTotal: 4 ingredients", "Fine.\nTotal: 54",
    "The lowest total cost is 30 coins, reached by:\n- Ivywick to Foxhollow\n- Ivywick to Saltcombe\n\nANSWER: 2",
    "22$)\n  - Ashcombe (Cost: $11 + 1 = 12$)\n\nTotal: 33",
])
def test_an_opening_that_is_no_answer_or_agrees_is_left_alone(reply):
    assert disagrees_with_itself(reply) is None


def test_a_reply_that_contradicts_itself_is_written_again(tmp_path):
    chat, memory = _chat(tmp_path, HAND + "Total: 36 + 9 + 9 = 54.", "54 points: 36 for the cards, 9 for the red one, 9 for blue.")
    assert chat.reply("And this one? green 8, blue 4, red 9, blue 8, blue 7").startswith("54 points")
    assert memory.conversation_history("sums")[-1]["content"].startswith("54 points")


# -------------------------------------------------------------------------------------------- two amounts side by side

@pytest.mark.parametrize("reply, says", [
    # Field exam, 2026-12-23: the opening line, before any working.
    ("The Nimbus plan costs more per gigabyte ($1.17/GB) than the Lumo plan ($2.13/GB), but it gives you ten times the data.",
     "$1.17/GB is less than $2.13/GB, so it is the cheaper one of the two"),
    ("Nimbus ($1.17/GB) is more expensive than Lumo ($2.13/GB).", "$1.17/GB is less than $2.13/GB, so it is the cheaper one of the two"),
    ("The **flat** is cheaper per week ($210) than the room ($180).", "$210 is more than $180, so it is the dearer one of the two"),
])
def test_a_comparison_of_two_prices_the_wrong_way_round_is_caught(reply, says):
    assert [str(one) for one in turned_round(reply)] == [says]


@pytest.mark.parametrize("reply", [
    "At $1.17 per GB, Nimbus is cheaper than Lumo at $2.13 per GB.", "Kestrel is cheaper at $0.40/GB compared to Lumo's $1.55/GB.",
    "It costs $5 more than the $20 of the other.", "Plan A is $5 a month cheaper than plan B at $4.",                # a difference, no price
    "Lumo isn't cheaper per GB ($2.13) than Nimbus ($1.17).", "If Lumo were cheaper ($2.13) than Nimbus ($1.17), I'd take it.",
    "It costs more per month ($58.50) than per GB ($1.17/GB).", "It is cheaper ($30) than the other (€20).",         # two units, two moneys
    "It is cheaper ($8) than the other ($5 + $6 shipping).", "It is cheaper ($1.2 million) than the other ($900).",
    "Nimbus is cheaper per GB ($1.17), dearer per month ($58.50) than Lumo ($10.65).", "",
])
def test_other_talk_of_two_prices_is_left_alone(reply):
    assert turned_round(reply) == []


PER_GB = "ok and if Nimbus drops to $55.00, what's the difference per GB between them then?"
WITHOUT = ("Nimbus at $55.00 works out to $1.10 per GB ($55.00 ÷ 50), so the gap versus Lumo's $2.13 per GB narrows slightly. Lumo would "
           "be about 94 % more expensive per gigabyte than it was before.")


def test_a_difference_that_was_asked_for_and_left_out_is_told():
    assert str(difference_left_out(WITHOUT, PER_GB)) == "the difference between $2.13 per GB and $1.10 per GB is $1.03 per GB"
    assert str(difference_left_out("The flat is $1,250 and the room $900.", "what's the price difference?")) == \
        "the difference between $1,250 and $900 is $350.00"


@pytest.mark.parametrize("reply, question", [
    ("Nimbus at $55.00 ÷ 50 = $1.10/GB\n\nDifference: $2.13 − $1.10 = $1.03 per GB cheaper with Nimbus.", PER_GB),
    ("Kestrel is $0.31/GB. Difference from Lumo ($1.55/GB): $1.24 cheaper per GB.", PER_GB),
    ("Lumo costs $2.13 per GB and Nimbus $1.10 per GB, about 103 cents apart.", PER_GB),
    (WITHOUT, "how much does each one cost per GB?"),                                          # nobody asked for it
    ("Crocodiles grow to 6 m, alligators to 4 m.", "what's the difference between a crocodile and an alligator?"),
    ("Lumo is $30, Nimbus $20, Kestrel $15.", "what's the price difference?"),                   # three: which two?
    ("The room is $900 and the flat $1,250, so it's 28% cheaper.", "how much cheaper is the room?"),
    ("The room is $900 and the flat €1,250.", "how much cheaper is the room?"),
])
def test_a_difference_that_is_there_or_was_not_asked_for(reply, question):
    assert difference_left_out(reply, question) is None


def test_the_reply_is_written_again_with_the_difference(tmp_path):
    chat, _ = _chat(tmp_path, WITHOUT, "The difference is $1.03 per GB: Lumo costs $2.13 per GB, Nimbus then $1.10 per GB.")
    assert chat.reply(PER_GB).startswith("The difference is $1.03 per GB")


def test_a_difference_left_out_twice_is_added_by_code(tmp_path):
    chat, _ = _chat(tmp_path, WITHOUT, WITHOUT)
    assert chat.reply(PER_GB).endswith("Checked by calculation: the difference between $2.13 per GB and $1.10 per GB is $1.03 per GB.")


BILL = ("You charge them 2,310 in September 2026.\n\nThe total from April to September 2026 is 10,990:\n- April: 4 × 325 = 1,300\n- May–August (4 months): 4 × 380 × 4 = 6,080\n"
        "- September: 6 × 380 + 30 = 2,310\n\nThe rate went from 325 to 380 in May.")


def test_a_total_that_its_own_parts_do_not_make():
    """The list was right and the total one month too many (discovery exam, 28 December 2026)."""
    from app.sums import not_holding, total_off

    assert str(total_off(BILL)) == "the sum of the parts listed (1,300 + 6,080 + 2,310) is 9,690, not 10,990"
    assert [str(one) for one in not_holding(BILL)] == [str(total_off(BILL))]
    assert total_off(BILL.replace("10,990", "9,690")) is None and total_off(BILL.replace("is 10,990", "is **9,690**")) is None
    assert str(total_off("- Rent: $800\n- Food: $310\n- **Total: $1,150**")) == "the sum of the parts listed (800 + 310) is 1,110, not 1,150"
    assert str(total_off("1. Ana 12\n2. Ben 15\n\nThat makes 28 in all.")) == "the sum of the parts listed (12 + 15) is 27, not 28"


@pytest.mark.parametrize("reply", [
    "The total is 100, including:\n- food: 30\n- fuel: 20",                                     # only some of it
    "The total is 90:\n- hotel: 100\n- discount: 10",                                           # something taken off
    "Total outcomes: 9 × 11 × 7 = 693\n- 9 ways\n- 11 ways\n- 7 ways",                          # not added at all
    "- D = 3: 1877\n- D = 4: 730\nTotal: 2607",                                                 # two figures in one item
    "The total is 12.35 kg:\n- box: 4.12\n- bag: 8.226",                                        # rounded
    "It costs 40 in total.\n\nThings to bring:\n- 2 towels\n- 1 hat",                           # another list, after a line of its own
    "The bill is 40 in total.\n- 2 towels\n- 1 hat",                                             # things, not amounts
    "The total came to 1,110 in 2025:\n- Rent: 800\n- Food: 310",
    "Total population is 700,000:\n- North: about 400,000 or so\n- South: 290,000",             # one or the other is rounded
])
def test_a_total_beside_another_kind_of_list_is_left_alone(reply):
    from app.sums import total_off

    assert total_off(reply) is None


def test_a_wrong_sum_that_is_quoted_and_put_right_is_no_slip():
    """"Is everything calculated right in this invoice?": the reply found the wrong line, and was asked again because it had quoted it (office tasks, 28 December 2026)."""
    found = "The invoice has one error:\n- Invoice says: 7 × 71.43 = 510.01\n- Correct amount: 7 × 71.43 = 500.01 (overstated by 10)"
    assert false_sums(found) == []
    assert false_sums("It shows 7 × 71.43 = 510.01. The line should be 7 × 71.43 = 500.01.") == []
    assert [str(one) for one in false_sums("The invoice shows 7 × 71.43 = 510.01, and everything is right.")] == ["7 × 71.43 is 500.01, not 510.01"]
    assert len(false_sums("7 × 71.43 = 510.01\nand again 7 × 71.43 = 500.01")) == 1                       # two values, and nothing says which


INVOICE = """I checked the invoice. The lines are calculated correctly:

- 8 × work light at 13.89 = 111.12 ✓
- 3 × cable drum at 50.83 = 152.49 ✓
- 4 × wall anchor at 12.60 = 50.40 ✓

"""


def test_a_subtotal_is_what_the_lines_of_the_bill_make():
    """The program had added up the unit prices instead of the line amounts (sealed exam, 29 December 2026)."""
    from app.sums import not_holding, subtotal_off

    wrong = INVOICE + "However, the subtotal is wrong. The correct subtotal should be 77.32, not 300.00."
    found = subtotal_off(wrong)
    assert found and found.stated == "77.32" and found.actual == "314.01" and found in not_holding(wrong)
    assert subtotal_off(INVOICE + "However, the subtotal is wrong: 314.01, not 300.00. With 20 % VAT that makes 376.81.") is None
    assert subtotal_off(INVOICE + "Everything else is fine.") is None                                                # no subtotal is spoken of
    assert subtotal_off("Two lines are wrong:\n\n- 8 × work light at 13.89 = 111.12\n- 3 × cable drum at 50.83 = 152.49\n\nThe subtotal of all nine lines is 903.10.") is None      # only some of the lines


def test_so_many_of_something_at_a_price():
    """90.20 was explained as five and a half hours at 24.60 (29 December 2026)."""
    from app.sums import not_holding, product_off

    wrong = "- Sunday 5 Sep (09:00–15:00, 30 min break): 5.50 paid hours × £24.60 (50% Sunday rate) = £90.20"
    assert str(product_off(wrong)) == "5.50 paid hours × 24.60 is 135.3, not 90.2" and product_off(wrong) in not_holding(wrong)
    for right in ("- Tuesday: 7.00 paid hours × £16.40 = £114.80", "6.50 regular hours × £16.40 + 1.00 late hour (22:00–23:00) × £21.32 = £127.92", "3 bags × 12.99 a bag = 38.97", "7.33 hours × 24.10 = 176.73",
                  "2 rooms × 80 (20% off) = 128", "4 visits × 325 = 1,300", "The invoice says 7 pieces × 71.43 = 510.01, which is wrong.", "12 eggs × 0.35 = 4.2", "April–June: 5 visits × 315 each month = 4,725 total", "May through August: 4 months of 4 visits × 380 = 6,080", "5 people × 3 days = 15 portions × 2 = 30"):
        assert product_off(right) is None, right
