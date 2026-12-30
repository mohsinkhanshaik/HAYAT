"""Ways of working said beside a request (app/agent/methods.py): they fit the kind of work, in other words too, and stay away from everything else."""
from __future__ import annotations

import pytest

from app.agent.methods import METHODS, first_step, fitting, note

PERIOD, RULE, SAME_THING, AGREED, OWED, DAYS, TERMS, WAYS, ORDERS, PAY, CLOCKS, ARRANGE, OFFERS, GAME = (method.name for method in METHODS)


@pytest.mark.parametrize("said, wanted", [
    ("how much rent did we pay between february and july? the landlord raised it twice, the letters are in the rent folder", PERIOD),
    ("what did electricity cost us in total from october 2025 to january 2026", PERIOD),
    ("add up what I earn from March until the end of June, my hourly pay went up in between", PERIOD),
    ("why do some of our deliveries arrive late? it's all in deliveries.csv", RULE),
    ("find the formula behind the numbers in readings.xlsx", RULE),
    ("the shop's price list in prices.csv: how is the price worked out from size and weight", RULE),
    ("help me with the seating for eight guests: Ana must not sit next to Ben, and Caro sits between two men", ARRANGE),
    ("make a rota for the five of us, nobody works two nights in a row and Tom never on Fridays", ARRANGE),
    ("compare the two roofing quotes in my folder and tell me which one i should take", OFFERS),
    ("which of these phone plans is cheaper for me if i use 12 gb a month", OFFERS),
    ("minutes.txt is what was said in our meeting. Who does what by when now?", AGREED),
    ("read the chat with my sister in party.txt, who brings what in the end?", AGREED),
    ("mails/ has our whole thread about the trip. what did we agree on for the hotel in the end", AGREED),
    ("which invoices are still open? the invoices are in bills.csv and what came in is in bank.csv", OWED),
    ("the folder rent holds who should pay and the bank statement, which tenants still owe us something", OWED),
    ("our gym contract is in gym.pdf. if I cancel today, when does it end?", DAYS),
    ("what is the last day to object according to the rules in club/statutes.txt? the letter came on 3 May", DAYS),
    ("the lease is in flat/lease.txt, the letter from the landlord too. Do we have to pay for the painter?", TERMS),
    ("is the broken hinge covered? the warranty and the receipt are in the folder laptop", TERMS),
    ("the bus times are in school/bus.txt and i need five minutes to change. which bus do i take to be there by eight?", WAYS),
    ("ferries.csv has all the crossings. when do we have to leave Dunmore at the latest to catch the night train in Port Ellis", WAYS),
    ("office/stock.csv says what we have left and what we use a week. what should I order today if delivery takes 8 days?", ORDERS),
    ("how much coffee must I buy so that the stock lasts until the end of march? the list is in kitchen.xlsx", ORDERS),
    ("my hours of march are in work/march.xlsx and the rates in work/rates.txt. how much do I get?", PAY),
    ("is my payslip right? the shifts are in shifts.csv, sundays are paid double. calculate it please", PAY),
    ("team.csv says who works from when to when in their own time. when can all of us have a call on Tuesday?", CLOCKS),
    ("our shifts are in shifts.csv, the people sit in different countries. when are at least two of them online together", CLOCKS),
    ("we play a game with one pile of 21 matches, each may take one to three, who takes the last one loses. what is my best first move", GAME),
])
def test_a_way_of_working_fits_the_kind_of_work_in_other_words_too(said, wanted):
    assert wanted in [method.name for method in fitting(said)], said


@pytest.mark.parametrize("said", [
    "I'm in Berlin from Monday to Friday, remind me to pack tomorrow evening", "what's the weather from Tuesday to Thursday in Lisbon", "good morning, how are you doing today?",
    "why is the sky blue and the sunset red?", "play some music from the nineties please", "write a short note to my landlord about the broken heating",
    "what is the best way to learn the guitar at forty", "when does the next train to Bern leave from here?", "is there a direct flight from Oslo to Lima", "should I buy more shares or is the stock too expensive now", "open my schedule for tomorrow please and thanks", "who won the football game last night in Madrid",
])
def test_no_way_of_working_for_talk_and_simple_requests(said):
    assert fitting(said) == [] and note(said) == ""


def test_a_method_says_how_and_never_what_comes_out():
    for method in METHODS:
        assert 120 < len(method.says) < 1400, method.name
    assert note("compare the two roofing quotes in my folder and tell me which one i should take").startswith("How to go about it:\n- Put them on the same footing first")


def test_the_search_for_a_rule_begins_the_work_when_one_table_is_named():
    step = first_step("In exam/readings.csv are readings of a machine. Find the rule behind them and tell me what it shows for dial 9.")
    assert step == {"tool": "find_rule", "arguments": {"path": "exam/readings.csv"}, "why": "Look for a rule that fits every row"}
    assert first_step('why do some orders in "late orders 2026.xlsx" get refused and others not')["arguments"] == {"path": "late orders 2026.xlsx"}
    assert first_step("what do the damaged parcels in parcels.csv and trips.csv have in common, and why only those") is None      # two tables: the brain joins them
    assert first_step("some parcels arrive broken, in work/parcels are the lists. what do all the broken ones have in common?")["arguments"] == {"path": "work/parcels"}
    assert first_step("which month was best in sales.csv") is None and first_step("compare the two phone plans in plans.csv") is None


#: What the example for payments reads.
TABLES = {"bills.csv": "no,to,sum\n71,Lund,80\n72,Ruiz,50\n73,Ruiz,30\n", "bank.csv": "who,text,sum\nLund,\"no. 71, first part\",20\nRuiz,thanks!,80\n",
          "booking.txt": "Booking 8812\nGroup of 12, Tuesday 4 May\n"}


def test_the_example_programs_in_the_methods_run():
    """An example is copied: one that does not run would teach the mistake."""
    import re
    import textwrap

    from app.agent.hands import kit
    from app.compute_sandbox import run_snippet
    from app.exact_working import without_own_copies

    ran = 0
    for method in METHODS:
        begins = re.search(r"(?m)^from \w+ import|^\w+ = \{\}$", method.says)
        if begins is None:
            continue
        start = begins.start()
        lines = method.says[start:].split("\n")
        code = "\n".join(line for line in lines if not line.startswith(("It lists the conditions", "Then tell only")))
        printed = run_snippet(without_own_copies(textwrap.dedent(code)), ready=kit(), data={"FILES": TABLES, "CUT": {}}).strip()
        assert "Error" not in printed and ("total 918" in printed or "1 solutions" in printed or printed.endswith(("cake Jon Sunday\nmusic Ida Saturday", "'came_in': 20.0, 'left': 60.0}\naltogether 60.0", "09:00 to 13:30\n23:00\n7 hours 50 minutes", "ends on 2031-12-31 | has to be there by 2031-11-19 | posted by 2031-11-16", "entry has to be paid\n'group' stands in booking.txt: Group of 12, Tuesday 4 May\ncancel a week before", "8:05 Lund - 8:50 Vik, 9:02 Vik - 9:40 Aros\nleaves later: leaves 8:10, arrives 9:55, 0 changes: 8:10 Lund - 9:55 Aros", "RUNS OUT after 8.0 days, before the delivery: order 9 packs\nstring: lasts until the delivery, 70.0 left then (0 packs would be enough for the 3 weeks after it)", "2031-03-04 8.5 hours 4.5 late 103.0\n2031-03-08 5.0 hours 0.0 late 100.0")) or printed in ("[(2, 17)] winning moves and what they leave", "2 different ones; [[1, 2]]")), printed
        ran += 1
    assert ran == 12


@pytest.mark.parametrize("asked, fits", [
    ("Some people are in work/contacts.csv twice. Which entries belong together, and how many different people are in the list?", True),
    ("are there duplicate customers in my list customers.xlsx? merge them", True), ("find the companies that stand in both tables twice", False),
    ("I told you twice that the meeting is on Friday, not on Thursday", False), ("which month was twice as good as March in sales.csv", True)])
def test_the_same_thing_written_differently(asked, fits):
    """ "0799..." and "+44 799..." were counted as two people (office tasks, 28 December 2026)."""
    names = [method.name for method in fitting(asked)]
    assert ("the same thing written differently" in names) is fits and first_step(asked) is None


def test_the_first_end_leaves_the_whole_notice():
    """ "Always to the end of a calendar quarter" became 31 July (sealed exam, 29 December 2026). Held against a plain search, day by day."""
    from datetime import date, timedelta

    from app.solver_kit import first_end, later

    assert first_end(date(2027, 5, 10), "calendar quarter", months=2) == date(2027, 9, 30) and first_end("2027-12-29", "week", days=3) == date(2028, 1, 2)
    for start in range(0, 800, 7):
        for every, size, notice in (("month", 1, {"months": 1}), ("quarter", 3, {"weeks": 6}), ("half-year", 6, {"days": 45}), ("year", 12, {"months": 3})):
            day = end = date(2027, 1, 1) + timedelta(start)
            while (end + timedelta(1)).day != 1 or end.month % size or later(end, **{name: -much for name, much in notice.items()}) < day:
                end += timedelta(1)
            assert first_end(day, every, **notice) == end, (day, every, notice)
    with pytest.raises(ValueError, match="say 'week'"):
        first_end(date(2027, 5, 10), "fortnight", days=3)


def test_a_condition_is_looked_up_in_the_papers_of_the_case():
    """ "Goods from the sale: a voucher" was applied to an order that says nothing of a sale (29 December 2026)."""
    from app.agent.hands import kit
    from app.compute_sandbox import run_snippet
    from app.exact_working import without_own_copies

    code = without_own_copies("from hayat_tools import stands_in\nprint('voucher' if stands_in('order.txt', 'sale') else 'money back')\nprint('no return' if stands_in('order.txt', 'made to  order', 'custom') else 'return')\n"
            "print([bool(stands_in('order.txt', word)) for word in ('Wholesale', 'whole', 'KETTLE')])")
    printed = run_snippet(code, ready=kit(), data={"FILES": {"order.txt": "Order 1\nkettle, from the Sale, 20.10\nwholesale price"}, "CUT": {}})
    assert "'sale' stands in order.txt: kettle, from the Sale, 20.10\nvoucher\n" in printed and "'made to  order' / 'custom': stands nowhere in order.txt, so this condition is not met\nreturn\n" in printed
    assert printed.strip().endswith("[True, True, True]")
    assert "money back" in run_snippet(code, ready=kit(), data={"FILES": {"order.txt": "Order 1\nkettle, wholesale, 20.10"}, "CUT": {}})


def test_a_way_through_a_timetable_is_searched(capsys):
    """Held against every chain of rides, tried one by one."""
    import random

    from app.solver_kit import ways_through

    def clock(minutes):
        return f"{minutes // 60}:{minutes % 60:02d}"

    def number(text):
        return int(text.split(":")[0]) * 60 + int(text.split(":")[1])

    rng, tried = random.Random(7), 0
    for _round in range(250):
        names = ["A", "B", "C", "D", "E"][:rng.randrange(3, 6)]
        rides = []
        for _ride in range(rng.randrange(4, 12)):
            (one, other), leaves, takes = rng.sample(names, 2), rng.randrange(360, 1200), rng.randrange(10, 90)
            rides.append((one, clock(leaves), other, clock(leaves + takes)))
        ready, change, every = rng.randrange(360, 900), rng.choice([0, 5, 12]), []

        def chains(place, time, way, first, *, rides=rides, change=change, every=every, goal=names[1]):
            for ride in rides:
                if ride in way or ride[0] != place or number(ride[1]) < (time + change if way else time) or ride[2] in {one[0] for one in way} | {place}:
                    continue
                begin = number(ride[1]) if first is None else first
                if ride[2] == goal:
                    every.append((begin, number(ride[3])))
                else:
                    chains(ride[2], number(ride[3]), [*way, ride], begin)

        chains(names[0], ready, [], None)
        if not {names[0], names[1]} <= {place for ride in rides for place in (ride[0], ride[2])}:
            continue
        best = sorted({one for one in every if not any(other != one and other[0] >= one[0] and other[1] <= one[1] for other in every)}, key=lambda one: one[1])
        found = [(number(leaves), number(there)) for leaves, there, _way in ways_through(rides, *names[:2], after=clock(ready), change=change) if "next" not in leaves + there]
        assert found == best, (rides, ready, change)
        tried += 1
    assert tried > 200
    capsys.readouterr()
    assert ways_through([("Vik", "23:40", "Aros", "0:35")], "vik", "Aros", after="22:00") == [("23:40", "0:35 the next day", [("Vik", "23:40", "Aros", "0:35")])]
    assert ways_through([("Vik", "8:00", "Aros", "8:30"), ("Vik", "9:00", "Aros", "9:30")], "Vik", "Aros", after="7:00", by="9:00")[0][0] == "8:00"
    with pytest.raises(KeyError, match="Places: Aros, Vik"):
        ways_through([("Vik", "8:00", "Aros", "8:30")], "Wick", "Aros")


def test_what_has_to_be_ordered_held_against_a_day_by_day_count(capsys):
    import random

    from app.solver_kit import what_to_order

    rng = random.Random(3)
    for _round in range(300):
        there, daily, pack, days, weeks = rng.randrange(0, 90), rng.randrange(1, 9), rng.randrange(2, 30), rng.randrange(1, 20), rng.randrange(1, 9)
        left, empty = there, False
        for _day in range(days):                                                      # used up day by day until the delivery is there
            empty = empty or left < daily
            left = max(0, left - daily)
        packs = 0
        while left + packs * pack < daily * 7 * weeks:
            packs += 1
        assert what_to_order([("x", there, 7 * daily, pack)], days, weeks) == [("x", empty, packs)], (there, daily, pack, days, weeks)
    capsys.readouterr()


def test_hours_in_a_part_of_the_day_held_against_every_minute():
    """A shift walked through hour by hour from 15:30 lost the half hour after 22:00 (29 December 2026)."""
    import random
    from datetime import datetime, timedelta

    from app.solver_kit import hours_within

    assert hours_within("2027-08-02 15:30", "23:00", "22:00", "6:00") == 1.0 and hours_within("2027-08-05 15:30", "00:00", "22:00", "6:00") == 2.0 and hours_within("2027-08-05 15:30", "0:00") == 8.5
    rng = random.Random(5)
    for _round in range(200):
        start = datetime(2027, 3, 1) + timedelta(minutes=rng.randrange(20000))
        end, first, last = start + timedelta(minutes=rng.randrange(1, 2000)), rng.randrange(1440), rng.randrange(1440)
        minutes = sum((first <= at < last) if first < last else (at >= first or at < last) for at in
                      ((start + timedelta(minutes=step)).hour * 60 + (start + timedelta(minutes=step)).minute for step in range(int((end - start).total_seconds() // 60))))
        assert abs(hours_within(start, end, f"{first // 60}:{first % 60:02d}", f"{last // 60}:{last % 60:02d}") - minutes / 60) < 1e-9, (start, end, first, last)


def test_a_condition_that_is_not_met_is_not_applied():
    from app.agent.methods import applied_all_the_same, not_met

    printed = ["'sale': stands nowhere in order.txt, so this condition is not met\nmoney", "'made to order' / 'custom': stands nowhere in order.txt, so this condition is not met"]
    missing = not_met(printed, {"order.txt": "toaster, 20.10", "terms.txt": "Goods from the sale: a voucher."})
    assert not_met(["'40.00': stands nowhere in order.txt, so this condition is not met"], {"order.txt": "27.81"}) == {}
    assert missing == {"sale": "order.txt", "made to order": "order.txt", "custom": "order.txt"} and not_met(printed, {"order.txt": "toaster, from the sale"}).keys() == {"made to order", "custom"}
    for wrong in ("You'll get a voucher, not a refund, because the terms say goods from the sale are not refunded.", "A voucher: it was a sale item.",
                  "You get a voucher, not a cash refund \u2014 the terms say goods from the sale are not refunded."):
        assert applied_all_the_same(wrong, missing) == "sale", wrong
    for right in ("You get your money back; your order doesn't say the kettle was from the sale.", "The voucher rule only applies to goods from the sale, so it is a refund.", "You get your money back.",
                  "If it was from the sale you would get a voucher.", "It is not a sale item, so you get your money back. Goods from the sale get a voucher."):
        assert applied_all_the_same(right, missing) == "", right


def test_the_conditions_of_the_terms_are_held_against_the_papers_of_the_case():
    from app.agent.methods import not_met, unmet

    terms = "Sending something back\n\nYou can send goods back within 21 days.\nGoods from the sale are not refunded; you get a voucher for them.\nFor goods above 50.00 we pay for the parcel.\nGoods made to order are excluded."
    assert unmet({"terms.txt": terms, "order.txt": "Order 35816\ndesk lamp, 102.36\nwholesale\ndelivered on 4 September 2027"}) == {"sale": "order.txt"}
    assert unmet({"terms.txt": terms, "order.txt": "desk lamp, from the sale, 102.36"}) == {} and unmet({"terms.txt": terms}) == {} and unmet({"a.csv": "x,y", "order.txt": "a sale"}) == {}
    assert unmet({"club/rules.txt": "Tickets for children cost half.\nMembers with a season ticket pay nothing.", "booking.txt": "two tickets, 4 May"}) == {"children": "booking.txt", "season": "booking.txt"}
    printed = ["'sale': stands nowhere in D:\\x\\order.txt, so this condition is not met"]
    assert not_met(printed, {"order.txt": "a lamp"}) == {"sale": "order.txt"} and not_met(printed, {"order.txt": "from the sale"}) == {}
